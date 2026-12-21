from uuid import UUID

from fastapi import APIRouter

from app import models
from app.api.dependencies import (
    DB,
    JSON,
    DayNo,
    End,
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
from app.services.locking import Data, State, encode
from app.services.owner_wallet_service import OwnerWalletService

router = APIRouter(tags=["wallet"], default_response_class=JSON, responses=errors)
G = "/games/{game_id}"
S = G + "/stores/{store_id}"


@router.get(G + "/owner-wallet")
def balances(g: Owned, db: DB) -> Data:
    return encode(OwnerWalletService(State(db, g)).balances())


@router.post(
    G + "/owner-wallet/withdraw", status_code=201, response_model=schema.Change
)
def withdraw(
    game_id: UUID, data: schema.Withdrawal, db: DB, player: Player, key: Key
) -> Data:
    return command(
        db, player, "owner-wallet/withdraw", data.model_dump(), game_id, key=key
    )


@router.get(G + "/owner-wallet/transactions", response_model=schema.Page)
def transfers(
    g: Owned,
    db: DB,
    day_from: DayNo = 1,
    day_to: End = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Data:
    return encode(
        queries.journal(
            db,
            g,
            models.OwnerWalletTransaction,
            day_from=day_from,
            day_to=day_to,
            limit=limit,
            offset=offset,
        )
    )
