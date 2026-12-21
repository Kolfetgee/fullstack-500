from datetime import UTC, datetime
from decimal import Decimal
from secrets import randbits
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.domain import finance_math as fm
from app.models import GameSession

from .finance_service import FinanceService
from .locking import ZERO, Data, State, invalid, row
from .owner_wallet_service import OwnerWalletService
from .progression_service import ProgressionService


class GameLifecycleService:
    @staticmethod
    def create(
        db: Session, player: UUID, name: str, rng_seed: int | None = None
    ) -> Data:
        if not name.strip():
            invalid()
        g = GameSession(
            id=uuid4(),
            player_token=player,
            name=name,
            status="ACTIVE",
            business_cash_balance=ZERO,
            rng_seed=randbits(62) if rng_seed is None else rng_seed,
        )
        db.add(g)
        db.flush()
        x = State(db, g)
        location = next(location for location in x.locations.values() if location.code == "RESIDENTIAL")
        s = ProgressionService(x).initialize("Ларёк №1", location.id, 1)
        j = FinanceService(x)
        j.post(
            None,
            "INITIAL_CAPITAL",
            Decimal("150000.00"),
            "INITIAL_CAPITAL",
            "Стартовый капитал",
        )
        j.event(s, "STORE_CREATED", "Открыт первый ларёк", "MILESTONE")
        j.flush()
        return dict(**row(g), stores=[row(s)])

    @staticmethod
    def update(g: GameSession, changes: Data) -> Data:
        if not changes.keys() & {"name", "min_cash_reserve"}:
            invalid()
        if "name" in changes:
            if not changes.get("name") or not changes["name"].strip():
                invalid()
            g.name = changes["name"]
        if "min_cash_reserve" in changes:
            v = changes["min_cash_reserve"]
            if v is None or v < 0:
                invalid()
            g.min_cash_reserve = fm.q2(v)
        return row(g)

    @staticmethod
    def archive(g: GameSession) -> Data:
        g.status = "ARCHIVED"
        g.archived_at = datetime.now(UTC)
        return dict(
            id=g.id, status=g.status, archived_at=g.archived_at, history_preserved=True
        )

    @staticmethod
    def balances(x: State) -> Data:
        g = x.g
        value = x.value()
        return dict(
            OwnerWalletService(x).balances(),
            inventory_value=value,
            business_equity=fm.calculate_business_equity(
                g.business_cash_balance, value
            ),
            total_owner_wealth=fm.calculate_total_owner_wealth(
                g.business_cash_balance, value, g.owner_wallet_balance
            ),
        )
