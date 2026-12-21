"""Read models scoped to a verified player and game."""

from typing import Any
from uuid import UUID

from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.domain import progression_rules as pr
from app.models import BusinessOperation as Op
from app.models import (
    DailyEvent,
    DailyProductMetric,
    DemandResetLog,
    GameSession,
    LedgerEntry,
    LocationTemplate,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    Store,
    StoreTier,
)
from app.models import DailyFinancialReport as R
from app.models import InventoryMovement as M
from app.models import OwnerWalletTransaction as W

from .game_service import GameLifecycleService
from .locking import Data, Problem, State, invalid, row
from .progression_service import ProgressionService
from .purchase_service import PurchaseService


def page(db: Session, q: Any, limit: int, offset: int) -> Data:
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
    return dict(
        items=[row(r) for r in db.scalars(q.limit(limit).offset(offset))],
        total=total,
        limit=limit,
        offset=offset,
    )


def catalog(db: Session) -> Data:
    products = [row(p) for p in db.scalars(select(Product).order_by(Product.id))]
    return dict(
        products=products,
        store_tiers=[row(t) for t in db.scalars(select(StoreTier).order_by(StoreTier.tier))],
        location_templates=[
            row(location)
            for location in db.scalars(select(LocationTemplate).order_by(LocationTemplate.id))
        ],
        categories=sorted({p["category"] for p in products}),
    )


def games(db: Session, player: UUID, include_archived: bool, limit: int, offset: int) -> Data:
    q = select(GameSession).where(GameSession.player_token == player)
    if not include_archived:
        q = q.where(GameSession.status != "ARCHIVED")
    return page(db, q.order_by(GameSession.updated_at.desc(), GameSession.id), limit, offset)


def inventory(
    x: State,
    s: Store,
    *,
    q: str = "",
    category: str | None = None,
    stock_status: str = "all",
    auto_restock: bool | None = None,
    sort: str = "product_id",
    limit: int = 50,
    offset: int = 0,
) -> Data:
    items = []
    service = PurchaseService(x)
    for pid, i in x.stock[s.id].items():
        p = x.products[pid]
        if q.casefold() not in (p.name + " " + p.sku_code).casefold():
            continue
        if category and category != p.category:
            continue
        if auto_restock is not None and i.auto_restock_enabled != auto_restock:
            continue
        status = "out" if i.quantity == 0 else "low" if i.quantity <= i.reorder_point else "normal"
        if stock_status != "all" and status != stock_status:
            continue
        items.append(
            dict(
                row(i),
                name=p.name,
                category=p.category,
                sku_code=p.sku_code,
                icon_key=p.icon_key,
                stock_status=status,
                spoilage_rate_daily=p.spoilage_rate_daily,
                base_market_price=p.base_market_price,
                purchase_price=service.quote(s, pid),
                discount_rate=service.discount(s),
            )
        )
    key = sort.removeprefix("-")
    if key not in {
        "product_id",
        "name",
        "retail_price",
        "carrying_value",
        "avg_unit_cost",
        "demand_index",
        "quantity",
    }:
        invalid(field="sort")
    items.sort(key=lambda i: i[key], reverse=sort.startswith("-"))
    return dict(
        items=items[offset : offset + limit],
        total=len(items),
        limit=limit,
        offset=offset,
    )


def scene(x: State, s: Store) -> Data:
    t = x.tiers[s.tier]
    return dict(
        row(s),
        tier_spec=row(t),
        location=row(x.locations[s.location_id]),
        storage_used=x.used(s),
        storage_capacity=t.storage_capacity,
        max_sku_slots=t.max_sku_slots,
        inventory_value=x.value(s),
        active_sku_count=sum(i.is_listed for i in x.stock[s.id].values()),
        inventory=inventory(x, s)["items"],
        upgrade_evaluation=ProgressionService(x).evaluate_upgrade(s) if s.tier == 1 else None,
    )


def detail(x: State) -> Data:
    p = ProgressionService(x)
    g = x.g
    return {
        **row(g),
        **GameLifecycleService.balances(x),
        "stores": [scene(x, s) for s in x.active],
        "avg_reputation": x.reputation(),
        "network_discount_bonus": pr.calculate_network_discount_bonus(len(x.active)),
        "open_evaluations": [p.evaluate_open(t) for t in x.tiers],
        "victory": dict(
            stores=pr.WIN_MIN_ACTIVE_STORES,
            wealth=pr.WIN_MIN_TOTAL_OWNER_WEALTH,
            reputation=pr.WIN_MIN_AVG_REPUTATION,
            profitable_days=pr.WIN_MIN_CONSECUTIVE_PROFITABLE_DAYS,
            negative_days=pr.BANKRUPT_CONSECUTIVE_NEGATIVE_CASH_DAYS,
        ),
        "recent_events": journal(x.db, g, DailyEvent, limit=10)["items"],
    }


def journal(
    db: Session,
    g: GameSession,
    model: Any,
    *,
    limit: int = 50,
    offset: int = 0,
    store_id: UUID | None = None,
    day_from: int = 1,
    day_to: int | None = None,
    **filters: Any,
) -> Data:
    if day_to is not None and day_to < day_from:
        invalid(field="day_to")
    q = select(model).where(model.game_session_id == g.id, model.game_day >= day_from)
    if day_to is not None:
        q = q.where(model.game_day <= day_to)
    if store_id is not None:
        if not db.scalar(
            select(Store.id).where(Store.id == store_id, Store.game_session_id == g.id)
        ):
            raise Problem(404, "NOT_FOUND")
        q = q.where(model.store_id == store_id)
    elif model is R:
        q = q.where(R.store_id.is_(None))
    if model is Op:
        term = filters.pop("q", "")
        category = filters.pop("category", None)
        pid = filters.pop("product_id", None)
        match = select(M.id).join(Product).where(M.operation_id == Op.id, M.game_session_id == g.id)
        if pid:
            match = match.where(Product.id == pid)
        if category:
            match = match.where(Product.category == category)
        if pid or category:
            q = q.where(exists(match))
        if term:
            pat = "%" + term.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"

            # Explicit ICU-independent Cyrillic case folding for PG clusters created with locale C.
            def contains(col: Any) -> Any:
                ru = "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
                return func.lower(func.translate(col, ru, ru.lower())).like(pat.lower(), escape="!")

            q = q.where(
                or_(
                    contains(Op.summary),
                    contains(Op.actor_label),
                    exists(match.where(or_(contains(Product.name), contains(Product.sku_code)))),
                )
            )
    for k, v in filters.items():
        if v is not None:
            q = q.where(getattr(model, k) == v)
    order = (
        model.seq_no
        if model is Op
        else model.created_at
        if model in (DailyEvent, DemandResetLog)
        else model.id
    )
    return page(
        db,
        q.order_by(model.game_day.desc(), order.desc(), model.id.desc()),
        limit,
        offset,
    )


def operation(db: Session, g: GameSession, oid: UUID) -> Data:
    op = db.scalar(select(Op).where(Op.id == oid, Op.game_session_id == g.id))
    if not op:
        raise Problem(404, "NOT_FOUND")

    def children(m: Any) -> list[Data]:
        return [
            row(v)
            for v in db.scalars(
                select(m).where(m.game_session_id == g.id, m.operation_id == oid).order_by(m.id)
            )
        ]

    po = next(iter(children(PurchaseOrder)), None)
    if po:
        po["items"] = [
            row(i)
            for i in db.scalars(
                select(PurchaseOrderItem)
                .where(PurchaseOrderItem.purchase_order_id == po["id"])
                .order_by(PurchaseOrderItem.product_id)
            )
        ]
    return dict(
        operation=row(op),
        ledger_entries=children(LedgerEntry),
        owner_wallet_transaction=next(iter(children(W)), None),
        inventory_movements=children(M),
        purchase_order=po,
    )


def metrics(db: Session, g: GameSession, day: int, store_id: UUID | None = None) -> Data:
    m = DailyProductMetric
    q = select(m).where(m.game_session_id == g.id, m.game_day == day)
    if store_id:
        if not db.scalar(
            select(Store.id).where(Store.id == store_id, Store.game_session_id == g.id)
        ):
            raise Problem(404, "NOT_FOUND")
        q = q.where(m.store_id == store_id)
    return dict(
        game_day=day,
        items=[row(i) for i in db.scalars(q.order_by(m.store_id, m.product_id))],
    )
