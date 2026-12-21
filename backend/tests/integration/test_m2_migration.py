"""Online schema and legacy data checks. Synthetic DDL only affects temporary tables."""

import runpy
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.database import get_engine
from app.domain.finance_math import InventoryPosition


def test_cost_pool_schema():
    with get_engine().connect() as c:
        assert (
            c.execute(text("select version_num from alembic_meta.alembic_version")).scalar_one()
            == "20261219_0002"
        )
        rows = c.execute(
            text("""
            SELECT column_name,data_type,numeric_precision,numeric_scale,is_nullable,column_default
            FROM information_schema.columns WHERE table_schema='public' AND table_name='store_inventory'
              AND column_name IN ('carrying_value','cost_pool_qty','cost_pool_value') ORDER BY 1
        """)
        ).all()
        assert rows == [
            ("carrying_value", "numeric", 14, 2, "NO", "0.00"),
            ("cost_pool_qty", "integer", 32, 0, "NO", "0"),
            ("cost_pool_value", "numeric", 14, 2, "NO", "0.00"),
        ]
        names = set(
            c.execute(
                text("""select conname from pg_constraint where
            conrelid='public.store_inventory'::regclass and contype='c' and convalidated""")
            ).scalars()
        )
        assert {
            "ck_store_inventory_" + n
            for n in (
                "carrying_value",
                "cost_pool_qty",
                "cost_pool_value",
                "empty_pool_consistency",
            )
        } <= names


@pytest.mark.parametrize("bad", [False, True])
def test_legacy_backfill_and_ambiguous_history(bad):
    revision = next((Path(__file__).parents[2] / "alembic/versions").glob("*_0002_*.py"))
    with get_engine().connect() as c, Operations.context(MigrationContext.configure(c)):
        c.execute(
            text("""create temporary table store_inventory
            (id int, store_id int, product_id int, quantity int, avg_unit_cost numeric(14,4))""")
        )
        c.execute(
            text("""create temporary table inventory_movements
            (store_id int, product_id int, quantity_delta int, movement_type text, total_cost numeric(14,2))""")
        )
        c.execute(text("insert into store_inventory values (1,1,1,0,9.9999),(2,1,2,3,10.0001)"))
        c.execute(
            text("insert into inventory_movements values (1,2,3,'PURCHASE',:amount)"),
            {"amount": Decimal("30.01" if bad else "30.00")},
        )
        upgrade = runpy.run_path(str(revision))["upgrade"]
        if bad:
            with (
                pytest.raises(DBAPIError, match="Ambiguous inventory history"),
                c.begin_nested(),
            ):
                upgrade()
            assert c.execute(text("select count(*) from store_inventory")).scalar_one() == 2
            assert "cost_pool_qty" not in c.execute(text("select * from store_inventory")).keys()
            return
        upgrade()
        rows = c.execute(
            text("""select quantity,carrying_value,cost_pool_qty,cost_pool_value,avg_unit_cost
                                 from store_inventory order by id""")
        ).all()
        assert [InventoryPosition(*r) for r in rows] == [
            InventoryPosition.empty(),
            InventoryPosition.from_initial_stock(3, Decimal("10.00")),
        ]
        for assignment in [
            "carrying_value=-1",
            "cost_pool_qty=-1",
            "cost_pool_value=-1",
            "cost_pool_qty=2",
            "cost_pool_value=29",
            "quantity=0",
        ]:
            with (
                pytest.raises(DBAPIError, match="ck_store_inventory"),
                c.begin_nested(),
            ):
                c.execute(text("update store_inventory set " + assignment + " where id=2"))
