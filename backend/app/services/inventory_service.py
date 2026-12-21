from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

from app.domain import finance_math as fm
from app.models import Store, StoreInventory

from .finance_service import FinanceService
from .locking import ZERO, Data, Problem, State, invalid, position, row


class InventoryService:
    def __init__(self, x: State):
        self.x = x

    def initialize(self, s: Store) -> None:
        stock = self.x.stock.setdefault(s.id, {})
        for p in self.x.products.values():
            if p.min_store_tier <= s.tier and p.id not in stock:
                i = StoreInventory(
                    id=uuid4(),
                    store_id=s.id,
                    product_id=p.id,
                    retail_price=p.base_market_price,
                    perceived_ref_price=p.base_market_price,
                )
                self.x.db.add(i)
                stock[p.id] = i
        self.x.db.flush()

    def configure(self, s: Store, pid: int, changes: Data) -> Data:
        i = self.x.inv(s, pid)
        keys = {
            "retail_price",
            "is_listed",
            "auto_restock_enabled",
            "reorder_point",
            "reorder_quantity",
        }
        if not changes.keys() & keys:
            invalid()
        for k in keys & changes.keys():
            v = changes[k]
            if v is None:
                invalid(field=k)
            if k == "retail_price":
                v = fm.q2(v)
                if v <= 0:
                    invalid(field=k)
            elif k.startswith("reorder_") and v < 0:
                invalid(field=k)
            setattr(i, k, v)
        if (
            sum(item.is_listed for item in self.x.stock[s.id].values())
            > self.x.tiers[s.tier].max_sku_slots
        ):
            raise Problem(422, "SKU_SLOTS_EXCEEDED")
        return row(i)

    def move(
        self,
        j: FinanceService,
        i: StoreInventory,
        oid: UUID,
        kind: str,
        after: fm.InventoryPosition,
        cost: Decimal,
        unit_cost: Decimal,
        revenue: Decimal | None = None,
    ) -> None:
        j.movements.append(
            dict(
                operation_id=oid,
                game_session_id=self.x.g.id,
                game_day=self.x.g.current_day,
                store_id=i.store_id,
                product_id=i.product_id,
                movement_type=kind,
                quantity_delta=after.quantity - i.quantity,
                balance_after_qty=after.quantity,
                unit_cost=unit_cost,
                total_cost=cost,
                unit_retail_price=i.retail_price if revenue is not None else None,
                line_revenue=revenue,
            )
        )
        i.quantity = after.quantity
        i.carrying_value = after.carrying_value
        i.cost_pool_qty = after.cost_pool_qty
        i.cost_pool_value = after.cost_pool_value
        i.avg_unit_cost = after.avg_unit_cost

    def spoil(self, s: Store, j: FinanceService) -> dict[int, tuple[int, Decimal]]:
        losses = {}
        for pid, i in self.x.stock[s.id].items():
            p = self.x.products[pid]
            qty = int(i.quantity * p.spoilage_rate_daily) if p.is_perishable else 0
            if qty:
                res = fm.apply_spoilage_to_inventory(position(i), qty)
                oid = j.post(
                    s,
                    "SPOILAGE",
                    ZERO,
                    None,
                    f"Списание · {p.name}",
                    units=-qty,
                    cost=-res.spoilage_loss,
                )
                self.move(
                    j,
                    i,
                    oid,
                    "SPOILAGE",
                    res.position,
                    res.spoilage_loss,
                    i.avg_unit_cost,
                )
                losses[pid] = (qty, res.spoilage_loss)
                j.event(
                    s,
                    "SPOILAGE",
                    f"{p.name} · списано {qty} шт.",
                    "WARNING",
                    product_id=pid,
                    quantity=qty,
                    loss=res.spoilage_loss,
                )
        return losses
