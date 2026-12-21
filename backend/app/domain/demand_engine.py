"""Pure deterministic 8-factor Adaptive Demand Engine for FULLSTACK-500 (v1.2.2 FROZEN).

Implements accepted ADR-04, ADR-05, and ADR-06:
- Exact Decimal price threshold comparisons (1.05, 1.20, 1.25, 1.80) before display rounding,
  supporting all valid positive prices down to 0.01 without ZeroDivisionError or overflow.
- Strict demand conservation (`SUM(primary_demand_qty) == SUM(sold_qty) + SUM(final_lost_demand_qty)`
  and `SUM(spillover_out_qty) == SUM(spillover_in_qty) <= floor(0.20 * SUM(primary_unmet_qty))`)
  with deterministic largest-remainder attribution (`product_id` tie-breaking).
- Explicit rejection of duplicate `product_id` values (`ValueError`) before calculation.
- Price-related reputation penalties preserved even when cutoff > 1.80 zeroes calculated demand.
- Honest spillover explainability reporting actual `added_units` and computed relative lift
  (or `None` when primary demand is 0), never a hardcoded 1.2000.
- Unlisted products never trigger phantom price cutoffs or customer reactions.
- Deterministic isolated Decimal calculation context (`prec=28`, `ROUND_HALF_UP`).
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from app.domain.finance_math import (
    MAX_NUMERIC_14_4,
    ZERO_MONEY,
    decimal_context,
    q2,
    q4,
)
from app.domain.prng import derive_demand_noise

# Calendar factor bounds (ADAPTIVE_DEMAND.md §1)
CALENDAR_MIN = Decimal("0.8200")
CALENDAR_MAX = Decimal("1.3500")
CALENDAR_CYCLE_DAYS = 28
CALENDAR_CYCLE_AMPLITUDE = 0.08

# Price factor bounds (ADAPTIVE_DEMAND.md §1 / ADR-04)
PRICE_CUTOFF_RATIO = Decimal("1.80")
PRICE_MULT_MIN = Decimal("0.0500")
PRICE_MULT_MAX = Decimal("2.5000")
_LOG_PRICE_MULT_MIN = math.log(0.05)
_LOG_PRICE_MULT_MAX = math.log(2.50)

# Spillover rules (ADAPTIVE_DEMAND.md §1 / ADR-04 / ADR-05)
SPILLOVER_RATE = Decimal("0.20")
SPILLOVER_MAX_PRICE_RATIO = Decimal("1.25")

# Adaptive update parameters (ADAPTIVE_DEMAND.md §3 & DATABASE.md)
DEMAND_INDEX_ALPHA = Decimal("0.15")
DEMAND_INDEX_MIN = Decimal("0.4000")
DEMAND_INDEX_MAX = Decimal("1.8000")
DEMAND_INDEX_DEFAULT = Decimal("1.0000")

REF_PRICE_ALPHA = Decimal("0.04")
REF_PRICE_MIN_MULT = Decimal("0.85")
REF_PRICE_MAX_MULT = Decimal("1.15")

REPUTATION_MIN = Decimal("0.00")
REPUTATION_MAX = Decimal("100.00")
REPUTATION_DEFAULT = Decimal("50.00")

HIGH_SERVICE_FILL_RATE = Decimal("0.9500")
LOW_SERVICE_FILL_RATE = Decimal("0.8500")
FAIR_PRICE_RATIO = Decimal("1.05")
OVERPRICED_RATIO = Decimal("1.20")


def _clamp_decimal(value: Decimal, low: Decimal, high: Decimal) -> tuple[Decimal, str | None]:
    if value < low:
        return low, "MIN"
    if value > high:
        return high, "MAX"
    return value, None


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


def _ensure_unique_sku_ids(skus: Sequence["SkuDemandInput"]) -> None:
    seen: set[int] = set()
    for sku in skus:
        if not isinstance(sku, SkuDemandInput):
            raise TypeError("skus must contain SkuDemandInput items")
        if sku.product_id in seen:
            raise ValueError(f"Duplicate product_id detected: {sku.product_id}")
        seen.add(sku.product_id)


@dataclass(frozen=True, slots=True)
class StoreDemandContext:
    """Immutable store-level context for a single day's demand calculation."""

    store_id: str
    foot_traffic_mult: Decimal
    location_traffic_mult: Decimal
    price_sensitivity_mult: Decimal
    reputation: Decimal

    def __post_init__(self) -> None:
        if not isinstance(self.store_id, str) or not self.store_id.strip():
            raise ValueError("store_id must be a non-empty string")
        ft = _require_decimal(self.foot_traffic_mult, "foot_traffic_mult")
        lt = _require_decimal(self.location_traffic_mult, "location_traffic_mult")
        ps = _require_decimal(self.price_sensitivity_mult, "price_sensitivity_mult")
        rep = _require_decimal(self.reputation, "reputation")
        if ft <= 0 or lt <= 0 or ps <= 0:
            raise ValueError("Store multipliers must be > 0")
        if not (REPUTATION_MIN <= rep <= REPUTATION_MAX):
            raise ValueError("reputation must be within [0.00, 100.00]")
        object.__setattr__(self, "foot_traffic_mult", q4(ft))
        object.__setattr__(self, "location_traffic_mult", q4(lt))
        object.__setattr__(self, "price_sensitivity_mult", q4(ps))
        object.__setattr__(self, "reputation", q2(rep))


@dataclass(frozen=True, slots=True)
class SkuDemandInput:
    """Immutable per-SKU input combining catalog parameters, pricing, stock, and adaptive state."""

    product_id: int
    category: str
    base_daily_demand: Decimal
    base_market_price: Decimal
    price_elasticity: Decimal
    weekend_demand_mult: Decimal
    retail_price: Decimal
    perceived_ref_price: Decimal
    demand_index: Decimal
    stock_quantity: int
    is_listed: bool = True
    consecutive_stockout_days: int = 0

    def __post_init__(self) -> None:
        _require_int(self.product_id, "product_id")
        if not isinstance(self.category, str) or not self.category.strip():
            raise ValueError("category must be a non-empty string")
        bdd = _require_decimal(self.base_daily_demand, "base_daily_demand")
        bmp = _require_decimal(self.base_market_price, "base_market_price")
        pe = _require_decimal(self.price_elasticity, "price_elasticity")
        wm = _require_decimal(self.weekend_demand_mult, "weekend_demand_mult")
        rp = _require_decimal(self.retail_price, "retail_price")
        prp = _require_decimal(self.perceived_ref_price, "perceived_ref_price")
        di = _require_decimal(self.demand_index, "demand_index")
        qty = _require_int(self.stock_quantity, "stock_quantity")
        so = _require_int(self.consecutive_stockout_days, "consecutive_stockout_days")

        if bdd <= 0 or bmp <= 0 or pe <= 0 or wm <= 0 or rp <= 0 or prp <= 0:
            raise ValueError("Demand, price, elasticity, and weekend multipliers must be > 0")
        bdd_q = q2(bdd)
        bmp_q = q2(bmp)
        rp_q = q2(rp)
        prp_q = q2(prp)
        if bdd_q <= ZERO_MONEY or bmp_q <= ZERO_MONEY or rp_q <= ZERO_MONEY or prp_q <= ZERO_MONEY:
            raise ValueError("Demand and prices must remain > 0.00 after monetary quantization")
        if not (DEMAND_INDEX_MIN <= di <= DEMAND_INDEX_MAX):
            raise ValueError("demand_index must be within [0.4000, 1.8000]")
        if qty < 0 or so < 0:
            raise ValueError("stock_quantity and consecutive_stockout_days must be >= 0")

        object.__setattr__(self, "base_daily_demand", bdd_q)
        object.__setattr__(self, "base_market_price", bmp_q)
        object.__setattr__(self, "retail_price", rp_q)
        object.__setattr__(self, "perceived_ref_price", prp_q)
        object.__setattr__(self, "demand_index", q4(di))


@dataclass(frozen=True, slots=True)
class DemandFactors:
    """Complete 8-factor breakdown for audit (`daily_product_metrics.demand_factors_json`) & UI."""

    base_daily_demand: Decimal
    store_traffic_mult: Decimal
    location_traffic_mult: Decimal
    calendar_mult: Decimal
    price_ratio: Decimal
    effective_elasticity: Decimal
    price_mult: Decimal
    reputation_mult: Decimal
    demand_index: Decimal
    noise_mult: Decimal
    raw_demand: Decimal

    def to_dict(self) -> dict[str, str]:
        return {
            "base_daily_demand": str(self.base_daily_demand),
            "store_traffic_mult": str(self.store_traffic_mult),
            "location_traffic_mult": str(self.location_traffic_mult),
            "calendar_mult": str(self.calendar_mult),
            "price_ratio": str(self.price_ratio),
            "effective_elasticity": str(self.effective_elasticity),
            "price_mult": str(self.price_mult),
            "reputation_mult": str(self.reputation_mult),
            "demand_index": str(self.demand_index),
            "noise_mult": str(self.noise_mult),
            "raw_demand": str(self.raw_demand),
        }


@dataclass(frozen=True, slots=True)
class DemandSignal:
    """Human-interpretable factor explaining why demand rose or fell (ADR-06)."""

    factor: str
    impact: Literal["POSITIVE", "NEGATIVE", "NEUTRAL"]
    multiplier: Decimal | None
    reason_code: str
    added_units: int | None = None


@dataclass(frozen=True, slots=True)
class DemandExplanation:
    """Structured explanation of demand drivers, applied constraints, and adaptive state change."""

    direction: Literal["UP", "DOWN", "NEUTRAL"]
    signals: tuple[DemandSignal, ...]
    constraints_applied: tuple[str, ...]
    demand_index_before: Decimal
    demand_index_after: Decimal
    ref_price_before: Decimal
    ref_price_after: Decimal


@dataclass(frozen=True, slots=True)
class SkuAdaptiveState:
    """Updated adaptive state for a single SKU (applies to day D+1)."""

    product_id: int
    demand_index: Decimal
    perceived_ref_price: Decimal
    consecutive_stockout_days: int


@dataclass(frozen=True, slots=True)
class SkuDemandOutcome:
    """Per-SKU demand conservation outcome, spillover, sales, final lost demand & explainability."""

    product_id: int
    category: str
    is_listed: bool
    retail_price: Decimal
    ref_price: Decimal
    primary_demand_qty: int
    primary_sold_qty: int
    primary_unmet_qty: int
    spillover_out_qty: int
    spillover_in_qty: int
    sold_qty: int
    final_lost_demand_qty: int
    price_cutoff_triggered: bool
    factors: DemandFactors
    next_state: SkuAdaptiveState
    explanation: DemandExplanation

    @property
    def demanded_qty(self) -> int:
        return self.primary_demand_qty

    @property
    def lost_demand_qty(self) -> int:
        return self.final_lost_demand_qty


@dataclass(frozen=True, slots=True)
class StoreDemandResult:
    """Complete immutable demand evaluation for a store on a single game day (ADR-05)."""

    day: int
    store_id: str
    sku_outcomes: tuple[SkuDemandOutcome, ...]
    reputation_before: Decimal
    reputation_after: Decimal
    total_primary_demand_qty: int
    total_primary_unmet_qty: int
    total_spillover_out_qty: int
    total_spillover_in_qty: int
    total_sold_qty: int
    total_final_lost_demand_qty: int

    @property
    def total_demanded_qty(self) -> int:
        return self.total_primary_demand_qty

    @property
    def total_lost_demand_qty(self) -> int:
        return self.total_final_lost_demand_qty

    @property
    def total_spillover_qty(self) -> int:
        return self.total_spillover_in_qty


@dataclass(frozen=True, slots=True)
class DemandResetResult:
    """Immutable result of resetting adaptive parameters without touching historical records."""

    store_id: str
    scope: Literal["STORE", "PRODUCTS"]
    affected_product_ids: tuple[int, ...]
    reputation_reset: bool
    reputation_before: Decimal
    reputation_after: Decimal
    snapshot_before: dict[str, Any]
    updated_states: tuple[SkuAdaptiveState, ...]


def calculate_calendar_multiplier(day: int, weekend_demand_mult: Decimal) -> Decimal:
    """M_cal(p, d) = clamp(dow_mult(p, d % 7) * (1 + 0.08 * sin(2π * d / 28)), 0.82, 1.35)."""
    d = _require_int(day, "day")
    if d < 1:
        raise ValueError("day must be >= 1")
    wm = _require_decimal(weekend_demand_mult, "weekend_demand_mult")
    if wm <= 0:
        raise ValueError("weekend_demand_mult must be > 0")

    is_weekend = (d % 7) in (0, 6)
    dow_mult = float(wm) if is_weekend else 1.0
    seasonal = 1.0 + CALENDAR_CYCLE_AMPLITUDE * math.sin(2.0 * math.pi * d / CALENDAR_CYCLE_DAYS)
    raw = q4(Decimal(f"{dow_mult * seasonal:.10f}"))
    clamped, _ = _clamp_decimal(raw, CALENDAR_MIN, CALENDAR_MAX)
    return clamped


def _safe_display_price_ratio(retail_price: Decimal, perceived_ref_price: Decimal) -> Decimal:
    """Compute display-only price ratio capped to PostgreSQL NUMERIC(14,4) bounds (ADR-04 / R-05)."""
    with decimal_context():
        try:
            return q4(retail_price / perceived_ref_price)
        except ValueError:
            return MAX_NUMERIC_14_4


def calculate_price_multiplier(
    retail_price: Decimal,
    perceived_ref_price: Decimal,
    price_elasticity: Decimal,
    price_sensitivity_mult: Decimal = Decimal("1.0000"),
) -> tuple[Decimal, Decimal, Decimal, bool]:
    """M_price(s, p, d) using exact Decimal threshold comparison before display rounding (ADR-04).

    - Validates that `retail_price` and `perceived_ref_price` remain > 0.00 after `q2` quantization.
    - Exact cutoff: `retail_price > perceived_ref_price * Decimal("1.80")` -> `0.0000`, `cutoff=True`.
    - Otherwise evaluates `r_exact ** (-eta_eff)` in log space, clamps to `[0.0500, 2.5000]`
      before final `q4` rounding, supporting all valid positive prices down to `0.01`.
    - Returns `(price_mult, display_price_ratio, effective_elasticity, cutoff_triggered)`.
    """
    rp_raw = _require_decimal(retail_price, "retail_price")
    prp_raw = _require_decimal(perceived_ref_price, "perceived_ref_price")
    pe = _require_decimal(price_elasticity, "price_elasticity")
    ps = _require_decimal(price_sensitivity_mult, "price_sensitivity_mult")
    if rp_raw <= 0 or prp_raw <= 0 or pe <= 0 or ps <= 0:
        raise ValueError("Price, reference price, elasticity, and sensitivity must be > 0")
    rp = q2(rp_raw)
    prp = q2(prp_raw)
    if rp <= ZERO_MONEY or prp <= ZERO_MONEY:
        raise ValueError("Price and reference price must remain > 0.00 after monetary quantization")

    with decimal_context():
        exact_ratio = rp / prp
        eta_eff = q4(pe * ps)
        cutoff = rp > (prp * PRICE_CUTOFF_RATIO)
        # Display ratio is rounded strictly for serialization, never for business decisions.
        display_ratio = _safe_display_price_ratio(rp, prp)

        if cutoff:
            return Decimal("0.0000"), display_ratio, eta_eff, True

        exact_ratio_f = float(exact_ratio)
        log_mult = -float(eta_eff) * math.log(exact_ratio_f)
        if log_mult >= _LOG_PRICE_MULT_MAX:
            return PRICE_MULT_MAX, display_ratio, eta_eff, False
        if log_mult <= _LOG_PRICE_MULT_MIN:
            return PRICE_MULT_MIN, display_ratio, eta_eff, False

        raw_dec = q4(Decimal(f"{math.exp(log_mult):.10f}"))
        clamped, _ = _clamp_decimal(raw_dec, PRICE_MULT_MIN, PRICE_MULT_MAX)
        return clamped, display_ratio, eta_eff, False


def calculate_reputation_multiplier(reputation: Decimal) -> Decimal:
    """M_rep(s, d) = 0.50 + (reputation / 100.0) in [0.5000, 1.5000]."""
    rep = _require_decimal(reputation, "reputation")
    if not (REPUTATION_MIN <= rep <= REPUTATION_MAX):
        raise ValueError("reputation must be within [0.00, 100.00]")
    with decimal_context():
        return q4(Decimal("0.5000") + (rep / Decimal("100")))


def _attribute_spillover_out_largest_remainder(
    stockout_records: list[dict[str, Any]],
    total_allocated: int,
    total_cat_unmet: int,
) -> None:
    """Deterministically attribute `total_allocated` back to stockout SKUs (ADR-05).

    Uses largest-remainder integer division proportional to `primary_unmet` with
    deterministic `product_id ASC` tie-breaking so `SUM(spillover_out) == total_allocated`
    and `0 <= spillover_out <= primary_unmet` for every SKU.
    """
    if total_allocated <= 0 or total_cat_unmet <= 0 or not stockout_records:
        return

    remainders: list[tuple[int, int, dict[str, Any]]] = []
    assigned = 0
    for rec in stockout_records:
        num = total_allocated * rec["primary_unmet"]
        base = num // total_cat_unmet
        rem = num % total_cat_unmet
        rec["spillover_out"] = base
        assigned += base
        remainders.append((rem, rec["sku"].product_id, rec))

    leftover = total_allocated - assigned
    remainders.sort(key=lambda item: (-item[0], item[1]))
    for i in range(leftover):
        remainders[i][2]["spillover_out"] += 1


def _update_sku_adaptive_state(
    sku: SkuDemandInput,
    *,
    primary_demand_qty: int,
    primary_sold_qty: int,
    primary_unmet_qty: int,
) -> tuple[SkuAdaptiveState, list[str]]:
    """Compute next-day adaptive state using exact Decimal price comparisons (ADR-04)."""
    constraints: list[str] = []

    if not sku.is_listed:
        return (
            SkuAdaptiveState(
                product_id=sku.product_id,
                demand_index=sku.demand_index,
                perceived_ref_price=sku.perceived_ref_price,
                consecutive_stockout_days=sku.consecutive_stockout_days,
            ),
            constraints,
        )

    with decimal_context():
        fill_rate = (
            Decimal("1.0000")
            if primary_demand_qty == 0
            else q4(Decimal(primary_sold_qty) / Decimal(primary_demand_qty))
        )
        next_stockouts = sku.consecutive_stockout_days + 1 if primary_unmet_qty > 0 else 0

        is_overpriced = sku.retail_price > (sku.perceived_ref_price * OVERPRICED_RATIO)
        is_fair_price = sku.retail_price <= (sku.perceived_ref_price * FAIR_PRICE_RATIO)

        target_index = sku.demand_index
        if primary_demand_qty > 0 and fill_rate < LOW_SERVICE_FILL_RATE:
            deficit_ratio = Decimal("1.0000") - fill_rate
            target_index = sku.demand_index - (Decimal("0.6000") * deficit_ratio)
        elif is_overpriced:
            exact_ratio = sku.retail_price / sku.perceived_ref_price
            over_excess = min(Decimal("0.6000"), exact_ratio - OVERPRICED_RATIO)
            target_index = sku.demand_index - (Decimal("0.5000") * over_excess)
        elif primary_demand_qty > 0 and fill_rate >= HIGH_SERVICE_FILL_RATE and is_fair_price:
            target_index = sku.demand_index + Decimal("0.1200")

        raw_next_index = q4(
            (Decimal("1") - DEMAND_INDEX_ALPHA) * sku.demand_index
            + DEMAND_INDEX_ALPHA * target_index
        )
        next_index, idx_clamp = _clamp_decimal(raw_next_index, DEMAND_INDEX_MIN, DEMAND_INDEX_MAX)
        if idx_clamp == "MIN":
            constraints.append("DEMAND_INDEX_CLAMP_MIN")
        elif idx_clamp == "MAX":
            constraints.append("DEMAND_INDEX_CLAMP_MAX")

        min_ref = q2(sku.base_market_price * REF_PRICE_MIN_MULT)
        max_ref = q2(sku.base_market_price * REF_PRICE_MAX_MULT)
        raw_next_ref = q2(
            (Decimal("1") - REF_PRICE_ALPHA) * sku.perceived_ref_price
            + REF_PRICE_ALPHA * sku.retail_price
        )
        next_ref, ref_clamp = _clamp_decimal(raw_next_ref, min_ref, max_ref)
        if ref_clamp == "MIN":
            constraints.append("REF_PRICE_BAND_MIN")
        elif ref_clamp == "MAX":
            constraints.append("REF_PRICE_BAND_MAX")

    return (
        SkuAdaptiveState(
            product_id=sku.product_id,
            demand_index=next_index,
            perceived_ref_price=next_ref,
            consecutive_stockout_days=next_stockouts,
        ),
        constraints,
    )


def _update_store_reputation(
    current_reputation: Decimal,
    *,
    total_primary_demand: int,
    total_sold: int,
    overpriced_sku_count: int,
    listed_sku_count: int,
) -> Decimal:
    """Update store reputation within [0.00, 100.00] (ADR-06 / M1-F06).

    - No listed products (`listed_sku_count == 0`) -> unchanged.
    - Service delta (`fill_rate`) applies when `total_primary_demand > 0`.
    - Overpricing penalty (`retail_price > 1.20 * ref`, including > 1.80 cutoff) ALWAYS applies
      whenever `overpriced_sku_count > 0`, even if price cutoff reduced total demand to 0.
    """
    if listed_sku_count == 0:
        return current_reputation

    with decimal_context():
        delta = ZERO_MONEY
        if total_primary_demand > 0:
            fill_rate = Decimal(total_sold) / Decimal(total_primary_demand)
            if fill_rate >= HIGH_SERVICE_FILL_RATE:
                delta += Decimal("1.00")
            elif fill_rate < LOW_SERVICE_FILL_RATE:
                deficit = Decimal("1.00") - fill_rate
                delta -= q2(Decimal("4.00") * deficit)

        if overpriced_sku_count > 0:
            overpriced_share = Decimal(overpriced_sku_count) / Decimal(listed_sku_count)
            delta -= q2(Decimal("2.00") * overpriced_share)

        updated, _ = _clamp_decimal(q2(current_reputation + delta), REPUTATION_MIN, REPUTATION_MAX)
        return updated


def _build_explanation(
    *,
    factors: DemandFactors,
    primary_demand_qty: int,
    price_cutoff: bool,
    stock_capped: bool,
    spillover_in_qty: int,
    state_before: SkuDemandInput,
    state_after: SkuAdaptiveState,
    adaptive_constraints: list[str],
) -> DemandExplanation:
    signals: list[DemandSignal] = []

    def _classify(mult: Decimal, pos_code: str, neg_code: str, factor_name: str) -> None:
        if mult > Decimal("1.0300"):
            signals.append(DemandSignal(factor_name, "POSITIVE", mult, pos_code))
        elif mult < Decimal("0.9700"):
            signals.append(DemandSignal(factor_name, "NEGATIVE", mult, neg_code))

    if state_before.is_listed:
        if price_cutoff:
            signals.append(
                DemandSignal("price", "NEGATIVE", Decimal("0.0000"), "PRICE_EXCEEDS_CUTOFF_1.80")
            )
        else:
            _classify(factors.price_mult, "ATTRACTIVE_PRICE", "HIGH_PRICE_PENALTY", "price")

        _classify(factors.store_traffic_mult, "HIGHER_TIER_TRAFFIC", "LOW_TIER_TRAFFIC", "store_tier")
        _classify(
            factors.location_traffic_mult, "HIGH_TRAFFIC_DISTRICT", "LOW_TRAFFIC_DISTRICT", "location"
        )
        _classify(factors.calendar_mult, "CALENDAR_PEAK", "CALENDAR_LOW", "calendar")
        _classify(factors.reputation_mult, "STRONG_REPUTATION", "WEAK_REPUTATION", "reputation")
        _classify(factors.demand_index, "LOYAL_DEMAND_HABIT", "ERODED_DEMAND_HABIT", "demand_index")
        _classify(factors.noise_mult, "FAVORABLE_NOISE", "UNFAVORABLE_NOISE", "noise")

        if spillover_in_qty > 0:
            if primary_demand_qty > 0:
                with decimal_context():
                    rel_lift: Decimal | None = q4(
                        Decimal(primary_demand_qty + spillover_in_qty)
                        / Decimal(primary_demand_qty)
                    )
            else:
                rel_lift = None
            signals.append(
                DemandSignal(
                    factor="spillover",
                    impact="POSITIVE",
                    multiplier=rel_lift,
                    reason_code="CATEGORY_STOCKOUT_SPILLOVER_IN",
                    added_units=spillover_in_qty,
                )
            )

    constraints: list[str] = list(adaptive_constraints)
    if price_cutoff:
        constraints.append("PRICE_CUTOFF_1.80")
    if stock_capped:
        constraints.append("STOCK_CAP")
    if not state_before.is_listed:
        constraints.append("NOT_LISTED")

    with decimal_context():
        effective_mult = (
            factors.raw_demand / factors.base_daily_demand
            if factors.base_daily_demand > ZERO_MONEY
            else Decimal("0.0000")
        )
    if effective_mult > Decimal("1.0300"):
        direction: Literal["UP", "DOWN", "NEUTRAL"] = "UP"
    elif effective_mult < Decimal("0.9700"):
        direction = "DOWN"
    else:
        direction = "NEUTRAL"

    return DemandExplanation(
        direction=direction,
        signals=tuple(signals),
        constraints_applied=tuple(constraints),
        demand_index_before=state_before.demand_index,
        demand_index_after=state_after.demand_index,
        ref_price_before=state_before.perceived_ref_price,
        ref_price_after=state_after.perceived_ref_price,
    )


def evaluate_store_daily_demand(
    *,
    seed: int,
    day: int,
    store: StoreDemandContext,
    skus: Sequence[SkuDemandInput],
) -> StoreDemandResult:
    """Evaluate deterministic 8-factor demand, stock caps, 20% spillover, and next-day adaptation."""
    d = _require_int(day, "day")
    if d < 1:
        raise ValueError("day must be >= 1")
    if not isinstance(store, StoreDemandContext):
        raise TypeError("store must be a StoreDemandContext")

    # ADR-05 (M1-F04): Reject duplicate product_id before any calculation.
    _ensure_unique_sku_ids(skus)

    rep_mult = calculate_reputation_multiplier(store.reputation)

    # Pass 1: Primary demand and primary stock-capped sales per SKU
    primary_records: list[dict[str, Any]] = []
    unmet_by_category: dict[str, int] = {}

    for sku in skus:
        cal_mult = calculate_calendar_multiplier(d, sku.weekend_demand_mult)
        noise_mult = derive_demand_noise(
            seed=seed,
            day=d,
            store_id=store.store_id,
            product_id=sku.product_id,
        )

        if not sku.is_listed:
            # ADR-06 (M1-F10 / R-05): Unlisted SKU produces zero demand, never triggers cutoff,
            # and uses the shared safe display-ratio helper without NUMERIC(14,4) overflow.
            with decimal_context():
                eta_eff = q4(sku.price_elasticity * store.price_sensitivity_mult)
            display_ratio = _safe_display_price_ratio(sku.retail_price, sku.perceived_ref_price)
            price_mult = Decimal("0.0000")
            cutoff = False
            raw_demand = Decimal("0.0000")
            primary_demand = 0
        else:
            price_mult, display_ratio, eta_eff, cutoff = calculate_price_multiplier(
                retail_price=sku.retail_price,
                perceived_ref_price=sku.perceived_ref_price,
                price_elasticity=sku.price_elasticity,
                price_sensitivity_mult=store.price_sensitivity_mult,
            )
            if cutoff:
                raw_demand = Decimal("0.0000")
                primary_demand = 0
            else:
                with decimal_context():
                    raw_val = (
                        sku.base_daily_demand
                        * store.foot_traffic_mult
                        * store.location_traffic_mult
                        * cal_mult
                        * price_mult
                        * rep_mult
                        * sku.demand_index
                        * noise_mult
                    )
                    raw_demand = q4(max(Decimal("0"), raw_val))
                    primary_demand = int(raw_demand.to_integral_value(rounding=ROUND_HALF_UP))

        primary_sold = min(primary_demand, sku.stock_quantity)
        primary_unmet = primary_demand - primary_sold
        remaining_stock = sku.stock_quantity - primary_sold

        if primary_unmet > 0:
            unmet_by_category[sku.category] = unmet_by_category.get(sku.category, 0) + primary_unmet

        factors = DemandFactors(
            base_daily_demand=sku.base_daily_demand,
            store_traffic_mult=store.foot_traffic_mult,
            location_traffic_mult=store.location_traffic_mult,
            calendar_mult=cal_mult,
            price_ratio=display_ratio,
            effective_elasticity=eta_eff,
            price_mult=price_mult,
            reputation_mult=rep_mult,
            demand_index=sku.demand_index,
            noise_mult=noise_mult,
            raw_demand=raw_demand,
        )

        primary_records.append(
            {
                "sku": sku,
                "factors": factors,
                "cutoff": cutoff,
                "primary_demand": primary_demand,
                "primary_sold": primary_sold,
                "primary_unmet": primary_unmet,
                "remaining_stock": remaining_stock,
                "spillover_in": 0,
                "spillover_out": 0,
            }
        )

    # Pass 2: <= 20% intra-category spillover + largest-remainder spillover_out attribution (ADR-05)
    for category, cat_unmet in sorted(unmet_by_category.items()):
        pool = (cat_unmet * 20) // 100
        if pool <= 0:
            continue

        with decimal_context():
            eligible = [
                rec
                for rec in primary_records
                if rec["sku"].category == category
                and rec["sku"].is_listed
                and rec["remaining_stock"] > 0
                and rec["sku"].retail_price
                <= (rec["sku"].perceived_ref_price * SPILLOVER_MAX_PRICE_RATIO)
            ]
        if not eligible:
            continue

        eligible.sort(key=lambda r: r["sku"].product_id)
        total_eligible_stock = sum(r["remaining_stock"] for r in eligible)
        allocated = min(pool, total_eligible_stock)

        to_allocate = allocated
        idx = 0
        while to_allocate > 0:
            rec = eligible[idx % len(eligible)]
            if rec["remaining_stock"] > 0:
                rec["spillover_in"] += 1
                rec["remaining_stock"] -= 1
                to_allocate -= 1
            idx += 1

        stockout_recs = [
            rec
            for rec in primary_records
            if rec["sku"].category == category and rec["primary_unmet"] > 0
        ]
        _attribute_spillover_out_largest_remainder(stockout_recs, allocated, cat_unmet)

    # Pass 3: Build outcomes, adaptive updates, and explainability
    outcomes: list[SkuDemandOutcome] = []
    total_primary_demand = 0
    total_primary_unmet = 0
    total_spillover_out = 0
    total_spillover_in = 0
    total_sold = 0
    total_final_lost = 0
    overpriced_count = 0
    listed_count = 0

    for rec in primary_records:
        sku = rec["sku"]
        primary_demand = rec["primary_demand"]
        primary_sold = rec["primary_sold"]
        primary_unmet = rec["primary_unmet"]
        spillover_out = rec["spillover_out"]
        spillover_in = rec["spillover_in"]
        sold_qty = primary_sold + spillover_in
        final_lost = primary_unmet - spillover_out

        if sku.is_listed:
            listed_count += 1
            with decimal_context():
                if sku.retail_price > (sku.perceived_ref_price * OVERPRICED_RATIO):
                    overpriced_count += 1

        next_state, adaptive_constraints = _update_sku_adaptive_state(
            sku,
            primary_demand_qty=primary_demand,
            primary_sold_qty=primary_sold,
            primary_unmet_qty=primary_unmet,
        )

        explanation = _build_explanation(
            factors=rec["factors"],
            primary_demand_qty=primary_demand,
            price_cutoff=rec["cutoff"],
            stock_capped=primary_unmet > 0,
            spillover_in_qty=spillover_in,
            state_before=sku,
            state_after=next_state,
            adaptive_constraints=adaptive_constraints,
        )

        outcomes.append(
            SkuDemandOutcome(
                product_id=sku.product_id,
                category=sku.category,
                is_listed=sku.is_listed,
                retail_price=sku.retail_price,
                ref_price=sku.perceived_ref_price,
                primary_demand_qty=primary_demand,
                primary_sold_qty=primary_sold,
                primary_unmet_qty=primary_unmet,
                spillover_out_qty=spillover_out,
                spillover_in_qty=spillover_in,
                sold_qty=sold_qty,
                final_lost_demand_qty=final_lost,
                price_cutoff_triggered=rec["cutoff"],
                factors=rec["factors"],
                next_state=next_state,
                explanation=explanation,
            )
        )

        total_primary_demand += primary_demand
        total_primary_unmet += primary_unmet
        total_spillover_out += spillover_out
        total_spillover_in += spillover_in
        total_sold += sold_qty
        total_final_lost += final_lost

    reputation_after = _update_store_reputation(
        store.reputation,
        total_primary_demand=total_primary_demand,
        total_sold=total_sold,
        overpriced_sku_count=overpriced_count,
        listed_sku_count=listed_count,
    )

    return StoreDemandResult(
        day=d,
        store_id=store.store_id,
        sku_outcomes=tuple(outcomes),
        reputation_before=store.reputation,
        reputation_after=reputation_after,
        total_primary_demand_qty=total_primary_demand,
        total_primary_unmet_qty=total_primary_unmet,
        total_spillover_out_qty=total_spillover_out,
        total_spillover_in_qty=total_spillover_in,
        total_sold_qty=total_sold,
        total_final_lost_demand_qty=total_final_lost,
    )


def reset_adaptive_state(
    *,
    store_id: str,
    current_reputation: Decimal,
    skus: Sequence[SkuDemandInput],
    scope: Literal["STORE", "PRODUCTS"] = "STORE",
    product_ids: Sequence[int] | None = None,
    reset_reputation: bool = False,
) -> DemandResetResult:
    """Pure adaptive reset (ADAPTIVE_DEMAND.md §3, ADR-05)."""
    if not isinstance(store_id, str) or not store_id.strip():
        raise ValueError("store_id must be a non-empty string")
    rep_before = q2(_require_decimal(current_reputation, "current_reputation"))
    if not (REPUTATION_MIN <= rep_before <= REPUTATION_MAX):
        raise ValueError("current_reputation must be within [0.00, 100.00]")
    if scope not in ("STORE", "PRODUCTS"):
        raise ValueError("scope must be 'STORE' or 'PRODUCTS'")

    # ADR-05 (M1-F04): Reject duplicate product_id before building reset snapshot.
    _ensure_unique_sku_ids(skus)
    sku_by_id: Mapping[int, SkuDemandInput] = {s.product_id: s for s in skus}

    if scope == "STORE":
        target_ids = sorted(sku_by_id.keys())
    else:
        if not product_ids:
            raise ValueError("product_ids must be non-empty when scope == 'PRODUCTS'")
        missing = [pid for pid in product_ids if pid not in sku_by_id]
        if missing:
            raise ValueError(f"Unknown product_ids for reset: {missing}")
        target_ids = sorted(set(product_ids))

    target_set = set(target_ids)
    snapshot_skus: dict[str, dict[str, Any]] = {}
    updated_states: list[SkuAdaptiveState] = []

    for sku in skus:
        if sku.product_id in target_set:
            snapshot_skus[str(sku.product_id)] = {
                "demand_index": str(sku.demand_index),
                "perceived_ref_price": str(sku.perceived_ref_price),
                "consecutive_stockout_days": sku.consecutive_stockout_days,
            }
            updated_states.append(
                SkuAdaptiveState(
                    product_id=sku.product_id,
                    demand_index=DEMAND_INDEX_DEFAULT,
                    perceived_ref_price=sku.base_market_price,
                    consecutive_stockout_days=0,
                )
            )
        else:
            updated_states.append(
                SkuAdaptiveState(
                    product_id=sku.product_id,
                    demand_index=sku.demand_index,
                    perceived_ref_price=sku.perceived_ref_price,
                    consecutive_stockout_days=sku.consecutive_stockout_days,
                )
            )

    rep_after = REPUTATION_DEFAULT if reset_reputation else rep_before

    return DemandResetResult(
        store_id=store_id,
        scope=scope,
        affected_product_ids=tuple(target_ids),
        reputation_reset=reset_reputation,
        reputation_before=rep_before,
        reputation_after=rep_after,
        snapshot_before={
            "reputation": str(rep_before),
            "skus": snapshot_skus,
        },
        updated_states=tuple(updated_states),
    )
