from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from sqlalchemy import insert

from app.domain import finance_math as fm
from app.domain import progression_rules as pr
from app.models import PurchaseOrder, PurchaseOrderItem, Store

from .finance_service import FinanceService
from .inventory_service import InventoryService
from .locking import ZERO, Data, Problem, State, invalid, position


class PurchaseService:
    def __init__(self, x: State):
        self.x = x

    def discount(self, s: Store) -> Decimal:
        return pr.calculate_total_wholesale_discount(
            self.x.tiers[s.tier].wholesale_discount_rate, len(self.x.active)
        )

    def quote(self, s: Store, pid: int) -> Decimal:
        return fm.calculate_discounted_unit_cost(
            self.x.products[pid].base_purchase_price, self.discount(s)
        )

    def restock(self, s: Store, j: FinanceService) -> Data | None:
        items = [
            dict(product_id=pid, quantity=i.reorder_quantity)
            for pid, i in self.x.stock[s.id].items()
            if i.auto_restock_enabled
            and i.is_listed
            and i.quantity <= i.reorder_point
            and i.reorder_quantity > 0
        ]
        if not items:
            return None
        return self.buy(s, items, j)

    def buy(
        self, s: Store, items: list[Data], journal: FinanceService | None = None
    ) -> Data:
        x = self.x
        auto = journal is not None
        g = x.g
        j = journal or FinanceService(x)
        if not items or len(set(i["product_id"] for i in items)) != len(items):
            invalid(field="items")
        capacity = x.tiers[s.tier].storage_capacity
        free = capacity - x.used(s)
        requested = 0
        total = ZERO
        units = 0
        reason = None
        lines = []
        budget = fm.calculate_safe_withdrawable_amount(
            g.business_cash_balance, g.min_cash_reserve
        )
        po = uuid4()
        for spec in sorted(items, key=lambda q: q["product_id"]):
            pid, n = spec["product_id"], spec["quantity"]
            x.inv(s, pid)
            if type(n) is not int or n <= 0:
                invalid()
            requested += n
            if not auto and requested > free:
                raise Problem(
                    422,
                    "STORAGE_CAPACITY_EXCEEDED",
                    available=free,
                    capacity=capacity,
                    required=requested,
                )
            cost = self.quote(s, pid)
            qty = n
            if auto:
                affordable = int(budget // cost)
                qty = min(n, free, affordable)
                if qty < n and not reason:
                    reason = (
                        "STORAGE_FULL"
                        if free == 0
                        else (
                            "INSUFFICIENT_CASH"
                            if affordable < n
                            else "STORAGE_CAPACITY_CAPPED"
                        )
                    )
                free -= qty
            subtotal = fm.calculate_purchase_cost(qty, cost) if qty else ZERO
            total += subtotal
            budget -= subtotal
            units += qty
            lines.append(
                dict(
                    id=uuid4(),
                    purchase_order_id=po,
                    product_id=pid,
                    requested_qty=n,
                    fulfilled_qty=qty,
                    unit_cost=cost,
                    line_total=subtotal,
                )
            )
        if not auto and total > g.business_cash_balance:
            raise Problem(
                422,
                "INSUFFICIENT_FUNDS",
                required=total,
                available=g.business_cash_balance,
                shortfall=total - g.business_cash_balance,
            )
        kind = "AUTO_PURCHASE" if auto else "PURCHASE"
        status = (
            "COMPLETED" if units == requested else ("PARTIAL" if units else "SKIPPED")
        )
        label = "Автозакупка" if auto else "Поставка"
        oid = None
        if units:
            oid = j.post(
                s,
                kind,
                -total,
                kind + "_EXPENSE",
                f"{label} · {units} шт.",
                units=units,
                cost=total,
            )
            for line in lines:
                if line["fulfilled_qty"]:
                    i = x.inv(s, line["product_id"])
                    r = fm.apply_purchase_to_inventory(
                        position(i), line["fulfilled_qty"], line["unit_cost"]
                    )
                    InventoryService(x).move(
                        j, i, oid, kind, r.position, r.total_cost, r.unit_cost
                    )
        result = dict(
            game_day=g.current_day,
            source="AUTO" if auto else "MANUAL",
            storage_capacity=capacity,
            storage_used_after=x.used(s),
            purchase_order_id=po,
            operation_id=oid,
            store_id=s.id,
            status=status,
            skip_reason=reason,
            discount_rate=self.discount(s),
            total_amount=total,
            items=lines,
            business_cash_balance_after=g.business_cash_balance,
        )
        event = (
            "AUTO_RESTOCK_" + ("EXECUTED" if status == "COMPLETED" else status)
            if auto
            else "DELIVERY"
        )
        j.event(
            s,
            event,
            f"{label} · {units} из {requested} шт.",
            "WARNING" if reason else "INFO",
            **result,
        )
        j.flush(defer_events=auto)
        x.db.add(
            PurchaseOrder(
                id=po,
                game_session_id=g.id,
                game_day=g.current_day,
                store_id=s.id,
                source="AUTO" if auto else "MANUAL",
                operation_id=oid,
                status=status,
                skip_reason=reason,
                total_amount=total,
                discount_rate=self.discount(s),
            )
        )
        x.db.flush()
        x.db.execute(insert(PurchaseOrderItem), lines)
        return result
