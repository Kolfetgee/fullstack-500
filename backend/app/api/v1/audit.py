from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app import models
from app.api.dependencies import (
    DB,
    JSON,
    DayNo,
    End,
    Limit,
    Offset,
    Owned,
    ProductNo,
    errors,
)
from app.schemas import game as schema
from app.services import queries
from app.services.audit_service import reconcile
from app.services.locking import Data, encode

router = APIRouter(tags=["audit"], default_response_class=JSON, responses=errors)
G = "/games/{game_id}"
S = G + "/stores/{store_id}"


@router.get(G + "/operations", response_model=schema.Page)
def operations(
    g: Owned,
    db: DB,
    kind: Annotated[
        Literal[
            "INITIAL_CAPITAL",
            "SALE",
            "PURCHASE",
            "AUTO_PURCHASE",
            "SPOILAGE",
            "OPEX",
            "UPGRADE",
            "STORE_OPENING",
            "OWNER_WITHDRAWAL",
        ]
        | None,
        Query(alias="type"),
    ] = None,
    store_id: UUID | None = None,
    day_from: DayNo = 1,
    day_to: End = None,
    product_id: ProductNo = None,
    category: str | None = None,
    q: str = "",
    limit: Limit = 50,
    offset: Offset = 0,
) -> Data:
    return encode(
        queries.journal(
            db,
            g,
            models.BusinessOperation,
            operation_type=kind,
            store_id=store_id,
            day_from=day_from,
            day_to=day_to,
            product_id=product_id,
            category=category,
            q=q,
            limit=limit,
            offset=offset,
        )
    )


@router.get(G + "/operations/{operation_id}")
def operation(g: Owned, db: DB, operation_id: UUID) -> Data:
    return encode(queries.operation(db, g, operation_id))


@router.get(G + "/audit/reconciliation", response_model=schema.Audit)
def audit(
    g: Owned,
    db: DB,
    store_id: UUID | None = None,
    day_from: DayNo = 1,
    day_to: End = None,
) -> Data:
    return encode(reconcile(db, g, day_from, day_to, store_id))
