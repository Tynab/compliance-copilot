"""Checks made before a request body is read, so oversized or anonymous uploads cost nothing."""

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .auth import bearer_token, decode_token
from .config import MAX_REQUEST_BODY_KB, MAX_UPLOAD_SIZE_MB

UPLOAD_PATH = "/api/admin/documents"
# Room for the multipart boundaries and the small form fields sent with the file.
MULTIPART_OVERHEAD = 1024 * 1024


class BodyTooLarge(HTTPException):
    def __init__(self) -> None:
        super().__init__(413, "Dữ liệu gửi lên vượt quá giới hạn cho phép.")


def body_limit(method: str, path: str) -> int:
    if method == "POST" and path == UPLOAD_PATH:
        return MAX_UPLOAD_SIZE_MB * 1024 * 1024 + MULTIPART_OVERHEAD
    return MAX_REQUEST_BODY_KB * 1024


class RequestGuardMiddleware:
    """Refuses a body bigger than its route allows (by Content-Length, then by counting the
    bytes that actually arrive) and refuses an upload without a valid token, before parsing."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        limit = body_limit(scope["method"], scope["path"])
        declared = headers.get("content-length")
        if declared is not None:
            if not declared.isdigit():
                await _reply(scope, receive, send, 400, "Content-Length không hợp lệ.")
                return
            if int(declared) > limit:
                await _reply(scope, receive, send, 413, BodyTooLarge().detail)
                return
        if scope["method"] == "POST" and scope["path"] == UPLOAD_PATH:
            try:
                decode_token(bearer_token(headers.get("authorization")))
            except HTTPException as error:
                await _reply(scope, receive, send, error.status_code, error.detail)
                return

        received = 0
        started = False

        async def counted_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise BodyTooLarge()
            return message

        async def tracked_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted_receive, tracked_send)
        except BodyTooLarge as error:
            if started:
                raise
            await _reply(scope, receive, send, error.status_code, error.detail)


async def _reply(scope: Scope, receive: Receive, send: Send, status: int, detail: str) -> None:
    # Ask the client to close, so a slow sender does not keep the connection after the refusal.
    response = JSONResponse({"detail": detail}, status_code=status, headers={"Connection": "close"})
    await response(scope, receive, send)
