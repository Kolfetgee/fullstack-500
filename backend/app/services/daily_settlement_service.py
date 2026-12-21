from collections import defaultdict
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, text

from app.domain import finance_math as fm
from app.models import DailyFinancialReport as R
from app.models import DailyProductMetric
from app.models import LedgerEntry as L

from .demand_service import DemandService
from .finance_service import FinanceService
from .game_service import GameLifecycleService
from .inventory_service import InventoryService
from .locking import ZERO, Data, InvariantError, Problem, State, encode, invalid
from .progression_service import ProgressionService
from .purchase_service import PurchaseService
from .sales_service import SalesService


class DailySettlementService:
    def __init__(self, x: State):
        self.x = x

    def opening(self) -> tuple[Decimal, Decimal, dict[UUID | None, Data]]:
        """Load the last close and all player-initiated cash flows before the trading run."""
        g = self.x.g
        flows: dict[UUID | None, Data] = defaultdict(
            lambda: dict(purchases=ZERO, capex=ZERO, withdrawals=ZERO)
        )
        capital = ZERO
        entries = self.x.db.execute(
            select(L.store_id, L.entry_type, func.sum(L.amount))
            .where(L.game_session_id == g.id, L.game_day == g.current_day)
            .group_by(L.store_id, L.entry_type)
        )
        for sid, kind, amount in entries:
            if kind == "INITIAL_CAPITAL":
                capital += amount
            elif kind == "PURCHASE_EXPENSE":
                flows[sid]["purchases"] -= amount
            elif kind in ("UPGRADE_COST", "STORE_OPENING_COST"):
                flows[sid]["capex"] -= amount
            elif kind == "OWNER_WITHDRAWAL":
                flows[sid]["withdrawals"] -= amount
            else:
                raise InvariantError("Unclosed settlement postings")
        if g.current_day == 1:
            if not capital:
                raise InvariantError("Missing initial capital")
            return capital, capital, flows
        prev = self.x.db.execute(
            select(R.business_equity_end, R.total_owner_wealth_end).where(
                R.game_session_id == g.id,
                R.game_day == g.current_day - 1,
                R.store_id.is_(None),
            )
        ).one()
        return prev[0], prev[1], flows

    def execute_single_day_in_tx(self) -> Data:
        x = self.x
        g = x.g
        if g.status != "ACTIVE":
            raise Problem(409, "GAME_NOT_ACTIVE")
        day = g.current_day
        stores = x.active
        # 1. The caller holds all three levels of locks for the complete run.
        prev_eq, prev_wealth, flows = self.opening()
        j = FinanceService(x)
        ds = DemandService(x)
        ss = SalesService(x)
        # 2–4. Domain calendar and market factors, demand, then discrete baskets.
        demand = {s.id: ds.evaluate(s) for s in stores}
        baskets = {s.id: ss.baskets(demand[s.id]) for s in stores}
        # 5–6. Capture exact depletion per visit and post the resulting positions.
        sales = {s.id: ss.sell(s, baskets[s.id], j) for s in stores}
        x.db.flush()
        # 7–10. No cash charge for spoiled goods. Pay expenses before ordering.
        losses = {s.id: InventoryService(x).spoil(s, j) for s in stores}
        expenses = {s.id: j.expenses(s) for s in stores}
        for s in stores:
            ds.adapt(s, demand[s.id])
        orders = {s.id: PurchaseService(x).restock(s, j) for s in stores}
        j.flush(defer_events=True)

        # 11. Financial results include purchases and CapEx already booked today.
        reports: list[Data] = []
        metrics: list[Data] = []
        replay = []
        for s in stores:
            sid = s.id
            d = demand[sid]
            a = sales[sid]
            order = orders[sid]
            purchases = flows[sid]["purchases"] + (
                order["total_amount"] if order else ZERO
            )
            capex = flows[sid]["capex"]
            loss = sum((v[1] for v in losses[sid].values()), ZERO)
            rev = a["revenue"]
            cogs = a["cogs"]
            reports.append(
                dict(
                    id=uuid4(),
                    game_session_id=g.id,
                    store_id=sid,
                    game_day=day,
                    revenue=rev,
                    cogs=cogs,
                    gross_profit=fm.calculate_gross_profit(rev, cogs),
                    spoilage_loss=loss,
                    opex_total=expenses[sid],
                    net_profit=fm.calculate_net_profit(rev, cogs, loss, expenses[sid]),
                    purchases_cash_out=purchases,
                    capex_cash_out=capex,
                    owner_withdrawals_out=ZERO,
                    net_cash_flow=rev - expenses[sid] - purchases - capex,
                    inventory_value_end=x.value(s),
                    units_sold=d.total_sold_qty,
                    lost_demand_units=d.total_final_lost_demand_qty,
                    business_cash_end=None,
                    owner_wallet_end=None,
                    business_equity_end=None,
                    total_owner_wealth_end=None,
                    reputation_end=s.reputation,
                )
            )
            replay.append(
                dict(
                    store_id=sid,
                    visits=a["visits"],
                    reactions=a["reactions"],
                    delivery=order,
                    spoilage=losses[sid],
                )
            )
            for sku in d.sku_outcomes:
                pid = sku.product_id
                sold = a["by_sku"][pid]
                conservation = {
                    k: getattr(sku, k)
                    for k in (
                        "primary_demand_qty",
                        "primary_sold_qty",
                        "primary_unmet_qty",
                        "spillover_out_qty",
                        "spillover_in_qty",
                        "sold_qty",
                        "final_lost_demand_qty",
                    )
                }
                factors = dict(
                    factors=sku.factors,
                    conservation=conservation,
                    explanation=sku.explanation,
                    is_listed=sku.is_listed,
                    price_cutoff_triggered=sku.price_cutoff_triggered,
                )
                metrics.append(
                    dict(
                        id=uuid4(),
                        game_session_id=g.id,
                        store_id=sid,
                        product_id=pid,
                        game_day=day,
                        retail_price=sku.retail_price,
                        ref_price=sku.ref_price,
                        demanded_qty=sku.primary_demand_qty,
                        spillover_in_qty=sku.spillover_in_qty,
                        sold_qty=sku.sold_qty,
                        lost_demand_qty=sku.final_lost_demand_qty,
                        spoiled_qty=losses[sid].get(pid, (0, ZERO))[0],
                        revenue=sold["revenue"],
                        cogs=sold["cogs"],
                        demand_factors_json=encode(factors),
                    )
                )
        totals = {
            k: sum(r[k] for r in reports)
            for k in (
                "revenue",
                "cogs",
                "gross_profit",
                "spoilage_loss",
                "opex_total",
                "net_profit",
                "purchases_cash_out",
                "capex_cash_out",
                "units_sold",
                "lost_demand_units",
                "net_cash_flow",
            )
        }
        withdrawn = flows[None]["withdrawals"]
        balances = GameLifecycleService.balances(x)
        totals["net_cash_flow"] -= withdrawn
        report: Data = dict(
            totals,
            id=uuid4(),
            game_session_id=g.id,
            store_id=None,
            game_day=day,
            owner_withdrawals_out=withdrawn,
            business_cash_end=g.business_cash_balance,
            owner_wallet_end=g.owner_wallet_balance,
            inventory_value_end=balances["inventory_value"],
            business_equity_end=balances["business_equity"],
            total_owner_wealth_end=balances["total_owner_wealth"],
            reputation_end=x.reputation(),
        )
        # 12. Evaluate outcome only after results.
        outcome = ProgressionService(x).finish_day(report, j)
        # 13. Verify in the current transaction, before immutable reports are written.
        if not fm.verify_daily_equity_invariants(
            prev_business_equity=prev_eq,
            curr_business_equity=report["business_equity_end"],
            prev_total_owner_wealth=prev_wealth,
            curr_total_owner_wealth=report["total_owner_wealth_end"],
            net_profit=report["net_profit"],
            capex_cash_out=report["capex_cash_out"],
            owner_withdrawals_out=withdrawn,
        ):
            raise InvariantError("Day equity mismatch")
        ledger = x.db.execute(
            text("""SELECT coalesce(sum(amount),0),
            coalesce(sum(amount) FILTER (WHERE game_day=:d AND entry_type='SALE_REVENUE'),0),
            coalesce(sum(amount) FILTER (WHERE game_day=:d AND entry_type<>'INITIAL_CAPITAL'),0),
            coalesce(-sum(amount) FILTER (WHERE entry_type='OWNER_WITHDRAWAL'),0)
            FROM ledger_entries WHERE game_session_id=:gid"""),
            dict(d=day, gid=g.id),
        ).one()
        if tuple(ledger) != (
            g.business_cash_balance,
            report["revenue"],
            report["net_cash_flow"],
            g.owner_wallet_balance,
        ):
            raise InvariantError("Cash reconciliation failed")
        if any(x.used(s) > x.tiers[s.tier].storage_capacity for s in stores):
            raise InvariantError("Storage capacity exceeded")
        # 14. Immutable records and next day.
        events = list(j.events)
        j.flush()
        x.db.execute(insert(R), reports + [report])
        x.db.execute(insert(DailyProductMetric), metrics)
        g.current_day += 1
        g.version += 1
        x.db.flush()
        return dict(
            day_completed=day,
            next_day=g.current_day,
            game_status=g.status,
            version=g.version,
            stop_reason=outcome.reason,
            consolidated_report=report,
            store_reports=reports,
            events=events,
            scene_replay=replay,
        )

    def advance_day(self) -> Data:
        result = self.execute_single_day_in_tx()
        counts = dict(
            self.x.db.execute(
                text(
                    "SELECT operation_type,count(*) FROM business_operations WHERE game_session_id=:gid AND game_day=:d GROUP BY operation_type"
                ),
                dict(gid=self.x.g.id, d=result["day_completed"]),
            )
            .tuples()
            .all()
        )
        result["operations_created"] = dict(total=sum(counts.values()), by_type=counts)
        result["balances_after"] = GameLifecycleService.balances(self.x)
        return result

    def simulate_days(self, days: int) -> Data:
        if type(days) is not int or not 1 <= days <= 30:
            invalid()
        g = self.x.g
        start = g.current_day
        history = []
        for _ in range(days):
            last = self.execute_single_day_in_tx()
            history.append(last["consolidated_report"])
            if g.status != "ACTIVE":
                break
        end = g.current_day - 1
        counts = dict(
            self.x.db.execute(
                text("""SELECT operation_type,count(*) FROM business_operations
            WHERE game_session_id=:gid AND game_day BETWEEN :start AND :end GROUP BY operation_type"""),
                dict(gid=g.id, start=start, end=end),
            )
            .tuples()
            .all()
        )
        sums = {
            k: sum(r[k] for r in history)
            for k in (
                "revenue",
                "cogs",
                "gross_profit",
                "spoilage_loss",
                "opex_total",
                "net_profit",
                "owner_withdrawals_out",
                "units_sold",
                "lost_demand_units",
                "capex_cash_out",
                "purchases_cash_out",
            )
        }
        sums["auto_purchases_cash_out"] = self.x.db.scalar(
            select(func.coalesce(-func.sum(L.amount), ZERO)).where(
                L.game_session_id == g.id,
                L.game_day.between(start, end),
                L.entry_type == "AUTO_PURCHASE_EXPENSE",
            )
        )
        return dict(
            days_requested=days,
            days_simulated=len(history),
            start_day=start,
            end_day=end,
            next_day=g.current_day,
            stopped_early=len(history) < days,
            stop_reason=last["stop_reason"],
            game_status=g.status,
            version=g.version,
            operations_created=dict(
                total=sum(counts.values()),
                sales=counts.get("SALE", 0),
                auto_purchases=counts.get("AUTO_PURCHASE", 0),
                opex=counts.get("OPEX", 0),
                spoilage=counts.get("SPOILAGE", 0),
                by_type=counts,
            ),
            period_totals=sums,
            balances_after=GameLifecycleService.balances(self.x),
            scene_replay=last["scene_replay"],
            scene_highlights=dict(
                sampled_customer_visits=sum(
                    len(a["visits"]) for a in last["scene_replay"]
                ),
                deliveries_count=counts.get("AUTO_PURCHASE", 0),
                stockout_alerts_count=sum(
                    r["reaction"] == "STOCKOUT"
                    for a in last["scene_replay"]
                    for r in a["reactions"]
                ),
            ),
            audit_filter_hint=dict(day_from=start, day_to=end),
        )
