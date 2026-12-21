from typing import Literal
from uuid import UUID

from fastapi import APIRouter

from app import models
from app.api.dependencies import (
    DB,
    JSON,
    DayNo,
    End,
    Limit,
    Offset,
    Owned,
    errors,
)
from app.schemas import game as schema
from app.services import queries
from app.services.locking import Data, encode

router = APIRouter(tags=["reports"], default_response_class=JSON, responses=errors)
G = "/games/{game_id}"
S = G + "/stores/{store_id}"


@router.get(G + "/reports/daily", response_model=schema.Page)
def reports(
    g: Owned,
    db: DB,
    scope: Literal["consolidated"] = "consolidated",
    store_id: UUID | None = None,
    day_from: DayNo = 1,
    day_to: End = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Data:
    return encode(
        queries.journal(
            db,
            g,
            models.DailyFinancialReport,
            store_id=store_id,
            day_from=day_from,
            day_to=day_to,
            limit=limit,
            offset=offset,
        )
    )


@router.get(G + "/ledger", response_model=schema.Page)
def ledger(
    g: Owned,
    db: DB,
    store_id: UUID | None = None,
    entry_type: Literal[
        "INITIAL_CAPITAL",
        "SALE_REVENUE",
        "PURCHASE_EXPENSE",
        "AUTO_PURCHASE_EXPENSE",
        "RENT_EXPENSE",
        "SALARY_EXPENSE",
        "UTILITY_EXPENSE",
        "UPGRADE_COST",
        "STORE_OPENING_COST",
        "OWNER_WITHDRAWAL",
    ]
    | None = None,
    day_from: DayNo = 1,
    day_to: End = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Data:
    return encode(
        queries.journal(
            db,
            g,
            models.LedgerEntry,
            store_id=store_id,
            entry_type=entry_type,
            day_from=day_from,
            day_to=day_to,
            limit=limit,
            offset=offset,
        )
    )


@router.get(G + "/events", response_model=schema.Page)
def events(
    g: Owned,
    db: DB,
    store_id: UUID | None = None,
    severity: Literal["INFO", "WARNING", "ALERT", "MILESTONE"] | None = None,
    day_from: DayNo = 1,
    day_to: End = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Data:
    return encode(
        queries.journal(
            db,
            g,
            models.DailyEvent,
            store_id=store_id,
            severity=severity,
            day_from=day_from,
            day_to=day_to,
            limit=limit,
            offset=offset,
        )
    )
