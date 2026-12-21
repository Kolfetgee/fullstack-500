"""Exercise the real command boundary, then audit persisted rows, with no economic overrides."""

from __future__ import annotations

import json
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import event, text

from app.core.database import get_engine, get_session_factory
from app.domain.finance_math import q2
from app.services.audit_service import reconcile
from app.services.commands import command
from app.services.demand_service import DemandService
from app.services.inventory_service import InventoryService
from app.services.locking import ZERO, Data, Problem, State, encode, mutate, owned
from app.services.owner_wallet_service import OwnerWalletService
from app.services.progression_service import ProgressionService
from app.services.purchase_service import PurchaseService

# Independent set-based check of pairing by operation, movements and per-day demand.
CHECK = text("""
 WITH changes AS (
 SELECT id, business_cash_delta cash,owner_wallet_delta wallet,total_units_delta units,inventory_cost_delta cost,
 (operation_type='SPOILAGE') spoiled,0 postings FROM business_operations
 WHERE game_session_id=:g AND game_day BETWEEN :lo AND :hi
 UNION ALL SELECT operation_id,-amount,0,0,0,false,1 FROM ledger_entries
 WHERE game_session_id=:g AND game_day BETWEEN :lo AND :hi
 UNION ALL SELECT operation_id,0,-amount,0,0,false,0 FROM owner_wallet_transactions
 WHERE game_session_id=:g AND game_day BETWEEN :lo AND :hi
 UNION ALL SELECT operation_id,0,0,-quantity_delta,CASE WHEN quantity_delta>0 THEN -total_cost ELSE total_cost END,false,0
 FROM inventory_movements WHERE game_session_id=:g AND game_day BETWEEN :lo AND :hi
 ), bad_ops AS (
 SELECT id FROM changes GROUP BY id HAVING sum(cash)<>0 OR sum(wallet)<>0 OR sum(units)<>0 OR sum(cost)<>0
 OR (bool_or(spoiled) AND sum(postings)>0)),
 d AS (SELECT store_id,game_day FROM daily_product_metrics WHERE game_session_id=:g AND game_day BETWEEN :lo AND :hi
    GROUP BY store_id,game_day HAVING sum(demanded_qty)<>sum(sold_qty+lost_demand_qty)
    OR sum(spillover_in_qty)<>sum((demand_factors_json->'conservation'->>'spillover_out_qty')::integer)),
 sums AS (SELECT game_day, sum(revenue) filter(where store_id is null) rev,
         sum(revenue) filter(where store_id is not null) shops,
         sum(net_profit) filter(where store_id is null) profit,
         sum(net_profit) filter(where store_id is not null) shopprofit FROM daily_financial_reports
         WHERE game_session_id=:g AND game_day BETWEEN :lo AND :hi GROUP BY game_day)
 SELECT (SELECT count(*) FROM bad_ops),
   (SELECT count(*) FROM d),(SELECT count(*) FROM sums WHERE rev IS DISTINCT FROM shops OR profit IS DISTINCT FROM shopprofit),
   (SELECT count(*) FROM stores s JOIN store_inventory i ON s.id=i.store_id WHERE s.game_session_id=:g AND
         (s.reputation NOT BETWEEN 0 AND 100 OR i.demand_index NOT BETWEEN 0.4 AND 1.8))""")


class Bot:
    def __init__(self, seed: int):
        self.player = uuid4()
        self.seed = seed
        with get_session_factory()() as db:
            r = command(db, self.player, "create", dict(name=f"Balance {seed}", rng_seed=seed))
        self.gid = UUID(r["id"])
        self.sid = UUID(r["stores"][0]["id"])
        self.version = 1
        self.days: list[Data] = []
        self.batch_checks: dict[int, str] = {}
        self.timings: list[Data] = []

    def run(self, op: str, **params: Any) -> Data:
        sid = self.sid if op in ("upgrade", "purchases", "demand-reset", "shelf") else None
        pid = params.pop("pid", None)
        params["expected_version"] = self.version
        with get_session_factory()() as db:
            if op == "simulate" and self.seed in (20260202, 20260203):
                from app.models import GameSession

                @event.listens_for(db, "after_flush")
                def check_close(session, ctx):
                    from sqlalchemy import inspect

                    for g in session.dirty:
                        if (
                            isinstance(g, GameSession)
                            and inspect(g).attrs.current_day.history.has_changes()
                        ):
                            closed = g.current_day - 1
                            a = reconcile(session, g)
                            assert a["status"] == "MATCH" and len(a["checks"]) == 6
                            assert tuple(
                                session.execute(CHECK, dict(g=self.gid, lo=closed, hi=closed)).one()
                            ) == (0, 0, 0, 0)
                            self.batch_checks[closed] = a["status"]

            start = perf_counter()
            r = command(db, self.player, op, params, self.gid, sid, pid, uuid4())
            elapsed = perf_counter() - start
        self.version = r["version"]
        if op in ("simulate", "advance-day"):
            self.timings.append(
                dict(
                    copy_calls=db.info.get("copy_count", 0),
                    days=r.get("days_simulated", 1),
                    ms=round(elapsed * 1000, 2),
                )
            )
        return r

    def reject(self, code: str, op: str, **params: Any) -> None:
        try:
            self.run(op, **params)
        except Problem as ex:
            assert ex.code == code, (ex.code, code)
            return
        raise AssertionError("Expected rejection " + code)

    def verify(self, lo: int, hi: int) -> None:
        with get_session_factory()() as db:
            g = owned(db, self.gid, self.player)
            a = reconcile(db, g)
            assert a["status"] == "MATCH" and len(a["checks"]) == 6, a
            assert tuple(db.execute(CHECK, dict(g=self.gid, lo=lo, hi=hi)).one()) == (
                0,
                0,
                0,
                0,
            )
            rows = (
                db.execute(
                    text("""select game_day as day,business_cash_end as cash,owner_wallet_end as wallet,
               inventory_value_end as inventory_value,business_equity_end as equity,total_owner_wealth_end as wealth,
               net_profit,capex_cash_out as capex,spoilage_loss as spoilage,reputation_end as avg_rep,units_sold,
               lost_demand_units as lost_demand,(select count(*) from stores where game_session_id=:g and opened_on_day<=game_day) stores
               from daily_financial_reports where game_session_id=:g and store_id is null
               and game_day between :lo and :hi order by game_day"""),
                    dict(g=self.gid, lo=lo, hi=hi),
                )
                .mappings()
                .all()
            )
            assert len(rows) == hi - lo + 1
            for r in rows:
                if hi > lo and self.seed in (20260202, 20260203):
                    assert self.batch_checks[r.day] == "MATCH"
                streak = (
                    1 + (self.days[-1]["profit_streak"] if self.days else 0)
                    if r.net_profit > 0
                    else 0
                )
                self.days.append(
                    dict(
                        r,
                        status=g.status if r.day == hi else "ACTIVE",
                        reconciliation_status=a["status"],
                        profit_streak=streak,
                    )
                )

    def operator(self, stress: bool = False) -> None:
        """One locked planning action. Uses only public service methods, never writes game rows directly."""

        def choose(db, g):
            x = State(db, g, True)
            inv = InventoryService(x)
            po = PurchaseService(x)
            prog = ProgressionService(x)
            wallet = OwnerWalletService(x)
            day = g.current_day
            first = x.active[0]
            if (
                day in ((7, 15, 21, 28) if stress else (14, 21, 28))
                and wallet.balances()["safe_withdrawable_amount"] >= 40000
            ):
                wallet.withdraw(D("1000") if stress else D("10000"))
            if (
                first.tier == 1
                and prog.evaluate_upgrade(first).allowed
                and g.business_cash_balance >= 135000
            ):
                prog.upgrade(first)
            if (
                len(x.active) < 3
                and prog.evaluate_open(2).allowed
                and g.business_cash_balance >= 260000
            ):
                n = len(x.active)
                prog.open(f"Точка {n + 1}", 3 if n == 1 else 2, 2)
            for s in x.active:
                t = x.tiers[s.tier]
                for pid, i in x.stock[s.id].items():
                    p = x.products[pid]
                    ratio = D("1") if s.tier == 1 else D("1.18")
                    if stress and day in (25, 26) and pid == 2:
                        ratio = D("1.85")
                    price = q2(i.perceived_ref_price * ratio)
                    target = max(
                        1,
                        int(
                            p.base_daily_demand
                            * t.foot_traffic_mult
                            * x.locations[s.location_id].traffic_mult
                        ),
                    )
                    inv.configure(
                        s,
                        pid,
                        dict(
                            retail_price=price,
                            auto_restock_enabled=True,
                            reorder_point=target // 2,
                            reorder_quantity=target,
                        ),
                    )
                if stress and day == 27 and s.id == self.sid:
                    for pid, i in x.stock[s.id].items():
                        if x.products[pid].is_perishable:
                            inv.configure(
                                s,
                                pid,
                                dict(retail_price=q2(i.perceived_ref_price * D("0.4"))),
                            )
                    continue
                if stress and day in (28, 29) and s.id == self.sid:
                    for pid in x.stock[s.id]:
                        inv.configure(
                            s,
                            pid,
                            dict(
                                retail_price=q2(x.products[pid].base_market_price * 3),
                                reorder_point=600,
                                reorder_quantity=600,
                            ),
                        )
                    if day == 28:
                        continue
                    free = t.storage_capacity - x.used(s)
                    if free:
                        po.buy(s, [dict(product_id=1, quantity=free)])
                    continue
                # Forecast without the daily random factor. Allow for noise and a larger opening stock.
                forecast = DemandService(x).evaluate(s)
                free = t.storage_capacity - x.used(s)
                items = []
                for sku in forecast.sku_outcomes:
                    pid = sku.product_id
                    i = x.inv(s, pid)
                    f = sku.factors
                    buffer = D("1.30") if s.tier == 1 else D("1.12")
                    desired = int(
                        (f.raw_demand / f.noise_mult * buffer).to_integral_value(
                            rounding="ROUND_CEILING"
                        )
                    )
                    n = min(free, max(0, desired - i.quantity))
                    if n:
                        items.append(dict(product_id=pid, quantity=n))
                        free -= n
                if items:
                    po.buy(s, items)
            db.flush()
            assert reconcile(db, g)["status"] == "MATCH"
            return {}

        with get_session_factory()() as db:
            r = mutate(
                db,
                self.player,
                self.gid,
                "bot-policy",
                dict(expected_version=self.version),
                choose,
            )
            self.version = r["version"]

    def grow(self, stress: bool = False) -> Data:
        start = perf_counter()
        while len(self.days) < 35:
            day = len(self.days) + 1
            if stress:
                if day == 1:
                    self.reject(
                        "STORAGE_CAPACITY_EXCEEDED",
                        "purchases",
                        items=[dict(product_id=1, quantity=201)],
                    )
                    self.reject("TIER_REQUIREMENT_NOT_MET", "upgrade")
                    self.reject(
                        "TIER_REQUIREMENT_NOT_MET",
                        "stores",
                        name="Рано",
                        location_id=2,
                        initial_tier=1,
                    )
                    self.reject(
                        "INSUFFICIENT_FUNDS",
                        "owner-wallet/withdraw",
                        amount=D("150000.01"),
                    )
                    self.reject(
                        "RESERVE_VIOLATION",
                        "owner-wallet/withdraw",
                        amount=D("140001.00"),
                    )
                if day in (18, 20):
                    before = self.fingerprint()
                    self.run(
                        "demand-reset",
                        scope="PRODUCTS",
                        product_ids=[1, 3],
                        reset_reputation=False,
                    )
                    if day == 20:
                        self.run("demand-reset", scope="STORE", reset_reputation=False)
                    assert before == self.fingerprint()
                if day == 27:
                    self.run("settings", min_cash_reserve=D("9999999.00"))
                if day == 28:
                    self.run("settings", min_cash_reserve=D("10000.00"))
            self.operator(stress)
            if stress and day == 8:
                r = self.run("simulate", days=7)
                assert r["operations_created"]["total"] >= 100
                self.verify(8, 14)
                continue
            r = self.run("advance-day")
            self.verify(day, day)
            if r["game_status"] != "ACTIVE":
                break
        return self.report(perf_counter() - start)

    def sql(self, sql):
        with get_session_factory()() as db:
            return db.execute(text(sql), dict(g=self.gid, s=self.sid)).all()

    def fingerprint(self):
        return tuple(
            self.sql(
                f"select md5(string_agg(to_jsonb(t)::text,'' order by id)) from {table} t where game_session_id=:g"
            )[0][0]
            for table in ("daily_product_metrics", "business_operations")
        )

    def evidence(self):
        return dict(
            operations=dict(
                self.sql(
                    "select operation_type,count(*) from business_operations where game_session_id=:g group by 1"
                )
            ),
            auto=[
                list(r)
                for r in self.sql(
                    "select status,skip_reason,count(*) from purchase_orders where game_session_id=:g and source='AUTO' group by 1,2 order by 1,2"
                )
            ],
            discounts=[
                r[0]
                for r in self.sql(
                    "select distinct discount_rate from purchase_orders where store_id=:s order by 1"
                )
            ],
            mixed=[
                list(r)
                for r in self.sql("""select p.discount_rate,count(*) from purchase_orders p join inventory_movements m
               on m.operation_id=p.operation_id where m.store_id=:s and m.balance_after_qty>m.quantity_delta group by 1 order by 1""")
            ],
            shortages=[
                list(r)
                for r in self.sql("""select i.product_id,sum(i.requested_qty-i.fulfilled_qty) from purchase_order_items i
               join purchase_orders p on p.id=i.purchase_order_id where p.game_session_id=:g and p.source='AUTO' group by 1 order by 1""")
            ],
        )

    def report(self, seconds: float) -> Data:
        last = self.days[-1]
        gaps = dict(
            wealth=max(ZERO, D("1000000.00") - last["wealth"]),
            reputation=max(ZERO, D("70") - last["avg_rep"]),
            stores=max(0, 3 - last["stores"]),
            profit_streak=max(0, 5 - last["profit_streak"]),
        )
        return dict(
            seed=self.seed,
            seconds=round(seconds, 3),
            outcome=last["status"],
            days=self.days,
            timing=self.timings,
            gaps=gaps,
            evidence=self.evidence(),
        )


def bankruptcy(positive_equity: bool) -> Data:
    b = Bot(20260203)
    b.run("settings", min_cash_reserve=ZERO)
    if positive_equity:
        # Tier 1 fits at most 11,000 in chips. Earn a cushion before drawing the same 135,000.
        b.operator()
        b.run("advance-day")
        b.verify(1, 1)
        # Clear opening stock through ordinary trade and stop automatic orders.
        for pid in range(1, 7):
            b.run("shelf", pid=pid, auto_restock_enabled=False)
        b.run("advance-day")
        b.verify(2, 2)
        qty = b.sql("select sum(quantity) from store_inventory where store_id=:s")[0][0]
        b.run("purchases", items=[dict(product_id=5, quantity=200 - int(qty))])
    b.run("owner-wallet/withdraw", amount=D("135000.00"))
    for pid in range(1, 7):
        b.run("shelf", pid=pid, retail_price=D("999.00"))
    r = b.run("simulate", days=10)
    b.verify(r["start_day"], r["end_day"])
    last = b.days[-1]
    assert r["game_status"] == "BANKRUPT" and last["wallet"] == 135000 and r["stopped_early"]
    expected = "CONSECUTIVE_NEGATIVE_CASH_DAYS" if positive_equity else "NEGATIVE_BUSINESS_EQUITY"
    assert r["stop_reason"] == expected, (r["stop_reason"], b.days)
    if positive_equity:
        assert last["equity"] > 0 and all(d["cash"] < 0 for d in b.days[-3:])
    for op, params in [
        ("advance-day", {}),
        ("owner-wallet/withdraw", dict(amount=D("1.00"))),
        ("purchases", dict(items=[dict(product_id=1, quantity=1)])),
    ]:
        b.reject("GAME_NOT_ACTIVE", op, **params)
    return dict(stop_reason=r["stop_reason"], days=b.days)


def benchmark(n: int) -> tuple[Bot, Data]:
    b = Bot(20260204)
    b.run("purchases", items=[dict(product_id=pid, quantity=30) for pid in range(1, 7)])
    for pid in range(1, 7):
        b.run(
            "shelf",
            pid=pid,
            auto_restock_enabled=True,
            reorder_point=18,
            reorder_quantity=22,
        )
    engine = get_engine()
    counts = defaultdict(int)
    durations = []

    def count(conn, cursor, statement, parameters, context, executemany):
        counts["execute_calls"] += 1
        counts["batched_calls"] += int(executemany)

    def begin(conn):
        durations.append(perf_counter())

    def end(conn):
        durations.append(perf_counter())

    hooks = [("before_cursor_execute", count), ("begin", begin), ("commit", end)]
    for name, fn in hooks:
        event.listen(engine, name, fn)
    try:
        if n == 0:
            for _ in range(7):
                b.run("advance-day")
            volume = None
        elif n == 1:
            volume = b.run("advance-day")["operations_created"]["total"]
        else:
            volume = b.run("simulate", days=n)["operations_created"]["total"]
    finally:
        for name, fn in hooks:
            event.remove(engine, name, fn)
    b.verify(1, n or 7)
    return b, dict(
        days=n or 7,
        calls=len(b.timings),
        duration_ms=round(sum(t["ms"] for t in b.timings), 2),
        transaction_ms=[
            round((e - s) * 1000, 2) for s, e in zip(durations[::2], durations[1::2], strict=True)
        ],
        operations=volume,
        copy_calls=sum(t["copy_calls"] for t in b.timings),
        **counts,
    )


def equivalence() -> Data:
    a, bulk = benchmark(7)
    b, single = benchmark(0)
    assert a.version == b.version and a.days == b.days and bulk["operations"] >= 100
    for table, where, order in [
        ("store_inventory", "store_id=:s", "product_id"),
        (
            "daily_financial_reports",
            "game_session_id=:g",
            "game_day,store_id nulls first",
        ),
        ("daily_product_metrics", "game_session_id=:g", "game_day,product_id"),
    ]:
        sql = f"select to_jsonb(t)-'{{id,store_id,game_session_id,created_at}}'::text[] from {table} t where {where} order by {order}"
        assert a.sql(sql) == b.sql(sql)
    assert a.evidence() == b.evidence()
    return dict(bulk=bulk, single=single, day=benchmark(1)[1], month=benchmark(30)[1])


def run_all(out: Path) -> Data:
    results: Data = {}
    for seed in [20260201, 20260211, 20260221, 20260202]:
        b = Bot(seed)
        r = b.grow(seed == 20260202)
        print(seed, r["outcome"], len(r["days"]), r["seconds"], r["gaps"], flush=True)
        results[str(seed)] = r
        if r["outcome"] == "WON":
            b.reject("GAME_NOT_ACTIVE", "advance-day")
        out.write_text(json.dumps(encode(results), indent=2), encoding="utf-8")
    results.update(S3a=bankruptcy(False), S3b=bankruptcy(True), S4=equivalence())
    out.write_text(json.dumps(encode(results), indent=2), encoding="utf-8")
    print(results["S4"])
    return results


if __name__ == "__main__":
    run_all(Path("../docs/balance.json"))
