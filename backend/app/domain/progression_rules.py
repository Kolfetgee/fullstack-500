"""Pure deterministic Game Progression & Outcome Rules for FULLSTACK-500 (v1.2.2 FROZEN).

Adheres strictly to architecture/FINANCIAL_MODEL.md (§6), architecture/DATABASE.md (§3.2),
architecture/API_SPECIFICATION.md (§1), and accepted ADR-06 (M1-F13):
- Tier 1 (Ларёк) -> Tier 2 (Магазин) upgrade eligibility & benefits preview.
- Opening additional stores (Торговая сеть, up to 3 active stores in MVP):
  requires >= 1 active Tier 2 store, reputation >= 60.00, and sufficient business cash.
- Network wholesale discount: +3% (2 stores), +5% (3+ stores), total capped at 15%.
- Victory (`WON`) and Bankruptcy (`BANKRUPT`) evaluation without touching owner wallet.
- Rejects contradictory aggregate states (e.g., `active_stores_count == 0` with `has_tier2_store=True`
  or reputation outside `[0.00, 100.00]`).
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.domain.finance_math import ZERO_COST, ZERO_MONEY, decimal_context, q2, q4

# MVP progression thresholds (FINANCIAL_MODEL.md §6)
MAX_MVP_STORE_TIER = 2
MAX_MVP_ACTIVE_STORES = 3
OPEN_STORE_MIN_REPUTATION = Decimal("60.00")

NETWORK_DISCOUNT_2_STORES = Decimal("0.0300")
NETWORK_DISCOUNT_3_PLUS_STORES = Decimal("0.0500")
MAX_TOTAL_WHOLESALE_DISCOUNT = Decimal("0.1500")

WIN_MIN_ACTIVE_STORES = 3
WIN_MIN_TOTAL_OWNER_WEALTH = Decimal("1000000.00")
WIN_MIN_AVG_REPUTATION = Decimal("70.00")
WIN_MIN_CONSECUTIVE_PROFITABLE_DAYS = 5

BANKRUPT_CONSECUTIVE_NEGATIVE_CASH_DAYS = 3

RefusalCode = Literal[
    "GAME_NOT_ACTIVE",
    "STORE_INACTIVE",
    "INVALID_TIER_TRANSITION",
    "MIN_DAY_NOT_MET",
    "MIN_REPUTATION_NOT_MET",
    "INSUFFICIENT_FUNDS",
    "TIER2_STORE_REQUIRED",
    "MAX_STORES_REACHED",
    "INVALID_TARGET_TIER",
]


def _require_decimal(value: Decimal, name: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float) or not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal")
    if not value.is_finite():
        raise ValueError(f"{name} must be finite")
    return value


def _require_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int")
    return value


@dataclass(frozen=True, slots=True)
class StoreTierSpec:
    """Immutable domain view of a `store_tiers` catalog row."""

    tier: int
    code: str
    name: str
    upgrade_cost: Decimal
    open_new_cost: Decimal
    min_reputation_required: Decimal
    min_day_required: int
    storage_capacity: int
    max_sku_slots: int
    foot_traffic_mult: Decimal
    wholesale_discount_rate: Decimal

    def __post_init__(self) -> None:
        t = _require_int(self.tier, "tier")
        if t < 1 or t > 4:
            raise ValueError("tier must be between 1 and 4")
        uc = _require_decimal(self.upgrade_cost, "upgrade_cost")
        oc = _require_decimal(self.open_new_cost, "open_new_cost")
        mr = _require_decimal(self.min_reputation_required, "min_reputation_required")
        md = _require_int(self.min_day_required, "min_day_required")
        sc = _require_int(self.storage_capacity, "storage_capacity")
        ms = _require_int(self.max_sku_slots, "max_sku_slots")
        ft = _require_decimal(self.foot_traffic_mult, "foot_traffic_mult")
        wd = _require_decimal(self.wholesale_discount_rate, "wholesale_discount_rate")
        if uc < 0 or oc < 0 or mr < 0 or md < 1 or sc <= 0 or ms <= 0 or ft <= 0:
            raise ValueError("Invalid StoreTierSpec numeric bounds")
        if wd < 0 or wd >= Decimal("0.5"):
            raise ValueError("wholesale_discount_rate must be in [0, 0.5)")
        object.__setattr__(self, "upgrade_cost", q2(uc))
        object.__setattr__(self, "open_new_cost", q2(oc))
        object.__setattr__(self, "min_reputation_required", q2(mr))
        object.__setattr__(self, "foot_traffic_mult", q4(ft))
        object.__setattr__(self, "wholesale_discount_rate", q4(wd))


@dataclass(frozen=True, slots=True)
class ProgressionRefusal:
    """Structured refusal reason explaining why an upgrade or expansion is blocked."""

    code: RefusalCode
    message: str


@dataclass(frozen=True, slots=True)
class UpgradeEvaluation:
    """Immutable evaluation of upgrading a store from `current_tier` to `target_tier`."""

    allowed: bool
    refusals: tuple[ProgressionRefusal, ...]
    current_tier: int
    target_tier: int
    required_cash: Decimal
    current_cash: Decimal
    cash_shortfall: Decimal
    unlocked_storage_capacity: int
    unlocked_max_sku_slots: int
    unlocked_traffic_mult: Decimal
    unlocked_wholesale_discount_rate: Decimal


@dataclass(frozen=True, slots=True)
class OpenStoreEvaluation:
    """Immutable evaluation of opening an additional store in the retail network."""

    allowed: bool
    refusals: tuple[ProgressionRefusal, ...]
    target_tier: int
    required_cash: Decimal
    current_cash: Decimal
    cash_shortfall: Decimal
    projected_active_stores: int
    projected_network_discount_bonus: Decimal


@dataclass(frozen=True, slots=True)
class GameOutcomeEvaluation:
    """Immutable end-of-day evaluation of game status (`ACTIVE`, `WON`, `BANKRUPT`)."""

    status: Literal["ACTIVE", "WON", "BANKRUPT"]
    reason: str | None


def calculate_network_discount_bonus(active_stores_count: int) -> Decimal:
    """Network volume bonus: 0% (1 store), +3% (2 stores), +5% (3+ stores)."""
    count = _require_int(active_stores_count, "active_stores_count")
    if count < 0:
        raise ValueError("active_stores_count must be >= 0")
    if count >= 3:
        return NETWORK_DISCOUNT_3_PLUS_STORES
    if count == 2:
        return NETWORK_DISCOUNT_2_STORES
    return ZERO_COST


def calculate_total_wholesale_discount(
    store_tier_discount: Decimal,
    active_stores_count: int,
) -> Decimal:
    """Total wholesale discount = min(0.1500, tier_discount + network_bonus)."""
    tier_disc = _require_decimal(store_tier_discount, "store_tier_discount")
    if tier_disc < 0 or tier_disc >= Decimal("0.5"):
        raise ValueError("store_tier_discount must be in [0, 0.5)")
    bonus = calculate_network_discount_bonus(active_stores_count)
    with decimal_context():
        total = q4(tier_disc + bonus)
        return min(total, MAX_TOTAL_WHOLESALE_DISCOUNT)


def evaluate_store_upgrade(
    *,
    game_status: str,
    current_day: int,
    business_cash_balance: Decimal,
    store_is_active: bool,
    current_tier: StoreTierSpec,
    target_tier: StoreTierSpec,
    store_reputation: Decimal,
) -> UpgradeEvaluation:
    """Check whether a store can upgrade from `current_tier` to `target_tier`."""
    day = _require_int(current_day, "current_day")
    if day < 1:
        raise ValueError("current_day must be >= 1")
    cash = q2(_require_decimal(business_cash_balance, "business_cash_balance"))
    rep = q2(_require_decimal(store_reputation, "store_reputation"))
    if rep < Decimal("0.00") or rep > Decimal("100.00"):
        raise ValueError("store_reputation must be within [0.00, 100.00]")

    refusals: list[ProgressionRefusal] = []

    if game_status != "ACTIVE":
        refusals.append(
            ProgressionRefusal("GAME_NOT_ACTIVE", "Game session must be ACTIVE to upgrade a store")
        )
    if not store_is_active:
        refusals.append(
            ProgressionRefusal("STORE_INACTIVE", "Inactive store cannot be upgraded")
        )
    if target_tier.tier != current_tier.tier + 1 or target_tier.tier > MAX_MVP_STORE_TIER:
        refusals.append(
            ProgressionRefusal(
                "INVALID_TIER_TRANSITION",
                f"Transition from tier {current_tier.tier} to tier {target_tier.tier} is not allowed in MVP",
            )
        )
    if day < target_tier.min_day_required:
        refusals.append(
            ProgressionRefusal(
                "MIN_DAY_NOT_MET",
                f"Requires day >= {target_tier.min_day_required} (current day: {day})",
            )
        )
    if rep < target_tier.min_reputation_required:
        refusals.append(
            ProgressionRefusal(
                "MIN_REPUTATION_NOT_MET",
                f"Requires reputation >= {target_tier.min_reputation_required} (current: {rep})",
            )
        )

    required_cash = target_tier.upgrade_cost
    with decimal_context():
        shortfall = q2(required_cash - cash) if cash < required_cash else ZERO_MONEY
    if cash < required_cash:
        refusals.append(
            ProgressionRefusal(
                "INSUFFICIENT_FUNDS",
                f"Requires {required_cash} RUB (available: {cash} RUB, shortfall: {shortfall} RUB)",
            )
        )

    return UpgradeEvaluation(
        allowed=len(refusals) == 0,
        refusals=tuple(refusals),
        current_tier=current_tier.tier,
        target_tier=target_tier.tier,
        required_cash=required_cash,
        current_cash=cash,
        cash_shortfall=shortfall,
        unlocked_storage_capacity=target_tier.storage_capacity,
        unlocked_max_sku_slots=target_tier.max_sku_slots,
        unlocked_traffic_mult=target_tier.foot_traffic_mult,
        unlocked_wholesale_discount_rate=target_tier.wholesale_discount_rate,
    )


def evaluate_open_new_store(
    *,
    game_status: str,
    business_cash_balance: Decimal,
    active_stores_count: int,
    has_tier2_store: bool,
    avg_reputation: Decimal,
    target_tier: StoreTierSpec,
) -> OpenStoreEvaluation:
    """Check whether the player can open an additional store in the network (FINANCIAL_MODEL.md §6)."""
    cash = q2(_require_decimal(business_cash_balance, "business_cash_balance"))
    count = _require_int(active_stores_count, "active_stores_count")
    if count < 0:
        raise ValueError("active_stores_count must be >= 0")
    if count == 0 and has_tier2_store:
        raise ValueError("Contradictory network state: has_tier2_store cannot be True when active_stores_count == 0")
    rep = q2(_require_decimal(avg_reputation, "avg_reputation"))
    if rep < Decimal("0.00") or rep > Decimal("100.00"):
        raise ValueError("avg_reputation must be within [0.00, 100.00]")

    refusals: list[ProgressionRefusal] = []

    if game_status != "ACTIVE":
        refusals.append(
            ProgressionRefusal("GAME_NOT_ACTIVE", "Game session must be ACTIVE to open a new store")
        )
    if target_tier.tier < 1 or target_tier.tier > MAX_MVP_STORE_TIER:
        refusals.append(
            ProgressionRefusal(
                "INVALID_TARGET_TIER",
                f"Target tier {target_tier.tier} is not available in MVP (allowed: 1..{MAX_MVP_STORE_TIER})",
            )
        )
    if count >= MAX_MVP_ACTIVE_STORES:
        refusals.append(
            ProgressionRefusal(
                "MAX_STORES_REACHED",
                f"Maximum MVP network size reached ({MAX_MVP_ACTIVE_STORES} active stores)",
            )
        )
    if not has_tier2_store:
        refusals.append(
            ProgressionRefusal(
                "TIER2_STORE_REQUIRED",
                "At least one active Tier 2 (Магазин) store is required before opening a new store",
            )
        )
    if rep < OPEN_STORE_MIN_REPUTATION:
        refusals.append(
            ProgressionRefusal(
                "MIN_REPUTATION_NOT_MET",
                f"Requires average reputation >= {OPEN_STORE_MIN_REPUTATION} (current: {rep})",
            )
        )

    required_cash = target_tier.open_new_cost
    with decimal_context():
        shortfall = q2(required_cash - cash) if cash < required_cash else ZERO_MONEY
    if cash < required_cash:
        refusals.append(
            ProgressionRefusal(
                "INSUFFICIENT_FUNDS",
                f"Requires {required_cash} RUB (available: {cash} RUB, shortfall: {shortfall} RUB)",
            )
        )

    projected_count = count + 1
    return OpenStoreEvaluation(
        allowed=len(refusals) == 0,
        refusals=tuple(refusals),
        target_tier=target_tier.tier,
        required_cash=required_cash,
        current_cash=cash,
        cash_shortfall=shortfall,
        projected_active_stores=projected_count,
        projected_network_discount_bonus=calculate_network_discount_bonus(projected_count),
    )


def evaluate_game_outcome(
    *,
    business_equity: Decimal,
    total_owner_wealth: Decimal,
    consecutive_negative_cash_days: int,
    consecutive_profitable_days: int,
    active_stores_count: int,
    has_tier2_store: bool,
    avg_reputation: Decimal,
) -> GameOutcomeEvaluation:
    """Evaluate end-of-day victory (`WON`) or bankruptcy (`BANKRUPT`) per FINANCIAL_MODEL.md §6."""
    equity = q2(_require_decimal(business_equity, "business_equity"))
    wealth = q2(_require_decimal(total_owner_wealth, "total_owner_wealth"))
    neg_days = _require_int(consecutive_negative_cash_days, "consecutive_negative_cash_days")
    prof_days = _require_int(consecutive_profitable_days, "consecutive_profitable_days")
    stores_cnt = _require_int(active_stores_count, "active_stores_count")
    rep = q2(_require_decimal(avg_reputation, "avg_reputation"))

    if neg_days < 0 or prof_days < 0 or stores_cnt < 0:
        raise ValueError("Day streaks and store count must be >= 0")
    if stores_cnt == 0 and has_tier2_store:
        raise ValueError("Contradictory network state: has_tier2_store cannot be True when active_stores_count == 0")
    if rep < Decimal("0.00") or rep > Decimal("100.00"):
        raise ValueError("avg_reputation must be within [0.00, 100.00]")
    if wealth < equity:
        raise ValueError(
            "Contradictory wealth state: total_owner_wealth cannot be less than business_equity"
        )

    # Bankruptcy takes precedence over victory (FINANCIAL_MODEL.md §6)
    if equity < ZERO_MONEY:
        return GameOutcomeEvaluation(status="BANKRUPT", reason="NEGATIVE_BUSINESS_EQUITY")
    if neg_days >= BANKRUPT_CONSECUTIVE_NEGATIVE_CASH_DAYS:
        return GameOutcomeEvaluation(status="BANKRUPT", reason="CONSECUTIVE_NEGATIVE_CASH_DAYS")

    if (
        stores_cnt >= WIN_MIN_ACTIVE_STORES
        and has_tier2_store
        and wealth >= WIN_MIN_TOTAL_OWNER_WEALTH
        and rep >= WIN_MIN_AVG_REPUTATION
        and prof_days >= WIN_MIN_CONSECUTIVE_PROFITABLE_DAYS
    ):
        return GameOutcomeEvaluation(status="WON", reason="VICTORY_CONDITIONS_MET")

    return GameOutcomeEvaluation(status="ACTIVE", reason=None)
