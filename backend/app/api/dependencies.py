from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import UUID4
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import GameSession
from app.schemas.game import Failure
from app.services.locking import Data, Problem

DB = Annotated[Session, Depends(get_db)]
Key = Annotated[UUID4, Header(alias="Idempotency-Key")]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]
DayNo = Annotated[int, Query(ge=1, le=2147483647)]
End = Annotated[int | None, Query(ge=1, le=2147483647)]
ProductNo = Annotated[int | None, Query(ge=1, le=2147483647)]


def authenticate(x_player_token: Annotated[str, Header(alias="X-Player-Token")]) -> UUID:
    try:
        u = UUID(x_player_token or "")
    except ValueError:
        raise Problem(401, "UNAUTHORIZED") from None
    if u.version != 4:
        raise Problem(401, "UNAUTHORIZED")
    return u


Player = Annotated[UUID, Depends(authenticate)]


def read_game(db: DB, player: Player, game_id: UUID) -> GameSession:
    # A shared root lock keeps dependent reads consistent with the writers' FOR UPDATE lock.
    db.execute(text("SET LOCAL lock_timeout = '5s'"))
    g = db.scalar(
        select(GameSession).where(GameSession.id == game_id).with_for_update(read=True)
    )
    if not g:
        raise Problem(404, "NOT_FOUND")
    if g.player_token != player:
        raise Problem(403, "FORBIDDEN")
    return g


Owned = Annotated[GameSession, Depends(read_game)]


class JSON(JSONResponse):
    media_type = "application/json; charset=utf-8"


errors: dict[int | str, Data] = {
    str(n): {
        "description": "RFC 7807",
        "content": {
            "application/problem+json": {"schema": Failure.model_json_schema()}
        },
    }
    for n in (400, 401, 403, 404, 409, 422, 503)
}
