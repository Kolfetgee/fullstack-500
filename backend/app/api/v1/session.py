from uuid import UUID, uuid4

from fastapi import APIRouter

from app.api.dependencies import (
    DB,
    JSON,
    errors,
)
from app.schemas import game as schema
from app.services import queries
from app.services.locking import Data, encode

router = APIRouter(tags=["session"], default_response_class=JSON, responses=errors)
G = "/games/{game_id}"
S = G + "/stores/{store_id}"


DEFAULT_PROFILE = schema.Init()

@router.post("/session/init")
def init(data: schema.Init = DEFAULT_PROFILE) -> dict[str, UUID]:
    return {"player_token": data.player_token or uuid4()}


@router.get("/catalog/reference")
def reference(db: DB) -> Data:
    return encode(queries.catalog(db))
