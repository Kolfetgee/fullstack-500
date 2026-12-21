from __future__ import annotations

from typing import Literal
from uuid import uuid4

from app.domain import demand_engine as de
from app.models import DemandResetLog, Store

from .finance_service import FinanceService
from .locking import Data, Problem, State, encode, invalid


class DemandService:
    def __init__(self, x: State):
        self.x = x

    def inputs(self, s: Store) -> list[de.SkuDemandInput]:
        result = []
        for pid, i in self.x.stock[s.id].items():
            p = self.x.products[pid]
            result.append(
                de.SkuDemandInput(
                    pid,
                    p.category,
                    p.base_daily_demand,
                    p.base_market_price,
                    p.price_elasticity,
                    p.weekend_demand_mult,
                    i.retail_price,
                    i.perceived_ref_price,
                    i.demand_index,
                    i.quantity,
                    i.is_listed,
                    i.consecutive_stockout_days,
                )
            )
        return result

    def evaluate(self, s: Store) -> de.StoreDemandResult:
        x = self.x
        loc = x.locations[s.location_id]
        # UUIDs differ between saves. Use the stable, 1-based opening slot as PRNG store identity.
        ctx = de.StoreDemandContext(
            str(x.stores.index(s) + 1),
            x.tiers[s.tier].foot_traffic_mult,
            loc.traffic_mult,
            loc.price_sensitivity_mult,
            s.reputation,
        )
        return de.evaluate_store_daily_demand(
            seed=x.g.rng_seed, day=x.g.current_day, store=ctx, skus=self.inputs(s)
        )

    def apply(self, s: Store, st: de.SkuAdaptiveState) -> None:
        i = self.x.inv(s, st.product_id)
        i.demand_index = st.demand_index
        i.perceived_ref_price = st.perceived_ref_price
        i.consecutive_stockout_days = st.consecutive_stockout_days

    def adapt(self, s: Store, d: de.StoreDemandResult) -> None:
        s.reputation = d.reputation_after
        for outcome in d.sku_outcomes:
            self.apply(s, outcome.next_state)

    def reset(
        self,
        s: Store,
        scope: Literal["STORE", "PRODUCTS"],
        reset_reputation: bool = False,
        product_ids: list[int] | None = None,
        reason: str | None = None,
    ) -> Data:
        if (scope == "STORE" and product_ids is not None) or (
            scope == "PRODUCTS" and not product_ids
        ):
            invalid()
        if product_ids and len(set(product_ids)) != len(product_ids):
            invalid()
        if product_ids and set(product_ids) - self.x.stock[s.id].keys():
            raise Problem(404, "NOT_FOUND")
        r = de.reset_adaptive_state(
            store_id=str(s.id),
            current_reputation=s.reputation,
            skus=self.inputs(s),
            scope=scope,
            product_ids=product_ids,
            reset_reputation=reset_reputation,
        )
        for st in r.updated_states:
            self.apply(s, st)
        s.reputation = r.reputation_after
        log = DemandResetLog(
            id=uuid4(),
            game_session_id=self.x.g.id,
            game_day=self.x.g.current_day,
            store_id=s.id,
            scope=scope,
            reason=reason,
            affected_product_ids=list(r.affected_product_ids),
            reputation_before=r.reputation_before,
            reputation_after=r.reputation_after,
            reputation_reset=r.reputation_reset,
            snapshot_before_json=encode(r.snapshot_before),
        )
        self.x.db.add(log)
        j = FinanceService(self.x)
        j.event(
            s,
            "DEMAND_RESET",
            "Параметры спроса сброшены",
            scope=scope,
            product_ids=r.affected_product_ids,
        )
        j.flush()
        return dict(
            reset_log_id=log.id,
            history_preserved=True,
            game_day=log.game_day,
            **encode(r),
        )
