"""Collect OpenAI chat-completion deltas without exposing tool arguments."""
from types import SimpleNamespace


class StreamCancelled(Exception):
    """The browser is no longer awaiting this response."""


def collect_completion(client, request_args, emit, cancelled, *, show_draft):
    """Preserve the original message and usage contract across streamed rounds."""
    stream = client.chat.completions.create(
        **request_args, stream=True, stream_options={"include_usage": True}
    )
    content = []
    calls = {}
    usage = None
    draft_visible = False
    finished = False
    try:
        for chunk in stream:
            if cancelled():
                raise StreamCancelled()
            if getattr(chunk, "usage", None) is not None:
                usage = chunk.usage
            for choice in chunk.choices:
                if choice.finish_reason is not None:
                    finished = True
                delta = choice.delta
                for part in delta.tool_calls or []:
                    if draft_visible:
                        emit({"type": "reset"})
                        draft_visible = False
                    call = calls.setdefault(part.index, {
                        "id": "", "type": "function",
                        "function": {"name": "", "arguments": ""},
                    })
                    call["id"] += part.id or ""
                    if part.function:
                        call["function"]["name"] += part.function.name or ""
                        call["function"]["arguments"] += part.function.arguments or ""
                if delta.content:
                    content.append(delta.content)
                    if show_draft and not calls:
                        emit({"type": "delta", "text": delta.content})
                        draft_visible = True
        if not finished:
            raise RuntimeError("Provider stream ended before completion.")
    except Exception:
        if draft_visible:
            emit({"type": "reset"})
        raise
    finally:
        stream.close()

    payload = {"role": "assistant", "content": "".join(content) or None}
    if calls:
        payload["tool_calls"] = [calls[index] for index in sorted(calls)]
    message = SimpleNamespace(
        content=payload["content"],
        tool_calls=[
            SimpleNamespace(id=call["id"], function=SimpleNamespace(**call["function"]))
            for call in payload.get("tool_calls", [])
        ],
        model_dump=lambda **kwargs: {k: v for k, v in payload.items() if v is not None},
    )
    return message, usage
