"""Pure deterministic Customer Basket Generator for FULLSTACK-500 (v1.2.2 FROZEN).

Implements accepted ADR-05 and ADR-06:
- Splits actual `sold_qty` per SKU (from `demand_engine`) into discrete customer baskets
  of 1-2 SKUs and 1-2 units/SKU using the deterministic SHA-256 `DeterministicPRNG`.
- Explicitly rejects duplicate `product_id` entries (`ValueError`) before generation (M1-F04).
- Uses `final_lost_demand_qty` for `STOCKOUT` reactions (M1-F05).
- Never generates baskets or reactions for unlisted SKUs (`is_listed=False`, M1-F10).
- Preserves exact SHA-256 PRNG stream compatibility (`fork("baskets", day, store_id)`).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.domain.demand_engine import SkuDemandOutcome
from app.domain.prng import DeterministicPRNG

MAX_SKUS_PER_BASKET = 2
MAX_UNITS_PER_SKU_IN_BASKET = 2


@dataclass(frozen=True, slots=True)
class BasketItem:
    """Single SKU line inside a discrete customer purchase basket."""

    product_id: int
    quantity: int

    def __post_init__(self) -> None:
        if isinstance(self.product_id, bool) or not isinstance(self.product_id, int):
            raise TypeError("product_id must be an int")
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int) or self.quantity <= 0:
            raise ValueError("quantity must be an int > 0")


@dataclass(frozen=True, slots=True)
class CustomerBasket:
    """Discrete customer purchase visit (`Покупатель #N`, 1-2 SKUs, 1-2 units/SKU)."""

    visit_index: int
    actor_label: str
    items: tuple[BasketItem, ...]
    reaction: Literal["PURCHASE"] = "PURCHASE"


@dataclass(frozen=True, slots=True)
class CustomerReactionEvent:
    """Non-purchase customer visit reaction for scene replay & audit separation."""

    product_id: int
    reaction: Literal["STOCKOUT", "TOO_EXPENSIVE"]
    unmet_units: int


@dataclass(frozen=True, slots=True)
class BasketGenerationResult:
    """Complete immutable output of basket generation for one store-day."""

    day: int
    store_id: str
    baskets: tuple[CustomerBasket, ...]
    reaction_events: tuple[CustomerReactionEvent, ...]
    sold_by_sku: dict[int, int]
    unmet_by_sku: dict[int, int]

    @property
    def total_baskets(self) -> int:
        return len(self.baskets)

    @property
    def total_units_in_baskets(self) -> int:
        return sum(item.quantity for b in self.baskets for item in b.items)


def generate_customer_baskets(
    *,
    seed: int,
    day: int,
    store_id: str,
    sku_outcomes: Sequence[SkuDemandOutcome],
) -> BasketGenerationResult:
    """Deterministically partition `sku_outcomes` into discrete customer baskets and reactions.

    Guaranteed invariants:
    - Rejects duplicate `product_id` entries (`ValueError`) before generating any output.
    - Unlisted SKUs produce zero baskets and zero customer reactions.
    - For every listed SKU `p`: `SUM(item.quantity in baskets for p) == outcome.sold_qty`.
    - Every basket has 1..2 distinct SKUs and 1..2 units per SKU.
    """
    if isinstance(day, bool) or not isinstance(day, int) or day < 1:
        raise ValueError("day must be an int >= 1")
    if not isinstance(store_id, str) or not store_id.strip():
        raise ValueError("store_id must be a non-empty string")

    seen_pids: set[int] = set()
    for outcome in sku_outcomes:
        if not isinstance(outcome, SkuDemandOutcome):
            raise TypeError("sku_outcomes must contain SkuDemandOutcome items")
        if outcome.product_id in seen_pids:
            raise ValueError(f"Duplicate product_id detected: {outcome.product_id}")
        seen_pids.add(outcome.product_id)
        if outcome.sold_qty < 0 or outcome.final_lost_demand_qty < 0:
            raise ValueError("sold_qty and final_lost_demand_qty must be >= 0")

    rng = DeterministicPRNG(seed=seed).fork("baskets", day, store_id)

    remaining_by_sku: dict[int, int] = {}
    sold_by_sku: dict[int, int] = {}
    unmet_by_sku: dict[int, int] = {}
    reactions: list[CustomerReactionEvent] = []

    # Sort deterministically by product_id so input order never causes drift.
    sorted_outcomes = sorted(sku_outcomes, key=lambda o: o.product_id)

    for outcome in sorted_outcomes:
        if not outcome.is_listed:
            continue

        sold_by_sku[outcome.product_id] = outcome.sold_qty
        unmet_by_sku[outcome.product_id] = outcome.final_lost_demand_qty

        if outcome.sold_qty > 0:
            remaining_by_sku[outcome.product_id] = outcome.sold_qty

        if outcome.price_cutoff_triggered:
            reactions.append(
                CustomerReactionEvent(
                    product_id=outcome.product_id,
                    reaction="TOO_EXPENSIVE",
                    unmet_units=0,
                )
            )
        elif outcome.final_lost_demand_qty > 0:
            reactions.append(
                CustomerReactionEvent(
                    product_id=outcome.product_id,
                    reaction="STOCKOUT",
                    unmet_units=outcome.final_lost_demand_qty,
                )
            )

    baskets: list[CustomerBasket] = []
    visit_index = 1

    while remaining_by_sku:
        available_pids = sorted(remaining_by_sku.keys())
        max_distinct = min(MAX_SKUS_PER_BASKET, len(available_pids))
        sku_count = 1 if max_distinct == 1 else rng.next_int(1, max_distinct)

        chosen_pids: list[int] = []
        pool = list(available_pids)
        for _ in range(sku_count):
            picked_idx = rng.next_int(0, len(pool) - 1)
            chosen_pids.append(pool.pop(picked_idx))
        chosen_pids.sort()

        basket_items: list[BasketItem] = []
        for pid in chosen_pids:
            avail = remaining_by_sku[pid]
            max_qty = min(MAX_UNITS_PER_SKU_IN_BASKET, avail)
            qty = 1 if max_qty == 1 else rng.next_int(1, max_qty)
            basket_items.append(BasketItem(product_id=pid, quantity=qty))
            new_rem = avail - qty
            if new_rem == 0:
                del remaining_by_sku[pid]
            else:
                remaining_by_sku[pid] = new_rem

        baskets.append(
            CustomerBasket(
                visit_index=visit_index,
                actor_label=f"Покупатель #{visit_index}",
                items=tuple(basket_items),
            )
        )
        visit_index += 1

    return BasketGenerationResult(
        day=day,
        store_id=store_id,
        baskets=tuple(baskets),
        reaction_events=tuple(reactions),
        sold_by_sku=sold_by_sku,
        unmet_by_sku=unmet_by_sku,
    )
