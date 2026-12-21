import re
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    UUID4,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    model_validator,
)


def parse_money(v: Any) -> Decimal:
    if (
        isinstance(v, (bool, float))
        or not isinstance(v, (str, Decimal, int))
        or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", str(v))
    ):
        raise ValueError("Ожидается сумма с точностью до копейки")
    return Decimal(v).quantize(Decimal("0.01"))


Money = Annotated[Decimal, BeforeValidator(parse_money)]
Positive = Annotated[int, Field(strict=True, ge=1, le=2147483647)]
Count = Annotated[int, Field(strict=True, ge=0, le=2147483647)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Init(Input):
    player_token: UUID4 | None = None


class Version(Input):
    expected_version: Positive | None = None


class Create(Input):
    name: str = Field(min_length=1, max_length=120)
    rng_seed: int | None = Field(default=None, strict=True, ge=-(2**63), le=2**63 - 1)


class Settings(Version):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    min_cash_reserve: Money | None = None


class Shelf(Version):
    retail_price: Money | None = None
    is_listed: StrictBool | None = None
    auto_restock_enabled: StrictBool | None = None
    reorder_point: Count | None = None
    reorder_quantity: Count | None = None


class Line(Input):
    product_id: Positive
    quantity: Positive


class Purchase(Version):
    items: list[Line] = Field(min_length=1, max_length=12)


class OpenStore(Version):
    name: str = Field(min_length=1, max_length=100)
    location_id: Positive
    initial_tier: int = Field(strict=True, ge=1, le=2)


class Withdrawal(Version):
    amount: Money
    note: str | None = Field(default=None, max_length=255)


class Day(Input):
    expected_version: Positive


class Simulation(Day):
    days: int = Field(strict=True, ge=1, le=30)


class Reset(Version):
    scope: Literal["STORE", "PRODUCTS"]
    product_ids: list[Positive] | None = Field(default=None, max_length=12)
    reset_reputation: StrictBool = False
    reason: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def check_scope(self) -> "Reset":
        if self.scope == "PRODUCTS" and not self.product_ids:
            raise ValueError("Выберите товары")
        return self


class Result(BaseModel):
    model_config = ConfigDict(extra="allow")


class Page(Result):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int


class Game(Result):
    id: UUID
    name: str
    status: str
    version: int
    current_day: int
    business_cash_balance: str
    owner_wallet_balance: str
    min_cash_reserve: str
    safe_withdrawable_amount: str
    stores: list[dict[str, Any]]


class Change(Result):
    version: int


class CloseDay(Change):
    day_completed: int
    consolidated_report: dict[str, Any]
    scene_replay: list[dict[str, Any]]


class SimulationResult(Change):
    days_simulated: int
    operations_created: dict[str, Any]
    period_totals: dict[str, Any]
    balances_after: dict[str, Any]


class Audit(Result):
    status: Literal["MATCH", "MISMATCH"]
    checked_scope: dict[str, Any]
    checks: dict[str, dict[str, Any]]


class Failure(BaseModel):
    type: str
    title: str
    status: int
    detail: str
    instance: str
    error_code: str
    request_id: str
    details: dict[str, Any]
