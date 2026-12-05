"""Request guards that run before FastAPI parses request bodies."""

from typing import Any, Awaitable, Callable

from starlette.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger(__name__)


ASGIApp = Callable[[dict[str, Any], Callable[..., Awaitable[Any]], Callable[..., Awaitable[Any]]], Awaitable[None]]


class RequestBodySecurityMiddleware:
    """Bound API request bodies and require JSON for API mutation bodies."""

    def __init__(self, app: ASGIApp, max_body_bytes: int, max_json_nesting: int = 64) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.max_json_nesting = max_json_nesting

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Awaitable[Any]], send: Callable[..., Awaitable[Any]]) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                content_length = int(raw_length)
            except ValueError:
                await self._respond(send, 400, "Invalid Content-Length header.")
                return
            if content_length < 0:
                await self._respond(send, 400, "Invalid Content-Length header.")
                return
            if content_length > self.max_body_bytes:
                await self._respond(send, 413, "Request body exceeds the configured size limit.")
                return

        body = bytearray()
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > self.max_body_bytes:
                await self._respond(send, 413, "Request body exceeds the configured size limit.")
                return
            body.extend(chunk)
            more_body = message.get("more_body", False)

        if body and scope.get("path", "").startswith("/api/v1/") and method in {
            "POST", "PUT", "PATCH", "DELETE"
        }:
            content_type = headers.get(b"content-type", b"").decode("latin-1").split(";", 1)[0].strip().lower()
            if content_type != "application/json" and not (
                content_type.startswith("application/") and content_type.endswith("+json")
            ):
                await self._respond(send, 415, "Content-Type must be application/json.")
                return
            if self._json_nesting_exceeded(bytes(body)):
                await self._respond(send, 400, "JSON nesting exceeds the configured maximum depth.")
                return

        replayed = False

        async def replay_receive() -> dict[str, Any]:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return {"type": "http.request", "body": b"", "more_body": False}

        response_started = False

        async def track_response_start(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, replay_receive, track_response_start)
        except Exception as exc:
            route = scope.get("route")
            logger.error(
                "unhandled_request_error",
                route=getattr(route, "path", "unmatched"),
                error_type=type(exc).__name__,
            )
            if not response_started:
                await self._respond_internal_error(send)

    @staticmethod
    async def _respond(send: Callable[..., Awaitable[Any]], status_code: int, detail: str) -> None:
        response = JSONResponse(
            status_code=status_code,
            content={"error": "RequestRejected", "detail": detail},
        )
        await response({"type": "http"}, None, send)

    @staticmethod
    async def _respond_internal_error(send: Callable[..., Awaitable[Any]]) -> None:
        response = JSONResponse(
            status_code=500,
            content={
                "error": "InternalServerError",
                "detail": "An unexpected server error occurred.",
            },
        )
        await response({"type": "http"}, None, send)

    def _json_nesting_exceeded(self, body: bytes) -> bool:
        depth = 0
        in_string = False
        escaped = False
        for value in body:
            if in_string:
                if escaped:
                    escaped = False
                elif value == 0x5C:
                    escaped = True
                elif value == 0x22:
                    in_string = False
                continue
            if value == 0x22:
                in_string = True
            elif value in (0x7B, 0x5B):
                depth += 1
                if depth > self.max_json_nesting:
                    return True
            elif value in (0x7D, 0x5D):
                depth = max(0, depth - 1)
        return False
