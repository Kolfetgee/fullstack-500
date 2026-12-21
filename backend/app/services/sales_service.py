from collections import defaultdict
from decimal import Decimal
from uuid import uuid4

from app.domain import basket_generator as bg
from app.domain import demand_engine as de
from app.domain import finance_math as fm
from app.models import Store

from .finance_service import FinanceService
from .inventory_service import InventoryService
from .locking import ZERO, Data, InvariantError, State, encode, position


class SalesService:
    def __init__(self, x: State):
        self.x = x

    def baskets(self, d: de.StoreDemandResult) -> bg.BasketGenerationResult:
        return bg.generate_customer_baskets(
            seed=self.x.g.rng_seed,
            day=d.day,
            store_id=d.store_id,
            sku_outcomes=d.sku_outcomes,
        )

    def sell(self, s: Store, b: bg.BasketGenerationResult, j: FinanceService) -> Data:
        inv = InventoryService(self.x)
        by_sku: dict[int, Data] = defaultdict(
            lambda: dict(revenue=ZERO, cogs=ZERO, qty=0)
        )
        positions = {pid: position(i) for pid, i in self.x.stock[s.id].items()}
        for visit in b.baskets:
            oid = uuid4()
            revenue: Decimal = ZERO
            cost: Decimal = ZERO
            units = 0
            for item in visit.items:
                i = self.x.inv(s, item.product_id)
                sale = fm.apply_sale_to_inventory(
                    positions[item.product_id], item.quantity, i.retail_price
                )
                positions[item.product_id] = sale.position
                inv.move(
                    j,
                    i,
                    oid,
                    "SALE",
                    sale.position,
                    sale.cogs,
                    i.avg_unit_cost,
                    sale.revenue,
                )
                t = by_sku[i.product_id]
                t["revenue"] += sale.revenue
                t["cogs"] += sale.cogs
                t["qty"] += item.quantity
                revenue += sale.revenue
                cost += sale.cogs
                units += item.quantity
            j.post(
                s,
                "SALE",
                revenue,
                "SALE_REVENUE",
                f"{visit.actor_label} · {units} шт.",
                units=-units,
                cost=-cost,
                actor=visit.actor_label,
                oid=oid,
            )
        for pid, expected in b.sold_by_sku.items():
            if by_sku[pid]["qty"] != expected:
                raise InvariantError("Basket mismatch")
        for event in b.reaction_events:
            p = self.x.products[event.product_id]
            reason = (
                "нет на полке" if event.reaction == "STOCKOUT" else "слишком дорого"
            )
            j.event(
                s, event.reaction, f"{p.name} · {reason}", "WARNING", **encode(event)
            )
        return dict(
            by_sku=by_sku,
            visits=encode(b.baskets[:20]),
            reactions=encode(b.reaction_events),
            revenue=sum((v["revenue"] for v in by_sku.values()), ZERO),
            cogs=sum((v["cogs"] for v in by_sku.values()), ZERO),
            count=len(b.baskets),
        )
