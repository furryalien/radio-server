"""HTTP hardening applied around the whole app (ADR 0187): a body-size bound and response headers.

Pure ASGI rather than ``BaseHTTPMiddleware``: the WebSocket audio paths pass through untouched.
"""

from __future__ import annotations

from fastapi import HTTPException, status
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

#: Largest request body accepted on any route but `UNBOUNDED_PATHS`. FastAPI reads a JSON body into
#: memory BEFORE it runs the token dependency, so without this anyone who could reach the port could
#: exhaust the process — the one holding PTT — with no credential. The largest real body is the
#: Mumble server list, a few KiB.
MAX_BODY_BYTES = 1024 * 1024

#: Routes that take the raw `Request` and so authenticate first; they bound the body themselves.
UNBOUNDED_PATHS = frozenset({"/transmit"})

#: ``data:`` in ``script-src`` is for the audio worklets, which Vite inlines as ``data:`` URLs — drop
#: it and Listen and Talk stop working. ``ws:``/``wss:`` are spelled out because older Safari does not
#: read ``'self'`` as covering them. ``frame-ancestors`` is the load-bearing one: a remembered token
#: means a framed control panel would be one stolen click away from keying the transmitter.
CONTENT_SECURITY_POLICY = "; ".join((
    "default-src 'self'",
    "script-src 'self' data:",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data:",
    "font-src 'self' data:",
    "connect-src 'self' ws: wss:",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
))

SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class HardeningMiddleware:
    """Bound request bodies and stamp `SECURITY_HEADERS` on every HTTP response."""

    def __init__(self, app: ASGIApp, *, max_body: int = MAX_BODY_BYTES) -> None:
        self._app = app
        self._max_body = max_body

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                # Live codes and freshly minted secrets travel as JSON; none of it belongs in a cache.
                if headers.get("content-type", "").startswith("application/json"):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        if scope["path"] in UNBOUNDED_PATHS:
            await self._app(scope, receive, send_with_headers)
            return

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self._max_body:
            response = JSONResponse(
                {"detail": self._detail()}, status_code=status.HTTP_413_CONTENT_TOO_LARGE
            )
            await response(scope, receive, send_with_headers)
            return

        received = 0

        async def bounded_receive() -> Message:
            # A chunked body declares no length, so count what actually arrives.
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self._max_body:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, self._detail())
            return message

        await self._app(scope, bounded_receive, send_with_headers)

    def _detail(self) -> str:
        return f"request body exceeds {self._max_body} bytes"
