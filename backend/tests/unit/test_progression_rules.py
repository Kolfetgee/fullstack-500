from decimal import ROUND_FLOOR, Decimal, Inexact, Rounded, localcontext

import pytest

from app.domain.progression_rules import (
    MAX_TOTAL_WHOLESALE_DISCOUNT,
    StoreTierSpec,
    calculate_network_discount_bonus,
    calculate_total_wholesale_discount,
    evaluate_game_outcome,
    evaluate_open_new_store,
    evaluate_store_upgrade,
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

TIER_3_POST_MVP = StoreTierSpec(
    tier=3,
    code="SUPERMARKET",
    name="Супермаркет",
    upgrade_cost=Decimal("500000.00"),
    open_new_cost=Decimal("600000.00"),
    min_reputation_required=Decimal("75.00"),
    min_day_required=20,
    storage_capacity=2000,
    max_sku_slots=24,
    foot_traffic_mult=Decimal("4.0000"),
    wholesale_discount_rate=Decimal("0.1000"),
)


def test_store_upgrade_allowed_at_exact_boundaries() -> None:
    ev = evaluate_store_upgrade(
        game_status="ACTIVE",
        current_day=5,
        business_cash_balance=Decimal("120000.00"),
        store_is_active=True,
        current_tier=TIER_1,
        target_tier=TIER_2,
        store_reputation=Decimal("55.00"),
    )
    assert ev.allowed is True
    assert ev.refusals == ()
    assert ev.cash_shortfall == Decimal("0.00")
    assert ev.unlocked_storage_capacity == 600
    assert ev.unlocked_max_sku_slots == 12
    assert ev.unlocked_wholesale_discount_rate == Decimal("0.0500")


def test_store_upgrade_refusal_reasons_for_funds_day_reputation_and_transitions() -> None:
    ev = evaluate_store_upgrade(
        game_status="ARCHIVED",
        current_day=4,
        business_cash_balance=Decimal("119999.99"),
        store_is_active=False,
        current_tier=TIER_1,
        target_tier=TIER_2,
        store_reputation=Decimal("54.99"),
    )
    codes = {r.code for r in ev.refusals}
    assert ev.allowed is False
    assert ev.cash_shortfall == Decimal("0.01")
    assert codes == {
        "GAME_NOT_ACTIVE",
        "STORE_INACTIVE",
        "MIN_DAY_NOT_MET",
        "MIN_REPUTATION_NOT_MET",
        "INSUFFICIENT_FUNDS",
    }

    ev_same = evaluate_store_upgrade(
        game_status="ACTIVE",
        current_day=10,
        business_cash_balance=Decimal("500000.00"),
        store_is_active=True,
        current_tier=TIER_2,
        target_tier=TIER_2,
        store_reputation=Decimal("80.00"),
    )
    assert not ev_same.allowed
    assert {r.code for r in ev_same.refusals} == {"INVALID_TIER_TRANSITION"}

    ev_t3 = evaluate_store_upgrade(
        game_status="ACTIVE",
        current_day=25,
        business_cash_balance=Decimal("900000.00"),
        store_is_active=True,
        current_tier=TIER_2,
        target_tier=TIER_3_POST_MVP,
        store_reputation=Decimal("90.00"),
    )
    assert not ev_t3.allowed
    assert {r.code for r in ev_t3.refusals} == {"INVALID_TIER_TRANSITION"}


def test_open_additional_store_eligibility_and_refusals() -> None:
    ev_ok = evaluate_open_new_store(
        game_status="ACTIVE",
        business_cash_balance=Decimal("100000.00"),
        active_stores_count=1,
        has_tier2_store=True,
        avg_reputation=Decimal("60.00"),
        target_tier=TIER_1,
    )
    assert ev_ok.allowed is True
    assert ev_ok.projected_active_stores == 2
    assert ev_ok.projected_network_discount_bonus == Decimal("0.0300")

    ev_blocked = evaluate_open_new_store(
        game_status="BANKRUPT",
        business_cash_balance=Decimal("99999.99"),
        active_stores_count=3,
        has_tier2_store=False,
        avg_reputation=Decimal("59.99"),
        target_tier=TIER_3_POST_MVP,
    )
    assert ev_blocked.allowed is False
    assert {r.code for r in ev_blocked.refusals} == {
        "GAME_NOT_ACTIVE",
        "INVALID_TARGET_TIER",
        "MAX_STORES_REACHED",
        "TIER2_STORE_REQUIRED",
        "MIN_REPUTATION_NOT_MET",
        "INSUFFICIENT_FUNDS",
    }


def test_contradictory_aggregated_states_rejected_f13() -> None:
    """ADR-06 / M1-F13: zero active stores cannot simultaneously have a Tier 2 store."""
    with pytest.raises(ValueError, match="Contradictory network state"):
        evaluate_open_new_store(
            game_status="ACTIVE",
            business_cash_balance=Decimal("100000.00"),
            active_stores_count=0,
            has_tier2_store=True,
            avg_reputation=Decimal("60.00"),
            target_tier=TIER_1,
        )
    with pytest.raises(ValueError, match="Contradictory network state"):
        evaluate_game_outcome(
            business_equity=Decimal("100000.00"),
            total_owner_wealth=Decimal("100000.00"),
            consecutive_negative_cash_days=0,
            consecutive_profitable_days=0,
            active_stores_count=0,
            has_tier2_store=True,
            avg_reputation=Decimal("60.00"),
        )
    with pytest.raises(ValueError):
        evaluate_open_new_store(
            game_status="ACTIVE",
            business_cash_balance=Decimal("100000.00"),
            active_stores_count=-1,
            has_tier2_store=False,
            avg_reputation=Decimal("60.00"),
            target_tier=TIER_1,
        )
    with pytest.raises(ValueError):
        evaluate_open_new_store(
            game_status="ACTIVE",
            business_cash_balance=Decimal("100000.00"),
            active_stores_count=1,
            has_tier2_store=True,
            avg_reputation=Decimal("105.00"),
            target_tier=TIER_1,
        )
    with pytest.raises(ValueError):
        evaluate_store_upgrade(
            game_status="ACTIVE",
            current_day=0,
            business_cash_balance=Decimal("120000.00"),
            store_is_active=True,
            current_tier=TIER_1,
            target_tier=TIER_2,
            store_reputation=Decimal("55.00"),
        )
    with pytest.raises(ValueError):
        evaluate_store_upgrade(
            game_status="ACTIVE",
            current_day=5,
            business_cash_balance=Decimal("120000.00"),
            store_is_active=True,
            current_tier=TIER_1,
            target_tier=TIER_2,
            store_reputation=Decimal("-1.00"),
        )
    with pytest.raises(ValueError):
        evaluate_game_outcome(
            business_equity=Decimal("100.00"),
            total_owner_wealth=Decimal("100.00"),
            consecutive_negative_cash_days=-1,
            consecutive_profitable_days=0,
            active_stores_count=1,
            has_tier2_store=False,
            avg_reputation=Decimal("50.00"),
        )
    with pytest.raises(ValueError):
        evaluate_game_outcome(
            business_equity=Decimal("100.00"),
            total_owner_wealth=Decimal("100.00"),
            consecutive_negative_cash_days=0,
            consecutive_profitable_days=0,
            active_stores_count=1,
            has_tier2_store=False,
            avg_reputation=Decimal("101.00"),
        )


def test_tier_spec_and_discount_validation_guards() -> None:
    with pytest.raises(ValueError):
        StoreTierSpec(0, "X", "X", Decimal("0"), Decimal("0"), Decimal("0"), 1, 10, 1, Decimal("1"), Decimal("0"))
    with pytest.raises(ValueError):
        StoreTierSpec(1, "X", "X", Decimal("-1"), Decimal("0"), Decimal("0"), 1, 10, 1, Decimal("1"), Decimal("0"))
    with pytest.raises(ValueError):
        StoreTierSpec(1, "X", "X", Decimal("0"), Decimal("0"), Decimal("0"), 1, 10, 1, Decimal("1"), Decimal("0.5"))
    with pytest.raises(TypeError):
        calculate_network_discount_bonus(True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        calculate_network_discount_bonus(-1)
    with pytest.raises(ValueError):
        calculate_total_wholesale_discount(Decimal("0.5"), 1)
    with pytest.raises(TypeError):
        calculate_total_wholesale_discount(0.05, 1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        calculate_total_wholesale_discount(Decimal("NaN"), 1)


def test_network_wholesale_discounts_and_cap() -> None:
    assert calculate_network_discount_bonus(1) == Decimal("0.0000")
    assert calculate_network_discount_bonus(2) == Decimal("0.0300")
    assert calculate_network_discount_bonus(3) == Decimal("0.0500")
    assert calculate_total_wholesale_discount(Decimal("0.0500"), 2) == Decimal("0.0800")
    assert calculate_total_wholesale_discount(Decimal("0.0500"), 3) == Decimal("0.1000")
    assert calculate_total_wholesale_discount(Decimal("0.1200"), 3) == MAX_TOTAL_WHOLESALE_DISCOUNT


def test_game_outcome_victory_bankruptcy_and_active() -> None:
    won = evaluate_game_outcome(
        business_equity=Decimal("800000.00"),
        total_owner_wealth=Decimal("1000000.00"),
        consecutive_negative_cash_days=0,
        consecutive_profitable_days=5,
        active_stores_count=3,
        has_tier2_store=True,
        avg_reputation=Decimal("70.00"),
    )
    assert won.status == "WON"

    bankrupt_eq = evaluate_game_outcome(
        business_equity=Decimal("-0.01"),
        total_owner_wealth=Decimal("500000.00"),
        consecutive_negative_cash_days=0,
        consecutive_profitable_days=10,
        active_stores_count=3,
        has_tier2_store=True,
        avg_reputation=Decimal("80.00"),
    )
    assert bankrupt_eq.status == "BANKRUPT"
    assert bankrupt_eq.reason == "NEGATIVE_BUSINESS_EQUITY"

    bankrupt_cash = evaluate_game_outcome(
        business_equity=Decimal("10000.00"),
        total_owner_wealth=Decimal("10000.00"),
        consecutive_negative_cash_days=3,
        consecutive_profitable_days=0,
        active_stores_count=1,
        has_tier2_store=False,
        avg_reputation=Decimal("40.00"),
    )
    assert bankrupt_cash.status == "BANKRUPT"
    assert bankrupt_cash.reason == "CONSECUTIVE_NEGATIVE_CASH_DAYS"

    active = evaluate_game_outcome(
        business_equity=Decimal("200000.00"),
        total_owner_wealth=Decimal("1200000.00"),
        consecutive_negative_cash_days=0,
        consecutive_profitable_days=4,
        active_stores_count=3,
        has_tier2_store=True,
        avg_reputation=Decimal("75.00"),
    )
    assert active.status == "ACTIVE"


def test_progression_rules_independent_of_hostile_decimal_context_r03() -> None:
    """R-03: hostile external Decimal contexts (prec=2, prec=4, ROUND_FLOOR, traps) do not alter results."""
    normal_disc = calculate_total_wholesale_discount(Decimal("0.0525"), 2)
    assert normal_disc == Decimal("0.0825")

    normal_upgrade = evaluate_store_upgrade(
        game_status="ACTIVE",
        current_day=5,
        business_cash_balance=Decimal("100.55"),
        store_is_active=True,
        current_tier=TIER_1,
        target_tier=TIER_2,
        store_reputation=Decimal("55.00"),
    )
    assert normal_upgrade.cash_shortfall == Decimal("119899.45")

    normal_open = evaluate_open_new_store(
        game_status="ACTIVE",
        business_cash_balance=Decimal("100.55"),
        active_stores_count=1,
        has_tier2_store=True,
        avg_reputation=Decimal("65.00"),
        target_tier=TIER_2,
    )
    assert normal_open.cash_shortfall == Decimal("219899.45")

    for prec in (2, 4):
        with localcontext() as ctx:
            ctx.prec = prec
            ctx.rounding = ROUND_FLOOR
            ctx.traps[Inexact] = True
            ctx.traps[Rounded] = True

            assert calculate_total_wholesale_discount(Decimal("0.0525"), 2) == normal_disc
            assert (
                evaluate_store_upgrade(
                    game_status="ACTIVE",
                    current_day=5,
                    business_cash_balance=Decimal("100.55"),
                    store_is_active=True,
                    current_tier=TIER_1,
                    target_tier=TIER_2,
                    store_reputation=Decimal("55.00"),
                )
                == normal_upgrade
            )
            assert (
                evaluate_open_new_store(
                    game_status="ACTIVE",
                    business_cash_balance=Decimal("100.55"),
                    active_stores_count=1,
                    has_tier2_store=True,
                    avg_reputation=Decimal("65.00"),
                    target_tier=TIER_2,
                )
                == normal_open
            )


def test_game_outcome_rejects_wealth_less_than_equity_r06() -> None:
    """R-06: total_owner_wealth < business_equity is impossible since OwnerWallet >= 0."""
    with pytest.raises(ValueError, match="total_owner_wealth"):
        evaluate_game_outcome(
            business_equity=Decimal("500000.00"),
            total_owner_wealth=Decimal("100000.00"),
            consecutive_negative_cash_days=0,
            consecutive_profitable_days=0,
            active_stores_count=1,
            has_tier2_store=False,
            avg_reputation=Decimal("50.00"),
        )
    with pytest.raises(ValueError, match="total_owner_wealth"):
        evaluate_game_outcome(
            business_equity=Decimal("-10.00"),
            total_owner_wealth=Decimal("-10.01"),
            consecutive_negative_cash_days=0,
            consecutive_profitable_days=0,
            active_stores_count=1,
            has_tier2_store=False,
            avg_reputation=Decimal("50.00"),
        )
    # Boundary total_owner_wealth == business_equity (OwnerWallet == 0.00) remains valid
    eq_zero_wallet = evaluate_game_outcome(
        business_equity=Decimal("1000000.00"),
        total_owner_wealth=Decimal("1000000.00"),
        consecutive_negative_cash_days=0,
        consecutive_profitable_days=5,
        active_stores_count=3,
        has_tier2_store=True,
        avg_reputation=Decimal("70.00"),
    )
    assert eq_zero_wallet.status == "WON"
