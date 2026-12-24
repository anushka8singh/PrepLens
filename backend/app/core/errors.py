"""One error format for the whole API: {"error": {"code": ..., "message": ...}}"""

import logging
import traceback
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Raise this anywhere to send an error to the user."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status, content={"error": {"code": code, "message": message}}
    )


class CatchUnexpectedErrors:
    """Turn a crash into our error format, and keep private data out of the logs.

    The message of a database error can hold a whole row, such as a resume or an
    answer. So only the error type and the lines of code are logged.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def watch(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, watch)
        except Exception as error:
            where = "".join(traceback.format_tb(error.__traceback__))
            logger.error("Unexpected %s\n%s", type(error).__name__, where)
            if not started:
                response = error_response(
                    500, "SERVER_ERROR", "Something went wrong. Please try again."
                )
                await response(scope, receive, send)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def handle_app_error(request: Request, error: AppError) -> JSONResponse:
        return error_response(error.status, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    def handle_invalid_input(
        request: Request, error: RequestValidationError
    ) -> JSONResponse:
        # FastAPI's default reply repeats the input, which may be a password.
        first = error.errors()[0]
        field = ".".join(str(part) for part in first["loc"][1:])
        message = first["msg"].removeprefix("Value error, ")
        return error_response(
            422, "INVALID_INPUT", f"{field}: {message}" if field else message
        )

    @app.exception_handler(HTTPException)
    def handle_http_error(request: Request, error: HTTPException) -> JSONResponse:
        code = HTTPStatus(error.status_code).name
        return error_response(error.status_code, code, str(error.detail))
