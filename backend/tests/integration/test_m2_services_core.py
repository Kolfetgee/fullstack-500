from decimal import Decimal as D
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_engine
from app.models import BusinessOperation as Op
from app.models import InventoryMovement as M
from app.models import LedgerEntry as L
from app.models import OwnerWalletTransaction as W
from app.services.daily_settlement_service import DailySettlementService
from app.services.demand_service import DemandService
from app.services.finance_service import FinanceService
from app.services.game_service import GameLifecycleService as Games
from app.services.inventory_service import InventoryService
from app.services.locking import Problem, State, mutate, owned, position
from app.services.owner_wallet_service import OwnerWalletService
from app.services.progression_service import ProgressionService
from app.services.purchase_service import PurchaseService
from app.services.sales_service import SalesService


@pytest.fixture
def state():
    with get_engine().connect() as con:
        tx = con.begin()
        try:
            with Session(bind=con, join_transaction_mode="create_savepoint") as db:
                player = uuid4()
                body = mutate(
                    db,
                    player,
                    None,
                    "create",
                    {},
                    lambda db, _: Games.create(db, player, "Уголок", 101),
                )
                yield State(db, owned(db, UUID(body["id"]), player, True), True)
        finally:
            tx.rollback()


def test_create_buy_sell_spoil_and_reset(state):
    x = state
    (s,) = x.active
    assert x.locations[s.location_id].code == "RESIDENTIAL"
    assert len(x.stock[s.id]) == 6 and x.used(s) == 0
    assert all(i.is_listed for i in x.stock[s.id].values())
    order = PurchaseService(x).buy(
        s, [dict(product_id=3, quantity=80), dict(product_id=1, quantity=20)]
    )
    assert order["total_amount"] == 2900 and x.value() == 2900
    ds = DemandService(x)
    d = ds.evaluate(s)
    ss = SalesService(x)
    j = FinanceService(x)
    result = ss.sell(s, ss.baskets(d), j)
    assert result["revenue"] > 0 and result["count"] > 0
    losses = InventoryService(x).spoil(s, j)
    assert losses[3][0] > 0
    ds.adapt(s, d)
    j.flush()
    assert x.value() + result["cogs"] + losses[3][1] == 2900
    assert (
        x.db.scalar(select(func.sum(L.amount)).where(L.game_session_id == x.g.id))
        == x.g.business_cash_balance
    )
    before = x.db.scalar(select(func.count(M.id)).where(M.game_session_id == x.g.id))
    ds.reset(s, "PRODUCTS", True, [3])
    assert x.inv(s, 3).demand_index == 1 and s.reputation == 50
    assert x.db.scalar(select(func.count(M.id)).where(M.game_session_id == x.g.id)) == before


def test_withdrawal_and_opening(state):
    x = state
    w = OwnerWalletService(x)
    for amount, status in [(0, 400), (140001, 422), (150001, 422)]:
        with pytest.raises(Problem) as e:
            w.withdraw(D(amount))
        assert e.value.status == status
    r = w.withdraw(D(1100), "Тест")
    assert r["safe_withdrawable_amount_after"] == 138900 and x.g.owner_wallet_balance == 1100
    assert (
        x.db.scalar(
            select(W.amount)
            .join(L, L.id == W.ledger_entry_id)
            .where(
                W.game_session_id == x.g.id,
                W.operation_id == L.operation_id,
                W.amount == -L.amount,
            )
        )
        == 1100
    )
    assert Games.balances(x)["total_owner_wealth"] == 150000
    equity, wealth, flows = DailySettlementService(x).opening()
    assert equity == wealth == 150000 and flows[None]["withdrawals"] == 1100


def test_capex_and_network(state):
    x = state
    (s,) = x.active
    p = ProgressionService(x)
    with pytest.raises(Problem):
        p.upgrade(s)
    with pytest.raises(Problem):
        p.open("Ещё", 2, 1)
    x.g.current_day = 6
    s.reputation = D("60.00")
    p.upgrade(s)
    assert x.g.business_cash_balance == 30000 and len(x.stock[s.id]) == 12
    j = FinanceService(x)
    j.post(s, "SALE", D("120000"), "SALE_REVENUE", "Выручка для теста")
    j.flush()
    p.open("Парк", 2, 1)
    assert x.g.business_cash_balance == 50000 and PurchaseService(x).discount(s) == D("0.0800")
    assert x.db.scalar(select(func.count(Op.id)).where(Op.game_session_id == x.g.id)) == 4


def test_capacity_and_partial(state):
    x = state
    s = x.active[0]
    p = PurchaseService(x)
    with pytest.raises(Problem) as e:
        p.buy(s, [dict(product_id=1, quantity=201)])
    assert e.value.code == "STORAGE_CAPACITY_EXCEEDED"
    for pid in (2, 1):
        InventoryService(x).configure(s, pid, dict(auto_restock_enabled=True, reorder_quantity=150))
    j = FinanceService(x)
    order = p.restock(s, j)
    assert (
        order["status"] == "PARTIAL" and position(x.inv(s, 1)).quantity == 150 and x.used(s) == 200
    )
    x.inv(s, 2).reorder_point = 100
    assert p.restock(s, j)["status"] == "SKIPPED"
    assert x.value() == 5750 and x.g.business_cash_balance == 144250
