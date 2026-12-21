from decimal import ROUND_FLOOR, Decimal, localcontext

import pytest

from app.domain.demand_engine import (
    CALENDAR_MAX,
    CALENDAR_MIN,
    DEMAND_INDEX_DEFAULT,
    DEMAND_INDEX_MAX,
    DEMAND_INDEX_MIN,
    PRICE_MULT_MAX,
    REPUTATION_DEFAULT,
    REPUTATION_MAX,
    REPUTATION_MIN,
    SkuDemandInput,
    StoreDemandContext,
    calculate_calendar_multiplier,
    calculate_price_multiplier,
    calculate_reputation_multiplier,
    evaluate_store_daily_demand,
    reset_adaptive_state,
)

# All 12 canonical catalog base market prices & elasticities (M0 seed)
CATALOG_12_SKU = (
    (1, "BEVERAGES", Decimal("55.00"), Decimal("1.100")),
    (2, "BEVERAGES", Decimal("85.00"), Decimal("1.300")),
    (3, "BAKERY", Decimal("65.00"), Decimal("0.950")),
    (4, "BAKERY", Decimal("60.00"), Decimal("1.200")),
    (5, "SNACKS", Decimal("120.00"), Decimal("1.350")),
    (6, "SNACKS", Decimal("95.00"), Decimal("1.250")),
    (7, "BEVERAGES", Decimal("420.00"), Decimal("1.150")),
    (8, "DAIRY", Decimal("110.00"), Decimal("0.900")),
    (9, "DAIRY", Decimal("90.00"), Decimal("1.150")),
    (10, "DAIRY", Decimal("290.00"), Decimal("1.200")),
    (11, "BAKERY", Decimal("115.00"), Decimal("1.300")),
    (12, "SNACKS", Decimal("260.00"), Decimal("1.400")),
)


def _base_store(
    *,
    foot_traffic_mult: Decimal = Decimal("1.0000"),
    location_traffic_mult: Decimal = Decimal("1.0000"),
    price_sensitivity_mult: Decimal = Decimal("1.0000"),
    reputation: Decimal = Decimal("50.00"),
) -> StoreDemandContext:
    return StoreDemandContext(
        store_id="store-01",
        foot_traffic_mult=foot_traffic_mult,
        location_traffic_mult=location_traffic_mult,
        price_sensitivity_mult=price_sensitivity_mult,
        reputation=reputation,
    )


def _sku(
    product_id: int = 1,
    *,
    category: str = "BEVERAGES",
    base_daily_demand: Decimal = Decimal("20.00"),
    base_market_price: Decimal = Decimal("100.00"),
    price_elasticity: Decimal = Decimal("1.200"),
    weekend_demand_mult: Decimal = Decimal("1.150"),
    retail_price: Decimal = Decimal("100.00"),
    perceived_ref_price: Decimal = Decimal("100.00"),
    demand_index: Decimal = Decimal("1.0000"),
    stock_quantity: int = 100,
    is_listed: bool = True,
    consecutive_stockout_days: int = 0,
) -> SkuDemandInput:
    return SkuDemandInput(
        product_id=product_id,
        category=category,
        base_daily_demand=base_daily_demand,
        base_market_price=base_market_price,
        price_elasticity=price_elasticity,
        weekend_demand_mult=weekend_demand_mult,
        retail_price=retail_price,
        perceived_ref_price=perceived_ref_price,
        demand_index=demand_index,
        stock_quantity=stock_quantity,
        is_listed=is_listed,
        consecutive_stockout_days=consecutive_stockout_days,
    )


def test_base_demand_determinism_and_non_negativity() -> None:
    store = _base_store()
    skus = [_sku(1), _sku(2, category="BAKERY")]

    r1 = evaluate_store_daily_demand(seed=42, day=1, store=store, skus=skus)
    r2 = evaluate_store_daily_demand(seed=42, day=1, store=store, skus=skus)

    assert r1 == r2
    assert r1.total_primary_demand_qty > 0
    assert r1.total_sold_qty == r1.total_primary_demand_qty
    assert r1.total_final_lost_demand_qty == 0
    assert r1.total_demanded_qty == r1.total_primary_demand_qty
    assert r1.total_lost_demand_qty == r1.total_final_lost_demand_qty
    assert r1.total_spillover_qty == r1.total_spillover_in_qty
    for o in r1.sku_outcomes:
        assert o.demanded_qty == o.primary_demand_qty >= 0
        assert o.lost_demand_qty == o.final_lost_demand_qty == 0
        assert o.sold_qty >= 0
        assert "raw_demand" in o.factors.to_dict()


def test_minimum_valid_prices_for_all_12_catalog_skus_f02() -> None:
    """ADR-04 / M1-F02: prices 0.01, 0.02, 0.03 must never raise ZeroDivisionError."""
    for _pid, _cat, market_price, elasticity in CATALOG_12_SKU:
        for low_price in (Decimal("0.01"), Decimal("0.02"), Decimal("0.03")):
            mult, _ratio, _eta, cutoff = calculate_price_multiplier(
                low_price, market_price, elasticity
            )
            assert cutoff is False
            assert mult == PRICE_MULT_MAX

        # Market price and extreme max monetary price
        m_mkt, _, _, c_mkt = calculate_price_multiplier(market_price, market_price, elasticity)
        assert c_mkt is False and m_mkt == Decimal("1.0000")

        m_max, _, _, c_max = calculate_price_multiplier(
            Decimal("999999999999.99"), market_price, elasticity
        )
        assert c_max is True and m_max == Decimal("0.0000")


def test_exact_price_thresholds_one_cent_precision_f03() -> None:
    """ADR-04 / M1-F03: exact comparisons for 1.05, 1.20, 1.25, 1.80 on boundary and +-0.01."""
    # Cutoff 1.80 at ref=420.00 -> exact boundary 756.00 allowed, 756.01 cut off
    m_ok, _, _, c_ok = calculate_price_multiplier(
        Decimal("756.00"), Decimal("420.00"), Decimal("1.150")
    )
    m_cut, _, _, c_cut = calculate_price_multiplier(
        Decimal("756.01"), Decimal("420.00"), Decimal("1.150")
    )
    assert c_ok is False and m_ok > Decimal("0")
    assert c_cut is True and m_cut == Decimal("0.0000")

    # Check 1.80 exact boundary across all 12 catalog prices
    for _pid, _cat, ref_p, elast in CATALOG_12_SKU:
        boundary = (ref_p * Decimal("1.80")).quantize(Decimal("0.01"))
        _, _, _, cut_at = calculate_price_multiplier(boundary, ref_p, elast)
        _, _, _, cut_above = calculate_price_multiplier(boundary + Decimal("0.01"), ref_p, elast)
        assert cut_at is False
        assert cut_above is True

    # Spillover 1.25 at ref=420.00 -> 525.00 eligible, 525.01 excluded
    store = _base_store()
    s_out = _sku(1, category="BEVERAGES", base_daily_demand=Decimal("30.00"), stock_quantity=0)
    s_at = _sku(
        2,
        category="BEVERAGES",
        base_market_price=Decimal("420.00"),
        perceived_ref_price=Decimal("420.00"),
        retail_price=Decimal("525.00"),
        stock_quantity=100,
    )
    s_above = _sku(
        3,
        category="BEVERAGES",
        base_market_price=Decimal("420.00"),
        perceived_ref_price=Decimal("420.00"),
        retail_price=Decimal("525.01"),
        stock_quantity=100,
    )
    res = evaluate_store_daily_demand(seed=7, day=1, store=store, skus=[s_out, s_at, s_above])
    assert res.sku_outcomes[1].spillover_in_qty > 0
    assert res.sku_outcomes[2].spillover_in_qty == 0

    # Fair price 1.05 (441.00 vs 441.01) & Overpriced 1.20 (504.00 vs 504.01) at ref=420.00
    r_fair = evaluate_store_daily_demand(
        seed=5,
        day=1,
        store=store,
        skus=[
            _sku(
                1,
                base_market_price=Decimal("420.00"),
                perceived_ref_price=Decimal("420.00"),
                retail_price=Decimal("441.00"),
                stock_quantity=100,
            )
        ],
    )
    r_above_fair = evaluate_store_daily_demand(
        seed=5,
        day=1,
        store=store,
        skus=[
            _sku(
                1,
                base_market_price=Decimal("420.00"),
                perceived_ref_price=Decimal("420.00"),
                retail_price=Decimal("441.01"),
                stock_quantity=100,
            )
        ],
    )
    assert r_fair.sku_outcomes[0].next_state.demand_index > Decimal("1.0000")
    assert r_above_fair.sku_outcomes[0].next_state.demand_index == Decimal("1.0000")

    r_at_120 = evaluate_store_daily_demand(
        seed=5,
        day=1,
        store=store,
        skus=[
            _sku(
                1,
                base_market_price=Decimal("420.00"),
                perceived_ref_price=Decimal("420.00"),
                retail_price=Decimal("504.00"),
                stock_quantity=100,
            )
        ],
    )
    r_above_120 = evaluate_store_daily_demand(
        seed=5,
        day=1,
        store=store,
        skus=[
            _sku(
                1,
                base_market_price=Decimal("420.00"),
                perceived_ref_price=Decimal("420.00"),
                retail_price=Decimal("504.01"),
                stock_quantity=100,
            )
        ],
    )
    # Exact 1.20 boundary: 504.00 -> 51.00 (no overpriced penalty); 504.01 -> 49.00 (full -2.00)
    assert r_at_120.reputation_after == Decimal("51.00")
    assert r_above_120.reputation_after == Decimal("49.00")
    assert r_at_120.reputation_after - r_above_120.reputation_after == Decimal("2.00")
    # Visible demand_index decay once excess*(0.10) >= 0.00005 (e.g. 505.00 vs ref 420.00)
    r_clearly_above_120 = evaluate_store_daily_demand(
        seed=5,
        day=1,
        store=store,
        skus=[
            _sku(
                1,
                base_market_price=Decimal("420.00"),
                perceived_ref_price=Decimal("420.00"),
                retail_price=Decimal("505.00"),
                stock_quantity=100,
            )
        ],
    )
    assert r_clearly_above_120.sku_outcomes[0].next_state.demand_index < Decimal("1.0000")


def test_duplicate_sku_rejection_in_demand_and_reset_f04() -> None:
    """ADR-05 / M1-F04: duplicate product_id must fail fast with ValueError."""
    store = _base_store()
    s1 = _sku(1, stock_quantity=80)
    s1_diff = _sku(1, stock_quantity=0)

    with pytest.raises(ValueError, match="Duplicate product_id"):
        evaluate_store_daily_demand(seed=1, day=1, store=store, skus=[s1, s1])
    with pytest.raises(ValueError, match="Duplicate product_id"):
        evaluate_store_daily_demand(seed=1, day=1, store=store, skus=[s1, s1_diff])
    with pytest.raises(ValueError, match="Duplicate product_id"):
        reset_adaptive_state(
            store_id="store-01",
            current_reputation=Decimal("50.00"),
            skus=[s1, s1_diff],
            scope="STORE",
        )


def test_stockout_demand_conservation_and_honest_spillover_signals_f05_f07() -> None:
    """ADR-05 & ADR-06: multi-stockout, multi-recipient, partial capacity, independent categories."""
    store = _base_store()
    skus = [
        # Category BEVERAGES: 2 stockouts + 2 recipients (1 with limited remaining capacity)
        _sku(1, category="BEVERAGES", base_daily_demand=Decimal("25.00"), stock_quantity=0),
        _sku(2, category="BEVERAGES", base_daily_demand=Decimal("15.00"), stock_quantity=0),
        _sku(3, category="BEVERAGES", base_daily_demand=Decimal("10.00"), stock_quantity=12),
        _sku(4, category="BEVERAGES", base_daily_demand=Decimal("10.00"), stock_quantity=100),
        # Independent category BAKERY: stockout with no sibling recipient
        _sku(5, category="BAKERY", base_daily_demand=Decimal("20.00"), stock_quantity=0),
    ]
    res = evaluate_store_daily_demand(seed=7, day=1, store=store, skus=skus)

    # Store-level conservation invariant (ADR-05)
    assert res.total_primary_demand_qty == res.total_sold_qty + res.total_final_lost_demand_qty
    assert res.total_spillover_out_qty == res.total_spillover_in_qty
    assert res.total_spillover_in_qty > 0
    assert res.total_spillover_in_qty * 5 <= res.total_primary_unmet_qty

    # Category-level conservation
    for cat in ("BEVERAGES", "BAKERY"):
        cat_outs = [o for o in res.sku_outcomes if o.category == cat]
        assert sum(o.primary_demand_qty for o in cat_outs) == sum(o.sold_qty for o in cat_outs) + sum(
            o.final_lost_demand_qty for o in cat_outs
        )
        assert sum(o.spillover_out_qty for o in cat_outs) == sum(o.spillover_in_qty for o in cat_outs)

    # Bakery had no recipient -> zero spillover, all primary_unmet is final_lost_demand
    o5 = res.sku_outcomes[4]
    assert o5.spillover_out_qty == 0
    assert o5.final_lost_demand_qty == o5.primary_unmet_qty

    # Honest spillover explanation on recipient (ADR-06 / M1-F07)
    o4 = res.sku_outcomes[3]
    sp_signals = [s for s in o4.explanation.signals if s.factor == "spillover"]
    assert len(sp_signals) == 1
    sig = sp_signals[0]
    assert sig.added_units == o4.spillover_in_qty
    expected_lift = (
        Decimal(o4.primary_demand_qty + o4.spillover_in_qty) / Decimal(o4.primary_demand_qty)
    ).quantize(Decimal("0.0001"))
    assert sig.multiplier == expected_lift


def test_spillover_explanation_handles_zero_primary_demand_f07() -> None:
    """When recipient has 0 primary demand (small base demand rounded to 0), no ZeroDivisionError."""
    store = _base_store(reputation=Decimal("0.00"))
    skus = [
        _sku(1, category="BEVERAGES", base_daily_demand=Decimal("40.00"), stock_quantity=0),
        _sku(
            2,
            category="BEVERAGES",
            base_daily_demand=Decimal("0.10"),
            retail_price=Decimal("100.00"),
            perceived_ref_price=Decimal("100.00"),
            stock_quantity=50,
        ),
    ]
    res = evaluate_store_daily_demand(seed=3, day=1, store=store, skus=skus)
    o2 = res.sku_outcomes[1]
    assert o2.primary_demand_qty == 0
    assert o2.spillover_in_qty > 0
    sp_sig = [s for s in o2.explanation.signals if s.factor == "spillover"][0]
    assert sp_sig.added_units == o2.spillover_in_qty
    assert sp_sig.multiplier is None


def test_reputation_penalty_applied_after_complete_price_cutoff_f06() -> None:
    """ADR-06 / M1-F06: excessive prices above 1.80 still penalize store reputation."""
    store = _base_store(reputation=Decimal("50.00"))
    sku_over = _sku(
        1,
        base_market_price=Decimal("85.00"),
        perceived_ref_price=Decimal("85.00"),
        retail_price=Decimal("200.00"),
        stock_quantity=50,
    )
    res = evaluate_store_daily_demand(seed=1, day=1, store=store, skus=[sku_over])
    assert res.total_primary_demand_qty == 0
    assert res.sku_outcomes[0].price_cutoff_triggered is True
    assert res.reputation_after == Decimal("48.00")  # -2.00 full overpriced share penalty

    # Compare boundary 1.80 (153.00 -> still > 1.20) vs >1.80 (200.00) vs fair (85.00)
    sku_fair = _sku(
        1,
        base_market_price=Decimal("85.00"),
        perceived_ref_price=Decimal("85.00"),
        retail_price=Decimal("85.00"),
        stock_quantity=50,
    )
    res_fair = evaluate_store_daily_demand(seed=1, day=1, store=store, skus=[sku_fair])
    assert res_fair.reputation_after > store.reputation > res.reputation_after


def test_unlisted_sku_never_triggers_price_cutoff_or_reactions_f10() -> None:
    store = _base_store()
    unlisted_exp = _sku(
        1,
        base_market_price=Decimal("85.00"),
        perceived_ref_price=Decimal("85.00"),
        retail_price=Decimal("200.00"),
        is_listed=False,
    )
    res = evaluate_store_daily_demand(seed=1, day=1, store=store, skus=[unlisted_exp])
    out = res.sku_outcomes[0]
    assert out.is_listed is False
    assert out.price_cutoff_triggered is False
    assert out.primary_demand_qty == 0
    assert out.sold_qty == 0
    assert out.final_lost_demand_qty == 0
    assert "NOT_LISTED" in out.explanation.constraints_applied
    assert res.reputation_after == store.reputation


def test_district_tier_reputation_and_calendar_effects() -> None:
    stall_suburb = _base_store(
        foot_traffic_mult=Decimal("1.0000"),
        location_traffic_mult=Decimal("0.8500"),
        reputation=Decimal("30.00"),
    )
    shop_downtown = _base_store(
        foot_traffic_mult=Decimal("2.2000"),
        location_traffic_mult=Decimal("1.3500"),
        reputation=Decimal("80.00"),
    )
    sku = _sku(1, stock_quantity=500)
    r_low = evaluate_store_daily_demand(seed=10, day=3, store=stall_suburb, skus=[sku])
    r_high = evaluate_store_daily_demand(seed=10, day=3, store=shop_downtown, skus=[sku])

    assert r_high.total_primary_demand_qty > r_low.total_primary_demand_qty
    assert calculate_reputation_multiplier(Decimal("0.00")) == Decimal("0.5000")
    assert calculate_reputation_multiplier(Decimal("100.00")) == Decimal("1.5000")

    for d in range(1, 35):
        cal = calculate_calendar_multiplier(d, Decimal("1.250"))
        assert CALENDAR_MIN <= cal <= CALENDAR_MAX


def test_demand_engine_independent_of_external_decimal_context_f12() -> None:
    store = _base_store()
    skus = [_sku(1), _sku(2, retail_price=Decimal("130.00"))]
    baseline = evaluate_store_daily_demand(seed=42, day=2, store=store, skus=skus)
    with localcontext() as ctx:
        ctx.prec = 6
        ctx.rounding = ROUND_FLOOR
        under_hostile_ctx = evaluate_store_daily_demand(seed=42, day=2, store=store, skus=skus)
    assert under_hostile_ctx == baseline


def test_adaptive_reset_store_and_products_scopes() -> None:
    skus = [
        _sku(
            1,
            base_market_price=Decimal("55.00"),
            retail_price=Decimal("70.00"),
            perceived_ref_price=Decimal("62.00"),
            demand_index=Decimal("0.7200"),
            stock_quantity=40,
            consecutive_stockout_days=3,
        ),
        _sku(
            2,
            base_market_price=Decimal("85.00"),
            retail_price=Decimal("90.00"),
            perceived_ref_price=Decimal("88.00"),
            demand_index=Decimal("1.2500"),
            stock_quantity=25,
            consecutive_stockout_days=0,
        ),
    ]

    r_partial = reset_adaptive_state(
        store_id="store-01",
        current_reputation=Decimal("68.50"),
        skus=skus,
        scope="PRODUCTS",
        product_ids=[1],
        reset_reputation=False,
    )
    assert r_partial.affected_product_ids == (1,)
    assert r_partial.reputation_after == Decimal("68.50")
    assert r_partial.updated_states[0].demand_index == DEMAND_INDEX_DEFAULT
    assert r_partial.updated_states[0].perceived_ref_price == Decimal("55.00")
    assert r_partial.updated_states[1].demand_index == Decimal("1.2500")

    r_full = reset_adaptive_state(
        store_id="store-01",
        current_reputation=Decimal("32.00"),
        skus=skus,
        scope="STORE",
        reset_reputation=True,
    )
    assert r_full.affected_product_ids == (1, 2)
    assert r_full.reputation_after == REPUTATION_DEFAULT

    with pytest.raises(ValueError):
        reset_adaptive_state(
            store_id="store-01",
            current_reputation=Decimal("50.00"),
            skus=skus,
            scope="PRODUCTS",
            product_ids=[],
        )
    with pytest.raises(ValueError):
        reset_adaptive_state(
            store_id="store-01",
            current_reputation=Decimal("50.00"),
            skus=skus,
            scope="PRODUCTS",
            product_ids=[999],
        )
    with pytest.raises(ValueError):
        reset_adaptive_state(
            store_id="",
            current_reputation=Decimal("50.00"),
            skus=skus,
        )
    with pytest.raises(ValueError):
        reset_adaptive_state(
            store_id="store-01",
            current_reputation=Decimal("150.00"),
            skus=skus,
        )
    with pytest.raises(ValueError):
        reset_adaptive_state(
            store_id="store-01",
            current_reputation=Decimal("50.00"),
            skus=skus,
            scope="INVALID",  # type: ignore[arg-type]
        )


def test_validation_guards_and_clamps_in_demand_engine() -> None:
    with pytest.raises(ValueError):
        StoreDemandContext("", Decimal("1"), Decimal("1"), Decimal("1"), Decimal("50"))
    with pytest.raises(ValueError):
        StoreDemandContext("s", Decimal("0"), Decimal("1"), Decimal("1"), Decimal("50"))
    with pytest.raises(ValueError):
        StoreDemandContext("s", Decimal("1"), Decimal("1"), Decimal("1"), Decimal("101"))
    with pytest.raises(TypeError):
        StoreDemandContext("s", 1.0, Decimal("1"), Decimal("1"), Decimal("50"))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        StoreDemandContext("s", Decimal("NaN"), Decimal("1"), Decimal("1"), Decimal("50"))

    with pytest.raises(ValueError):
        _sku(1, category="")
    with pytest.raises(ValueError):
        _sku(1, retail_price=Decimal("0.00"))
    with pytest.raises(ValueError):
        _sku(1, demand_index=Decimal("2.0000"))
    with pytest.raises(ValueError):
        _sku(1, stock_quantity=-1)
    with pytest.raises(TypeError):
        evaluate_store_daily_demand(seed=1, day=1, store="bad", skus=[])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        evaluate_store_daily_demand(seed=1, day=0, store=_base_store(), skus=[])
    with pytest.raises(TypeError):
        evaluate_store_daily_demand(seed=1, day=1, store=_base_store(), skus=["bad"])  # type: ignore[list-item]
    with pytest.raises(ValueError):
        calculate_calendar_multiplier(0, Decimal("1.1"))
    with pytest.raises(ValueError):
        calculate_calendar_multiplier(1, Decimal("0"))
    with pytest.raises(ValueError):
        calculate_price_multiplier(Decimal("0"), Decimal("10"), Decimal("1"))
    with pytest.raises(ValueError):
        calculate_reputation_multiplier(Decimal("-1"))
    # Extreme elasticity hits PRICE_MULT_MIN clamp
    m_min, _, _, c_min = calculate_price_multiplier(
        Decimal("179.00"), Decimal("100.00"), Decimal("10.000")
    )
    assert c_min is False and m_min == Decimal("0.0500")

    # Clamps on demand_index MIN/MAX and ref_price band MIN/MAX
    res_min = evaluate_store_daily_demand(
        seed=1,
        day=1,
        store=_base_store(),
        skus=[
            _sku(
                1,
                base_market_price=Decimal("100.00"),
                retail_price=Decimal("50.00"),
                perceived_ref_price=Decimal("85.00"),
                demand_index=DEMAND_INDEX_MIN,
                stock_quantity=0,
            )
        ],
    )
    assert "DEMAND_INDEX_CLAMP_MIN" in res_min.sku_outcomes[0].explanation.constraints_applied
    assert "REF_PRICE_BAND_MIN" in res_min.sku_outcomes[0].explanation.constraints_applied

    res_max = evaluate_store_daily_demand(
        seed=1,
        day=1,
        store=_base_store(),
        skus=[
            _sku(
                1,
                base_market_price=Decimal("100.00"),
                retail_price=Decimal("120.00"),
                perceived_ref_price=Decimal("115.00"),
                demand_index=DEMAND_INDEX_MAX,
                stock_quantity=100,
            )
        ],
    )
    assert "REF_PRICE_BAND_MAX" in res_max.sku_outcomes[0].explanation.constraints_applied


def test_long_sequence_adaptive_updates_remain_strictly_bounded() -> None:
    reputation = Decimal("50.00")
    demand_index = Decimal("1.0000")
    ref_price = Decimal("100.00")

    for day in range(1, 31):
        store = _base_store(reputation=reputation)
        sku = _sku(
            1,
            base_market_price=Decimal("100.00"),
            retail_price=Decimal("95.00"),
            perceived_ref_price=ref_price,
            demand_index=demand_index,
            stock_quantity=200,
        )
        res = evaluate_store_daily_demand(seed=500, day=day, store=store, skus=[sku])
        nxt = res.sku_outcomes[0].next_state
        demand_index = nxt.demand_index
        ref_price = nxt.perceived_ref_price
        reputation = res.reputation_after

        assert DEMAND_INDEX_MIN <= demand_index <= DEMAND_INDEX_MAX
        assert Decimal("85.00") <= ref_price <= Decimal("115.00")
        assert REPUTATION_MIN <= reputation <= REPUTATION_MAX

    assert demand_index > Decimal("1.0000")
    assert reputation > Decimal("50.00")


def test_sub_cent_prices_rejected_and_quantized_consistently_r01() -> None:
    """R-01: sub-cent values rounding to 0.00 are rejected in SkuDemandInput & price multiplier."""
    for bad in (Decimal("0.001"), Decimal("0.004")):
        with pytest.raises(ValueError):
            _sku(1, retail_price=bad)
        with pytest.raises(ValueError):
            _sku(1, perceived_ref_price=bad)
        with pytest.raises(ValueError):
            _sku(1, base_market_price=bad)
        with pytest.raises(ValueError):
            _sku(1, base_daily_demand=bad)
        with pytest.raises(ValueError):
            calculate_price_multiplier(bad, Decimal("100.00"), Decimal("1.100"))
        with pytest.raises(ValueError):
            calculate_price_multiplier(Decimal("100.00"), bad, Decimal("1.100"))

    # Values >= 0.005 round HALF_UP consistently to >= 0.01
    for raw, expected in (
        (Decimal("0.005"), Decimal("0.01")),
        (Decimal("0.009"), Decimal("0.01")),
        (Decimal("10.004"), Decimal("10.00")),
        (Decimal("10.005"), Decimal("10.01")),
        (Decimal("10.006"), Decimal("10.01")),
    ):
        sku = _sku(1, retail_price=raw, perceived_ref_price=raw)
        assert sku.retail_price == expected
        assert sku.perceived_ref_price == expected
        m_raw, r_raw, _, c_raw = calculate_price_multiplier(raw, raw, Decimal("1.100"))
        m_exp, r_exp, _, c_exp = calculate_price_multiplier(expected, expected, Decimal("1.100"))
        assert (m_raw, r_raw, c_raw) == (m_exp, r_exp, c_exp) == (Decimal("1.0000"), Decimal("1.0000"), False)


def test_extreme_unlisted_sku_price_ratio_does_not_overflow_r05() -> None:
    """R-05: unlisted SKU with extreme price/ref ratio uses shared safe display ratio."""
    from app.domain.basket_generator import generate_customer_baskets

    unlisted_extreme = _sku(
        1,
        retail_price=Decimal("999999999.00"),
        perceived_ref_price=Decimal("0.01"),
        stock_quantity=10,
        is_listed=False,
    )
    res = evaluate_store_daily_demand(
        seed=1,
        day=1,
        store=_base_store(),
        skus=[unlisted_extreme],
    )
    out = res.sku_outcomes[0]
    assert out.is_listed is False
    assert out.primary_demand_qty == 0
    assert out.sold_qty == 0
    assert out.price_cutoff_triggered is False
    assert out.factors.price_ratio == Decimal("9999999999.9999")
    assert out.explanation.signals == ()

    baskets = generate_customer_baskets(
        seed=1,
        day=1,
        store_id="store-01",
        sku_outcomes=res.sku_outcomes,
    )
    assert baskets.total_baskets == 0
    assert baskets.reaction_events == ()
