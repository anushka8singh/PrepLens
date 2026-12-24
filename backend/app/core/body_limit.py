"""Refuse very large requests before they fill the memory or disk."""

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.errors import error_response

_MESSAGE = "The upload is too large."
_MB = 1024 * 1024


class LimitBodySize:
    """The limit is 1 MB above the resume limit. A file just over the resume
    limit still reaches our own check, which has a clearer message."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = (get_settings().resume_max_mb + 1) * _MB
        length = Headers(scope=scope).get("content-length", "")
        if length.isdecimal() and int(length) > limit:
            response = error_response(413, "CONTENT_TOO_LARGE", _MESSAGE)
            await response(scope, receive, send)
            return

        received = 0

        # Not every request says its length, so count what really arrives.
        async def count() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, _MESSAGE)
            return message

        await self.app(scope, count, send)
