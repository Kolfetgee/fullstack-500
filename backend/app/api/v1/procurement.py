from uuid import UUID

from fastapi import APIRouter

from app.api.dependencies import (
    DB,
    JSON,
    Key,
    Player,
    errors,
)
from app.schemas import game as schema
from app.services.commands import command
from app.services.locking import Data

router = APIRouter(tags=["procurement"], default_response_class=JSON, responses=errors)
G = "/games/{game_id}"
S = G + "/stores/{store_id}"


@router.post(S + "/purchases", status_code=201, response_model=schema.Change)
def buy(
    game_id: UUID,
    store_id: UUID,
    data: schema.Purchase,
    db: DB,
    player: Player,
    key: Key,
) -> Data:
    return command(
        db, player, "purchases", data.model_dump(), game_id, store_id, key=key
    )


DEFAULT_UPGRADE = schema.Version()

@router.post(S + "/upgrade", response_model=schema.Change)
def upgrade(
    game_id: UUID,
    store_id: UUID,
    db: DB,
    player: Player,
    key: Key,
    data: schema.Version = DEFAULT_UPGRADE,
) -> Data:
    return command(db, player, "upgrade", data.model_dump(), game_id, store_id, key=key)


@router.post(G + "/stores", status_code=201, response_model=schema.Change)
def open_store(
    game_id: UUID, data: schema.OpenStore, db: DB, player: Player, key: Key
) -> Data:
    return command(db, player, "stores", data.model_dump(), game_id, key=key)
