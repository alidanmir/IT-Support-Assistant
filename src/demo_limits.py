"""Thread-safe, process-local demo request and generation-token budgets."""
from __future__ import annotations

import os
import re
import threading
import time
from collections import defaultdict, deque

try:
    import tiktoken

    _ENCODING = tiktoken.get_encoding("o200k_base")
    _TOKENIZER_MODE = "tiktoken"
except Exception:
    # Tokenizer data is normally bundled/cached in deployed environments, but
    # loading it can otherwise make an offline test or degraded deployment try
    # to reach OpenAI's blob storage during module import. A conservative local
    # approximation keeps the safety budget active without requiring network.
    class _FallbackEncoding:
        _pattern = re.compile(r"\w+|[^\w\s]", re.UNICODE)

        def encode(self, text, disallowed_special=()):
            return self._pattern.findall(str(text))

        def decode(self, tokens):
            return " ".join(str(token) for token in tokens)

    _ENCODING = _FallbackEncoding()
    _TOKENIZER_MODE = "local_approximation"


class DemoLimitExceeded(Exception):
    pass


def configured_token_limit(name, previous_default, new_default):
    """Migrate stale v1 defaults on existing manually configured deployments."""
    raw = os.getenv(name)
    if raw is None:
        return new_default
    value = int(raw)
    if value == previous_default and os.getenv("DEMO_TOKEN_LIMITS_CONFIG_VERSION") != "2":
        return new_default
    return value


def estimate_tokens(text: str) -> int:
    return len(_ENCODING.encode(text, disallowed_special=()))


def truncate_tokens(text: str, maximum: int) -> str:
    tokens = _ENCODING.encode(text, disallowed_special=())
    return text if len(tokens) <= maximum else _ENCODING.decode(tokens[:maximum])


def reported_tokens(usage):
    """Return provider usage, or None when usage was not delivered."""
    if usage is None:
        return None
    data = usage if isinstance(usage, dict) else (
        usage.model_dump() if hasattr(usage, "model_dump") else vars(usage)
    )
    total = data.get("total_tokens")
    if total is None:
        prompt, completion = data.get("prompt_tokens"), data.get("completion_tokens")
        if prompt is None or completion is None:
            return None
        total = prompt + completion
    return max(0, int(total))


class RequestReservation:
    """One request owns a concurrency slot; each model round owns a token hold."""

    def __init__(self, budget, session_id, initial_hold):
        self.budget = budget
        self.session_id = session_id
        self.hold = initial_hold
        self.call_started = False
        self.closed = False

    def begin_call(self, estimated_input, max_output):
        budget = self.budget
        if estimated_input > budget.input_tokens:
            raise DemoLimitExceeded("The context is too large. Try a shorter question.")
        amount = estimated_input + max_output
        with budget._lock:
            if self.closed or self.call_started:
                raise RuntimeError("Invalid token reservation state.")
            total = budget._tokens[self.session_id] + budget._reserved[self.session_id]
            if total - self.hold + amount > budget.cumulative_tokens:
                raise DemoLimitExceeded("Session token allowance exhausted. Please try again in a new session.")
            budget._reserved[self.session_id] += amount - self.hold
            self.hold = amount
            self.call_started = True

    def settle_call(self, usage):
        """Replace the hold with reported usage, or the estimate if unreported."""
        actual = reported_tokens(usage)
        with self.budget._lock:
            if not self.call_started or self.closed:
                raise RuntimeError("No active model call to settle.")
            self.budget._reserved[self.session_id] -= self.hold
            self.budget._tokens[self.session_id] += self.hold if actual is None else actual
            self.hold = 0
            self.call_started = False

    def finish(self):
        """Release exactly once, retaining unknown in-flight usage conservatively."""
        with self.budget._lock:
            if self.closed:
                return
            self.budget._reserved[self.session_id] -= self.hold
            if self.call_started:
                self.budget._tokens[self.session_id] += self.hold
            self.hold = 0
            self.call_started = False
            self.closed = True
            self.budget._active -= 1


class InMemoryBudget:
    def __init__(self, *, session_requests, client_requests, application_requests,
                 input_tokens, cumulative_tokens, concurrent_requests):
        self.session_requests = session_requests
        self.client_requests = client_requests
        self.application_requests = application_requests
        self.input_tokens = input_tokens
        self.cumulative_tokens = cumulative_tokens
        self.concurrent_requests = concurrent_requests
        self._lock = threading.Lock()
        self._sessions = defaultdict(deque)
        self._clients = defaultdict(deque)
        self._application = deque()
        self._tokens = defaultdict(int)
        self._reserved = defaultdict(int)
        self._active = 0

    def reserve(self, session_id: str, client_id: str, estimated_tokens: int,
                cumulative_tokens: int | None = None) -> RequestReservation:
        cumulative_tokens = cumulative_tokens if cumulative_tokens is not None else estimated_tokens
        if estimated_tokens > self.input_tokens:
            raise DemoLimitExceeded("The context is too large. Try a shorter question.")
        now = time.monotonic()
        with self._lock:
            for bucket in (self._sessions[session_id], self._clients[client_id], self._application):
                while bucket and now - bucket[0] >= 60:
                    bucket.popleft()
            if self._active >= self.concurrent_requests:
                raise DemoLimitExceeded("Concurrent request limit reached.")
            if len(self._sessions[session_id]) >= self.session_requests:
                raise DemoLimitExceeded("Session request limit reached.")
            if len(self._clients[client_id]) >= self.client_requests:
                raise DemoLimitExceeded("Client request limit reached.")
            if len(self._application) >= self.application_requests:
                raise DemoLimitExceeded("Application request allowance exhausted.")
            if self._tokens[session_id] + self._reserved[session_id] + cumulative_tokens > self.cumulative_tokens:
                raise DemoLimitExceeded("Session token allowance exhausted. Please try again in a new session.")
            self._sessions[session_id].append(now)
            self._clients[client_id].append(now)
            self._application.append(now)
            self._reserved[session_id] += cumulative_tokens
            self._active += 1
            return RequestReservation(self, session_id, cumulative_tokens)
