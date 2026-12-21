"""Shared use cases for the HTTP layer and the simulation harness."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.models import GameSession

from .daily_settlement_service import DailySettlementService
from .demand_service import DemandService
from .game_service import GameLifecycleService as Games
from .inventory_service import InventoryService
from .locking import Data, Problem, State, invalid, mutate
from .owner_wallet_service import OwnerWalletService
from .progression_service import ProgressionService
from .purchase_service import PurchaseService
from .queries import detail


def command(
    db: Session,
    player: UUID,
    op: str,
    data: Data,
    gid: UUID | None = None,
    sid: UUID | None = None,
    pid: int | None = None,
    key: UUID | None = None,
) -> Data:
    required = op in (
        "purchases",
        "owner-wallet/withdraw",
        "stores",
        "upgrade",
        "advance-day",
        "simulate",
        "demand-reset",
    )
    if required and not key:
        invalid(field="Idempotency-Key")
    if key and key.version != 4:
        invalid(field="Idempotency-Key")
    if op in ("advance-day", "simulate") and not data.get("expected_version"):
        invalid(field="expected_version")
    path = "POST /api/v1/games"
    if gid:
        path += f"/{gid}"
        if sid:
            path += f"/stores/{sid}"
        path += "/" + op
    params = {k: v for k, v in data.items() if k != "expected_version"}

    def invoke(session: Session, g: GameSession | None) -> Data:
        if op == "create":
            created = Games.create(session, player, **params)
            return detail(State(session, session.get_one(GameSession, created["id"])))
        if not g:
            raise Problem(404, "NOT_FOUND")
        if op == "settings":
            Games.update(g, params)
            return detail(State(session, g))
        if op == "archive":
            return Games.archive(g)
        x = State(session, g, True)
        if op == "owner-wallet/withdraw":
            return OwnerWalletService(x).withdraw(**params)
        if op == "stores":
            return ProgressionService(x).open(**params)
        if op == "advance-day":
            return DailySettlementService(x).advance_day()
        if op == "simulate":
            return DailySettlementService(x).simulate_days(params["days"])
        if sid is None:
            invalid()
        store = x.store(sid)
        if op == "purchases":
            return PurchaseService(x).buy(store, params["items"])
        if op == "upgrade":
            return ProgressionService(x).upgrade(store)
        if op == "demand-reset":
            return DemandService(x).reset(store, **params)
        if op == "shelf" and pid is not None:
            return dict(item=InventoryService(x).configure(store, pid, params))
        invalid()

    return mutate(
        db,
        player,
        gid,
        path,
        data,
        invoke,
        key=key if required or op == "create" else None,
        status=201
        if op in ("create", "purchases", "stores", "owner-wallet/withdraw")
        else 200,
        archive=op == "archive",
    )
