"""Lightweight signed anonymous sessions for the public portfolio deployment."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from collections import defaultdict, deque


class AuthenticationError(Exception):
    status_code = 401


class AuthenticationRateLimited(AuthenticationError):
    status_code = 429


class DemoAuth:
    def __init__(self):
        self._secret = os.getenv("DEMO_SESSION_SECRET", "").encode() or secrets.token_bytes(32)
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    @property
    def ttl_seconds(self) -> int:
        return max(300, min(int(os.getenv("DEMO_SESSION_TTL_SECONDS", "3600")), 86400))

    @property
    def max_issues_per_minute(self) -> int:
        return max(1, int(os.getenv("DEMO_SESSION_ISSUES_PER_MINUTE", "5")))

    def issue_anonymous_session(self, client_key: str) -> dict[str, str | int]:
        """Issue a signed, expiring session without exposing provider credentials."""
        now = time.time()
        attempts = self._attempts[client_key]
        while attempts and now - attempts[0] >= 60:
            attempts.popleft()
        if len(attempts) >= self.max_issues_per_minute:
            raise AuthenticationRateLimited("Too many demo sessions requested. Please try again shortly.")
        attempts.append(now)
        session_id = str(uuid.uuid4())
        expires_at = int(now + self.ttl_seconds)
        payload = self._encode({"sid": session_id, "exp": expires_at})
        signature = hmac.new(self._secret, payload, hashlib.sha256).digest()
        token = f"{payload.decode()}.{self._b64(signature)}"
        return {"access_token": token, "session_id": session_id, "expires_at": expires_at}

    def verify(self, token: str) -> str:
        try:
            payload_text, signature_text = token.split(".", 1)
            payload = payload_text.encode()
            expected = hmac.new(self._secret, payload, hashlib.sha256).digest()
            if not hmac.compare_digest(self._b64(expected), signature_text):
                raise ValueError
            data = json.loads(self._unb64(payload_text))
            if int(data["exp"]) <= int(time.time()):
                raise ValueError
            return str(data["sid"])
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, UnicodeError, binascii.Error):
            raise AuthenticationError("Invalid or expired demo session.") from None

    @staticmethod
    def _b64(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    @staticmethod
    def _encode(value: dict) -> bytes:
        raw = json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    @staticmethod
    def _unb64(value: str) -> str:
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode()
