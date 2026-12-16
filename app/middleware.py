"""純 ASGI 閘門：在讀取請求本文之前先驗證，並限制本文大小。

順序：/v1/* 驗證（含失敗限速）→ Content-Length／實際位元組數上限 → 才交給 FastAPI 解析。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections import defaultdict, deque

from .errors import ApiError


class _TooLarge(Exception):
    pass


class FailureLimiter:
    def __init__(self, limit: int, window_s: int):
        self.limit = limit
        self.window = window_s
        self._fails: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, who: str, now: float) -> deque[float]:
        q = self._fails[who]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, who: str) -> bool:
        return len(self._prune(who, time.monotonic())) >= self.limit

    def record(self, who: str) -> None:
        now = time.monotonic()
        self._prune(who, now).append(now)


def _key_ok(header_value: str | None, api_key: str) -> bool:
    if not header_value or not header_value.lower().startswith("bearer "):
        return False
    given = header_value[7:].strip().encode()
    # 先雜湊再常數時間比對，避免長度側信道
    return hmac.compare_digest(hashlib.sha256(given).digest(), hashlib.sha256(api_key.encode()).digest())


class Gate:
    def __init__(self, app, api_key: str, max_body: int, limiter: FailureLimiter):
        self.app = app
        self.api_key = api_key
        self.max_body = max_body
        self.limiter = limiter

    async def _reject(self, send, err: ApiError, extra_headers=()):
        body = json.dumps(err.body()).encode()
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
        headers += list(extra_headers)
        await send({"type": "http.response.start", "status": err.status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        headers = {k.lower(): v for k, v in scope.get("headers", [])}

        if path == "/health" or path.startswith("/v1/"):
            who = (scope.get("client") or ("?", 0))[0]
            if self.limiter.blocked(who):
                return await self._reject(send, ApiError("rate_limited"), [(b"retry-after", b"60")])
            auth = headers.get(b"authorization", b"").decode("latin-1")
            if not _key_ok(auth, self.api_key):
                self.limiter.record(who)
                return await self._reject(send, ApiError("unauthorized"), [(b"www-authenticate", b"Bearer")])

            if not path.startswith("/v1/"):
                return await self.app(scope, receive, send)

            limit = self.max_body + 64 * 1024  # multipart 框架開銷
            cl = headers.get(b"content-length")
            if cl is not None:
                try:
                    if int(cl) > limit:
                        return await self._reject(send, ApiError("file_too_large"))
                except ValueError:
                    return await self._reject(send, ApiError("bad_request"))

            total = 0
            started = False

            async def limited_receive():
                nonlocal total
                msg = await receive()
                if msg["type"] == "http.request":
                    total += len(msg.get("body", b""))
                    if total > limit:
                        raise _TooLarge
                return msg

            async def tracking_send(message):
                nonlocal started
                if message["type"] == "http.response.start":
                    started = True
                await send(message)

            try:
                return await self.app(scope, limited_receive, tracking_send)
            except _TooLarge:
                if not started:
                    return await self._reject(send, ApiError("file_too_large"))
                raise

        return await self.app(scope, receive, send)
