"""One game per transaction. Mutations enter via mutate(), reads via a consistent snapshot."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, NoReturn
from uuid import UUID, uuid4

from pydantic_core import to_jsonable_python
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.domain import finance_math as fm
from app.models import (
    GameSession,
    IdempotencyRecord,
    LocationTemplate,
    Product,
    Store,
    StoreInventory,
    StoreTier,
)

Data = dict[str, Any]
ZERO = Decimal("0.00")


class Problem(Exception):
    def __init__(self, status: int, code: str, **details: Any):
        super().__init__(code)
        self.status, self.code, self.details = status, code, details


class InvariantError(RuntimeError):
    """Abort the transaction before a broken state can become visible."""


def invalid(**details: Any) -> NoReturn:
    raise Problem(400, "VALIDATION_ERROR", **details)


def encode(value: Any) -> Any:
    return to_jsonable_python(value)


def row(obj: Any) -> Data:
    return {
        col.name: getattr(obj, col.name)
        for col in obj.__table__.columns
        if col.name != "player_token"
    }


def owned(db: Session, gid: UUID, player: UUID, lock: bool = False) -> GameSession:
    q = select(GameSession).where(GameSession.id == gid).execution_options(populate_existing=True)
    g = db.scalar(q.with_for_update() if lock else q)
    if not g:
        raise Problem(404, "NOT_FOUND")
    if g.player_token != player:
        raise Problem(403, "FORBIDDEN")
    return g


def position(i: StoreInventory) -> fm.InventoryPosition:
    return fm.InventoryPosition(
        i.quantity,
        i.carrying_value,
        i.cost_pool_qty,
        i.cost_pool_value,
        i.avg_unit_cost,
    )


class State:
    def __init__(self, db: Session, g: GameSession, lock: bool = False):
        self.db, self.g = db, g
        stores = (
            select(Store)
            .where(Store.game_session_id == g.id)
            .order_by(Store.opened_on_day, Store.id)
        )
        self.stores = list(
            db.scalars(
                stores.with_for_update().execution_options(populate_existing=True)
                if lock
                else stores
            )
        )
        self.stock: dict[UUID, dict[int, StoreInventory]] = {s.id: {} for s in self.stores}
        inv = (
            select(StoreInventory)
            .where(StoreInventory.store_id.in_(list(self.stock)))
            .order_by(StoreInventory.store_id, StoreInventory.product_id)
        )
        for i in db.scalars(
            inv.with_for_update().execution_options(populate_existing=True) if lock else inv
        ):
            position(i)
            self.stock[i.store_id][i.product_id] = i
        self.tiers = {t.tier: t for t in db.scalars(select(StoreTier).order_by(StoreTier.tier))}
        self.locations = {
            location.id: location
            for location in db.scalars(select(LocationTemplate).order_by(LocationTemplate.id))
        }
        self.products = {p.id: p for p in db.scalars(select(Product).order_by(Product.id))}

    @property
    def active(self) -> list[Store]:
        return [s for s in self.stores if s.is_active]

    def store(self, sid: UUID) -> Store:
        for s in self.active:
            if s.id == sid:
                return s
        raise Problem(404, "NOT_FOUND")

    def inv(self, s: Store, pid: int) -> StoreInventory:
        if pid not in self.products:
            raise Problem(404, "NOT_FOUND")
        if self.products[pid].min_store_tier > s.tier:
            raise Problem(422, "PRODUCT_TIER_LOCKED")
        if pid not in self.stock[s.id]:
            raise InvariantError("Missing inventory")
        return self.stock[s.id][pid]

    def used(self, s: Store) -> int:
        return sum(i.quantity for i in self.stock[s.id].values())

    def value(self, s: Store | None = None) -> Decimal:
        return fm.calculate_inventory_value(
            position(i)
            for sid, items in self.stock.items()
            if not s or sid == s.id
            for i in items.values()
        )

    def reputation(self) -> Decimal:
        return fm.q2(sum((s.reputation for s in self.active), ZERO) / len(self.active))


def mutate(
    db: Session,
    player: UUID,
    gid: UUID | None,
    endpoint: str,
    payload: Data,
    action: Callable[[Session, GameSession | None], Data],
    *,
    key: UUID | None = None,
    status: int = 200,
    archive: bool = False,
) -> Data:
    with fm.decimal_context(), db.begin():
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        g = owned(db, gid, player, True) if gid else None
        if key:
            if not g:
                db.execute(
                    text("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"),
                    {"k": f"create_game:{player}:{key}"},
                )
            digest = hashlib.sha256(
                json.dumps(
                    encode([endpoint, payload]),
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            q = select(IdempotencyRecord).where(
                IdempotencyRecord.endpoint == endpoint,
                IdempotencyRecord.idempotency_key == str(key),
            )
            if g:
                q = q.where(IdempotencyRecord.game_session_id == g.id)
            else:
                q = q.join(GameSession).where(GameSession.player_token == player)
            replay = db.scalar(q)
            if replay:
                if replay.request_hash != digest:
                    raise Problem(409, "IDEMPOTENCY_CONFLICT")
                return replay.response_body
        if g:
            if archive and g.status == "ARCHIVED":
                return encode(
                    dict(
                        id=g.id,
                        status=g.status,
                        archived_at=g.archived_at,
                        history_preserved=True,
                        version=g.version,
                    )
                )
            if g.status != "ACTIVE":
                raise Problem(409, "GAME_NOT_ACTIVE", status_now=g.status)
            expected = payload.get("expected_version")
            if expected is not None and g.version != expected:
                raise Problem(409, "VERSION_CONFLICT", current_version=g.version)
            old = g.version
        result = action(db, g)
        if g:
            if g.version == old:
                g.version += 1
            g.updated_at = datetime.now(UTC)
            result["version"] = g.version
            if "updated_at" in result:
                result["updated_at"] = g.updated_at
        body: Data = encode(result)
        if key:
            db.add(
                IdempotencyRecord(
                    id=uuid4(),
                    game_session_id=g.id if g else result["id"],
                    idempotency_key=str(key),
                    endpoint=endpoint,
                    request_hash=digest,
                    response_status=status,
                    response_body=body,
                )
            )
        db.flush()
        return body
