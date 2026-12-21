from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path

from app import models
from app.api.dependencies import (
    DB,
    JSON,
    Key,
    Limit,
    Offset,
    Owned,
    Player,
    errors,
)
from app.schemas import game as schema
from app.services import queries
from app.services.commands import command
from app.services.locking import Data, encode

router = APIRouter(tags=["simulation"], default_response_class=JSON, responses=errors)
G = "/games/{game_id}"
S = G + "/stores/{store_id}"


@router.post(G + "/advance-day", response_model=schema.CloseDay)
def advance(game_id: UUID, data: schema.Day, db: DB, player: Player, key: Key) -> Data:
    return command(db, player, "advance-day", data.model_dump(), game_id, key=key)


@router.post(G + "/simulate", response_model=schema.SimulationResult)
def simulate(
    game_id: UUID, data: schema.Simulation, db: DB, player: Player, key: Key
) -> Data:
    return command(db, player, "simulate", data.model_dump(), game_id, key=key)


@router.post(S + "/demand-reset", response_model=schema.Change)
def reset(
    game_id: UUID, store_id: UUID, data: schema.Reset, db: DB, player: Player, key: Key
) -> Data:
    return command(
        db, player, "demand-reset", data.model_dump(), game_id, store_id, key=key
    )


@router.get(G + "/demand-resets", response_model=schema.Page)
def resets(
    g: Owned,
    db: DB,
    store_id: UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Data:
    return encode(
        queries.journal(
            db, g, models.DemandResetLog, store_id=store_id, limit=limit, offset=offset
        )
    )


@router.get(G + "/reports/daily/{day}/products")
def metrics(
    g: Owned,
    db: DB,
    day: Annotated[int, Path(ge=1, le=2147483647)],
    store_id: UUID | None = None,
) -> Data:
    return encode(queries.metrics(db, g, day, store_id))
