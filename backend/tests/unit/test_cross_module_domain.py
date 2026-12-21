"""Cross-module pure domain simulation tests (v1.2.2 FROZEN / ADR-01..07).

Preserves 14-day and 30-day scenarios and extends them with:
- Mixed purchase prices and changing wholesale discounts (0% -> 5% on Tier 2 upgrade).
- Actual Tier 1 -> Tier 2 upgrade execution with CapEx accounting.
- Partial depletion, repeated restocking, spoilage, owner withdrawals, and adaptive reset.
- Exact 0.00 daily equity & wealth reconciliation and demand conservation on every day.
- Deterministic dual 30-day replay and explicit 7-day >= 100 baskets verification.
"""

from decimal import Decimal

from app.domain.basket_generator import generate_customer_baskets
from app.domain.demand_engine import (
    DEMAND_INDEX_DEFAULT,
    DEMAND_INDEX_MAX,
    DEMAND_INDEX_MIN,
    REPUTATION_MAX,
    REPUTATION_MIN,
    SkuDemandInput,
    StoreDemandContext,
    evaluate_store_daily_demand,
    reset_adaptive_state,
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
    calculate_discounted_unit_cost,
    calculate_inventory_value,
    calculate_net_profit,
    calculate_opex_total,
    calculate_safe_withdrawable_amount,
    calculate_total_owner_wealth,
    q2,
    verify_daily_equity_invariants,
)
from app.domain.progression_rules import (
    StoreTierSpec,
    calculate_total_wholesale_discount,
    evaluate_game_outcome,
    evaluate_store_upgrade,
)

CATALOG_T1 = (
    (1, "BEVERAGES", Decimal("25.00"), Decimal("55.00"), Decimal("22.00"), Decimal("1.100"), Decimal("0.00"), Decimal("1.150")),
    (2, "BEVERAGES", Decimal("40.00"), Decimal("85.00"), Decimal("16.00"), Decimal("1.300"), Decimal("0.00"), Decimal("1.250")),
    (3, "BAKERY", Decimal("30.00"), Decimal("65.00"), Decimal("20.00"), Decimal("0.950"), Decimal("0.15"), Decimal("1.100")),
    (4, "BAKERY", Decimal("28.00"), Decimal("60.00"), Decimal("18.00"), Decimal("1.200"), Decimal("0.20"), Decimal("1.200")),
    (5, "SNACKS", Decimal("55.00"), Decimal("120.00"), Decimal("14.00"), Decimal("1.350"), Decimal("0.00"), Decimal("1.300")),
    (6, "SNACKS", Decimal("45.00"), Decimal("95.00"), Decimal("15.00"), Decimal("1.250"), Decimal("0.00"), Decimal("1.200")),
)

TIER_1 = StoreTierSpec(
    tier=1,
    code="STALL",
    name="Ларёк",
    upgrade_cost=Decimal("0.00"),
    open_new_cost=Decimal("100000.00"),
    min_reputation_required=Decimal("0.00"),
    min_day_required=1,
    storage_capacity=200,
    max_sku_slots=6,
    foot_traffic_mult=Decimal("1.0000"),
    wholesale_discount_rate=Decimal("0.0000"),
)

TIER_2 = StoreTierSpec(
    tier=2,
    code="SHOP",
    name="Магазин",
    upgrade_cost=Decimal("120000.00"),
    open_new_cost=Decimal("220000.00"),
    min_reputation_required=Decimal("55.00"),
    min_day_required=5,
    storage_capacity=600,
    max_sku_slots=12,
    foot_traffic_mult=Decimal("2.2000"),
    wholesale_discount_rate=Decimal("0.0500"),
)


def _run_pure_domain_simulation(
    seed: int,
    days: int,
    *,
    reset_on_day: int | None = None,
    perform_upgrade: bool = False,
) -> dict:
    balances = OwnerBalances(
        business_cash_balance=Decimal("150000.00"),
        owner_wallet_balance=ZERO_MONEY,
        min_cash_reserve=Decimal("10000.00"),
    )
    reputation = Decimal("50.00")
    current_tier = TIER_1
    positions: dict[int, InventoryPosition] = {
        row[0]: InventoryPosition.empty() for row in CATALOG_T1
    }
    demand_indices: dict[int, Decimal] = {row[0]: DEMAND_INDEX_DEFAULT for row in CATALOG_T1}
    ref_prices: dict[int, Decimal] = {row[0]: row[3] for row in CATALOG_T1}
    stockout_streaks: dict[int, int] = {row[0]: 0 for row in CATALOG_T1}

    total_baskets = 0
    first_7_days_baskets = 0
    upgrade_unlocked_day: int | None = None
    upgraded_on_day: int | None = None
    consecutive_neg_cash = 0
    consecutive_prof = 0
    day_snapshots: list[tuple] = []

    for day in range(1, days + 1):
        prev_inv = calculate_inventory_value(positions.values())
        prev_equity = calculate_business_equity(balances.business_cash_balance, prev_inv)
        prev_wealth = calculate_total_owner_wealth(
            balances.business_cash_balance, prev_inv, balances.owner_wallet_balance
        )

        # Dynamic wholesale discount (0% on Tier 1, 5% after Tier 2 upgrade -> mixed MWAC!)
        discount_rate = calculate_total_wholesale_discount(
            current_tier.wholesale_discount_rate, active_stores_count=1
        )
        target_stock = 30 if current_tier.tier == 1 else 70

        purchase_cash_out = ZERO_MONEY
        for pid, _cat, base_buy_price, *_rest in CATALOG_T1:
            pos = positions[pid]
            if pos.quantity < target_stock // 2 + 5:
                buy_qty = target_stock - pos.quantity
                unit_buy = calculate_discounted_unit_cost(base_buy_price, discount_rate)
                pr = apply_purchase_to_inventory(pos, buy_qty, unit_buy)
                positions[pid] = pr.position
                purchase_cash_out = q2(purchase_cash_out + pr.total_cost)

        store_ctx = StoreDemandContext(
            store_id="store-01",
            foot_traffic_mult=current_tier.foot_traffic_mult,
            location_traffic_mult=Decimal("1.0000"),
            price_sensitivity_mult=Decimal("1.0000"),
            reputation=reputation,
        )
        sku_inputs = [
            SkuDemandInput(
                product_id=pid,
                category=cat,
                base_daily_demand=base_d,
                base_market_price=mkt_p,
                price_elasticity=elast,
                weekend_demand_mult=wk_m,
                retail_price=mkt_p,
                perceived_ref_price=ref_prices[pid],
                demand_index=demand_indices[pid],
                stock_quantity=positions[pid].quantity,
                consecutive_stockout_days=stockout_streaks[pid],
            )
            for pid, cat, _bp, mkt_p, base_d, elast, _sp, wk_m in CATALOG_T1
        ]
        demand_res = evaluate_store_daily_demand(
            seed=seed, day=day, store=store_ctx, skus=sku_inputs
        )
        # ADR-05 demand conservation on every simulated day
        assert (
            demand_res.total_primary_demand_qty
            == demand_res.total_sold_qty + demand_res.total_final_lost_demand_qty
        )
        assert demand_res.total_spillover_out_qty == demand_res.total_spillover_in_qty

        basket_res = generate_customer_baskets(
            seed=seed, day=day, store_id="store-01", sku_outcomes=demand_res.sku_outcomes
        )
        total_baskets += basket_res.total_baskets
        if day <= 7:
            first_7_days_baskets += basket_res.total_baskets
        assert basket_res.total_units_in_baskets == demand_res.total_sold_qty

        # Apply basket-by-basket sales and verify exact partition independence vs bulk daily sale
        day_revenue = ZERO_MONEY
        day_cogs = ZERO_MONEY
        price_by_pid = {row[0]: row[3] for row in CATALOG_T1}
        pre_sale_positions = dict(positions)
        for basket in basket_res.baskets:
            for item in basket.items:
                sale_res = apply_sale_to_inventory(
                    positions[item.product_id],
                    sold_qty=item.quantity,
                    unit_retail_price=price_by_pid[item.product_id],
                )
                positions[item.product_id] = sale_res.position
                day_revenue = q2(day_revenue + sale_res.revenue)
                day_cogs = q2(day_cogs + sale_res.cogs)

        # Verify total basket COGS == bulk daily COGS (ADR-02 partition independence!)
        bulk_day_cogs = ZERO_MONEY
        for out in demand_res.sku_outcomes:
            if out.sold_qty > 0:
                bulk_res = apply_sale_to_inventory(
                    pre_sale_positions[out.product_id],
                    sold_qty=out.sold_qty,
                    unit_retail_price=price_by_pid[out.product_id],
                )
                bulk_day_cogs = q2(bulk_day_cogs + bulk_res.cogs)
                assert bulk_res.position == positions[out.product_id]
        assert day_cogs == bulk_day_cogs

        day_spoilage = ZERO_MONEY
        for pid, _cat, _bp, _mp, _bd, _el, spoil_rate, _wk in CATALOG_T1:
            if spoil_rate > ZERO_MONEY and positions[pid].quantity > 0:
                spoiled_qty = int(Decimal(positions[pid].quantity) * spoil_rate)
                if spoiled_qty > 0:
                    sp_res = apply_spoilage_to_inventory(positions[pid], spoiled_qty)
                    positions[pid] = sp_res.position
                    day_spoilage = q2(day_spoilage + sp_res.spoilage_loss)

        if current_tier.tier == 1:
            opex = calculate_opex_total(Decimal("1500.00"), Decimal("1800.00"), Decimal("500.00"))
        else:
            opex = calculate_opex_total(Decimal("4000.00"), Decimal("4200.00"), Decimal("1300.00"))
        net_profit = calculate_net_profit(day_revenue, day_cogs, day_spoilage, opex)

        cash_after_ops = calculate_business_cash_after(
            balances.business_cash_balance, day_revenue - purchase_cash_out - opex
        )
        balances = OwnerBalances(
            business_cash_balance=cash_after_ops,
            owner_wallet_balance=balances.owner_wallet_balance,
            min_cash_reserve=balances.min_cash_reserve,
        )

        # Check/perform actual Tier 1 -> Tier 2 upgrade (CapEx)
        capex_out = ZERO_MONEY
        if current_tier.tier == 1:
            upg = evaluate_store_upgrade(
                game_status="ACTIVE",
                current_day=day,
                business_cash_balance=balances.business_cash_balance,
                store_is_active=True,
                current_tier=TIER_1,
                target_tier=TIER_2,
                store_reputation=demand_res.reputation_after,
            )
            if upg.allowed:
                if upgrade_unlocked_day is None:
                    upgrade_unlocked_day = day
                if perform_upgrade and balances.business_cash_balance >= Decimal("135000.00"):
                    capex_out = TIER_2.upgrade_cost
                    balances = OwnerBalances(
                        business_cash_balance=calculate_business_cash_after(
                            balances.business_cash_balance, -capex_out
                        ),
                        owner_wallet_balance=balances.owner_wallet_balance,
                        min_cash_reserve=balances.min_cash_reserve,
                    )
                    current_tier = TIER_2
                    upgraded_on_day = day

        wd_amount = ZERO_MONEY
        if day % 7 == 0:
            safe = calculate_safe_withdrawable_amount(
                balances.business_cash_balance, balances.min_cash_reserve
            )
            if safe >= Decimal("2000.00"):
                wd_res = apply_owner_withdrawal(balances, Decimal("2000.00"))
                balances = wd_res.balances
                wd_amount = wd_res.amount

        reputation = demand_res.reputation_after
        assert REPUTATION_MIN <= reputation <= REPUTATION_MAX
        for outcome in demand_res.sku_outcomes:
            nxt = outcome.next_state
            assert DEMAND_INDEX_MIN <= nxt.demand_index <= DEMAND_INDEX_MAX
            demand_indices[nxt.product_id] = nxt.demand_index
            ref_prices[nxt.product_id] = nxt.perceived_ref_price
            stockout_streaks[nxt.product_id] = nxt.consecutive_stockout_days

        if reset_on_day == day:
            reset_res = reset_adaptive_state(
                store_id="store-01",
                current_reputation=reputation,
                skus=sku_inputs,
                scope="STORE",
                reset_reputation=False,
            )
            for st in reset_res.updated_states:
                demand_indices[st.product_id] = st.demand_index
                ref_prices[st.product_id] = st.perceived_ref_price
                stockout_streaks[st.product_id] = st.consecutive_stockout_days

        # Exact 0.00 financial conservation and daily equity invariants (ADR-01/02/03)
        curr_inv = calculate_inventory_value(positions.values())
        assert q2(prev_inv + purchase_cash_out) == q2(curr_inv + day_cogs + day_spoilage)

        curr_equity = calculate_business_equity(balances.business_cash_balance, curr_inv)
        curr_wealth = calculate_total_owner_wealth(
            balances.business_cash_balance, curr_inv, balances.owner_wallet_balance
        )
        assert verify_daily_equity_invariants(
            prev_business_equity=prev_equity,
            curr_business_equity=curr_equity,
            prev_total_owner_wealth=prev_wealth,
            curr_total_owner_wealth=curr_wealth,
            net_profit=net_profit,
            capex_cash_out=capex_out,
            owner_withdrawals_out=wd_amount,
        )

        consecutive_neg_cash = consecutive_neg_cash + 1 if balances.business_cash_balance < ZERO_MONEY else 0
        consecutive_prof = consecutive_prof + 1 if net_profit > ZERO_MONEY else 0

        outcome_ev = evaluate_game_outcome(
            business_equity=curr_equity,
            total_owner_wealth=curr_wealth,
            consecutive_negative_cash_days=consecutive_neg_cash,
            consecutive_profitable_days=consecutive_prof,
            active_stores_count=1,
            has_tier2_store=(current_tier.tier >= 2),
            avg_reputation=reputation,
        )
        assert outcome_ev.status == "ACTIVE"

        day_snapshots.append(
            (day, balances.business_cash_balance, balances.owner_wallet_balance, curr_inv, reputation, current_tier.tier)
        )

    return {
        "total_baskets": total_baskets,
        "first_7_days_baskets": first_7_days_baskets,
        "upgrade_unlocked_day": upgrade_unlocked_day,
        "upgraded_on_day": upgraded_on_day,
        "final_balances": balances,
        "final_reputation": reputation,
        "snapshots": day_snapshots,
    }


def test_cross_module_14_day_simulation_is_reproducible_and_invariant_safe() -> None:
    run_a = _run_pure_domain_simulation(seed=20261218, days=14)
    run_b = _run_pure_domain_simulation(seed=20261218, days=14)

    assert run_a == run_b
    assert run_a["first_7_days_baskets"] >= 100
    assert run_a["total_baskets"] >= 200
    assert run_a["upgrade_unlocked_day"] is not None
    assert run_a["upgrade_unlocked_day"] >= 5
    assert run_a["final_balances"].owner_wallet_balance == Decimal("4000.00")


def test_cross_module_30_day_simulation_with_upgrade_mixed_discounts_and_reset_replay() -> None:
    """M1-F15: 30-day replay with actual Tier 2 upgrade, 5% discount change, and Day 15 reset."""
    run_a = _run_pure_domain_simulation(seed=98765, days=30, reset_on_day=15, perform_upgrade=True)
    run_b = _run_pure_domain_simulation(seed=98765, days=30, reset_on_day=15, perform_upgrade=True)

    assert run_a == run_b
    assert run_a["first_7_days_baskets"] >= 100
    assert run_a["upgraded_on_day"] is not None
    assert run_a["total_baskets"] >= 500
    assert REPUTATION_MIN <= run_a["final_reputation"] <= REPUTATION_MAX
