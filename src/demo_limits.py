"""Process-local demo request and token budgets."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class DemoLimitExceeded(Exception):
    pass


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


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
        self._active = 0

    def reserve(self, session_id: str, client_id: str, estimated_tokens: int,
                cumulative_tokens: int | None = None) -> None:
        cumulative_tokens = cumulative_tokens if cumulative_tokens is not None else estimated_tokens
        if estimated_tokens > self.input_tokens:
            raise DemoLimitExceeded("Input token limit exceeded.")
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
            if self._tokens[session_id] + cumulative_tokens > self.cumulative_tokens:
                raise DemoLimitExceeded("Session token allowance exhausted.")
            self._sessions[session_id].append(now)
            self._clients[client_id].append(now)
            self._application.append(now)
            self._tokens[session_id] += cumulative_tokens
            self._active += 1

    def release(self) -> None:
        with self._lock:
            self._active = max(0, self._active - 1)
