"""One PostgreSQL statement gives the six checks a common MVCC snapshot."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.finance_math import q2
from app.models import GameSession

from .locking import Data, Problem, invalid

AUDIT = text("""
WITH game AS (SELECT * FROM game_sessions WHERE id=:gid),
bounds AS (SELECT :lo AS lo,least(current_day-1, :hi) AS hi FROM game),
cash AS (
 SELECT coalesce(sum(amount),0) balance,
 coalesce(sum(amount) FILTER (WHERE entry_type='INITIAL_CAPITAL'),0) initial,
 coalesce(sum(amount) FILTER (WHERE entry_type IN ('UPGRADE_COST','STORE_OPENING_COST','OWNER_WITHDRAWAL')),0) distributions,
 coalesce(sum(amount) FILTER (WHERE entry_type='SALE_REVENUE' AND game_day BETWEEN lo AND hi
 AND (cast(:sid AS uuid) IS NULL OR store_id=:sid)),0) sales
 FROM ledger_entries,bounds WHERE game_session_id=:gid
), wallet AS (
 SELECT coalesce(sum(w.amount),0) wallet_sum, count(*) FILTER(WHERE l.id IS NULL OR
 w.amount<>-l.amount OR w.operation_id<>l.operation_id OR w.game_session_id<>l.game_session_id
 OR l.entry_type<>'OWNER_WITHDRAWAL') bad_pairs
 FROM owner_wallet_transactions w LEFT JOIN ledger_entries l ON l.id=w.ledger_entry_id WHERE w.game_session_id=:gid
), inv AS (
 SELECT i.*,sum(quantity) OVER(PARTITION BY store_id) used,t.storage_capacity
 FROM store_inventory i JOIN stores s ON s.id=i.store_id JOIN store_tiers t USING(tier)
 WHERE s.game_session_id=:gid
), mov AS (
 SELECT store_id,product_id,sum(quantity_delta) qty,
 sum(CASE WHEN movement_type IN ('PURCHASE','AUTO_PURCHASE') THEN total_cost ELSE -total_cost END) val
 FROM inventory_movements WHERE game_session_id=:gid GROUP BY store_id,product_id
), stock AS (
 SELECT count(*) FILTER(WHERE id IS NULL OR quantity<>coalesce(qty,0) OR quantity<0 OR used>storage_capacity) bad_qty,
 count(*) FILTER(WHERE id IS NULL OR carrying_value<>coalesce(val,0)
 OR (quantity>0 AND (carrying_value<=0 OR avg_unit_cost<>round(cost_pool_value/nullif(cost_pool_qty,0),4)
 OR cost_pool_value-carrying_value<>round(cost_pool_value*(cost_pool_qty-quantity)/nullif(cost_pool_qty,0),2)))) bad_cost,
 coalesce(sum(coalesce(carrying_value,0)-coalesce(val,0)),0) cost_diff
 FROM inv FULL JOIN mov USING(store_id,product_id) WHERE cast(:sid AS uuid) IS NULL OR store_id=:sid
), closed AS (
 SELECT game_day,business_equity_end actual,
 lag(business_equity_end,1,initial) OVER (ORDER BY game_day)+net_profit-capex_cash_out-owner_withdrawals_out expected,
 total_owner_wealth_end wealth,
 lag(total_owner_wealth_end,1,initial) OVER (ORDER BY game_day)+net_profit-capex_cash_out target
 FROM daily_financial_reports,cash WHERE game_session_id=:gid AND store_id IS NULL
), period AS (
 SELECT * FROM closed,bounds WHERE game_day BETWEEN lo AND hi
), totals AS (
 SELECT coalesce(sum(revenue),0) reported,count(*) n FROM daily_financial_reports,bounds
 WHERE game_session_id=:gid AND store_id IS NOT DISTINCT FROM cast(:sid AS uuid) AND game_day BETWEEN lo AND hi
)
SELECT balance, initial, distributions, sales,wallet_sum,bad_pairs,bad_qty,bad_cost,cost_diff,reported,n,lo,hi,
 (SELECT count(*) FROM period WHERE actual<>expected OR wealth<>target) bad_equity,
 (SELECT count(*) FROM period) n_period,
 (SELECT actual FROM period ORDER BY game_day DESC LIMIT 1) actual,
 (SELECT expected FROM period ORDER BY game_day DESC LIMIT 1) expected,
 (SELECT coalesce(sum(carrying_value),0) FROM inv) inventory,
 (SELECT coalesce(sum(net_profit),0) FROM daily_financial_reports WHERE store_id IS NULL AND game_session_id=:gid) earned,
 (SELECT opened_on_day FROM stores WHERE id=:sid AND game_session_id=:gid) opened,
 business_cash_balance,owner_wallet_balance,current_day
 FROM cash,wallet,stock,totals,bounds,game
""")


def reconcile(
    db: Session,
    g: GameSession,
    day_from: int = 1,
    day_to: int | None = None,
    store_id: UUID | None = None,
) -> Data:
    if day_from < 1 or (day_to is not None and day_to < day_from):
        invalid()
    a = (
        db.execute(
            AUDIT, dict(gid=g.id, lo=day_from, hi=day_to or 2147483647, sid=store_id)
        )
        .mappings()
        .one()
    )
    if store_id and not a.opened:
        raise Problem(404, "NOT_FOUND")

    def pair(
        lhs: Decimal,
        rhs: Decimal,
        ok: bool = True,
        left: str = "state_value",
        right: str = "ledger_sum",
    ) -> Data:
        return {
            left: q2(lhs),
            right: q2(rhs),
            "delta": q2(lhs - rhs),
            "passed": ok and lhs == rhs,
        }

    count = max(0, a.hi - a.lo + 1)
    actual, expected = a.actual, a.expected
    if not count:
        actual = a.business_cash_balance + a.inventory
        expected = a.initial + a.distributions + a.earned
    checks = {
        "business_cash_vs_ledger": pair(a.business_cash_balance, a.balance),
        "owner_wallet_vs_transactions": dict(
            pair(a.owner_wallet_balance, a.wallet_sum, a.bad_pairs == 0),
            bad_pairs=a.bad_pairs,
        ),
        "inventory_qty_vs_movements": dict(
            mismatched_skus=a.bad_qty, delta=a.bad_qty, passed=a.bad_qty == 0
        ),
        "inventory_carrying_value_vs_movements": dict(
            mismatched_skus=a.bad_cost,
            delta=q2(a.cost_diff),
            passed=a.bad_cost == 0 and a.cost_diff == 0,
        ),
        "reports_revenue_vs_ledger_sales": pair(
            a.reported,
            a.sales,
            a.n == max(0, a.hi - max(a.lo, a.opened or 1) + 1),
            "reports_sum",
        ),
        "equity_equation_check": dict(
            pair(
                expected or Decimal(0),
                actual or Decimal(0),
                a.bad_equity == 0 and a.n_period == count,
                "expected_equity",
                "actual_equity",
            ),
            days_checked=a.n_period,
            failed_days=a.bad_equity,
        ),
    }
    return dict(
        status="MATCH" if all(c["passed"] for c in checks.values()) else "MISMATCH",
        checked_scope=dict(day_from=a.lo, day_to=a.hi, store_id=store_id),
        checks=checks,
    )
