from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import insert

from app.domain import finance_math as fm
from app.models import (
    BusinessOperation,
    DailyEvent,
    InventoryMovement,
    LedgerEntry,
    Store,
)

from .locking import ZERO, Data, InvariantError, State, encode


class FinanceService:
    """Ordered journal for one transaction. Parent rows always precede their children."""

    def __init__(self, x: State):
        self.x = x
        self.ops: list[Data] = []
        self.ledger: list[Data] = []
        self.movements: list[Data] = []
        self.events: list[Data] = []

    def post(
        self,
        s: Store | None,
        kind: str,
        amount: Decimal,
        entry: str | None,
        label: str,
        *,
        units: int = 0,
        cost: Decimal = ZERO,
        wallet: Decimal = ZERO,
        actor: str | None = None,
        oid: UUID | None = None,
    ) -> UUID:
        g = self.x.g
        oid = oid or uuid4()
        g.business_cash_balance = fm.calculate_business_cash_after(
            g.business_cash_balance, amount
        )
        base = dict(
            game_session_id=g.id, store_id=s.id if s else None, game_day=g.current_day
        )
        self.ops.append(
            dict(
                base,
                id=oid,
                operation_type=kind,
                actor_label=actor,
                total_units_delta=units,
                business_cash_delta=amount,
                owner_wallet_delta=wallet,
                inventory_cost_delta=cost,
                business_cash_after=g.business_cash_balance,
                summary=label,
            )
        )
        if amount:
            if not entry:
                raise InvariantError("Unclassified entry")
            self.ledger.append(
                dict(
                    base,
                    operation_id=oid,
                    entry_type=entry,
                    amount=amount,
                    balance_after=g.business_cash_balance,
                    description=label,
                )
            )
        return oid

    def event(
        self,
        s: Store | None,
        kind: str,
        message: str,
        severity: str = "INFO",
        **payload: Any,
    ) -> None:
        self.events.append(
            dict(
                id=uuid4(),
                game_session_id=self.x.g.id,
                game_day=self.x.g.current_day,
                store_id=s.id if s else None,
                event_type=kind,
                message=message,
                severity=severity,
                payload=encode(payload),
            )
        )

    def expenses(self, s: Store) -> Decimal:
        t = self.x.tiers[s.tier]
        rent = fm.q2(t.daily_rent * self.x.locations[s.location_id].rent_mult)
        for code, cost, label in [
            ("RENT_EXPENSE", rent, "Аренда"),
            ("SALARY_EXPENSE", t.daily_salary, "Зарплата"),
            ("UTILITY_EXPENSE", t.daily_utilities, "Коммунальные услуги"),
        ]:
            if cost:
                self.post(s, "OPEX", -cost, code, label)
        return fm.calculate_opex_total(rent, t.daily_salary, t.daily_utilities)

    def flush(
        self, return_ledger: bool = False, *, defer_events: bool = False
    ) -> int | None:
        db = self.x.db
        db.flush()
        lid = None
        for model, rows in [
            (BusinessOperation, self.ops),
            (LedgerEntry, self.ledger),
            (InventoryMovement, self.movements),
            (DailyEvent, [] if defer_events else self.events),
        ]:
            if not rows:
                continue
            table: Any = model.__table__
            if model is LedgerEntry and return_ledger:
                lid = db.execute(
                    insert(LedgerEntry).returning(LedgerEntry.id), rows
                ).scalar_one()
            elif len(rows) >= 15 and model is not DailyEvent:
                # Stream plain journal values on the session's own PostgreSQL transaction.
                cols = list(rows[0])
                db.info["copy_count"] = db.info.get("copy_count", 0) + 1
                driver: Any = db.connection().connection.driver_connection
                with (
                    driver.cursor() as cur,
                    cur.copy(f"COPY {table.name} ({','.join(cols)}) FROM STDIN") as cp,
                ):
                    for item in rows:
                        cp.write_row(tuple(item[c] for c in cols))
            else:
                db.execute(table.insert(), rows)
            rows.clear()
        return lid
