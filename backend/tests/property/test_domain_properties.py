"""Property-based & Stateful Hypothesis tests for FULLSTACK-500 domain (v1.2.2 FROZEN / ADR-07).

Uses independent integer-cent reference oracles (never the implementation as its own oracle)
to prove exact financial conservation, partition independence (partial and complete),
price monotonicity, demand conservation, and PRNG determinism.
"""

from decimal import Decimal
from fractions import Fraction

from hypothesis import given
from hypothesis import settings as h_settings
from hypothesis import strategies as st

from app.domain.basket_generator import (
    MAX_SKUS_PER_BASKET,
    MAX_UNITS_PER_SKU_IN_BASKET,
    generate_customer_baskets,
)
from app.domain.demand_engine import (
    DEMAND_INDEX_MAX,
    DEMAND_INDEX_MIN,
    REPUTATION_MAX,
    REPUTATION_MIN,
    SkuDemandInput,
    StoreDemandContext,
    calculate_price_multiplier,
    evaluate_store_daily_demand,
)
from app.domain.finance_math import (
    ZERO_MONEY,
    InventoryPosition,
    OwnerBalances,
    apply_owner_withdrawal,
    apply_purchase_to_inventory,
    apply_sale_to_inventory,
    apply_spoilage_to_inventory,
    calculate_business_cash_after,
    calculate_business_equity,
    calculate_inventory_value,
    calculate_net_profit,
    calculate_safe_withdrawable_amount,
    calculate_total_owner_wealth,
    q2,
    q4,
    verify_daily_equity_invariants,
)
from app.domain.prng import (
    DEMAND_NOISE_MAX,
    DEMAND_NOISE_MIN,
    DeterministicPRNG,
    PRNGState,
    derive_demand_noise,
)

money_positive = st.decimals(
    min_value=Decimal("0.01"),
    max_value=Decimal("10000.00"),
    places=2,
    allow_nan=False,
    allow_infinity=False,
)
money_non_negative = st.decimals(
    min_value=Decimal("0.00"),
    max_value=Decimal("100000.00"),
    places=2,
    allow_nan=False,
    allow_infinity=False,
)


def _independent_fraction_oracle_cents(d: int, q_pool: int, c_pool_cents: int) -> int:
    """Truly independent rational oracle using fractions.Fraction with explicit HALF_UP (R-02).

    Does NOT duplicate the implementation's integer floor formula `(2*C*d + Q) // (2*Q)`.
    """
    if d == 0:
        return 0
    exact = Fraction(c_pool_cents * d, q_pool)
    whole = exact.numerator // exact.denominator
    remainder = exact - whole
    return whole + (1 if remainder >= Fraction(1, 2) else 0)


@given(
    val=st.decimals(
        min_value=Decimal("-1000000"),
        max_value=Decimal("1000000"),
        allow_nan=False,
        allow_infinity=False,
    )
)
def test_prop_q2_and_q4_are_idempotent(val: Decimal) -> None:
    r2 = q2(val)
    r4 = q4(val)
    assert q2(r2) == r2
    assert q4(r4) == r4
    assert r2.as_tuple().exponent == -2
    assert r4.as_tuple().exponent == -4


@given(
    q1=st.integers(min_value=1, max_value=300),
    c1=money_positive,
    q2_qty=st.integers(min_value=1, max_value=300),
    c2=money_positive,
)
def test_prop_mwac_mixed_purchases_conserve_value_and_bounds(
    q1: int, c1: Decimal, q2_qty: int, c2: Decimal
) -> None:
    r1 = apply_purchase_to_inventory(InventoryPosition.empty(), q1, c1)
    r2 = apply_purchase_to_inventory(r1.position, q2_qty, c2)

    low = min(q4(c1), q4(c2))
    high = max(q4(c1), q4(c2))
    assert low <= r2.position.avg_unit_cost <= high
    assert r2.position.quantity == q1 + q2_qty
    assert r2.position.carrying_value == q2(r1.total_cost + r2.total_cost)


@given(
    q1=st.integers(min_value=1, max_value=200),
    c1=money_positive,
    q2_qty=st.integers(min_value=1, max_value=200),
    c2=money_positive,
    retail_price=money_positive,
)
def test_prop_full_sale_after_mixed_purchases_exact_conservation(
    q1: int, c1: Decimal, q2_qty: int, c2: Decimal, retail_price: Decimal
) -> None:
    p1 = apply_purchase_to_inventory(InventoryPosition.empty(), q1, c1)
    p2 = apply_purchase_to_inventory(p1.position, q2_qty, c2)
    total_qty = q1 + q2_qty
    expected_total_cost = q2(p1.total_cost + p2.total_cost)

    sold_all = apply_sale_to_inventory(p2.position, total_qty, retail_price)
    assert sold_all.position == InventoryPosition.empty()
    assert sold_all.cogs == expected_total_cost
    assert calculate_inventory_value([sold_all.position]) == ZERO_MONEY


@given(
    q1=st.integers(min_value=1, max_value=60),
    c1=money_positive,
    q2_qty=st.integers(min_value=1, max_value=60),
    c2=money_positive,
    baskets=st.lists(st.integers(min_value=1, max_value=10), min_size=1, max_size=25),
    retail_price=money_positive,
)
def test_prop_partial_and_complete_partition_independence(
    q1: int,
    c1: Decimal,
    q2_qty: int,
    c2: Decimal,
    baskets: list[int],
    retail_price: Decimal,
) -> None:
    """Equivalent sales split into arbitrary baskets yield identical COGS & carrying value."""
    p = apply_purchase_to_inventory(InventoryPosition.empty(), q1, c1).position
    p = apply_purchase_to_inventory(p, q2_qty, c2).position

    # Trim baskets to fit within stock (tests both partial and complete depletion)
    planned: list[int] = []
    rem = p.quantity
    for b in baskets:
        if rem <= 0:
            break
        take = min(b, rem)
        planned.append(take)
        rem -= take
    total_sell = sum(planned)

    # Path A: single bulk sale
    bulk = apply_sale_to_inventory(p, total_sell, retail_price)

    # Path B: partitioned basket-by-basket sales
    cur = p
    split_cogs = ZERO_MONEY
    for qty in planned:
        step = apply_sale_to_inventory(cur, qty, retail_price)
        split_cogs = q2(split_cogs + step.cogs)
        cur = step.position

    assert split_cogs == bulk.cogs
    assert cur == bulk.position
    assert q2(cur.carrying_value + split_cogs) == p.carrying_value


@h_settings(max_examples=75)
@given(
    ops=st.lists(
        st.one_of(
            st.tuples(st.just("BUY"), st.integers(1, 50), money_positive),
            st.tuples(st.just("SELL"), st.integers(1, 30), money_positive),
            st.tuples(st.just("SELL_SPLIT_CHECK"), st.integers(2, 20), money_positive),
            st.tuples(st.just("SPOIL"), st.integers(1, 15), st.just(ZERO_MONEY)),
            st.tuples(st.just("FULL_DEPLETE"), st.integers(0, 1), money_positive),
            st.tuples(st.just("WITHDRAW"), st.integers(1, 100), st.just(ZERO_MONEY)),
        ),
        min_size=5,
        max_size=30,
    )
)
def test_prop_stateful_economic_sequence_exact_conservation_and_equity(
    ops: list[tuple[str, int, Decimal]],
) -> None:
    """R-02: Stateful sequence verified against independent Fraction oracle & direct impl accumulators."""
    pos = InventoryPosition.empty()
    opening_value = ZERO_MONEY
    cash = Decimal("500000.00")
    wallet = ZERO_MONEY
    reserve = Decimal("10000.00")

    # Separate implementation-side accumulators (directly verified on impl outputs)
    impl_purchases = ZERO_MONEY
    impl_cogs = ZERO_MONEY
    impl_spoilage = ZERO_MONEY

    # Independent rational-arithmetic oracle state
    oracle_pool_qty = 0
    oracle_pool_cents = 0
    oracle_qty = 0
    oracle_carrying_cents = 0

    for kind, qty, price in ops:
        prev_inv = pos.carrying_value
        prev_eq = calculate_business_equity(cash, prev_inv)
        prev_w = calculate_total_owner_wealth(cash, prev_inv, wallet)

        if kind == "BUY":
            res = apply_purchase_to_inventory(pos, qty, price)
            pos = res.position
            cash = calculate_business_cash_after(cash, -res.total_cost)
            impl_purchases = q2(impl_purchases + res.total_cost)

            buy_cents = int((Fraction(price) * qty * 100))
            oracle_qty += qty
            oracle_carrying_cents += buy_cents
            oracle_pool_qty = oracle_qty
            oracle_pool_cents = oracle_carrying_cents

            assert pos.carrying_value == Decimal(oracle_carrying_cents) / Decimal(100)
            assert verify_daily_equity_invariants(
                prev_business_equity=prev_eq,
                curr_business_equity=calculate_business_equity(cash, pos.carrying_value),
                prev_total_owner_wealth=prev_w,
                curr_total_owner_wealth=calculate_total_owner_wealth(cash, pos.carrying_value, wallet),
                net_profit=ZERO_MONEY,
            )

        elif kind == "SELL" and pos.quantity > 0:
            sell_qty = min(qty, pos.quantity)
            res = apply_sale_to_inventory(pos, sell_qty, price)
            pos = res.position
            cash = calculate_business_cash_after(cash, res.revenue)
            impl_cogs = q2(impl_cogs + res.cogs)

            d_before = oracle_pool_qty - oracle_qty
            d_after = d_before + sell_qty
            step_cents = _independent_fraction_oracle_cents(d_after, oracle_pool_qty, oracle_pool_cents) - (
                oracle_pool_cents - oracle_carrying_cents
            )
            oracle_qty -= sell_qty
            oracle_carrying_cents -= step_cents
            if oracle_qty == 0:
                oracle_pool_qty = 0
                oracle_pool_cents = 0

            assert res.cogs == Decimal(step_cents) / Decimal(100)
            assert pos.carrying_value == Decimal(oracle_carrying_cents) / Decimal(100)

            np_val = calculate_net_profit(res.revenue, res.cogs, ZERO_MONEY, ZERO_MONEY)
            assert verify_daily_equity_invariants(
                prev_business_equity=prev_eq,
                curr_business_equity=calculate_business_equity(cash, pos.carrying_value),
                prev_total_owner_wealth=prev_w,
                curr_total_owner_wealth=calculate_total_owner_wealth(cash, pos.carrying_value, wallet),
                net_profit=np_val,
            )

        elif kind == "SELL_SPLIT_CHECK" and pos.quantity >= 2:
            sell_total = min(qty, pos.quantity)
            bulk_res = apply_sale_to_inventory(pos, sell_total, price)

            # Split into two or more baskets and verify identical COGS & closing state
            split_pos = pos
            split_cogs = ZERO_MONEY
            split_rev = ZERO_MONEY
            rem = sell_total
            chunk_idx = 0
            while rem > 0:
                chunk = min(rem, 1 if chunk_idx % 2 == 0 else 2)
                step_r = apply_sale_to_inventory(split_pos, chunk, price)
                split_pos = step_r.position
                split_cogs = q2(split_cogs + step_r.cogs)
                split_rev = q2(split_rev + step_r.revenue)
                rem -= chunk
                chunk_idx += 1

            assert split_cogs == bulk_res.cogs
            assert split_rev == bulk_res.revenue
            assert split_pos == bulk_res.position

            # Commit split path
            pos = split_pos
            cash = calculate_business_cash_after(cash, split_rev)
            impl_cogs = q2(impl_cogs + split_cogs)

            d_before = oracle_pool_qty - oracle_qty
            d_after = d_before + sell_total
            step_cents = _independent_fraction_oracle_cents(d_after, oracle_pool_qty, oracle_pool_cents) - (
                oracle_pool_cents - oracle_carrying_cents
            )
            oracle_qty -= sell_total
            oracle_carrying_cents -= step_cents
            if oracle_qty == 0:
                oracle_pool_qty = 0
                oracle_pool_cents = 0

            assert split_cogs == Decimal(step_cents) / Decimal(100)
            assert pos.carrying_value == Decimal(oracle_carrying_cents) / Decimal(100)

            np_val = calculate_net_profit(split_rev, split_cogs, ZERO_MONEY, ZERO_MONEY)
            assert verify_daily_equity_invariants(
                prev_business_equity=prev_eq,
                curr_business_equity=calculate_business_equity(cash, pos.carrying_value),
                prev_total_owner_wealth=prev_w,
                curr_total_owner_wealth=calculate_total_owner_wealth(cash, pos.carrying_value, wallet),
                net_profit=np_val,
            )

        elif kind == "SPOIL" and pos.quantity > 0:
            spoil_qty = min(qty, pos.quantity)
            res = apply_spoilage_to_inventory(pos, spoil_qty)
            pos = res.position
            impl_spoilage = q2(impl_spoilage + res.spoilage_loss)

            d_before = oracle_pool_qty - oracle_qty
            d_after = d_before + spoil_qty
            step_cents = _independent_fraction_oracle_cents(d_after, oracle_pool_qty, oracle_pool_cents) - (
                oracle_pool_cents - oracle_carrying_cents
            )
            oracle_qty -= spoil_qty
            oracle_carrying_cents -= step_cents
            if oracle_qty == 0:
                oracle_pool_qty = 0
                oracle_pool_cents = 0

            assert res.spoilage_loss == Decimal(step_cents) / Decimal(100)
            assert pos.carrying_value == Decimal(oracle_carrying_cents) / Decimal(100)

            np_val = calculate_net_profit(ZERO_MONEY, ZERO_MONEY, res.spoilage_loss, ZERO_MONEY)
            assert verify_daily_equity_invariants(
                prev_business_equity=prev_eq,
                curr_business_equity=calculate_business_equity(cash, pos.carrying_value),
                prev_total_owner_wealth=prev_w,
                curr_total_owner_wealth=calculate_total_owner_wealth(cash, pos.carrying_value, wallet),
                net_profit=np_val,
            )

        elif kind == "FULL_DEPLETE" and pos.quantity > 0:
            all_qty = pos.quantity
            if qty == 0:
                res_s = apply_sale_to_inventory(pos, all_qty, price)
                pos = res_s.position
                cash = calculate_business_cash_after(cash, res_s.revenue)
                impl_cogs = q2(impl_cogs + res_s.cogs)
                step_dec = res_s.cogs
                np_val = calculate_net_profit(res_s.revenue, res_s.cogs, ZERO_MONEY, ZERO_MONEY)
            else:
                res_sp = apply_spoilage_to_inventory(pos, all_qty)
                pos = res_sp.position
                impl_spoilage = q2(impl_spoilage + res_sp.spoilage_loss)
                step_dec = res_sp.spoilage_loss
                np_val = calculate_net_profit(ZERO_MONEY, ZERO_MONEY, res_sp.spoilage_loss, ZERO_MONEY)

            assert pos == InventoryPosition.empty()
            assert step_dec == Decimal(oracle_carrying_cents) / Decimal(100)
            oracle_qty = 0
            oracle_carrying_cents = 0
            oracle_pool_qty = 0
            oracle_pool_cents = 0

            assert verify_daily_equity_invariants(
                prev_business_equity=prev_eq,
                curr_business_equity=calculate_business_equity(cash, pos.carrying_value),
                prev_total_owner_wealth=prev_w,
                curr_total_owner_wealth=calculate_total_owner_wealth(cash, pos.carrying_value, wallet),
                net_profit=np_val,
            )

        elif kind == "WITHDRAW":
            safe = calculate_safe_withdrawable_amount(cash, reserve)
            if safe > ZERO_MONEY:
                req = q2(safe * Decimal(qty) / Decimal(100))
                if req <= ZERO_MONEY:
                    req = Decimal("0.01")
                wd = apply_owner_withdrawal(OwnerBalances(cash, wallet, reserve), req)
                cash = wd.balances.business_cash_balance
                wallet = wd.balances.owner_wallet_balance
                assert verify_daily_equity_invariants(
                    prev_business_equity=prev_eq,
                    curr_business_equity=calculate_business_equity(cash, pos.carrying_value),
                    prev_total_owner_wealth=prev_w,
                    curr_total_owner_wealth=calculate_total_owner_wealth(
                        cash, pos.carrying_value, wallet
                    ),
                    net_profit=ZERO_MONEY,
                    owner_withdrawals_out=wd.amount,
                )

        # Direct implementation-side exact conservation check after EVERY operation:
        # Opening + impl_purchases == carrying_value + impl_cogs + impl_spoilage
        assert q2(opening_value + impl_purchases) == q2(
            pos.carrying_value + impl_cogs + impl_spoilage
        )


@given(
    business_cash=money_non_negative,
    owner_wallet=money_non_negative,
    reserve=money_non_negative,
    fraction=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("1.00"), places=2),
)
def test_prop_owner_withdrawal_conserves_total_wealth_and_respects_reserve(
    business_cash: Decimal,
    owner_wallet: Decimal,
    reserve: Decimal,
    fraction: Decimal,
) -> None:
    balances = OwnerBalances(business_cash, owner_wallet, reserve)
    safe_limit = calculate_safe_withdrawable_amount(business_cash, reserve)
    if safe_limit <= ZERO_MONEY:
        return

    amount = q2(safe_limit * fraction)
    if amount <= ZERO_MONEY:
        amount = Decimal("0.01")

    res = apply_owner_withdrawal(balances, amount)
    assert res.balances.business_cash_balance >= reserve
    assert res.balances.owner_wallet_balance == q2(owner_wallet + amount)
    assert q2(res.balances.business_cash_balance + res.balances.owner_wallet_balance) == q2(
        business_cash + owner_wallet
    )
    assert res.operating_net_profit_affected is False


@given(
    seed=st.integers(min_value=-(1 << 62), max_value=(1 << 62)),
    steps=st.integers(min_value=1, max_value=25),
)
def test_prop_prng_state_roundtrip_and_determinism(seed: int, steps: int) -> None:
    rng = DeterministicPRNG(seed=seed)
    for _ in range(steps):
        rng.next_uint64()
    state = PRNGState.from_dict(rng.get_state().to_dict())
    expected = [rng.next_float() for _ in range(10)]

    replayed = DeterministicPRNG.from_state(state)
    assert [replayed.next_float() for _ in range(10)] == expected
    assert all(0.0 <= x < 1.0 for x in expected)


@given(
    seed=st.integers(min_value=0, max_value=(1 << 32)),
    a=st.integers(min_value=-10000, max_value=10000),
    b=st.integers(min_value=-10000, max_value=10000),
)
def test_prop_prng_next_int_always_within_inclusive_bounds(seed: int, a: int, b: int) -> None:
    low, high = (a, b) if a <= b else (b, a)
    rng = DeterministicPRNG(seed=seed)
    for _ in range(15):
        val = rng.next_int(low, high)
        assert low <= val <= high


@given(
    seed=st.integers(min_value=-(1 << 62), max_value=(1 << 62)),
    day=st.integers(min_value=1, max_value=365),
    product_id=st.integers(min_value=1, max_value=100),
)
def test_prop_demand_noise_always_clamped_and_deterministic(
    seed: int, day: int, product_id: int
) -> None:
    n1 = derive_demand_noise(seed=seed, day=day, store_id="store-01", product_id=product_id)
    n2 = derive_demand_noise(seed=seed, day=day, store_id="store-01", product_id=product_id)
    assert n1 == n2
    assert DEMAND_NOISE_MIN <= n1 <= DEMAND_NOISE_MAX
    assert n1.as_tuple().exponent == -4


@given(
    ref_price=st.decimals(min_value=Decimal("10.00"), max_value=Decimal("500.00"), places=2),
    p_low=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("1000.00"), places=2),
    p_high=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("1000.00"), places=2),
    elasticity=st.decimals(min_value=Decimal("0.500"), max_value=Decimal("2.500"), places=3),
)
def test_prop_price_multiplier_is_monotonically_non_increasing(
    ref_price: Decimal, p_low: Decimal, p_high: Decimal, elasticity: Decimal
) -> None:
    low_p, high_p = (p_low, p_high) if p_low <= p_high else (p_high, p_low)
    m_low, _, _, _ = calculate_price_multiplier(low_p, ref_price, elasticity)
    m_high, _, _, _ = calculate_price_multiplier(high_p, ref_price, elasticity)
    assert m_low >= m_high >= Decimal("0.0000")


@given(
    seed=st.integers(min_value=1, max_value=100000),
    day=st.integers(min_value=1, max_value=365),
    stock_a=st.integers(min_value=0, max_value=30),
    stock_b=st.integers(min_value=0, max_value=100),
)
def test_prop_spillover_demand_conservation_and_baskets(
    seed: int, day: int, stock_a: int, stock_b: int
) -> None:
    store = StoreDemandContext(
        store_id="prop-store",
        foot_traffic_mult=Decimal("1.0000"),
        location_traffic_mult=Decimal("1.0000"),
        price_sensitivity_mult=Decimal("1.0000"),
        reputation=Decimal("50.00"),
    )
    skus = [
        SkuDemandInput(
            product_id=1,
            category="BEVERAGES",
            base_daily_demand=Decimal("25.00"),
            base_market_price=Decimal("60.00"),
            price_elasticity=Decimal("1.100"),
            weekend_demand_mult=Decimal("1.150"),
            retail_price=Decimal("60.00"),
            perceived_ref_price=Decimal("60.00"),
            demand_index=Decimal("1.0000"),
            stock_quantity=stock_a,
        ),
        SkuDemandInput(
            product_id=2,
            category="BEVERAGES",
            base_daily_demand=Decimal("15.00"),
            base_market_price=Decimal("80.00"),
            price_elasticity=Decimal("1.200"),
            weekend_demand_mult=Decimal("1.200"),
            retail_price=Decimal("80.00"),
            perceived_ref_price=Decimal("80.00"),
            demand_index=Decimal("1.0000"),
            stock_quantity=stock_b,
        ),
    ]
    demand = evaluate_store_daily_demand(seed=seed, day=day, store=store, skus=skus)
    # ADR-05 strict conservation invariants
    assert demand.total_primary_demand_qty == demand.total_sold_qty + demand.total_final_lost_demand_qty
    assert demand.total_spillover_out_qty == demand.total_spillover_in_qty
    assert demand.total_spillover_in_qty * 5 <= demand.total_primary_unmet_qty
    assert REPUTATION_MIN <= demand.reputation_after <= REPUTATION_MAX
    for sku, out in zip(skus, demand.sku_outcomes, strict=True):
        assert 0 <= out.sold_qty <= sku.stock_quantity
        assert DEMAND_INDEX_MIN <= out.next_state.demand_index <= DEMAND_INDEX_MAX

    baskets = generate_customer_baskets(
        seed=seed, day=day, store_id="prop-store", sku_outcomes=demand.sku_outcomes
    )
    assert baskets.total_units_in_baskets == demand.total_sold_qty
    for b in baskets.baskets:
        assert 1 <= len(b.items) <= MAX_SKUS_PER_BASKET
        assert all(1 <= it.quantity <= MAX_UNITS_PER_SKU_IN_BASKET for it in b.items)
