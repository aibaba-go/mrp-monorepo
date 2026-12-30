"""Error handlers that turn every failure into ErrorResponse, never exposing internals."""

import logging
from collections.abc import Mapping, Sequence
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


# Every reason that an answer can give. The contract carries this list to the frontend, whose
# checks fail while one of them has no text (AC-COM-29).
MESSAGE_KEYS = frozenset(
    f"error.{name}"
    for name in (
        "administrator_exists",
        "administrator_role",
        "already_invited",
        "already_member",
        "barcode_check_digit",
        "barcode_taken",
        "bom_loop",
        "bom_replaced",
        "cell_required",
        "choose_quantity",
        "columns_missing",
        "company_required",
        "conflict",
        "contradiction",
        "conversion_in_use",
        "conversion_twice",
        "cross_site",
        "currency_in_use",
        "day_missing",
        "email_unavailable",
        "file_empty",
        "file_too_large",
        "file_unreadable",
        "forbidden",
        "http",
        "in_future",
        "in_past",
        "in_use",
        "in_use_by_deleted",
        "insufficient_stock",
        "internal",
        "invalid_credentials",
        "item_is_draft",
        "item_is_made",
        "after_due",
        "item_is_bought",
        "nothing_to_use",
        "part_used",
        "already_replaced",
        "already_shipped",
        "cannot_close",
        "before_shipped",
        "goods_not_there",
        "line_shipped",
        "more_than_booked",
        "shipment_delivered",
        "item_not_draft",
        "item_not_sellable",
        "item_not_stocked",
        "items_are_drafts",
        "last_administrator",
        "line_received",
        "line_twice",
        "location_missing",
        "lot_in_use",
        "more_than_ordered",
        "link_invalid",
        "method_not_allowed",
        "more_rights_than_own",
        "name_taken",
        "not_a_number",
        "not_a_picture",
        "not_applicable",
        "not_all_shipped",
        "not_free",
        "not_shipped",
        "order_closed",
        "not_found",
        "not_there",
        "not_signed_in",
        "number_taken",
        "number_used",
        "one_default",
        "ordered_meanwhile",
        "other_account",
        "other_product",
        "other_unit",
        "own_role",
        "partly_received",
        "password.common",
        "password.length",
        "password.same_as_name",
        "pdf_unavailable",
        "prices_missing",
        "quantity_twice",
        "quotation_not_accepted",
        "rate_missing",
        "reason_required",
        "record_deleted",
        "requirements_changed",
        "role_in_use",
        "same_location",
        "same_name",
        "several",
        "sign_in_first",
        "stock_changed",
        "stock_is_booked",
        "submission_required",
        "submission_reused",
        "tax_id_check_digit",
        "too_long",
        "too_many",
        "too_many_columns",
        "too_many_rows",
        "too_small",
        "too_many_attempts",
        "unit_in_use",
        "unknown_choice",
        "unknown_unit",
        "uses_deleted",
        "validation",
        "version_conflict",
        "version_required",
        "visit_link_invalid",
        "wrong_password",
        "wrong_status",
    )
)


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
        if message_key not in MESSAGE_KEYS:
            raise ValueError(f"{message_key} is not in MESSAGE_KEYS")
        self.status, self.code, self.message_key = status, code, message_key
        self.fields, self.details = fields, details


def wrong(field: str, reason: str = "validation_error") -> AppError:
    """A value that cannot be accepted, for what the types of a request do not find."""
    key = "validation" if reason == "validation_error" else reason
    return AppError(422, reason, f"error.{key}", [field])


def uses_deleted(names: list[str]) -> AppError:
    details = {"names": ", ".join(names)}
    return AppError(409, "uses_deleted", "error.uses_deleted", details=details)


def in_use(users: Sequence[str], *, only_deleted: bool = False) -> AppError:
    """Something cannot be deleted because of these; names up to 10 of them (BR-GEN-008)."""
    code = "in_use_by_deleted" if only_deleted else "in_use"
    return AppError(409, code, f"error.{code}", details={"users": first_ten(users)})


def first_ten(names: Sequence[str]) -> str:
    return ", ".join([*names[:10], *(["…"] if len(names) > 10 else [])])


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
