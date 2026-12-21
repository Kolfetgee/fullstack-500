from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query
from pydantic import UUID4

from app.api.dependencies import DB, JSON, Limit, Offset, Owned, Player, errors
from app.schemas import game as schema
from app.services import queries
from app.services.commands import command
from app.services.locking import Data, State, encode

router = APIRouter(tags=["games"], default_response_class=JSON, responses=errors)
G = "/games/{game_id}"
S = G + "/stores/{store_id}"


@router.get("/games", response_model=schema.Page)
def games(
    db: DB,
    player: Player,
    include_archived: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Data:
    return encode(queries.games(db, player, include_archived, limit, offset))


@router.post("/games", status_code=201, response_model=schema.Game)
def create(
    data: schema.Create,
    db: DB,
    player: Player,
    key: Annotated[UUID4 | None, Header(alias="Idempotency-Key")] = None,
) -> Data:
    return command(db, player, "create", data.model_dump(), key=key)


@router.get(G, response_model=schema.Game)
def detail(g: Owned, db: DB) -> Data:
    return encode(queries.detail(State(db, g)))


@router.patch(G, response_model=schema.Game)
def settings(game_id: UUID, data: schema.Settings, db: DB, player: Player) -> Data:
    return command(db, player, "settings", data.model_dump(exclude_unset=True), game_id)


@router.delete(G, response_model=schema.Change)
def archive(
    game_id: UUID,
    db: DB,
    player: Player,
    expected_version: Annotated[int | None, Query(ge=1)] = None,
) -> Data:
    return command(
        db, player, "archive", {"expected_version": expected_version}, game_id
    )
