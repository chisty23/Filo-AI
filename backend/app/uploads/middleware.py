import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import error_body


class UploadRequestSizeLimitMiddleware:
    """Bounds multipart request bodies before FastAPI parses uploaded files."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") not in {"/api/v1/uploads", "/api/v1/uploads/"} or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        content_length = next(
            (value for name, value in scope.get("headers", []) if name.lower() == b"content-length"),
            b"",
        )
        if content_length.isdigit() and int(content_length) > self.max_bytes:
            await self._send_limit_error(scope, receive, send)
            return

        received_bytes = 0
        exceeded = False

        async def bounded_receive() -> Message:
            nonlocal received_bytes, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_bytes:
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def bounded_send(message: Message) -> None:
            if not exceeded:
                await send(message)

        try:
            await self.app(scope, bounded_receive, bounded_send)
        except Exception:
            if not exceeded:
                raise
        if exceeded:
            await self._send_limit_error(scope, receive, send)

    async def _send_limit_error(self, scope: Scope, receive: Receive, send: Send) -> None:
        body = json.dumps(
            error_body("upload_too_large", "The upload exceeds the configured total size limit.")
        ).encode("utf-8")
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode("ascii"))]
        await send({"type": "http.response.start", "status": 413, "headers": headers})
        await send({"type": "http.response.body", "body": body})
