"""Exercise service rules on transient ORM values. No storage is emulated."""

from decimal import Decimal as D
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.models import (
    GameSession,
    LocationTemplate,
    Product,
    Store,
    StoreInventory,
    StoreTier,
)
from app.services.demand_service import DemandService
from app.services.finance_service import FinanceService
from app.services.game_service import GameLifecycleService
from app.services.inventory_service import InventoryService
from app.services.locking import Problem, State
from app.services.owner_wallet_service import OwnerWalletService
from app.services.progression_service import ProgressionService
from app.services.purchase_service import PurchaseService
from app.services.sales_service import SalesService


def test_transient_store_rules():
    x = State.__new__(State)
    x.g = GameSession(
        id=uuid4(),
        status="ACTIVE",
        current_day=1,
        business_cash_balance=D("5000"),
        rng_seed=1,
        owner_wallet_balance=D("0"),
        min_cash_reserve=D("1000"),
        consecutive_negative_cash_days=0,
        consecutive_profitable_days=0,
    )
    s = Store(id=uuid4(), tier=1, reputation=D(50), is_active=True, location_id=1)
    x.stores = [s]
    x.locations = {
        1: LocationTemplate(
            rent_mult=D("1.45"), traffic_mult=D("1.35"), price_sensitivity_mult=D("1")
        )
    }
    x.tiers = {
        1: StoreTier(
            wholesale_discount_rate=D("0"),
            foot_traffic_mult=D("1"),
            daily_rent=D("1500"),
            daily_salary=D("1800"),
            daily_utilities=D("500"),
            storage_capacity=200,
            max_sku_slots=6,
        )
    }
    x.products = {
        1: Product(
            id=1,
            category="DRINK",
            min_store_tier=1,
            base_purchase_price=D("25"),
            base_daily_demand=D("22"),
            base_market_price=D("55"),
            price_elasticity=D("1.1"),
            weekend_demand_mult=D("1"),
        )
    }
    x.stock = {
        s.id: {
            1: StoreInventory(
                product_id=1,
                is_listed=True,
                quantity=0,
                carrying_value=D(0),
                avg_unit_cost=D(0),
                cost_pool_qty=0,
                cost_pool_value=D(0),
                retail_price=D(55),
                perceived_ref_price=D(55),
                demand_index=D("1"),
                consecutive_stockout_days=0,
            )
        }
    }
    assert PurchaseService(x).quote(s, 1) == 25
    assert OwnerWalletService(x).balances()["safe_withdrawable_amount"] == 4000
    assert GameLifecycleService.balances(x)["total_owner_wealth"] == 5000
    with pytest.raises(Problem):
        InventoryService(x).configure(s, 1, {"retail_price": D("0")})
    d = DemandService(x).evaluate(s)
    assert (
        d.total_sold_qty == 0
        and SalesService(x).baskets(d).reaction_events[0].reaction == "STOCKOUT"
    )
    j = FinanceService(x)
    assert j.expenses(s) == 4475 and x.g.business_cash_balance == 525
    assert (
        ProgressionService(x)
        .finish_day(
            {
                "net_profit": D("-4475"),
                "business_equity_end": D(525),
                "total_owner_wealth_end": D(525),
            },
            j,
        )
        .status
        == "ACTIVE"
    )
    with Session() as db, pytest.raises(Problem):
        GameLifecycleService.create(db, uuid4(), "  ")
