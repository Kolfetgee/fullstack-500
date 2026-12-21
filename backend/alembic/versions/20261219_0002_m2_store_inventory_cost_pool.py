"""M2.0: Add carrying_value, cost_pool_qty, and cost_pool_value to store_inventory (ADR-01/02).

Revision ID: 20261219_0002
Revises: 20261215_0001
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "20261219_0002"
down_revision: str | None = "20261215_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Reject ambiguous legacy balances before treating the confirmed balance as a fresh pool.
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("LOCK TABLE store_inventory IN ACCESS EXCLUSIVE MODE")
    op.execute("LOCK TABLE inventory_movements IN SHARE MODE")
    op.execute('''
        DO $audit$
        DECLARE bad RECORD;
        BEGIN
          WITH m AS (
             SELECT store_id, product_id, sum(quantity_delta) qty,
                    sum(CASE WHEN movement_type IN ('PURCHASE','AUTO_PURCHASE')
                             THEN total_cost ELSE -total_cost END) val
             FROM inventory_movements GROUP BY store_id, product_id
          )
          SELECT store_id,product_id INTO bad
          FROM store_inventory i FULL JOIN m USING (store_id,product_id)
          WHERE i.id IS NULL OR quantity <> coalesce(m.qty,0)
             OR round(quantity * avg_unit_cost,2) <> coalesce(m.val,0)
             OR (quantity > 0 AND (round(quantity * avg_unit_cost,2) <= 0
                 OR round(quantity * avg_unit_cost,2) >= 1000000000000
                 OR round(round(quantity * avg_unit_cost,2)/quantity,4) >= 10000000000))
          LIMIT 1;
          IF FOUND THEN
             RAISE EXCEPTION 'Ambiguous inventory history for store %, product %',
                 bad.store_id, bad.product_id;
          END IF;
        END $audit$
    ''')
    # 1. Add the 3 new columns with safe NOT NULL server defaults
    op.add_column(
        "store_inventory",
        sa.Column(
            "carrying_value",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
    )
    op.add_column(
        "store_inventory",
        sa.Column(
            "cost_pool_qty",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "store_inventory",
        sa.Column(
            "cost_pool_value",
            sa.Numeric(14, 2),
            nullable=False,
            server_default=sa.text("0.00"),
        ),
    )

    # 2. Safe backfill for any pre-existing rows (no-op on empty store_inventory)
    op.execute(
        """
        UPDATE store_inventory
        SET carrying_value = 0.00,
            cost_pool_qty = 0,
            cost_pool_value = 0.00,
            avg_unit_cost = 0.0000
        WHERE quantity = 0
        """
    )
    op.execute(
        """
        UPDATE store_inventory
        SET carrying_value = ROUND(quantity * avg_unit_cost, 2),
            cost_pool_qty = quantity,
            cost_pool_value = ROUND(quantity * avg_unit_cost, 2)
        WHERE quantity > 0
        """
    )
    op.execute(
        """
        UPDATE store_inventory
        SET avg_unit_cost = ROUND(cost_pool_value / cost_pool_qty, 4)
        WHERE quantity > 0
        """
    )

    # 3. Add CHECK constraints after backfill normalization
    op.create_check_constraint(
        "ck_store_inventory_carrying_value",
        "store_inventory",
        "carrying_value >= 0",
    )
    op.create_check_constraint(
        "ck_store_inventory_cost_pool_qty",
        "store_inventory",
        "cost_pool_qty >= 0",
    )
    op.create_check_constraint(
        "ck_store_inventory_cost_pool_value",
        "store_inventory",
        "cost_pool_value >= 0",
    )
    op.create_check_constraint(
        "ck_store_inventory_empty_pool_consistency",
        "store_inventory",
        "(quantity = 0 AND carrying_value = 0.00 AND avg_unit_cost = 0.0000 "
        "AND cost_pool_qty = 0 AND cost_pool_value = 0.00) "
        "OR (quantity > 0 AND cost_pool_qty >= quantity AND cost_pool_value >= carrying_value)",
    )


def downgrade() -> None:
    # Drop constraints in reverse order before dropping columns
    op.drop_constraint(
        "ck_store_inventory_empty_pool_consistency",
        "store_inventory",
        type_="check",
    )
    op.drop_constraint(
        "ck_store_inventory_cost_pool_value",
        "store_inventory",
        type_="check",
    )
    op.drop_constraint(
        "ck_store_inventory_cost_pool_qty",
        "store_inventory",
        type_="check",
    )
    op.drop_constraint(
        "ck_store_inventory_carrying_value",
        "store_inventory",
        type_="check",
    )

    op.drop_column("store_inventory", "cost_pool_value")
    op.drop_column("store_inventory", "cost_pool_qty")
    op.drop_column("store_inventory", "carrying_value")
