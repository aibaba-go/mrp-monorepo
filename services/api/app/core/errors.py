"""Error handlers that turn every failure into ErrorResponse, never exposing internals."""

import logging
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import request_id_var

logger = logging.getLogger("app.errors")


class ErrorResponse(BaseModel):
    """The body of every 4xx and 5xx response (FR-PLAT-02)."""

    code: str
    message_key: str
    request_id: str
    fields: list[str] | None = None
    details: dict[str, Any] | None = None


class AppError(Exception):
    """A deliberate, documented error response; the frontend translates `message_key`."""

    def __init__(
        self,
        status: int,
        code: str,
        message_key: str,
        fields: list[str] | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(code)
        self.status, self.code, self.message_key = status, code, message_key
        self.fields, self.details = fields, details


_HTTP_CODES = {
    404: ("not_found", "error.not_found"),
    405: ("method_not_allowed", "error.method_not_allowed"),
}


def _respond(
    status: int,
    code: str,
    message_key: str,
    fields: list[str] | None = None,
    details: dict[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        code=code,
        message_key=message_key,
        request_id=request_id_var.get(),
        fields=fields,
        details=details,
    )
    return JSONResponse(status_code=status, content=body.model_dump(), headers=headers)


async def _app_error(request: Request, exc: AppError) -> JSONResponse:
    return _respond(exc.status, exc.code, exc.message_key, exc.fields, exc.details)


async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code, key = _HTTP_CODES.get(exc.status_code, (f"http_{exc.status_code}", "error.http"))
    return _respond(exc.status_code, code, key, headers=exc.headers)


async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    if any(err.get("loc", ("",))[0] == "path" for err in exc.errors()):
        # an ID in the path that cannot name anything is "not found", not a wrong field
        return _respond(404, "not_found", "error.not_found")
    fields: list[str] = []
    for err in exc.errors():
        name = str(err["loc"][-1]) if err.get("loc") else ""
        if name and name not in fields:
            fields.append(name)
    return _respond(422, "validation_error", "error.validation", fields)


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled error", exc_info=exc)
    # This handler runs outside RequestIdMiddleware, so the header is added here.
    headers = {"X-Request-ID": request_id_var.get()}
    return _respond(500, "internal_error", "error.internal", headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    app.exception_handler(AppError)(_app_error)
    app.exception_handler(StarletteHTTPException)(_http_error)
    app.exception_handler(RequestValidationError)(_validation_error)
    app.exception_handler(Exception)(_unhandled_error)
