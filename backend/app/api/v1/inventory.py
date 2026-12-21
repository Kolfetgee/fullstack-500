from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Path

from app import models
from app.api.dependencies import (
    DB,
    JSON,
    DayNo,
    End,
    Limit,
    Offset,
    Owned,
    Player,
    ProductNo,
    errors,
)
from app.schemas import game as schema
from app.services import queries
from app.services.commands import command
from app.services.locking import Data, State, encode

router = APIRouter(tags=["inventory"], default_response_class=JSON, responses=errors)
G = "/games/{game_id}"
S = G + "/stores/{store_id}"


@router.get(S)
def scene(g: Owned, db: DB, store_id: UUID) -> Data:
    x = State(db, g)
    return encode(queries.scene(x, x.store(store_id)))


@router.get(S + "/inventory", response_model=schema.Page)
def inventory(
    g: Owned,
    db: DB,
    store_id: UUID,
    q: str = "",
    category: str | None = None,
    stock_status: Literal["all", "low", "out"] = "all",
    auto_restock: bool | None = None,
    sort: str = "product_id",
    limit: Limit = 50,
    offset: Offset = 0,
) -> Data:
    x = State(db, g)
    return encode(
        queries.inventory(
            x,
            x.store(store_id),
            q=q,
            category=category,
            stock_status=stock_status,
            auto_restock=auto_restock,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    )


@router.patch(S + "/inventory/{product_id}", response_model=schema.Change)
def configure(
    game_id: UUID,
    store_id: UUID,
    product_id: Annotated[int, Path(ge=1)],
    data: schema.Shelf,
    db: DB,
    player: Player,
) -> Data:
    return command(
        db,
        player,
        "shelf",
        data.model_dump(exclude_unset=True),
        game_id,
        store_id,
        product_id,
    )


@router.get(G + "/inventory-movements", response_model=schema.Page)
def movements(
    g: Owned,
    db: DB,
    store_id: UUID | None = None,
    product_id: ProductNo = None,
    movement_type: Literal["PURCHASE", "AUTO_PURCHASE", "SALE", "SPOILAGE"]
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
            models.InventoryMovement,
            store_id=store_id,
            product_id=product_id,
            movement_type=movement_type,
            day_from=day_from,
            day_to=day_to,
            limit=limit,
            offset=offset,
        )
    )
