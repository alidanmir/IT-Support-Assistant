import asyncio
import json
import os
import re
import threading
import time
from collections import defaultdict, deque

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from openai import OpenAI
from pydantic import BaseModel, Field

from src.agent import SYSTEM_PROMPT, support_chat
from src.citations import validate_sources
from src.context import fit_model_prompt, prompt_tokens, stored_turn, trim_history
from src.demo_auth import (
    AuthenticationError,
    AuthenticationRateLimited,
    DemoAuth,
)
from src.demo_limits import DemoLimitExceeded, InMemoryBudget, configured_token_limit
from src.observability import RequestTrace
from src.policy_documents import policy_pdf_path
from src.retrieval import build_policy_index, get_embedding_status, ingest_documents
from src.streaming import StreamCancelled
from src.tools import assistant_tools

load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")

client = OpenAI(
    api_key=api_key,
    default_headers={"Accept-Encoding": "identity"},
    timeout=30.0,
    max_retries=1,
) if api_key else None


policies = build_policy_index(client)
if os.getenv("IT_SUPPORT_SKIP_STARTUP_INGEST") != "1":
    ingest_documents(client)


app = FastAPI(
    title="IT Support Assistant API"
)


allowed_origins = [origin.strip() for origin in os.getenv(
    "DEMO_ALLOWED_ORIGINS",
    "http://localhost:5173,https://it-support-assistant-theta.vercel.app",
).split(",") if origin.strip()]
allowed_origin_regex = os.getenv(
    "DEMO_ALLOWED_ORIGIN_REGEX",
    r"^https://it-support-assistant-[a-z0-9-]+-it-support-assistant\.vercel\.app$",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=allowed_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_safety_guard(request: Request, call_next):
    """Best-effort per-instance abuse and request-size protection."""
    if request.url.path in {"/chat", "/chat/stream"}:
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "Request body is too large."}, status_code=413)
        now = time.monotonic()
        bucket = request_windows[request.client.host if request.client else "unknown"]
        while bucket and now - bucket[0] >= 60:
            bucket.popleft()
        if len(bucket) >= MAX_REQUESTS_PER_MINUTE:
            return JSONResponse({"detail": "Rate limit exceeded."}, status_code=429)
        bucket.append(now)
    return await call_next(request)


# Stores conversation history for each browser session
sessions = {}
session_generations = defaultdict(int)
session_locks = defaultdict(threading.RLock)
request_windows = defaultdict(deque)
MAX_BODY_BYTES = 64 * 1024
MAX_QUESTION_CHARS = 4000
MAX_HISTORY_MESSAGES = int(os.getenv("DEMO_MAX_HISTORY_MESSAGES", "40"))
MAX_REQUESTS_PER_MINUTE = int(os.getenv("DEMO_MAX_REQUESTS_PER_MINUTE", "30"))
MAX_SESSION_REQUESTS = int(os.getenv("DEMO_MAX_REQUESTS_PER_SESSION", "40"))
MAX_CLIENT_REQUESTS = int(os.getenv("DEMO_MAX_REQUESTS_PER_CLIENT", "60"))
MAX_APPLICATION_REQUESTS = int(os.getenv("DEMO_MAX_APPLICATION_REQUESTS", "500"))
MAX_INPUT_TOKENS = configured_token_limit("DEMO_MAX_INPUT_TOKENS", 1200, 8000)
MAX_OUTPUT_TOKENS = configured_token_limit("DEMO_MAX_OUTPUT_TOKENS", 800, 2000)
MAX_CUMULATIVE_TOKENS = configured_token_limit("DEMO_MAX_CUMULATIVE_TOKENS", 20000, 250000)
MAX_CONCURRENT_REQUESTS = int(os.getenv("DEMO_MAX_CONCURRENT_REQUESTS", "4"))
MAX_TOOL_CALLS = int(os.getenv("DEMO_MAX_TOOL_CALLS", "3"))
budget = InMemoryBudget(
    session_requests=MAX_SESSION_REQUESTS,
    client_requests=MAX_CLIENT_REQUESTS,
    application_requests=MAX_APPLICATION_REQUESTS,
    input_tokens=MAX_INPUT_TOKENS,
    cumulative_tokens=MAX_CUMULATIVE_TOKENS,
    concurrent_requests=MAX_CONCURRENT_REQUESTS,
)
auth = DemoAuth()
bearer = HTTPBearer(auto_error=False)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    session_id: str | None = Field(default=None, max_length=128)


class AnonymousSessionResponse(BaseModel):
    access_token: str
    session_id: str
    expires_at: int


class ChatResponse(BaseModel):
    response: str
    session_id: str
    source_id: str | None = None
    ticket: dict | None = None
    sources: list[dict] = []
    route: str | None = None
    tool_activity: list[dict] = []
    web_used: bool = False
    request_id: str | None = None
    embedding_mode: str | None = None
    degraded: bool = False
    generation_degraded: bool = False


def get_latest_tool_data(history, answer=None, *, generation_degraded=False):
    """
    Get any policy source or ticket returned
    by a tool during the current request.
    """

    source_id = None
    ticket = None
    source_candidates = []
    retrieved_sources = []
    activity = []
    embedding_mode = None
    degraded = False

    for message in reversed(history):

        if message.get("role") != "tool":
            continue

        try:
            result = json.loads(message["content"])
        except (json.JSONDecodeError, TypeError):
            continue

        if source_id is None and result.get("source_id"):
            source_id = result["source_id"]

        if ticket is None and result.get("ticket_id"):
            ticket = result
        if result.get("embedding_mode"):
            embedding_mode = result["embedding_mode"]
            degraded = bool(result.get("degraded", False))
        for item in result.get("results", []):
            if not isinstance(item, dict):
                continue
            retrieved_sources.append(item)
            if item.get("document_id") or item.get("source_filename") or item.get("url"):
                source_candidates.append(item)

        # Full PDF reads expose their actual pages and section titles as evidence.
        if result.get("document_id") and result.get("pages"):
            for page in result["pages"]:
                item = {key: result.get(key) for key in (
                    "document_id", "policy_id", "title", "source_filename", "source_type", "last_updated"
                )}
                item.update({"page_number": page["page_number"], "section": page["section"]})
                source_candidates.append(item)
                retrieved_sources.append(item)
        elif result.get("source_id") and not result.get("results") and result.get("content"):
            # Compatibility with legacy tool responses: verify the ID against the
            # PDF catalog, but never claim a page that the tool did not return.
            policy = next((p for p in policies if p["id"] == result["source_id"]), None)
            if policy:
                item = {
                    "document_id": policy["id"], "policy_id": policy["id"],
                    "title": policy["title"], "source_filename": policy["source_filename"],
                    "source_type": "internal_policy",
                }
                source_candidates.append(item)
                retrieved_sources.append(item)

        if source_id is not None and ticket is not None:
            break

    sources = validate_sources(source_candidates, retrieved_sources)
    if answer is not None:
        # When the response explicitly cites policy pages, do not display every
        # retrieved page as if it were used. Keep actual public search links
        # available in degraded mode (the answer labels them as unsynthesized).
        cited_pages = set()
        for policy_id, page_list in re.findall(
            r"\b(IT-\d{3})\s*[,;·:]?\s*pages?\s+(\d+(?:\s*(?:[-–—,]|and)\s*\d+)*)", answer, re.I
        ):
            # Bound ranges and intersect with the retrieved pages below.
            for segment in re.split(r"\s*(?:,|and)\s*", page_list, flags=re.I):
                numbers = [int(number) for number in re.findall(r"\d+", segment)]
                if len(numbers) == 1 and 0 < numbers[0] <= 100:
                    cited_pages.add((policy_id.upper(), numbers[0]))
                elif len(numbers) == 2 and 0 < numbers[0] <= numbers[1] <= 100:
                    cited_pages.update((policy_id.upper(), p) for p in range(numbers[0], numbers[1] + 1))
        cited_docs = set(re.findall(r"\bSYN-[A-Z0-9-]+\b", answer))
        if cited_pages or cited_docs or generation_degraded:
            sources = [item for item in sources if (
                item.get("url")
                or (item.get("policy_id") or item.get("document_id"), item.get("page_number")) in cited_pages
                or item.get("document_id") in cited_docs
                or (not generation_degraded and not item.get("page_number") and item.get("document_id") in answer)
            )]
            # The frontend's legacy source-ID fallback must not resurrect a
            # policy that was not cited in the current response.
            if source_id and not any(source_id in (item.get("policy_id"), item.get("document_id")) for item in sources):
                source_id = next((item.get("policy_id") or item.get("document_id") for item in sources if not item.get("url")), None)
    return source_id, ticket, sources, activity, embedding_mode, degraded



def _tool_activity(history):
    results = {
        message.get("tool_call_id"): message
        for message in history
        if message.get("role") == "tool"
    }
    activity = []
    for message in history:
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls", []):
            tool_result = results.get(call.get("id"))
            try:
                result = json.loads(tool_result.get("content", "{}")) if tool_result else {"error": "Tool result missing."}
            except (TypeError, json.JSONDecodeError):
                result = {"error": "Tool result was invalid."}
            if result.get("blocked"):
                status = "blocked"
            elif result.get("error") or result.get("unavailable") or result.get("rate_limited"):
                status = "failed"
            else:
                status = "completed"
            execution = result.get("_execution", {}).get("mode", "unknown")
            activity.append({"tool": call.get("function", {}).get("name", "unknown"), "status": status, "execution": execution})
    return activity


@app.get("/")
def root():
    return {
        "message": "IT Support Assistant API is running",
        "release": os.getenv("RENDER_GIT_COMMIT"),
        "provider_configuration": {
            "openai_configured": client is not None,
            "tavily_configured": bool(os.getenv("TAVILY_API_KEY")),
            "langsmith_tracing_configured": bool(os.getenv("LANGSMITH_API_KEY")) and
                (os.getenv("LANGSMITH_TRACING", "").lower() in {"1", "true", "yes"}
                 or os.getenv("LANGCHAIN_TRACING_V2", "").lower() in {"1", "true", "yes"}),
        },
        "token_limits": {
            "input": MAX_INPUT_TOKENS,
            "output": MAX_OUTPUT_TOKENS,
            "session": MAX_CUMULATIVE_TOKENS,
        }
    }


def _client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _session_from_credentials(credentials: HTTPAuthorizationCredentials | None) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Anonymous demo session required.")
    try:
        return auth.verify(credentials.credentials)
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from None


@app.post("/auth/anonymous", response_model=AnonymousSessionResponse)
def create_anonymous_session(request: Request):
    try:
        return auth.issue_anonymous_session(_client_key(request))
    except AuthenticationRateLimited as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None


class PolicyPage(BaseModel):
    page_number: int
    section: str
    content: str


class CompanyPolicy(BaseModel):
    id: str
    title: str
    version: str
    last_updated: str
    source_filename: str
    content: str
    pages: list[PolicyPage]


@app.get("/policies", response_model=list[CompanyPolicy])
def list_company_policies(
    response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
):
    """Expose only authored demo policies, from the same PDF index used by retrieval."""
    _session_from_credentials(credentials)
    response.headers["Cache-Control"] = "no-store"
    return policies


@app.get("/policies/{policy_id}/pdf")
def download_company_policy(
    policy_id: str,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
):
    """Serve only allowlisted, version-controlled policy PDFs."""
    _session_from_credentials(credentials)
    try:
        path = policy_pdf_path(policy_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Policy was not found.") from None
    return FileResponse(path, media_type="application/pdf", filename=path.name,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@app.post("/conversation/reset")
def reset_conversation(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    session_id = _session_from_credentials(credentials)
    lock = session_locks[session_id]
    with lock:
        sessions[session_id] = []
        session_generations[session_id] += 1
    return {"session_id": session_id, "reset": True}


def _prepare_chat(request, http_request, credentials):
    session_id = _session_from_credentials(credentials)
    if request.session_id and request.session_id != session_id:
        raise HTTPException(status_code=403, detail="Session does not own this conversation.")
    if client is None:
        raise HTTPException(status_code=503, detail="OpenAI provider is not configured.")
    try:
        with session_locks[session_id]:
            bounded_history = trim_history(sessions.get(session_id, []),
                                           token_limit=MAX_INPUT_TOKENS,
                                           max_messages=MAX_HISTORY_MESSAGES)
            generation = session_generations[session_id]
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + bounded_history + [
            {"role": "user", "content": request.question}
        ]
        fitted = fit_model_prompt(messages, len(bounded_history), max_input_tokens=MAX_INPUT_TOKENS,
                                  tools=assistant_tools)
        bounded_history = fitted[1:-1]
        input_tokens = prompt_tokens(fitted, assistant_tools)
        reservation = budget.reserve(
            session_id, _client_key(http_request), input_tokens,
            input_tokens + MAX_OUTPUT_TOKENS,
        )
    except DemoLimitExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from None
    return session_id, bounded_history, generation, reservation


def _run_chat(request, prepared, *, stream_event=None, cancelled=lambda: False):
    session_id, history, generation, reservation = prepared
    try:
        trace = RequestTrace()
        if cancelled():
            raise StreamCancelled()
        history_start = len(history)

        response = support_chat(
            request.question,
            history,
            client,
            policies,
            max_tool_rounds=MAX_TOOL_CALLS,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            max_input_tokens=MAX_INPUT_TOKENS,
            usage_reservation=reservation,
            owner_session_id=session_id,
            trace=trace,
            **({"stream_event": stream_event, "cancelled": cancelled} if stream_event else {}),
        )

        current_turn = history[history_start:]
        source_id, ticket, sources, activity, embedding_mode, degraded = get_latest_tool_data(current_turn, response, generation_degraded=trace.generation_degraded)
        with session_locks[session_id]:
            if cancelled():
                raise StreamCancelled()
            if generation != session_generations[session_id]:
                raise HTTPException(status_code=409, detail="Conversation was reset while the request was in flight.")
            if session_id not in sessions and len(sessions) >= 1000:
                sessions.pop(next(iter(sessions)))
            sessions[session_id] = trim_history(
                history[:history_start] + stored_turn(request.question, response or "", ticket),
                token_limit=MAX_INPUT_TOKENS, max_messages=MAX_HISTORY_MESSAGES,
            )
        activity = _tool_activity(current_turn)
        tool_names = [item["tool"] for item in activity]
        route = "ticket" if any(name in {"create_dock_ticket", "get_ticket"} for name in tool_names) else (
            "web" if any(item["tool"] in {"web_search", "fetch_page"} and item["status"] == "completed" for item in activity) else "knowledge"
        )
        trace_data = trace.finish(route, tools=tool_names, session_id=session_id,
                                  embedding_mode=get_embedding_status().get("embedding_mode"))

        return ChatResponse(
            response=response,
            session_id=session_id,
            source_id=source_id,
            ticket=ticket, sources=sources, route=route, tool_activity=activity,
            web_used="web_search" in tool_names or "fetch_page" in tool_names,
            request_id=trace_data["request_id"], embedding_mode=embedding_mode or trace_data.get("embedding_mode"), degraded=degraded or trace.generation_degraded, generation_degraded=trace.generation_degraded
        )
    finally:
        reservation.finish()


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, http_request: Request,
         credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    return _run_chat(request, _prepare_chat(request, http_request, credentials))


@app.post("/chat/stream")
async def chat_stream(request: ChatRequest, http_request: Request,
                      credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    # Authentication, size and quota checks occur before response headers.
    prepared = _prepare_chat(request, http_request, credentials)
    loop = asyncio.get_running_loop()
    events = asyncio.Queue()
    disconnected = threading.Event()

    def cancelled():
        return disconnected.is_set() or session_generations[prepared[0]] != prepared[2]

    def emit(event):
        if not disconnected.is_set():
            try:
                loop.call_soon_threadsafe(events.put_nowait, event)
            except RuntimeError:
                disconnected.set()

    def worker():
        try:
            result = _run_chat(request, prepared, stream_event=emit, cancelled=cancelled)
            emit({"type": "final", "data": result.model_dump(mode="json")})
        except StreamCancelled:
            emit({"type": "error", "message": "Conversation was reset or interrupted."})
        except HTTPException as exc:
            emit({"type": "error", "message": str(exc.detail)})
        except Exception:
            emit({"type": "error", "message": "The response was interrupted. Please try again."})

    async def body():
        try:
            yield '{"type":"status"}\n'
            while True:
                try:
                    event = await asyncio.wait_for(events.get(), timeout=10)
                except TimeoutError:
                    event = {"type": "status"}
                yield json.dumps(event, ensure_ascii=False) + "\n"
                if event["type"] in {"final", "error"}:
                    break
        finally:
            disconnected.set()

    # Start immediately so a disconnect before body iteration cannot leak a budget slot.
    try:
        threading.Thread(target=worker, daemon=True).start()
    except Exception:
        prepared[3].finish()
        raise
    return StreamingResponse(body(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})
