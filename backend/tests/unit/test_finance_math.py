from decimal import (
    ROUND_FLOOR,
    Decimal,
    Inexact,
    Rounded,
    localcontext,
)

import pytest

from app.domain.finance_math import (
    MAX_NUMERIC_14_2,
    MAX_NUMERIC_14_4,
    MIN_NUMERIC_14_2,
    MIN_NUMERIC_14_4,
    ZERO_MONEY,
    InsufficientFundsError,
    InvalidFinancialInputError,
    InventoryPosition,
    OwnerBalances,
    ReserveViolationError,
    apply_owner_withdrawal,
    apply_purchase_to_inventory,
    apply_sale_to_inventory,
    apply_spoilage_to_inventory,
    calculate_business_cash_after,
    calculate_business_equity,
    calculate_cogs,
    calculate_discounted_unit_cost,
    calculate_gross_profit,
    calculate_inventory_value,
    calculate_net_profit,
    calculate_opex_total,
    calculate_purchase_cost,
    calculate_revenue,
    calculate_safe_withdrawable_amount,
    calculate_total_owner_wealth,
    cumulative_pool_allocation,
    q2,
    q4,
    verify_daily_equity_invariants,
)


def test_rounding_q2_and_q4_half_up_and_zero_normalization() -> None:
    assert q2(Decimal("10.005")) == Decimal("10.01")
    assert q2(Decimal("10.004")) == Decimal("10.00")
    assert q2(Decimal("-0.001")) == Decimal("0.00")
    assert q4(Decimal("87.50005")) == Decimal("87.5001")
    assert q4(Decimal("87.50004")) == Decimal("87.5000")
    assert q4(Decimal("-0.00001")) == Decimal("0.0000")


def test_float_and_non_finite_inputs_are_rejected() -> None:
    with pytest.raises(TypeError):
        q2(10.5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        q4(True)  # type: ignore[arg-type]
    with pytest.raises(InvalidFinancialInputError):
        q2(Decimal("NaN"))
    with pytest.raises(InvalidFinancialInputError):
        q2(Decimal("Infinity"))
    with pytest.raises(TypeError):
        calculate_purchase_cost(True, Decimal("10.00"))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        calculate_revenue(5, 10.0)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        apply_purchase_to_inventory("not-a-pos", 1, Decimal("10.00"))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        calculate_cogs("not-a-pos", 1)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        apply_sale_to_inventory("not-a-pos", 1, Decimal("10.00"))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        apply_spoilage_to_inventory("not-a-pos", 1)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        calculate_inventory_value(["not-a-pos"])  # type: ignore[list-item]
    with pytest.raises(TypeError):
        apply_owner_withdrawal("not-balances", Decimal("10.00"))  # type: ignore[arg-type]


def test_numeric_persistence_bounds_and_overflow_rejection_f08() -> None:
    assert q2(MAX_NUMERIC_14_2) == MAX_NUMERIC_14_2
    assert q2(MIN_NUMERIC_14_2) == MIN_NUMERIC_14_2
    assert q4(MAX_NUMERIC_14_4) == MAX_NUMERIC_14_4
    assert q4(MIN_NUMERIC_14_4) == MIN_NUMERIC_14_4

    with pytest.raises(InvalidFinancialInputError):
        q2(Decimal("1000000000000.00"))
    with pytest.raises(InvalidFinancialInputError):
        q2(Decimal("-1000000000000.00"))
    # Overflow after rounding (999999999999.995 rounds up to 10^12)
    with pytest.raises(InvalidFinancialInputError):
        q2(Decimal("999999999999.995"))
    with pytest.raises(InvalidFinancialInputError):
        q4(Decimal("10000000000.0000"))
    with pytest.raises(InvalidFinancialInputError):
        q4(Decimal("-10000000000.0000"))
    with pytest.raises(InvalidFinancialInputError):
        q4(Decimal("9999999999.99995"))
    # Huge exponent triggering InvalidOperation on quantize
    with pytest.raises(InvalidFinancialInputError):
        q2(Decimal("1e50"))
    with pytest.raises(InvalidFinancialInputError):
        q4(Decimal("1e50"))
    # Wallet overflow on withdrawal
    huge_bal = OwnerBalances(Decimal("100.00"), MAX_NUMERIC_14_2, ZERO_MONEY)
    with pytest.raises(InvalidFinancialInputError):
        apply_owner_withdrawal(huge_bal, Decimal("1.00"))


def test_independence_from_external_decimal_context_f12() -> None:
    with localcontext() as ctx:
        ctx.prec = 6
        ctx.rounding = ROUND_FLOOR
        ctx.traps[Inexact] = True
        ctx.traps[Rounded] = True

        assert q2(Decimal("150000")) == Decimal("150000.00")
        assert q2(Decimal("10.005")) == Decimal("10.01")
        p = apply_purchase_to_inventory(InventoryPosition.empty(), 1, Decimal("25.00")).position
        p = apply_purchase_to_inventory(p, 1, Decimal("23.75")).position
        s1 = apply_sale_to_inventory(p, 1, Decimal("55.00"))
        s2 = apply_sale_to_inventory(s1.position, 1, Decimal("55.00"))
        assert s1.cogs == Decimal("24.38")
        assert s2.cogs == Decimal("24.37")
        assert s1.cogs + s2.cogs == Decimal("48.75")


def test_purchase_cost_and_discounted_unit_cost() -> None:
    assert calculate_purchase_cost(0, Decimal("50.00")) == ZERO_MONEY
    assert calculate_purchase_cost(100, Decimal("80.00")) == Decimal("8000.00")
    assert calculate_revenue(0, Decimal("50.00")) == ZERO_MONEY
    assert calculate_revenue(10, Decimal("55.00")) == Decimal("550.00")
    assert calculate_discounted_unit_cost(Decimal("100.00"), Decimal("0.0500")) == Decimal("95.00")
    assert calculate_discounted_unit_cost(Decimal("100.00"), Decimal("0.0000")) == Decimal("100.00")

    with pytest.raises(InvalidFinancialInputError):
        calculate_purchase_cost(-1, Decimal("50.00"))
    with pytest.raises(InvalidFinancialInputError):
        calculate_purchase_cost(5, Decimal("0.00"))
    with pytest.raises(InvalidFinancialInputError):
        calculate_revenue(5, Decimal("0.00"))
    with pytest.raises(InvalidFinancialInputError):
        calculate_discounted_unit_cost(Decimal("100.00"), Decimal("0.5000"))
    with pytest.raises(InvalidFinancialInputError):
        calculate_discounted_unit_cost(Decimal("0.00"), Decimal("0.05"))
    with pytest.raises(InvalidFinancialInputError):
        calculate_discounted_unit_cost(Decimal("0.004"), Decimal("0.0000"))
    with pytest.raises(InvalidFinancialInputError):
        apply_purchase_to_inventory(InventoryPosition.empty(), 1, Decimal("0.00"))


def test_mwac_repeated_purchases_at_different_prices_and_immutability() -> None:
    initial = InventoryPosition.empty()

    r1 = apply_purchase_to_inventory(initial, purchase_qty=10, unit_cost=Decimal("100.00"))
    assert initial == InventoryPosition.empty()
    assert r1.total_cost == Decimal("1000.00")
    assert r1.position.quantity == 10
    assert r1.position.carrying_value == Decimal("1000.00")
    assert r1.position.avg_unit_cost == Decimal("100.0000")

    r2 = apply_purchase_to_inventory(r1.position, purchase_qty=20, unit_cost=Decimal("130.00"))
    assert r2.total_cost == Decimal("2600.00")
    assert r2.position.quantity == 30
    assert r2.position.carrying_value == Decimal("3600.00")
    assert r2.position.avg_unit_cost == Decimal("120.0000")

    r3 = apply_purchase_to_inventory(r2.position, purchase_qty=3, unit_cost=Decimal("100.00"))
    assert r3.position.quantity == 33
    assert r3.position.carrying_value == Decimal("3900.00")
    assert r3.position.avg_unit_cost == Decimal("118.1818")


def test_zero_quantity_operations_do_not_rebase_cost_pool() -> None:
    p = apply_purchase_to_inventory(InventoryPosition.empty(), 1, Decimal("25.00")).position
    p = apply_purchase_to_inventory(p, 2, Decimal("23.75")).position
    # Partial depletion leaves pool (Q_pool=3, V_pool=72.50) with quantity=2, carrying_value=48.33
    p_partial = apply_sale_to_inventory(p, 1, Decimal("55.00")).position
    assert p_partial.cost_pool_qty == 3
    assert p_partial.quantity == 2

    # Zero-qty purchase, sale, and spoilage must preserve pool untouched
    z_buy = apply_purchase_to_inventory(p_partial, 0, Decimal("99.00"))
    assert z_buy.position == p_partial
    assert z_buy.total_cost == ZERO_MONEY

    z_sale = apply_sale_to_inventory(p_partial, 0, Decimal("55.00"))
    assert z_sale.position == p_partial
    assert z_sale.cogs == ZERO_MONEY

    z_spoil = apply_spoilage_to_inventory(p_partial, 0)
    assert z_spoil.position == p_partial
    assert z_spoil.spoilage_loss == ZERO_MONEY


def test_mandatory_f01_mixed_25_and_2375_exact_conservation_and_equity() -> None:
    """ADR-01/02/03 mandatory example: 1x25.00 + 1x23.75 = 48.75 (2 together vs 1+1)."""
    p = apply_purchase_to_inventory(InventoryPosition.empty(), 1, Decimal("25.00")).position
    p = apply_purchase_to_inventory(p, 1, Decimal("23.75")).position
    assert p.quantity == 2
    assert p.carrying_value == Decimal("48.75")
    assert p.avg_unit_cost == Decimal("24.3750")

    # Bulk sale of 2 units
    bulk = apply_sale_to_inventory(p, 2, Decimal("55.00"))
    assert bulk.cogs == Decimal("48.75")
    assert bulk.position == InventoryPosition.empty()

    # Split 1 + 1 sales
    s1 = apply_sale_to_inventory(p, 1, Decimal("55.00"))
    assert s1.cogs == Decimal("24.38")
    assert s1.position.quantity == 1
    assert s1.position.carrying_value == Decimal("24.37")

    # Exact Day 1 equity check right after Sale 1 (start cash 100.00)
    cash_s1 = Decimal("100.00") - Decimal("48.75") + Decimal("55.00")
    inv_s1 = calculate_inventory_value([s1.position])
    eq_s1 = calculate_business_equity(cash_s1, inv_s1)
    np_s1 = calculate_net_profit(s1.revenue, s1.cogs, ZERO_MONEY, ZERO_MONEY)
    assert eq_s1 == Decimal("130.62")
    assert np_s1 == Decimal("30.62")
    assert verify_daily_equity_invariants(
        prev_business_equity=Decimal("100.00"),
        curr_business_equity=eq_s1,
        prev_total_owner_wealth=Decimal("100.00"),
        curr_total_owner_wealth=eq_s1,
        net_profit=np_s1,
    )

    s2 = apply_sale_to_inventory(s1.position, 1, Decimal("55.00"))
    assert s2.cogs == Decimal("24.37")
    assert s1.cogs + s2.cogs == Decimal("48.75")
    assert s2.position == InventoryPosition.empty()


def test_partial_depletion_partition_independence_and_rebase_with_spoilage() -> None:
    """ADR-02 examples 2, 4, 5: partial sale 2 vs 1+1, rebase after partial sale, mixed spoilage."""
    p = apply_purchase_to_inventory(InventoryPosition.empty(), 1, Decimal("25.00")).position
    p = apply_purchase_to_inventory(p, 2, Decimal("23.75")).position
    assert p.carrying_value == Decimal("72.50")

    # Partial sale of 2 units (leaving 1): bulk 2 vs split 1+1 must match identically
    bulk2 = apply_sale_to_inventory(p, 2, Decimal("60.00"))
    split1 = apply_sale_to_inventory(p, 1, Decimal("60.00"))
    split2 = apply_sale_to_inventory(split1.position, 1, Decimal("60.00"))
    assert bulk2.cogs == Decimal("48.33")
    assert split1.cogs == Decimal("24.17")
    assert split2.cogs == Decimal("24.16")
    assert split1.cogs + split2.cogs == bulk2.cogs
    assert split2.position == bulk2.position
    assert split2.position.carrying_value == Decimal("24.17")

    # Rebase after partial sale (from split1: qty=2, carrying_value=48.33) + buy 2 x 26.00 = 52.00
    rebased = apply_purchase_to_inventory(split1.position, 2, Decimal("26.00"))
    assert rebased.position.quantity == 4
    assert rebased.position.carrying_value == Decimal("100.33")
    assert rebased.position.cost_pool_qty == 4
    assert rebased.position.cost_pool_value == Decimal("100.33")
    assert rebased.position.avg_unit_cost == Decimal("25.0825")

    # Mixed sale (bulk 2 vs split 1+1) followed by end-of-day spoilage (1 unit)
    b_sale = apply_sale_to_inventory(rebased.position, 2, Decimal("60.00"))
    b_spoil = apply_spoilage_to_inventory(b_sale.position, 1)
    b_final = apply_sale_to_inventory(b_spoil.position, 1, Decimal("60.00"))

    s_a1 = apply_sale_to_inventory(rebased.position, 1, Decimal("60.00"))
    s_a2 = apply_sale_to_inventory(s_a1.position, 1, Decimal("60.00"))
    s_spoil = apply_spoilage_to_inventory(s_a2.position, 1)

    assert s_a1.cogs + s_a2.cogs == b_sale.cogs == Decimal("50.17")
    assert s_spoil.spoilage_loss == b_spoil.spoilage_loss == Decimal("25.08")
    assert s_spoil.position == b_spoil.position
    assert b_final.cogs == Decimal("25.08")
    assert b_final.position == InventoryPosition.empty()
    # Exact historical conservation: 25.00 + 47.50 + 52.00 = 124.50
    assert (
        split1.cogs + b_sale.cogs + b_spoil.spoilage_loss + b_final.cogs
        == Decimal("124.50")
    )


def test_capacity_200_and_600_one_by_one_and_100_cycles_zero_drift() -> None:
    """ADR-02 examples 3 & 6: full Tier 1 (200) and Tier 2 (600) capacities + 100 repeated cycles."""
    for n_second in (199, 599):
        p = apply_purchase_to_inventory(InventoryPosition.empty(), 1, Decimal("25.00")).position
        p = apply_purchase_to_inventory(p, n_second, Decimal("23.75")).position
        expected = Decimal("25.00") + Decimal(n_second) * Decimal("23.75")
        assert p.carrying_value == expected
        total_cogs = ZERO_MONEY
        cur = p
        for _ in range(1 + n_second):
            res = apply_sale_to_inventory(cur, 1, Decimal("55.00"))
            total_cogs += res.cogs
            cur = res.position
        assert cur == InventoryPosition.empty()
        assert total_cogs == expected

    # 100 repeated cycles of (1x25.00 + 1x23.75 -> sell 1 + sell 1)
    tot_in = ZERO_MONEY
    tot_cogs = ZERO_MONEY
    cur = InventoryPosition.empty()
    for _ in range(100):
        r1 = apply_purchase_to_inventory(cur, 1, Decimal("25.00"))
        tot_in += r1.total_cost
        r2 = apply_purchase_to_inventory(r1.position, 1, Decimal("23.75"))
        tot_in += r2.total_cost
        s1 = apply_sale_to_inventory(r2.position, 1, Decimal("55.00"))
        s2 = apply_sale_to_inventory(s1.position, 1, Decimal("55.00"))
        tot_cogs += s1.cogs + s2.cogs
        cur = s2.position
    assert cur == InventoryPosition.empty()
    assert tot_in == Decimal("4875.00")
    assert tot_cogs == tot_in


def test_partial_and_full_sale_with_zero_tail_reset() -> None:
    """Updated for ADR-01/02: exact carrying value (30 units @ 1000.00 = 33.3333 MWAC)."""
    p = apply_purchase_to_inventory(InventoryPosition.empty(), 10, Decimal("33.33")).position
    p = apply_purchase_to_inventory(p, 20, Decimal("33.34")).position
    # Total carrying_value = 333.30 + 666.80 = 1000.10
    assert p.carrying_value == Decimal("1000.10")

    partial = apply_sale_to_inventory(p, sold_qty=10, unit_retail_price=Decimal("60.00"))
    assert partial.revenue == Decimal("600.00")
    assert partial.cogs == Decimal("333.37")
    assert partial.position.carrying_value == Decimal("666.73")

    full = apply_sale_to_inventory(partial.position, sold_qty=20, unit_retail_price=Decimal("60.00"))
    assert full.revenue == Decimal("1200.00")
    assert full.cogs == Decimal("666.73")
    assert partial.cogs + full.cogs == Decimal("1000.10")
    assert full.position == InventoryPosition.empty()
    assert calculate_inventory_value([full.position]) == ZERO_MONEY

    with pytest.raises(InvalidFinancialInputError):
        apply_sale_to_inventory(partial.position, sold_qty=21, unit_retail_price=Decimal("60.00"))
    with pytest.raises(InvalidFinancialInputError):
        apply_sale_to_inventory(partial.position, sold_qty=-1, unit_retail_price=Decimal("60.00"))
    with pytest.raises(InvalidFinancialInputError):
        apply_sale_to_inventory(partial.position, sold_qty=1, unit_retail_price=Decimal("0.00"))


def test_spoilage_non_cash_write_off_and_full_liquidation() -> None:
    pos = InventoryPosition.from_initial_stock(quantity=10, unit_cost=Decimal("45.50"))

    r0 = apply_spoilage_to_inventory(pos, spoiled_qty=0)
    assert r0.spoilage_loss == ZERO_MONEY
    assert r0.position == pos

    r1 = apply_spoilage_to_inventory(pos, spoiled_qty=3)
    assert r1.spoilage_loss == Decimal("136.50")
    assert r1.position.quantity == 7
    assert r1.position.carrying_value == Decimal("318.50")

    r2 = apply_spoilage_to_inventory(r1.position, spoiled_qty=7)
    assert r2.spoilage_loss == Decimal("318.50")
    assert r2.position == InventoryPosition.empty()

    with pytest.raises(InvalidFinancialInputError):
        apply_spoilage_to_inventory(r1.position, spoiled_qty=8)


def test_financial_model_section_4_reference_example() -> None:
    """Exact verification of architecture/FINANCIAL_MODEL.md §4 numerical walkthrough."""
    start_balances = OwnerBalances(
        business_cash_balance=Decimal("150000.00"),
        owner_wallet_balance=Decimal("0.00"),
        min_cash_reserve=Decimal("10000.00"),
    )
    prev_equity = calculate_business_equity(start_balances.business_cash_balance, ZERO_MONEY)
    prev_wealth = calculate_total_owner_wealth(
        start_balances.business_cash_balance, ZERO_MONEY, start_balances.owner_wallet_balance
    )
    assert prev_equity == Decimal("150000.00")
    assert prev_wealth == Decimal("150000.00")

    purchase = apply_purchase_to_inventory(
        InventoryPosition.empty(),
        purchase_qty=100,
        unit_cost=Decimal("80.00"),
    )
    assert purchase.total_cost == Decimal("8000.00")

    sale = apply_sale_to_inventory(
        purchase.position,
        sold_qty=60,
        unit_retail_price=Decimal("150.00"),
    )
    assert sale.revenue == Decimal("9000.00")
    assert sale.cogs == Decimal("4800.00")
    assert sale.gross_profit == Decimal("4200.00")

    opex = calculate_opex_total(Decimal("1500.00"), Decimal("1800.00"), Decimal("500.00"))
    assert opex == Decimal("3800.00")

    net_profit = calculate_net_profit(
        revenue=sale.revenue,
        cogs=sale.cogs,
        spoilage_loss=ZERO_MONEY,
        opex_total=opex,
    )
    assert net_profit == Decimal("400.00")

    cash_after_trade = calculate_business_cash_after(
        start_balances.business_cash_balance,
        sale.revenue - purchase.total_cost - opex,
    )
    assert cash_after_trade == Decimal("147200.00")

    balances_after_trade = OwnerBalances(
        business_cash_balance=cash_after_trade,
        owner_wallet_balance=Decimal("0.00"),
        min_cash_reserve=Decimal("10000.00"),
    )
    safe_limit = calculate_safe_withdrawable_amount(
        balances_after_trade.business_cash_balance,
        balances_after_trade.min_cash_reserve,
    )
    assert safe_limit == Decimal("137200.00")

    with pytest.raises(InsufficientFundsError):
        apply_owner_withdrawal(balances_after_trade, Decimal("150000.00"))
    with pytest.raises(ReserveViolationError):
        apply_owner_withdrawal(balances_after_trade, Decimal("140000.00"))
    with pytest.raises(InvalidFinancialInputError):
        apply_owner_withdrawal(balances_after_trade, Decimal("0.00"))
    with pytest.raises(InvalidFinancialInputError):
        apply_owner_withdrawal(balances_after_trade, Decimal("0.001"))
    with pytest.raises(InvalidFinancialInputError):
        apply_owner_withdrawal(balances_after_trade, Decimal("-500.00"))

    withdrawal = apply_owner_withdrawal(balances_after_trade, Decimal("20000.00"))
    assert balances_after_trade.business_cash_balance == Decimal("147200.00")
    assert withdrawal.balances.business_cash_balance == Decimal("127200.00")
    assert withdrawal.balances.owner_wallet_balance == Decimal("20000.00")
    assert withdrawal.business_cash_delta == Decimal("-20000.00")
    assert withdrawal.owner_wallet_delta == Decimal("20000.00")
    assert withdrawal.safe_withdrawable_after == Decimal("117200.00")
    assert withdrawal.operating_net_profit_affected is False

    inv_value = calculate_inventory_value([sale.position])
    assert inv_value == Decimal("3200.00")

    curr_equity = calculate_business_equity(withdrawal.balances.business_cash_balance, inv_value)
    curr_wealth = calculate_total_owner_wealth(
        withdrawal.balances.business_cash_balance,
        inv_value,
        withdrawal.balances.owner_wallet_balance,
    )
    assert curr_equity == Decimal("130400.00")
    assert curr_wealth == Decimal("150400.00")

    assert verify_daily_equity_invariants(
        prev_business_equity=prev_equity,
        curr_business_equity=curr_equity,
        prev_total_owner_wealth=prev_wealth,
        curr_total_owner_wealth=curr_wealth,
        net_profit=net_profit,
        capex_cash_out=ZERO_MONEY,
        owner_withdrawals_out=withdrawal.amount,
    )


def test_negative_business_cash_and_zero_reserve_edge_cases() -> None:
    assert calculate_safe_withdrawable_amount(Decimal("-500.00"), Decimal("10000.00")) == ZERO_MONEY
    assert calculate_safe_withdrawable_amount(Decimal("5000.00"), Decimal("10000.00")) == ZERO_MONEY
    assert calculate_safe_withdrawable_amount(Decimal("5000.00"), ZERO_MONEY) == Decimal("5000.00")

    zero_reserve = OwnerBalances(Decimal("5000.00"), Decimal("100.00"), ZERO_MONEY)
    res = apply_owner_withdrawal(zero_reserve, Decimal("5000.00"))
    assert res.balances.business_cash_balance == ZERO_MONEY
    assert res.balances.owner_wallet_balance == Decimal("5100.00")
    assert res.safe_withdrawable_after == ZERO_MONEY


def test_inventory_position_and_cumulative_pool_validation() -> None:
    assert InventoryPosition.from_initial_stock(0, Decimal("10.00")) == InventoryPosition.empty()
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition.from_initial_stock(5, Decimal("0.00"))

    # Empty position with any non-zero field rejected
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(quantity=0, carrying_value=Decimal("1.00"))
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(quantity=0, cost_pool_qty=1)
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(quantity=0, avg_unit_cost=Decimal("10.0000"))

    # Negative / inconsistent non-empty states rejected
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(quantity=-1)
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(10, Decimal("100.00"), 5, Decimal("100.00"), Decimal("10.0000"))
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(5, Decimal("120.00"), 10, Decimal("100.00"), Decimal("10.0000"))
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(1, Decimal("24.38"), 2, Decimal("48.75"), Decimal("24.3750"))
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(1, Decimal("24.37"), 2, Decimal("48.75"), Decimal("25.0000"))

    # cumulative_pool_allocation bounds
    with pytest.raises(InvalidFinancialInputError):
        cumulative_pool_allocation(0, 0, Decimal("10.00"))
    with pytest.raises(InvalidFinancialInputError):
        cumulative_pool_allocation(3, 2, Decimal("10.00"))

    pos = InventoryPosition.from_initial_stock(quantity=5, unit_cost=Decimal("20.00"))
    assert calculate_cogs(pos, 0) == ZERO_MONEY
    assert calculate_cogs(pos, 5) == Decimal("100.00")
    with pytest.raises(InvalidFinancialInputError):
        calculate_cogs(pos, 6)
    assert calculate_gross_profit(Decimal("150.00"), Decimal("100.00")) == Decimal("50.00")


def test_sub_cent_and_monetary_price_precision_r01() -> None:
    """R-01: reject sub-cent prices rounding to 0.00 and keep qty * unit_price == total."""
    # Sub-cent values rounding to 0.00 MUST be rejected everywhere
    for bad_price in (Decimal("0.001"), Decimal("0.004")):
        with pytest.raises(InvalidFinancialInputError):
            calculate_purchase_cost(1, bad_price)
        with pytest.raises(InvalidFinancialInputError):
            apply_purchase_to_inventory(InventoryPosition.empty(), 1, bad_price)
        with pytest.raises(InvalidFinancialInputError):
            InventoryPosition.from_initial_stock(1, bad_price)
        with pytest.raises(InvalidFinancialInputError):
            calculate_revenue(1, bad_price)
        with pytest.raises(InvalidFinancialInputError):
            apply_sale_to_inventory(InventoryPosition.from_initial_stock(1, Decimal("10.00")), 1, bad_price)
        with pytest.raises(InvalidFinancialInputError):
            calculate_discounted_unit_cost(bad_price, Decimal("0.0000"))

    # Values rounding HALF_UP to >= 0.01 must use quantized unit price consistently
    expected_cases = (
        (Decimal("0.005"), Decimal("0.01")),
        (Decimal("0.009"), Decimal("0.01")),
        (Decimal("10.004"), Decimal("10.00")),
        (Decimal("10.005"), Decimal("10.01")),
        (Decimal("10.006"), Decimal("10.01")),
    )
    for raw_price, exp_unit in expected_cases:
        qty = 10
        exp_total = q2(Decimal(qty) * exp_unit)

        assert calculate_purchase_cost(qty, raw_price) == exp_total
        pr = apply_purchase_to_inventory(InventoryPosition.empty(), qty, raw_price)
        assert pr.unit_cost == exp_unit
        assert pr.total_cost == exp_total
        assert Decimal(pr.purchased_qty) * pr.unit_cost == pr.total_cost
        assert pr.position.carrying_value == exp_total

        init_pos = InventoryPosition.from_initial_stock(qty, raw_price)
        assert init_pos == pr.position

        assert calculate_revenue(qty, raw_price) == exp_total
        sr = apply_sale_to_inventory(pr.position, qty, raw_price)
        assert sr.unit_retail_price == exp_unit
        assert sr.revenue == exp_total
        assert Decimal(sr.sold_qty) * sr.unit_retail_price == sr.revenue
        assert sr.position == InventoryPosition.empty()


def test_inventory_position_rejects_nonempty_zero_value_r04() -> None:
    """R-04: positive quantity cannot have zero carrying_value or zero cost_pool_value."""
    # Valid empty state preserved
    empty = InventoryPosition.empty()
    assert empty.quantity == 0 and empty.carrying_value == ZERO_MONEY

    # Nonempty zero-value positions must be rejected
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(
            quantity=5,
            carrying_value=Decimal("0.00"),
            cost_pool_qty=5,
            cost_pool_value=Decimal("0.00"),
            avg_unit_cost=Decimal("0.0000"),
        )
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(
            quantity=1,
            carrying_value=Decimal("0.00"),
            cost_pool_qty=2,
            cost_pool_value=Decimal("0.01"),
            avg_unit_cost=Decimal("0.0050"),
        )
    with pytest.raises(InvalidFinancialInputError):
        InventoryPosition(
            quantity=1,
            carrying_value=Decimal("-1.00"),
            cost_pool_qty=1,
            cost_pool_value=Decimal("10.00"),
            avg_unit_cost=Decimal("10.0000"),
        )
