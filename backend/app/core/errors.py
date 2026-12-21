from collections.abc import Mapping, Sequence
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_BASE_URI = "https://fullstack-500.local/problems"
PROBLEM_MEDIA_TYPE = "application/problem+json; charset=utf-8"

STATUS_TO_PROBLEM_META: dict[int, tuple[str, str, str]] = {
    400: ("VALIDATION_ERROR", "validation-error", "Bad Request"),
    401: ("UNAUTHORIZED", "unauthorized", "Unauthorized"),
    403: ("FORBIDDEN", "forbidden", "Forbidden"),
    404: ("NOT_FOUND", "not-found", "Not Found"),
    405: ("METHOD_NOT_ALLOWED", "method-not-allowed", "Method Not Allowed"),
    409: ("CONFLICT", "conflict", "Conflict"),
    422: ("UNPROCESSABLE_ENTITY", "unprocessable-entity", "Unprocessable Entity"),
    503: ("SERVICE_UNAVAILABLE", "service-unavailable", "Service Unavailable"),
}


def sanitize_validation_errors(
    errors: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Serialize validation errors safely without echoing raw user input or non-JSON ctx (W-01)."""
    sanitized: list[dict[str, Any]] = []
    for err in errors:
        raw_loc = err.get("loc", ())
        loc = (
            [str(part) for part in raw_loc]
            if isinstance(raw_loc, (list, tuple))
            else [str(raw_loc)]
        )
        sanitized.append(
            {
                "loc": loc,
                "msg": str(err.get("msg", "Invalid value")),
                "type": str(err.get("type", "value_error")),
            }
        )
    return sanitized


def build_problem_response(
    *,
    status_code: int,
    error_code: str,
    title: str,
    detail: str,
    type_slug: str,
    instance: str,
    details: dict[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build an RFC 7807 response using a plain URI in `type` (never a Markdown link)."""
    payload: dict[str, Any] = {
        "type": f"{PROBLEM_BASE_URI}/{type_slug.lstrip('/')}",
        "title": title,
        "status": status_code,
        "detail": detail,
        "instance": instance,
        "error_code": error_code,
        "request_id": f"req_{uuid4().hex[:12]}",
        "details": details or {},
    }
    return JSONResponse(
        status_code=status_code,
        content=payload,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=dict(headers) if headers else None,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        if any(
            tuple(str(v).lower() for v in error.get("loc", ())) == ("header", "x-player-token")
            for error in exc.errors()
        ):
            return await game_error(request, Problem(401, "UNAUTHORIZED"))
        return build_problem_response(
            status_code=400,
            error_code="VALIDATION_ERROR",
            title="Validation Error",
            detail="Request validation failed.",
            type_slug="validation-error",
            instance=str(request.url.path),
            details={"errors": sanitize_validation_errors(exc.errors())},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        error_code, slug, title = STATUS_TO_PROBLEM_META.get(
            exc.status_code,
            ("HTTP_ERROR", "http-error", "HTTP Error"),
        )
        detail = str(exc.detail) if exc.detail else title
        return build_problem_response(
            status_code=exc.status_code,
            error_code=error_code,
            title=title,
            detail=detail,
            type_slug=slug,
            instance=str(request.url.path),
            headers=exc.headers,
        )

    from psycopg import Error as DriverError
    from sqlalchemy.exc import SQLAlchemyError

    from app.domain.finance_math import InvalidFinancialInputError
    from app.services.locking import InvariantError, Problem, encode

    @app.exception_handler(Problem)
    async def game_error(request: Request, exc: Problem) -> JSONResponse:
        titles = {
            "INSUFFICIENT_FUNDS": "Недостаточно денег в кассе",
            "RESERVE_VIOLATION": "Нужно сохранить резерв бизнеса",
            "STORAGE_CAPACITY_EXCEEDED": "На складе недостаточно места",
            "VERSION_CONFLICT": "Обновите состояние игры",
            "IDEMPOTENCY_CONFLICT": "С этим ключом уже выполнена другая операция",
            "GAME_NOT_ACTIVE": "Игра завершена или в архиве",
            "TIER_REQUIREMENT_NOT_MET": "Условия развития пока не выполнены",
            "PRODUCT_TIER_LOCKED": "Товар доступен после расширения",
            "UNAUTHORIZED": "Нужен профиль игрока",
            "FORBIDDEN": "Это сохранение принадлежит другому игроку",
            "NOT_FOUND": "Запись не найдена",
            "VALIDATION_ERROR": "Проверьте параметры запроса",
            "SKU_SLOTS_EXCEEDED": "Нет свободной полки",
        }
        return build_problem_response(
            status_code=exc.status,
            error_code=exc.code,
            type_slug=exc.code.lower().replace("_", "-"),
            title=exc.code.replace("_", " ").title(),
            detail=titles.get(exc.code, "Операция недоступна"),
            instance=request.url.path,
            details=encode(exc.details),
        )

    @app.exception_handler(InvalidFinancialInputError)
    async def invalid_amount(request: Request, exc: InvalidFinancialInputError) -> JSONResponse:
        return await game_error(request, Problem(400, "VALIDATION_ERROR", field="amount"))

    @app.exception_handler(DriverError)
    @app.exception_handler(SQLAlchemyError)
    async def unavailable(request: Request, exc: SQLAlchemyError | DriverError) -> JSONResponse:
        return build_problem_response(
            status_code=503,
            error_code="SERVICE_UNAVAILABLE",
            title="Service unavailable",
            type_slug="service-unavailable",
            detail="Операция не подтверждена. Повторите с тем же ключом.",
            instance=request.url.path,
        )

    @app.exception_handler(InvariantError)
    async def invariant(request: Request, exc: InvariantError) -> JSONResponse:
        return build_problem_response(
            status_code=500,
            error_code="INTERNAL_INVARIANT_ERROR",
            title="Integrity check failed",
            type_slug="internal-invariant-error",
            detail="Сверка не пройдена. Транзакция отменена.",
            instance=request.url.path,
        )
