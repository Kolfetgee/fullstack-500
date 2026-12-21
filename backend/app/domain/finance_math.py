"""Pure deterministic financial mathematics for FULLSTACK-500 (Architecture v1.2.2 FROZEN).

Implements accepted ADR-01, ADR-02, and ADR-03:
- Authoritative inventory `carrying_value` (NUMERIC(14,2)) with stable cost pool
  (`cost_pool_qty`, `cost_pool_value`) and cached display MWAC (`avg_unit_cost`, NUMERIC(14,4)).
- Exact integer-cent cumulative allocation `F(d) = floor((2*C_pool*d + Q_pool) / (2*Q_pool)) / 100`
  guaranteeing zero-drift conservation (`Opening + Purchases == Closing + COGS + Spoilage`)
  and partition independence across arbitrary basket splits (partial and complete depletion).
- PostgreSQL persistence bounds enforced (`NUMERIC(14,2)` and `NUMERIC(14,4)`).
- Isolated deterministic `Decimal` calculation context (`prec=28`, `ROUND_HALF_UP`).
- Strictly pure: no DB, no HTTP, no input mutation, `float` and `bool` rejected.
"""

from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from decimal import (
    ROUND_HALF_UP,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

MONEY_QUANT = Decimal("0.01")
COST_QUANT = Decimal("0.0001")
MONEY_ROUNDING = ROUND_HALF_UP
INTERNAL_DECIMAL_PREC = 28

ZERO_MONEY = Decimal("0.00")
ZERO_COST = Decimal("0.0000")
MAX_DISCOUNT_RATE_EXCLUSIVE = Decimal("0.5000")

# PostgreSQL NUMERIC(14,2) and NUMERIC(14,4) persistence limits (ADR-03 / M1-F08)
MAX_NUMERIC_14_2 = Decimal("999999999999.99")
MIN_NUMERIC_14_2 = -MAX_NUMERIC_14_2
MAX_NUMERIC_14_4 = Decimal("9999999999.9999")
MIN_NUMERIC_14_4 = -MAX_NUMERIC_14_4


class FinanceDomainError(ValueError):
    """Base error for pure financial domain validation and rule violations."""


class InvalidFinancialInputError(FinanceDomainError):
    """Raised when an input is non-finite, out-of-range, overflows NUMERIC, or violates invariants."""


class InsufficientFundsError(FinanceDomainError):
    """Raised when business cash is insufficient for a requested disbursement."""


class ReserveViolationError(FinanceDomainError):
    """Raised when a withdrawal exceeds `safe_withdrawable_amount = max(0, cash - reserve)`."""


# localcontext always clones this template. Values, flags and traps cannot leak
# between calls, even if a caller changes its active context during settlement.
_TEMPLATE = Context(
    prec=INTERNAL_DECIMAL_PREC,
    rounding=MONEY_ROUNDING,
    traps=[InvalidOperation, DivisionByZero, Overflow],
)

def decimal_context() -> AbstractContextManager[Context]:
    """Isolate all arithmetic using a fresh copy of the ADR-03 context."""
    return localcontext(_TEMPLATE)


def _require_decimal(value: Decimal, name: str) -> Decimal:
    if isinstance(value, bool) or isinstance(value, float) or not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal (float/bool are prohibited)")
    if not value.is_finite():
        raise InvalidFinancialInputError(f"{name} must be a finite Decimal")
    return value


def _require_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int (bool is prohibited)")
    return value


def _require_non_negative_decimal(value: Decimal, name: str) -> Decimal:
    dec = _require_decimal(value, name)
    if dec < Decimal("0"):
        raise InvalidFinancialInputError(f"{name} must be >= 0")
    return dec


def _require_positive_decimal(value: Decimal, name: str) -> Decimal:
    dec = _require_decimal(value, name)
    if dec <= Decimal("0"):
        raise InvalidFinancialInputError(f"{name} must be > 0")
    return dec


def _require_positive_money(value: Decimal, name: str) -> Decimal:
    """Validate and quantize a positive monetary price/amount to NUMERIC(14,2) > 0.00 (R-01)."""
    dec = _require_positive_decimal(value, name)
    quantized = q2(dec)
    if quantized <= ZERO_MONEY:
        raise InvalidFinancialInputError(
            f"{name} must remain > 0.00 after monetary quantization"
        )
    return quantized


def _require_non_negative_int(value: int, name: str) -> int:
    num = _require_int(value, name)
    if num < 0:
        raise InvalidFinancialInputError(f"{name} must be >= 0")
    return num


def q2(value: Decimal) -> Decimal:
    """Round a Decimal monetary value to NUMERIC(14,2) with ROUND_HALF_UP and range check."""
    dec = _require_decimal(value, "value")
    with decimal_context():
        try:
            rounded = dec.quantize(MONEY_QUANT, rounding=MONEY_ROUNDING)
        except InvalidOperation as exc:
            raise InvalidFinancialInputError("value exceeds NUMERIC(14,2) precision") from exc
        if rounded < MIN_NUMERIC_14_2 or rounded > MAX_NUMERIC_14_2:
            raise InvalidFinancialInputError("value exceeds PostgreSQL NUMERIC(14,2) bounds")
        return ZERO_MONEY if rounded == 0 else rounded


def q4(value: Decimal) -> Decimal:
    """Round a Decimal MWAC cost or factor to NUMERIC(14,4) with ROUND_HALF_UP and range check."""
    dec = _require_decimal(value, "value")
    with decimal_context():
        try:
            rounded = dec.quantize(COST_QUANT, rounding=MONEY_ROUNDING)
        except InvalidOperation as exc:
            raise InvalidFinancialInputError("value exceeds NUMERIC(14,4) precision") from exc
        if rounded < MIN_NUMERIC_14_4 or rounded > MAX_NUMERIC_14_4:
            raise InvalidFinancialInputError("value exceeds PostgreSQL NUMERIC(14,4) bounds")
        return ZERO_COST if rounded == 0 else rounded


def cumulative_pool_allocation(
    depleted_qty: int,
    cost_pool_qty: int,
    cost_pool_value: Decimal,
) -> Decimal:
    """Exact integer-cent cumulative cost allocation `F(d)` (ADR-02).

    `F(d) = floor((2 * C_pool * d + Q_pool) / (2 * Q_pool)) / 100`
    where `C_pool = int(cost_pool_value * 100)`.
    """
    d = _require_non_negative_int(depleted_qty, "depleted_qty")
    q_pool = _require_int(cost_pool_qty, "cost_pool_qty")
    if q_pool <= 0:
        raise InvalidFinancialInputError("cost_pool_qty must be > 0")
    if d > q_pool:
        raise InvalidFinancialInputError("depleted_qty cannot exceed cost_pool_qty")
    v_pool = q2(_require_non_negative_decimal(cost_pool_value, "cost_pool_value"))

    if d == 0:
        return ZERO_MONEY
    if d == q_pool:
        return v_pool

    with decimal_context():
        c_pool_cents = int((v_pool * Decimal("100")).to_integral_exact())
        allocated_cents = (2 * c_pool_cents * d + q_pool) // (2 * q_pool)
        return q2(Decimal(allocated_cents) / Decimal("100"))


@dataclass(frozen=True, slots=True)
class InventoryPosition:
    """Immutable authoritative inventory state for a single SKU in a store (ADR-01, ADR-02)."""

    quantity: int = 0
    carrying_value: Decimal = ZERO_MONEY
    cost_pool_qty: int = 0
    cost_pool_value: Decimal = ZERO_MONEY
    avg_unit_cost: Decimal = ZERO_COST

    def __post_init__(self) -> None:
        qty = _require_non_negative_int(self.quantity, "quantity")
        val = q2(_require_non_negative_decimal(self.carrying_value, "carrying_value"))
        pool_q = _require_non_negative_int(self.cost_pool_qty, "cost_pool_qty")
        pool_v = q2(_require_non_negative_decimal(self.cost_pool_value, "cost_pool_value"))
        mwac = q4(_require_non_negative_decimal(self.avg_unit_cost, "avg_unit_cost"))

        if qty == 0:
            if val != ZERO_MONEY or pool_q != 0 or pool_v != ZERO_MONEY or mwac != ZERO_COST:
                raise InvalidFinancialInputError(
                    "Empty inventory position must have carrying_value=0.00, "
                    "cost_pool_qty=0, cost_pool_value=0.00, avg_unit_cost=0.0000"
                )
        else:
            if pool_q < qty:
                raise InvalidFinancialInputError("cost_pool_qty must be >= quantity")
            if pool_v <= ZERO_MONEY:
                raise InvalidFinancialInputError("cost_pool_value must be > 0 when quantity > 0")
            if val <= ZERO_MONEY:
                raise InvalidFinancialInputError("carrying_value must be > 0 when quantity > 0")
            if pool_v < val:
                raise InvalidFinancialInputError("cost_pool_value must be >= carrying_value")
            depleted = pool_q - qty
            expected_allocated = cumulative_pool_allocation(depleted, pool_q, pool_v)
            with decimal_context():
                actual_allocated = q2(pool_v - val)
                expected_mwac = q4(pool_v / Decimal(pool_q))
            if actual_allocated != expected_allocated:
                raise InvalidFinancialInputError(
                    "Inconsistent inventory carrying_value vs cumulative cost pool allocation"
                )
            if mwac != expected_mwac:
                raise InvalidFinancialInputError(
                    "Inconsistent avg_unit_cost vs cost_pool_value / cost_pool_qty"
                )

        object.__setattr__(self, "carrying_value", val)
        object.__setattr__(self, "cost_pool_value", pool_v)
        object.__setattr__(self, "avg_unit_cost", mwac)

    @classmethod
    def empty(cls) -> "InventoryPosition":
        return cls()

    @classmethod
    def from_initial_stock(cls, quantity: int, unit_cost: Decimal) -> "InventoryPosition":
        """Construct a valid position from an exact single-lot opening balance."""
        qty = _require_non_negative_int(quantity, "quantity")
        if qty == 0:
            _require_non_negative_decimal(unit_cost, "unit_cost")
            return cls.empty()
        cost = _require_positive_money(unit_cost, "unit_cost")
        with decimal_context():
            total_val = q2(Decimal(qty) * cost)
            avg_cost = q4(total_val / Decimal(qty))
        return cls(
            quantity=qty,
            carrying_value=total_val,
            cost_pool_qty=qty,
            cost_pool_value=total_val,
            avg_unit_cost=avg_cost,
        )


@dataclass(frozen=True, slots=True)
class PurchaseInventoryResult:
    """Immutable result of applying a purchase to an inventory position."""

    position: InventoryPosition
    purchased_qty: int
    unit_cost: Decimal
    total_cost: Decimal


@dataclass(frozen=True, slots=True)
class SaleInventoryResult:
    """Immutable result of applying a sale to an inventory position."""

    position: InventoryPosition
    sold_qty: int
    unit_retail_price: Decimal
    revenue: Decimal
    cogs: Decimal
    gross_profit: Decimal


@dataclass(frozen=True, slots=True)
class SpoilageInventoryResult:
    """Immutable result of non-cash spoilage write-off on an inventory position."""

    position: InventoryPosition
    spoiled_qty: int
    spoilage_loss: Decimal


@dataclass(frozen=True, slots=True)
class OwnerBalances:
    """Immutable snapshot of strictly separated business cash and owner personal wallet."""

    business_cash_balance: Decimal
    owner_wallet_balance: Decimal
    min_cash_reserve: Decimal

    def __post_init__(self) -> None:
        cash = q2(_require_decimal(self.business_cash_balance, "business_cash_balance"))
        wallet = q2(_require_non_negative_decimal(self.owner_wallet_balance, "owner_wallet_balance"))
        reserve = q2(_require_non_negative_decimal(self.min_cash_reserve, "min_cash_reserve"))
        object.__setattr__(self, "business_cash_balance", cash)
        object.__setattr__(self, "owner_wallet_balance", wallet)
        object.__setattr__(self, "min_cash_reserve", reserve)


@dataclass(frozen=True, slots=True)
class OwnerWithdrawalResult:
    """Immutable result of an owner withdrawal from business cash to owner wallet."""

    balances: OwnerBalances
    amount: Decimal
    business_cash_delta: Decimal
    owner_wallet_delta: Decimal
    safe_withdrawable_after: Decimal
    operating_net_profit_affected: bool = False


def calculate_discounted_unit_cost(
    base_purchase_price: Decimal,
    discount_rate: Decimal = ZERO_COST,
) -> Decimal:
    """Compute wholesale unit purchase price after tier/network discount (`0 <= rate < 0.5`)."""
    base_price = _require_positive_money(base_purchase_price, "base_purchase_price")
    rate = _require_non_negative_decimal(discount_rate, "discount_rate")
    if rate >= MAX_DISCOUNT_RATE_EXCLUSIVE:
        raise InvalidFinancialInputError("discount_rate must be < 0.5")
    with decimal_context():
        return q2(base_price * (Decimal("1") - rate))


def calculate_purchase_cost(quantity: int, unit_cost: Decimal) -> Decimal:
    """Compute total purchase cost (`q2(quantity * q2(unit_cost))`) with quantized unit cost."""
    qty = _require_non_negative_int(quantity, "quantity")
    if qty == 0:
        _require_non_negative_decimal(unit_cost, "unit_cost")
        return ZERO_MONEY
    cost = _require_positive_money(unit_cost, "unit_cost")
    with decimal_context():
        return q2(Decimal(qty) * cost)


def apply_purchase_to_inventory(
    position: InventoryPosition,
    purchase_qty: int,
    unit_cost: Decimal,
) -> PurchaseInventoryResult:
    """Increase carrying_value and rebase the cost pool on positive purchases (ADR-01/02, R-01).

    Zero-quantity purchases are pure no-ops that preserve the existing cost pool untouched.
    Positive purchases quantize `unit_cost` to monetary precision and reject values <= 0.00.
    """
    if not isinstance(position, InventoryPosition):
        raise TypeError("position must be an InventoryPosition")
    qty = _require_non_negative_int(purchase_qty, "purchase_qty")

    if qty == 0:
        cost_zero = q2(_require_non_negative_decimal(unit_cost, "unit_cost"))
        return PurchaseInventoryResult(
            position=position,
            purchased_qty=0,
            unit_cost=cost_zero,
            total_cost=ZERO_MONEY,
        )

    cost = _require_positive_money(unit_cost, "unit_cost")
    with decimal_context():
        total_cost = q2(Decimal(qty) * cost)
        new_qty = position.quantity + qty
        new_carrying_value = q2(position.carrying_value + total_cost)
        new_avg_cost = q4(new_carrying_value / Decimal(new_qty))

    new_position = InventoryPosition(
        quantity=new_qty,
        carrying_value=new_carrying_value,
        cost_pool_qty=new_qty,
        cost_pool_value=new_carrying_value,
        avg_unit_cost=new_avg_cost,
    )
    return PurchaseInventoryResult(
        position=new_position,
        purchased_qty=qty,
        unit_cost=cost,
        total_cost=total_cost,
    )


def _deplete_from_pool(position: InventoryPosition, deplete_qty: int) -> tuple[InventoryPosition, Decimal]:
    """Deplete `deplete_qty` units using cumulative cost-pool allocation `F(d)` (ADR-02)."""
    if deplete_qty == 0:
        return position, ZERO_MONEY

    d_before = position.cost_pool_qty - position.quantity
    d_after = d_before + deplete_qty
    with decimal_context():
        allocated_before = q2(position.cost_pool_value - position.carrying_value)
        allocated_after = cumulative_pool_allocation(
            d_after, position.cost_pool_qty, position.cost_pool_value
        )
        step_cost = q2(allocated_after - allocated_before)
        remaining_qty = position.quantity - deplete_qty
        new_carrying_value = q2(position.carrying_value - step_cost)

    if remaining_qty == 0:
        return InventoryPosition.empty(), step_cost

    return (
        InventoryPosition(
            quantity=remaining_qty,
            carrying_value=new_carrying_value,
            cost_pool_qty=position.cost_pool_qty,
            cost_pool_value=position.cost_pool_value,
            avg_unit_cost=position.avg_unit_cost,
        ),
        step_cost,
    )


def calculate_revenue(quantity: int, unit_retail_price: Decimal) -> Decimal:
    """Compute sales revenue (`q2(quantity * q2(unit_retail_price))`) with quantized retail price."""
    qty = _require_non_negative_int(quantity, "quantity")
    if qty == 0:
        _require_non_negative_decimal(unit_retail_price, "unit_retail_price")
        return ZERO_MONEY
    price = _require_positive_money(unit_retail_price, "unit_retail_price")
    with decimal_context():
        return q2(Decimal(qty) * price)


def calculate_cogs(
    position: InventoryPosition,
    sold_qty: int,
) -> Decimal:
    """Compute exact incremental COGS for `sold_qty` units via `F(d)` without mutating `position`."""
    if not isinstance(position, InventoryPosition):
        raise TypeError("position must be an InventoryPosition")
    qty = _require_non_negative_int(sold_qty, "sold_qty")
    if qty > position.quantity:
        raise InvalidFinancialInputError("sold_qty cannot exceed available inventory quantity")
    _, cogs = _deplete_from_pool(position, qty)
    return cogs


def apply_sale_to_inventory(
    position: InventoryPosition,
    sold_qty: int,
    unit_retail_price: Decimal,
) -> SaleInventoryResult:
    """Apply a partial or full sale using exact cumulative cost-pool allocation (ADR-01/02, R-01)."""
    if not isinstance(position, InventoryPosition):
        raise TypeError("position must be an InventoryPosition")
    qty = _require_non_negative_int(sold_qty, "sold_qty")
    if qty > position.quantity:
        raise InvalidFinancialInputError("sold_qty cannot exceed available inventory quantity")

    if qty == 0:
        price_zero = q2(_require_non_negative_decimal(unit_retail_price, "unit_retail_price"))
        return SaleInventoryResult(
            position=position,
            sold_qty=0,
            unit_retail_price=price_zero,
            revenue=ZERO_MONEY,
            cogs=ZERO_MONEY,
            gross_profit=ZERO_MONEY,
        )

    price = _require_positive_money(unit_retail_price, "unit_retail_price")
    with decimal_context():
        revenue = q2(Decimal(qty) * price)
    new_position, cogs = _deplete_from_pool(position, qty)
    gross_profit = calculate_gross_profit(revenue=revenue, cogs=cogs)
    return SaleInventoryResult(
        position=new_position,
        sold_qty=qty,
        unit_retail_price=price,
        revenue=revenue,
        cogs=cogs,
        gross_profit=gross_profit,
    )


def apply_spoilage_to_inventory(
    position: InventoryPosition,
    spoiled_qty: int,
) -> SpoilageInventoryResult:
    """Apply non-cash spoilage write-off using the exact same cumulative cost pool (ADR-02)."""
    if not isinstance(position, InventoryPosition):
        raise TypeError("position must be an InventoryPosition")
    qty = _require_non_negative_int(spoiled_qty, "spoiled_qty")
    if qty > position.quantity:
        raise InvalidFinancialInputError("spoiled_qty cannot exceed available inventory quantity")
    new_position, spoilage_loss = _deplete_from_pool(position, qty)
    return SpoilageInventoryResult(
        position=new_position,
        spoiled_qty=qty,
        spoilage_loss=spoilage_loss,
    )


def calculate_inventory_value(positions: Iterable[InventoryPosition]) -> Decimal:
    """Compute authoritative total inventory carrying value: `SUM(pos.carrying_value)` (ADR-01)."""
    with decimal_context():
        total = ZERO_MONEY
        for pos in positions:
            if not isinstance(pos, InventoryPosition):
                raise TypeError("positions must contain InventoryPosition items")
            total = q2(total + pos.carrying_value)
        return total


def calculate_gross_profit(revenue: Decimal, cogs: Decimal) -> Decimal:
    """Compute gross profit (`Revenue - COGS`)."""
    rev = _require_non_negative_decimal(revenue, "revenue")
    cost = _require_non_negative_decimal(cogs, "cogs")
    with decimal_context():
        return q2(rev - cost)


def calculate_opex_total(
    daily_rent: Decimal,
    daily_salary: Decimal,
    daily_utilities: Decimal,
) -> Decimal:
    """Compute total daily operating expenses (`Rent + Salary + Utilities`)."""
    rent = _require_non_negative_decimal(daily_rent, "daily_rent")
    salary = _require_non_negative_decimal(daily_salary, "daily_salary")
    utilities = _require_non_negative_decimal(daily_utilities, "daily_utilities")
    with decimal_context():
        return q2(rent + salary + utilities)


def calculate_net_profit(
    revenue: Decimal,
    cogs: Decimal,
    spoilage_loss: Decimal,
    opex_total: Decimal,
) -> Decimal:
    """Compute operating net profit (`Revenue - COGS - SpoilageLoss - OpExTotal`).

    Owner withdrawals, inventory purchases, and CapEx do NOT reduce operating net profit.
    """
    rev = _require_non_negative_decimal(revenue, "revenue")
    cost = _require_non_negative_decimal(cogs, "cogs")
    spoilage = _require_non_negative_decimal(spoilage_loss, "spoilage_loss")
    opex = _require_non_negative_decimal(opex_total, "opex_total")
    with decimal_context():
        return q2(rev - cost - spoilage - opex)


def calculate_business_cash_after(
    current_balance: Decimal,
    cash_delta: Decimal,
) -> Decimal:
    """Compute updated business cash balance after a signed cash delta."""
    current = _require_decimal(current_balance, "current_balance")
    delta = _require_decimal(cash_delta, "cash_delta")
    with decimal_context():
        return q2(current + delta)


def calculate_safe_withdrawable_amount(
    business_cash_balance: Decimal,
    min_cash_reserve: Decimal,
) -> Decimal:
    """Unified withdrawal limit (`max(0.00, business_cash_balance - min_cash_reserve)`)."""
    cash = _require_decimal(business_cash_balance, "business_cash_balance")
    reserve = _require_non_negative_decimal(min_cash_reserve, "min_cash_reserve")
    with decimal_context():
        available = q2(cash - reserve)
    return available if available > ZERO_MONEY else ZERO_MONEY


def apply_owner_withdrawal(
    balances: OwnerBalances,
    amount: Decimal,
) -> OwnerWithdrawalResult:
    """Transfer funds from business cash to personal owner wallet (FINANCIAL_MODEL.md §2)."""
    if not isinstance(balances, OwnerBalances):
        raise TypeError("balances must be an OwnerBalances instance")
    withdrawal = _require_positive_money(amount, "amount")

    if withdrawal > balances.business_cash_balance:
        raise InsufficientFundsError(
            "Requested withdrawal exceeds available business_cash_balance"
        )

    safe_limit = calculate_safe_withdrawable_amount(
        balances.business_cash_balance,
        balances.min_cash_reserve,
    )
    if withdrawal > safe_limit:
        raise ReserveViolationError(
            "Requested withdrawal violates min_cash_reserve limit"
        )

    with decimal_context():
        new_business_cash = q2(balances.business_cash_balance - withdrawal)
        new_owner_wallet = q2(balances.owner_wallet_balance + withdrawal)
        neg_delta = q2(-withdrawal)

    new_balances = OwnerBalances(
        business_cash_balance=new_business_cash,
        owner_wallet_balance=new_owner_wallet,
        min_cash_reserve=balances.min_cash_reserve,
    )
    safe_after = calculate_safe_withdrawable_amount(
        new_business_cash,
        balances.min_cash_reserve,
    )
    return OwnerWithdrawalResult(
        balances=new_balances,
        amount=withdrawal,
        business_cash_delta=neg_delta,
        owner_wallet_delta=withdrawal,
        safe_withdrawable_after=safe_after,
        operating_net_profit_affected=False,
    )


def calculate_business_equity(
    business_cash_balance: Decimal,
    inventory_value: Decimal,
) -> Decimal:
    """Compute `BusinessEquity = BusinessCash + InventoryValue`."""
    cash = _require_decimal(business_cash_balance, "business_cash_balance")
    inv = _require_non_negative_decimal(inventory_value, "inventory_value")
    with decimal_context():
        return q2(cash + inv)


def calculate_total_owner_wealth(
    business_cash_balance: Decimal,
    inventory_value: Decimal,
    owner_wallet_balance: Decimal,
) -> Decimal:
    """Compute `TotalOwnerWealth = BusinessEquity + OwnerWallet`."""
    equity = calculate_business_equity(business_cash_balance, inventory_value)
    wallet = _require_non_negative_decimal(owner_wallet_balance, "owner_wallet_balance")
    with decimal_context():
        return q2(equity + wallet)


def verify_daily_equity_invariants(
    *,
    prev_business_equity: Decimal,
    curr_business_equity: Decimal,
    prev_total_owner_wealth: Decimal,
    curr_total_owner_wealth: Decimal,
    net_profit: Decimal,
    capex_cash_out: Decimal = ZERO_MONEY,
    owner_withdrawals_out: Decimal = ZERO_MONEY,
) -> bool:
    """Check DATABASE.md §5 invariants #6 and #7 to exact 0.00 precision (ADR-03)."""
    prev_eq = _require_decimal(prev_business_equity, "prev_business_equity")
    curr_eq = _require_decimal(curr_business_equity, "curr_business_equity")
    prev_w = _require_decimal(prev_total_owner_wealth, "prev_total_owner_wealth")
    curr_w = _require_decimal(curr_total_owner_wealth, "curr_total_owner_wealth")
    np_val = _require_decimal(net_profit, "net_profit")
    capex = _require_non_negative_decimal(capex_cash_out, "capex_cash_out")
    withdrawals = _require_non_negative_decimal(
        owner_withdrawals_out, "owner_withdrawals_out"
    )

    with decimal_context():
        eq_ok = q2(curr_eq - prev_eq) == q2(np_val - capex - withdrawals)
        wealth_ok = q2(curr_w - prev_w) == q2(np_val - capex)
    return eq_ok and wealth_ok
