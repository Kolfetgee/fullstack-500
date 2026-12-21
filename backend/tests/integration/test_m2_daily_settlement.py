from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
from threading import Barrier
from time import perf_counter
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.core.database import get_session_factory
from app.services.commands import command
from app.services.daily_settlement_service import DailySettlementService
from app.services.locking import Problem


class Run:
    def __init__(self, seed=20260204):
        self.player = uuid4()
        with get_session_factory()() as db:
            data = command(db, self.player, "create", dict(name="QA", rng_seed=seed))
        self.gid = UUID(data["id"])
        self.sid = UUID(data["stores"][0]["id"])
        self.v = 1

    def go(self, op, key=None, pid=None, **data):
        sid = self.sid if op in ("shelf", "purchases", "upgrade", "demand-reset") else None
        with get_session_factory()() as db:
            r = command(db, self.player, op, data, self.gid, sid, pid, key or uuid4())
        self.v = r["version"]
        return r

    def sql(self, sql):
        with get_session_factory()() as db:
            return db.execute(text(sql), {"g": self.gid, "s": self.sid}).all()

    def stock(self):
        self.go("purchases", items=[dict(product_id=i, quantity=30) for i in range(1, 7)])
        for i in range(1, 7):
            self.go(
                "shelf",
                pid=i,
                auto_restock_enabled=True,
                reorder_point=18,
                reorder_quantity=22,
            )
        return self


def test_equivalence():
    a = Run().stock()
    b = Run().stock()
    t = perf_counter()
    r = a.go("simulate", days=7, expected_version=a.v)
    print("simulate(7) ms:", round((perf_counter() - t) * 1000, 1))
    for _ in range(7):
        b.go("advance-day", expected_version=b.v)
    assert a.v == b.v == 15
    assert (
        a.sql("select count(*) from business_operations where game_session_id=:g")[0][0]
        == r["operations_created"]["total"]
        >= 100
    )
    for sql in [
        "select current_day,business_cash_balance,owner_wallet_balance,version from game_sessions where id=:g",
        "select reputation from stores where id=:s",
        "select quantity,carrying_value,cost_pool_qty,cost_pool_value,avg_unit_cost,demand_index,perceived_ref_price,consecutive_stockout_days from store_inventory where store_id=:s order by product_id",
        "select count(*) from business_operations where game_session_id=:g",
        "select to_jsonb(d)-'{id,game_session_id,store_id,created_at}'::text[] from daily_product_metrics d where game_session_id=:g order by game_day,product_id",
        "select to_jsonb(d)-'{id,game_session_id,store_id,created_at}'::text[] from daily_financial_reports d where game_session_id=:g order by game_day,store_id nulls first",
    ]:
        assert a.sql(sql) == b.sql(sql)


def test_races_and_replay():
    a = Run()

    def race(op, keys, **kw):
        sync = Barrier(len(keys))

        def task(k):
            sync.wait(timeout=5)
            try:
                return a.go(op, key=k, **kw)
            except Problem as e:
                return e.code

        with ThreadPoolExecutor(max_workers=len(keys)) as pool:
            return list(pool.map(task, keys))

    k = uuid4()
    items = [dict(product_id=1, quantity=101)]
    left, right = race("purchases", [k, k], items=items, expected_version=1)
    assert left == right and left["version"] == 2
    assert a.sql("select sum(quantity) from store_inventory where store_id=:s")[0][0] == 101
    with pytest.raises(Problem, match="IDEMPOTENCY_CONFLICT"):
        a.go(
            "purchases",
            key=k,
            items=[dict(product_id=1, quantity=99)],
            expected_version=1,
        )
    res = race("purchases", [uuid4(), uuid4()], items=[dict(product_id=2, quantity=80)])
    assert res.count("STORAGE_CAPACITY_EXCEEDED") == 1
    res = race("advance-day", [uuid4(), uuid4()], expected_version=3)
    assert res.count("VERSION_CONFLICT") == 1
    assert a.sql("select count(*) from daily_financial_reports where game_session_id=:g")[0][0] == 2
    res = race("advance-day", [uuid4()] * 3, expected_version=4)
    assert res[0] == res[1] == res[2] and res[0]["version"] == 5


def test_injected_failure(monkeypatch):
    a = Run().stock()
    orig = DailySettlementService.execute_single_day_in_tx

    def fail(self):
        result = orig(self)
        if result["day_completed"] == 3:
            raise RuntimeError("injected")
        return result

    key = uuid4()
    with monkeypatch.context() as m:
        m.setattr(DailySettlementService, "execute_single_day_in_tx", fail)
        with pytest.raises(RuntimeError, match="injected"):
            a.go("simulate", key=key, expected_version=8, days=7)
    for table in ("daily_product_metrics", "daily_financial_reports"):
        assert a.sql(f"select count(*) from {table} where game_session_id=:g")[0][0] == 0
    assert a.sql("select current_day,version from game_sessions where id=:g") == [(1, 8)]
    assert a.sql("select count(*) from ledger_entries where game_session_id=:g") == [(2,)]
    assert a.go("simulate", key=key, expected_version=8, days=7)["version"] == 15


def test_intraday_and_early_stop():
    a = Run()
    a.go("settings", min_cash_reserve=D("0"))
    a.go("owner-wallet/withdraw", amount=D("135000.00"))
    report = a.go("advance-day", expected_version=3)["consolidated_report"]
    assert report["owner_withdrawals_out"] == "135000.00" and report["net_profit"] == "-3800.00"
    assert report["total_owner_wealth_end"] == "146200.00"
    r = a.go("simulate", days=30, expected_version=4)
    assert r["days_simulated"] == 3 and r["stopped_early"] and r["game_status"] == "BANKRUPT"
    assert r["balances_after"]["owner_wallet_balance"] == "135000.00"
    with pytest.raises(Problem, match="GAME_NOT_ACTIVE"):
        a.go("archive")


def test_audit_and_rollback_on_stale_state():
    from app.services.audit_service import reconcile
    from app.services.locking import owned

    a = Run().stock()
    with get_session_factory()() as db:
        g = owned(db, a.gid, a.player)
        assert reconcile(db, g)["status"] == "MATCH"
    a.go("simulate", days=3, expected_version=8)
    with get_session_factory()() as db:
        g = owned(db, a.gid, a.player, True)
        for sid in (None, a.sid):
            report = reconcile(db, g, 2, 3, sid)
            assert report["status"] == "MATCH" and len(report["checks"]) == 6
        g.business_cash_balance += D("0.01")
        db.flush()
        assert reconcile(db, g)["checks"]["business_cash_vs_ledger"]["delta"] == D("0.01")
        db.rollback()
    with get_session_factory()() as db:
        assert reconcile(db, owned(db, a.gid, a.player))["status"] == "MATCH"


def test_long_lived_session_refresh():
    from sqlalchemy import select

    from app.models import StoreInventory

    a = Run()
    items = [dict(product_id=1, quantity=4)]
    with get_session_factory()() as db:
        item = db.scalar(
            select(StoreInventory).where(
                StoreInventory.store_id == a.sid, StoreInventory.product_id == 1
            )
        )
        assert item.quantity == 0
        db.commit()
        a.go("purchases", items=items)
        command(db, a.player, "purchases", dict(items=items), a.gid, a.sid, key=uuid4())
        assert item.quantity == 8 and item.carrying_value == 200
