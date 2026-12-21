from __future__ import annotations

from dataclasses import fields
from decimal import Decimal
from uuid import UUID, uuid4

from app.domain import progression_rules as pr
from app.models import Store

from .finance_service import FinanceService
from .inventory_service import InventoryService
from .locking import Data, Problem, State, encode, invalid, row


class ProgressionService:
    def __init__(self, x: State):
        self.x = x

    def spec(self, tier: int) -> pr.StoreTierSpec:
        if tier not in self.x.tiers:
            raise Problem(422, "TIER_REQUIREMENT_NOT_MET")
        t = self.x.tiers[tier]
        return pr.StoreTierSpec(
            **{f.name: getattr(t, f.name) for f in fields(pr.StoreTierSpec)}
        )

    def evaluate_upgrade(self, s: Store) -> pr.UpgradeEvaluation:
        g = self.x.g
        return pr.evaluate_store_upgrade(
            game_status=g.status,
            current_day=g.current_day,
            business_cash_balance=g.business_cash_balance,
            store_is_active=s.is_active,
            current_tier=self.spec(s.tier),
            target_tier=self.spec(2),
            store_reputation=s.reputation,
        )

    def evaluate_open(self, tier: int) -> pr.OpenStoreEvaluation:
        g = self.x.g
        return pr.evaluate_open_new_store(
            game_status=g.status,
            business_cash_balance=g.business_cash_balance,
            active_stores_count=len(self.x.active),
            has_tier2_store=any(s.tier == 2 for s in self.x.active),
            avg_reputation=self.x.reputation(),
            target_tier=self.spec(tier),
        )

    def require(self, e: pr.UpgradeEvaluation | pr.OpenStoreEvaluation) -> None:
        if e.allowed:
            return
        code = (
            "INSUFFICIENT_FUNDS"
            if all(r.code == "INSUFFICIENT_FUNDS" for r in e.refusals)
            else "TIER_REQUIREMENT_NOT_MET"
        )
        raise Problem(422, code, **encode(e))

    def initialize(self, name: str, location_id: int, tier: int) -> Store:
        x = self.x
        if not name.strip():
            invalid()
        if location_id not in x.locations:
            raise Problem(404, "NOT_FOUND")
        # Stable opening order for stores opened on the same day. Low 120 bits stay random.
        sid = UUID(int=((len(x.stores) + 1) << 120) | (uuid4().int & ((1 << 120) - 1)))
        s = Store(
            id=sid,
            name=name,
            game_session_id=x.g.id,
            tier=tier,
            location_id=location_id,
            opened_on_day=x.g.current_day,
        )
        x.db.add(s)
        x.db.flush()
        x.stores.append(s)
        InventoryService(x).initialize(s)
        return s

    def open(self, name: str, location_id: int, initial_tier: int) -> Data:
        e = self.evaluate_open(initial_tier)
        self.require(e)
        s = self.initialize(name, location_id, initial_tier)
        return self.charge(s, e.required_cash, "STORE_OPENING", "Открытие точки")

    def upgrade(self, s: Store) -> Data:
        e = self.evaluate_upgrade(s)
        self.require(e)
        s.tier = 2
        InventoryService(self.x).initialize(s)
        return self.charge(s, e.required_cash, "UPGRADE", "Расширение магазина")

    def charge(self, s: Store, amount: Decimal, kind: str, label: str) -> Data:
        j = FinanceService(self.x)
        oid = j.post(s, kind, -amount, kind + "_COST", label)
        j.event(s, kind, label, "MILESTONE", cost=amount)
        j.flush()
        extra = (
            dict(
                upgrade_cost=amount,
                unlocked_sku_count=sum(
                    p.min_store_tier == 2 for p in self.x.products.values()
                ),
            )
            if kind == "UPGRADE"
            else dict(
                opening_cost=amount,
                active_stores_count=len(self.x.active),
                network_discount_bonus=pr.calculate_network_discount_bonus(
                    len(self.x.active)
                ),
            )
        )
        return dict(
            store=row(s),
            operation_id=oid,
            cost=amount,
            business_cash_balance_after=self.x.g.business_cash_balance,
            **extra,
        )

    def finish_day(self, report: Data, j: FinanceService) -> pr.GameOutcomeEvaluation:
        x = self.x
        g = x.g
        g.consecutive_negative_cash_days = (
            g.consecutive_negative_cash_days + 1 if g.business_cash_balance < 0 else 0
        )
        g.consecutive_profitable_days = (
            g.consecutive_profitable_days + 1 if report["net_profit"] > 0 else 0
        )
        outcome = pr.evaluate_game_outcome(
            business_equity=report["business_equity_end"],
            total_owner_wealth=report["total_owner_wealth_end"],
            consecutive_negative_cash_days=g.consecutive_negative_cash_days,
            consecutive_profitable_days=g.consecutive_profitable_days,
            active_stores_count=len(x.active),
            has_tier2_store=any(s.tier == 2 for s in x.active),
            avg_reputation=x.reputation(),
        )
        g.status = outcome.status
        if g.status != "ACTIVE":
            j.event(
                None,
                "GAME_" + g.status,
                "Победа" if g.status == "WON" else "Банкротство",
                "MILESTONE" if g.status == "WON" else "ALERT",
                reason=outcome.reason,
            )
        return outcome
