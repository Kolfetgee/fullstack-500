import hashlib
import json
import random
from dataclasses import asdict
from decimal import Decimal

import pytest

from app.domain.basket_generator import (
    MAX_SKUS_PER_BASKET,
    MAX_UNITS_PER_SKU_IN_BASKET,
    BasketItem,
    generate_customer_baskets,
)
from app.domain.demand_engine import (
    SkuDemandInput,
    StoreDemandContext,
    evaluate_store_daily_demand,
)


def _sample_store() -> StoreDemandContext:
    return StoreDemandContext(
        store_id="store-01",
        foot_traffic_mult=Decimal("1.0000"),
        location_traffic_mult=Decimal("1.0000"),
        price_sensitivity_mult=Decimal("1.0000"),
        reputation=Decimal("50.00"),
    )


def _sample_skus(stock: int = 100) -> list[SkuDemandInput]:
    return [
        SkuDemandInput(
            product_id=pid,
            category="BEVERAGES" if pid <= 2 else "BAKERY",
            base_daily_demand=Decimal("15.00"),
            base_market_price=Decimal("60.00"),
            price_elasticity=Decimal("1.100"),
            weekend_demand_mult=Decimal("1.150"),
            retail_price=Decimal("60.00"),
            perceived_ref_price=Decimal("60.00"),
            demand_index=Decimal("1.0000"),
            stock_quantity=stock,
        )
        for pid in (1, 2, 3, 4)
    ]


def test_empty_assortment_and_zero_demand_generate_no_baskets() -> None:
    empty = generate_customer_baskets(seed=1, day=1, store_id="store-01", sku_outcomes=[])
    assert empty.total_baskets == 0
    assert empty.total_units_in_baskets == 0
    assert empty.reaction_events == ()

    demand_zero_stock = evaluate_store_daily_demand(
        seed=1, day=1, store=_sample_store(), skus=_sample_skus(stock=0)
    )
    res = generate_customer_baskets(
        seed=1, day=1, store_id="store-01", sku_outcomes=demand_zero_stock.sku_outcomes
    )
    assert res.total_baskets == 0
    assert res.total_units_in_baskets == 0
    assert len(res.reaction_events) == 4
    assert all(ev.reaction == "STOCKOUT" and ev.unmet_units > 0 for ev in res.reaction_events)


def test_baskets_conserve_exact_sold_quantities_and_bounds() -> None:
    demand = evaluate_store_daily_demand(
        seed=42, day=2, store=_sample_store(), skus=_sample_skus(stock=100)
    )
    res = generate_customer_baskets(
        seed=42, day=2, store_id="store-01", sku_outcomes=demand.sku_outcomes
    )

    assert res.total_baskets > 0
    assert res.total_units_in_baskets == demand.total_sold_qty

    totals: dict[int, int] = {}
    for idx, basket in enumerate(res.baskets, start=1):
        assert basket.visit_index == idx
        assert basket.actor_label == f"Покупатель #{idx}"
        assert 1 <= len(basket.items) <= MAX_SKUS_PER_BASKET
        seen_pids: set[int] = set()
        for item in basket.items:
            assert 1 <= item.quantity <= MAX_UNITS_PER_SKU_IN_BASKET
            assert item.product_id not in seen_pids
            seen_pids.add(item.product_id)
            totals[item.product_id] = totals.get(item.product_id, 0) + item.quantity

    expected = {o.product_id: o.sold_qty for o in demand.sku_outcomes if o.sold_qty > 0}
    assert totals == expected


def test_limited_stock_separates_sold_baskets_from_stockout_reactions() -> None:
    demand = evaluate_store_daily_demand(
        seed=99, day=1, store=_sample_store(), skus=_sample_skus(stock=5)
    )
    res = generate_customer_baskets(
        seed=99, day=1, store_id="store-01", sku_outcomes=demand.sku_outcomes
    )
    assert res.total_units_in_baskets == 20
    assert all(v == 5 for v in res.sold_by_sku.values())
    assert all(v > 0 for v in res.unmet_by_sku.values())
    assert len(res.reaction_events) == 4


def test_too_expensive_and_unlisted_sku_reactions_f09_f10() -> None:
    """Listed overpriced SKU yields TOO_EXPENSIVE; unlisted SKU yields ZERO baskets & reactions."""
    skus = [
        SkuDemandInput(
            product_id=1,
            category="BEVERAGES",
            base_daily_demand=Decimal("16.00"),
            base_market_price=Decimal("85.00"),
            price_elasticity=Decimal("1.200"),
            weekend_demand_mult=Decimal("1.100"),
            retail_price=Decimal("200.00"),
            perceived_ref_price=Decimal("85.00"),
            demand_index=Decimal("1.0000"),
            stock_quantity=50,
            is_listed=True,
        ),
        SkuDemandInput(
            product_id=2,
            category="BEVERAGES",
            base_daily_demand=Decimal("16.00"),
            base_market_price=Decimal("85.00"),
            price_elasticity=Decimal("1.200"),
            weekend_demand_mult=Decimal("1.100"),
            retail_price=Decimal("200.00"),
            perceived_ref_price=Decimal("85.00"),
            demand_index=Decimal("1.0000"),
            stock_quantity=50,
            is_listed=False,
        ),
    ]
    demand = evaluate_store_daily_demand(seed=1, day=1, store=_sample_store(), skus=skus)
    res = generate_customer_baskets(
        seed=1, day=1, store_id="store-01", sku_outcomes=demand.sku_outcomes
    )
    assert res.total_baskets == 0
    assert len(res.reaction_events) == 1
    assert res.reaction_events[0].product_id == 1
    assert res.reaction_events[0].reaction == "TOO_EXPENSIVE"
    assert 2 not in res.sold_by_sku
    assert 2 not in res.unmet_by_sku


def test_duplicate_sku_outcomes_rejected_in_basket_generator_f04() -> None:
    demand = evaluate_store_daily_demand(
        seed=1, day=1, store=_sample_store(), skus=[_sample_skus(stock=20)[0]]
    )
    dup = demand.sku_outcomes[0]
    with pytest.raises(ValueError, match="Duplicate product_id"):
        generate_customer_baskets(seed=1, day=1, store_id="store-01", sku_outcomes=[dup, dup])


def test_basket_generator_validation_guards() -> None:
    with pytest.raises(TypeError):
        BasketItem(product_id=True, quantity=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        BasketItem(product_id=1, quantity=0)
    with pytest.raises(ValueError):
        generate_customer_baskets(seed=1, day=0, store_id="s", sku_outcomes=[])
    with pytest.raises(ValueError):
        generate_customer_baskets(seed=1, day=1, store_id="", sku_outcomes=[])
    with pytest.raises(TypeError):
        generate_customer_baskets(seed=1, day=1, store_id="s", sku_outcomes=["bad"])  # type: ignore[list-item]


def test_basket_generator_reproducibility_and_reference_vector() -> None:
    demand = evaluate_store_daily_demand(
        seed=777, day=4, store=_sample_store(), skus=_sample_skus(stock=80)
    )

    random.seed(1)
    r1 = generate_customer_baskets(
        seed=777, day=4, store_id="store-01", sku_outcomes=demand.sku_outcomes
    )

    random.seed(999999)
    _ = [random.random() for _ in range(50)]
    r2 = generate_customer_baskets(
        seed=777, day=4, store_id="store-01", sku_outcomes=list(reversed(demand.sku_outcomes))
    )

    assert r1 == r2
    assert r1.total_units_in_baskets == demand.total_sold_qty

    # R-07: Fixed golden expected values for deterministic basket generation
    assert r1.total_baskets == 32
    assert r1.total_units_in_baskets == 63
    first_three = [
        (b.visit_index, tuple((it.product_id, it.quantity) for it in b.items))
        for b in r1.baskets[:3]
    ]
    assert first_three == [
        (1, ((3, 2), (4, 1))),
        (2, ((3, 1),)),
        (3, ((3, 1),)),
    ]
    snapshot_bytes = json.dumps(
        [asdict(b) for b in r1.baskets], separators=(",", ":")
    ).encode("utf-8")
    assert (
        hashlib.sha256(snapshot_bytes).hexdigest()
        == "4bd3aa59eb8d222c5a25f01b2d23ce040fd8dad324a7920a29126cd381781897"
    )
