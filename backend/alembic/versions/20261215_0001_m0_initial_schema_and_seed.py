"""M0 initial schema: 17 canonical tables, 7 append-only triggers, and catalog seeds.

Revision ID: 20261215_0001
Revises:
Create Date: 2026-12-15
"""

from collections.abc import Sequence
from decimal import Decimal

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "20261215_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APPEND_ONLY_TABLES: tuple[str, ...] = (
    "business_operations",
    "ledger_entries",
    "owner_wallet_transactions",
    "inventory_movements",
    "demand_reset_logs",
    "daily_financial_reports",
    "daily_product_metrics",
)


def upgrade() -> None:
    # ------------------------------------------------------------------
    # 1. game_sessions
    # ------------------------------------------------------------------
    op.create_table(
        "game_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("player_token", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=False, server_default=sa.text("'RUB'")),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("current_day", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("business_cash_balance", sa.Numeric(14, 2), nullable=False),
        sa.Column("owner_wallet_balance", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("min_cash_reserve", sa.Numeric(14, 2), nullable=False, server_default=sa.text("10000.00")),
        sa.Column("consecutive_negative_cash_days", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("consecutive_profitable_days", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("rng_seed", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "status IN ('ACTIVE','WON','BANKRUPT','ARCHIVED')",
            name="ck_game_sessions_status",
        ),
        sa.CheckConstraint("current_day >= 1", name="ck_game_sessions_current_day"),
        sa.CheckConstraint("owner_wallet_balance >= 0", name="ck_game_sessions_owner_wallet"),
        sa.CheckConstraint("min_cash_reserve >= 0", name="ck_game_sessions_min_cash_reserve"),
        sa.CheckConstraint(
            "consecutive_negative_cash_days >= 0",
            name="ck_game_sessions_neg_cash_days",
        ),
        sa.CheckConstraint(
            "consecutive_profitable_days >= 0",
            name="ck_game_sessions_profitable_days",
        ),
        sa.CheckConstraint("version >= 1", name="ck_game_sessions_version"),
        sa.CheckConstraint(
            "(status = 'ARCHIVED' AND archived_at IS NOT NULL) "
            "OR (status <> 'ARCHIVED' AND archived_at IS NULL)",
            name="ck_game_sessions_archived_consistency",
        ),
    )
    op.create_index(
        "idx_game_sessions_player",
        "game_sessions",
        ["player_token", sa.text("updated_at DESC")],
    )
    op.create_index(
        "idx_game_sessions_active",
        "game_sessions",
        ["player_token"],
        postgresql_where=sa.text("status <> 'ARCHIVED'"),
    )

    # ------------------------------------------------------------------
    # 2. store_tiers
    # ------------------------------------------------------------------
    op.create_table(
        "store_tiers",
        sa.Column("tier", sa.SmallInteger(), primary_key=True),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("upgrade_cost", sa.Numeric(14, 2), nullable=False),
        sa.Column("open_new_cost", sa.Numeric(14, 2), nullable=False),
        sa.Column("min_reputation_required", sa.Numeric(5, 2), nullable=False, server_default=sa.text("0")),
        sa.Column("min_day_required", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("storage_capacity", sa.Integer(), nullable=False),
        sa.Column("max_sku_slots", sa.Integer(), nullable=False),
        sa.Column("daily_rent", sa.Numeric(14, 2), nullable=False),
        sa.Column("daily_salary", sa.Numeric(14, 2), nullable=False),
        sa.Column("daily_utilities", sa.Numeric(14, 2), nullable=False),
        sa.Column("foot_traffic_mult", sa.Numeric(6, 4), nullable=False),
        sa.Column("wholesale_discount_rate", sa.Numeric(5, 4), nullable=False),
        sa.Column("auto_restock_unlocked", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.UniqueConstraint("code", name="uq_store_tiers_code"),
        sa.CheckConstraint("tier BETWEEN 1 AND 4", name="ck_store_tiers_tier"),
        sa.CheckConstraint("upgrade_cost >= 0", name="ck_store_tiers_upgrade_cost"),
        sa.CheckConstraint("open_new_cost >= 0", name="ck_store_tiers_open_new_cost"),
        sa.CheckConstraint("storage_capacity > 0", name="ck_store_tiers_storage_capacity"),
        sa.CheckConstraint("max_sku_slots > 0", name="ck_store_tiers_max_sku_slots"),
        sa.CheckConstraint("daily_rent >= 0", name="ck_store_tiers_daily_rent"),
        sa.CheckConstraint("daily_salary >= 0", name="ck_store_tiers_daily_salary"),
        sa.CheckConstraint("daily_utilities >= 0", name="ck_store_tiers_daily_utilities"),
        sa.CheckConstraint("foot_traffic_mult > 0", name="ck_store_tiers_foot_traffic_mult"),
        sa.CheckConstraint(
            "wholesale_discount_rate >= 0 AND wholesale_discount_rate < 0.5",
            name="ck_store_tiers_wholesale_discount_rate",
        ),
    )

    # ------------------------------------------------------------------
    # 3. location_templates
    # ------------------------------------------------------------------
    op.create_table(
        "location_templates",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("traffic_mult", sa.Numeric(6, 4), nullable=False),
        sa.Column("rent_mult", sa.Numeric(6, 4), nullable=False),
        sa.Column(
            "price_sensitivity_mult",
            sa.Numeric(6, 4),
            nullable=False,
            server_default=sa.text("1.0000"),
        ),
        sa.UniqueConstraint("code", name="uq_location_templates_code"),
        sa.CheckConstraint("traffic_mult > 0", name="ck_location_templates_traffic_mult"),
        sa.CheckConstraint("rent_mult > 0", name="ck_location_templates_rent_mult"),
        sa.CheckConstraint(
            "price_sensitivity_mult > 0",
            name="ck_location_templates_price_sensitivity_mult",
        ),
    )

    # ------------------------------------------------------------------
    # 4. products
    # ------------------------------------------------------------------
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("sku_code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column(
            "min_store_tier",
            sa.SmallInteger(),
            sa.ForeignKey("store_tiers.tier", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("base_purchase_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("base_market_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("base_daily_demand", sa.Numeric(8, 2), nullable=False),
        sa.Column("price_elasticity", sa.Numeric(5, 3), nullable=False),
        sa.Column("spoilage_rate_daily", sa.Numeric(5, 4), nullable=False, server_default=sa.text("0")),
        sa.Column("is_perishable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("weekend_demand_mult", sa.Numeric(5, 3), nullable=False, server_default=sa.text("1.000")),
        sa.Column("icon_key", sa.String(length=32), nullable=False),
        sa.UniqueConstraint("sku_code", name="uq_products_sku_code"),
        sa.CheckConstraint("base_purchase_price > 0", name="ck_products_base_purchase_price"),
        sa.CheckConstraint("base_market_price > 0", name="ck_products_base_market_price"),
        sa.CheckConstraint("base_daily_demand > 0", name="ck_products_base_daily_demand"),
        sa.CheckConstraint("price_elasticity > 0", name="ck_products_price_elasticity"),
        sa.CheckConstraint(
            "spoilage_rate_daily >= 0 AND spoilage_rate_daily <= 0.5",
            name="ck_products_spoilage_rate_daily",
        ),
        sa.CheckConstraint("weekend_demand_mult > 0", name="ck_products_weekend_demand_mult"),
    )
    op.create_index("idx_products_category", "products", ["category"])
    op.create_index("idx_products_name_lower", "products", [sa.text("lower(name)")])

    # ------------------------------------------------------------------
    # 5. stores
    # ------------------------------------------------------------------
    op.create_table(
        "stores",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "tier",
            sa.SmallInteger(),
            sa.ForeignKey("store_tiers.tier", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "location_id",
            sa.Integer(),
            sa.ForeignKey("location_templates.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reputation", sa.Numeric(5, 2), nullable=False, server_default=sa.text("50.00")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("opened_on_day", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("reputation BETWEEN 0 AND 100", name="ck_stores_reputation"),
        sa.CheckConstraint("opened_on_day >= 1", name="ck_stores_opened_on_day"),
    )
    op.create_index("idx_stores_game", "stores", ["game_session_id"])

    # ------------------------------------------------------------------
    # 6. store_inventory
    # ------------------------------------------------------------------
    op.create_table(
        "store_inventory",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("is_listed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("avg_unit_cost", sa.Numeric(14, 4), nullable=False, server_default=sa.text("0.0000")),
        sa.Column("retail_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("demand_index", sa.Numeric(6, 4), nullable=False, server_default=sa.text("1.0000")),
        sa.Column("perceived_ref_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("auto_restock_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("reorder_point", sa.Integer(), nullable=False, server_default=sa.text("10")),
        sa.Column("reorder_quantity", sa.Integer(), nullable=False, server_default=sa.text("25")),
        sa.Column("consecutive_stockout_days", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.UniqueConstraint("store_id", "product_id", name="uq_store_inventory_store_product"),
        sa.CheckConstraint("quantity >= 0", name="ck_store_inventory_quantity"),
        sa.CheckConstraint("avg_unit_cost >= 0", name="ck_store_inventory_avg_unit_cost"),
        sa.CheckConstraint("retail_price > 0", name="ck_store_inventory_retail_price"),
        sa.CheckConstraint(
            "demand_index BETWEEN 0.4000 AND 1.8000",
            name="ck_store_inventory_demand_index",
        ),
        sa.CheckConstraint("perceived_ref_price > 0", name="ck_store_inventory_perceived_ref_price"),
        sa.CheckConstraint("reorder_point >= 0", name="ck_store_inventory_reorder_point"),
        sa.CheckConstraint("reorder_quantity >= 0", name="ck_store_inventory_reorder_quantity"),
        sa.CheckConstraint(
            "consecutive_stockout_days >= 0",
            name="ck_store_inventory_stockout_days",
        ),
    )
    op.create_index(
        "idx_store_inventory_auto",
        "store_inventory",
        ["store_id"],
        postgresql_where=sa.text("auto_restock_enabled = true"),
    )

    # ------------------------------------------------------------------
    # 7. business_operations (Append-Only #1)
    # ------------------------------------------------------------------
    op.execute("CREATE SEQUENCE business_operations_seq_no_seq AS BIGINT")
    op.create_table(
        "business_operations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "seq_no",
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text("nextval('business_operations_seq_no_seq')"),
        ),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("operation_type", sa.String(length=24), nullable=False),
        sa.Column("actor_label", sa.String(length=80), nullable=True),
        sa.Column("total_units_delta", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("business_cash_delta", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("owner_wallet_delta", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("inventory_cost_delta", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("business_cash_after", sa.Numeric(14, 2), nullable=False),
        sa.Column("summary", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("seq_no", name="uq_business_operations_seq_no"),
        sa.CheckConstraint("game_day >= 1", name="ck_business_operations_game_day"),
        sa.CheckConstraint(
            "operation_type IN ('INITIAL_CAPITAL','SALE','PURCHASE','AUTO_PURCHASE',"
            "'SPOILAGE','OPEX','UPGRADE','STORE_OPENING','OWNER_WITHDRAWAL')",
            name="ck_business_operations_type",
        ),
    )
    op.execute("ALTER SEQUENCE business_operations_seq_no_seq OWNED BY business_operations.seq_no")
    op.create_index(
        "idx_ops_game_day_seq",
        "business_operations",
        ["game_session_id", sa.text("game_day DESC"), sa.text("seq_no DESC")],
    )
    op.create_index(
        "idx_ops_game_type_day",
        "business_operations",
        ["game_session_id", "operation_type", sa.text("game_day DESC")],
    )
    op.create_index(
        "idx_ops_game_store_day",
        "business_operations",
        ["game_session_id", "store_id", sa.text("game_day DESC")],
    )

    # ------------------------------------------------------------------
    # 8. ledger_entries (Append-Only #2)
    # ------------------------------------------------------------------
    op.create_table(
        "ledger_entries",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "operation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("business_operations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("entry_type", sa.String(length=32), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("balance_after", sa.Numeric(14, 2), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("game_day >= 1", name="ck_ledger_entries_game_day"),
        sa.CheckConstraint(
            "entry_type IN ('INITIAL_CAPITAL','SALE_REVENUE','PURCHASE_EXPENSE',"
            "'AUTO_PURCHASE_EXPENSE','RENT_EXPENSE','SALARY_EXPENSE','UTILITY_EXPENSE',"
            "'UPGRADE_COST','STORE_OPENING_COST','OWNER_WITHDRAWAL')",
            name="ck_ledger_entries_type",
        ),
        sa.CheckConstraint("amount <> 0", name="ck_ledger_entries_amount_nonzero"),
    )
    op.create_index("idx_ledger_op", "ledger_entries", ["operation_id"])
    op.create_index(
        "idx_ledger_game_day",
        "ledger_entries",
        ["game_session_id", sa.text("game_day DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "idx_ledger_game_type_day",
        "ledger_entries",
        ["game_session_id", "entry_type", "game_day"],
    )

    # ------------------------------------------------------------------
    # 9. owner_wallet_transactions (Append-Only #3)
    # ------------------------------------------------------------------
    op.create_table(
        "owner_wallet_transactions",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "operation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("business_operations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "ledger_entry_id",
            sa.BigInteger(),
            sa.ForeignKey("ledger_entries.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("tx_type", sa.String(length=32), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("wallet_balance_after", sa.Numeric(14, 2), nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("operation_id", name="uq_owner_wallet_tx_operation_id"),
        sa.UniqueConstraint("ledger_entry_id", name="uq_owner_wallet_tx_ledger_entry_id"),
        sa.CheckConstraint("game_day >= 1", name="ck_owner_wallet_tx_game_day"),
        sa.CheckConstraint("tx_type IN ('WITHDRAWAL_FROM_BUSINESS')", name="ck_owner_wallet_tx_type"),
        sa.CheckConstraint("amount > 0", name="ck_owner_wallet_tx_amount"),
        sa.CheckConstraint("wallet_balance_after >= 0", name="ck_owner_wallet_tx_balance_after"),
    )
    op.create_index(
        "idx_owner_wallet_game_day",
        "owner_wallet_transactions",
        ["game_session_id", sa.text("game_day DESC"), sa.text("id DESC")],
    )

    # ------------------------------------------------------------------
    # 10. inventory_movements (Append-Only #4)
    # ------------------------------------------------------------------
    op.create_table(
        "inventory_movements",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "operation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("business_operations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("movement_type", sa.String(length=24), nullable=False),
        sa.Column("quantity_delta", sa.Integer(), nullable=False),
        sa.Column("balance_after_qty", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(14, 4), nullable=False),
        sa.Column("total_cost", sa.Numeric(14, 2), nullable=False),
        sa.Column("unit_retail_price", sa.Numeric(14, 2), nullable=True),
        sa.Column("line_revenue", sa.Numeric(14, 2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("game_day >= 1", name="ck_inventory_movements_game_day"),
        sa.CheckConstraint(
            "movement_type IN ('PURCHASE','AUTO_PURCHASE','SALE','SPOILAGE')",
            name="ck_inventory_movements_type",
        ),
        sa.CheckConstraint("quantity_delta <> 0", name="ck_inventory_movements_qty_delta"),
        sa.CheckConstraint("balance_after_qty >= 0", name="ck_inventory_movements_balance_qty"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_inventory_movements_unit_cost"),
        sa.CheckConstraint("total_cost >= 0", name="ck_inventory_movements_total_cost"),
        sa.CheckConstraint(
            "unit_retail_price IS NULL OR unit_retail_price > 0",
            name="ck_inventory_movements_retail_price",
        ),
    )
    op.create_index("idx_inv_mov_op", "inventory_movements", ["operation_id"])
    op.create_index(
        "idx_inv_mov_store_prod",
        "inventory_movements",
        ["store_id", "product_id", sa.text("id DESC")],
    )
    op.create_index(
        "idx_inv_mov_game_day",
        "inventory_movements",
        ["game_session_id", sa.text("game_day DESC")],
    )

    # ------------------------------------------------------------------
    # 11. purchase_orders
    # ------------------------------------------------------------------
    op.create_table(
        "purchase_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "operation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("business_operations.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=12), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("skip_reason", sa.String(length=64), nullable=True),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("discount_rate", sa.Numeric(5, 4), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("operation_id", name="uq_purchase_orders_operation_id"),
        sa.CheckConstraint("game_day >= 1", name="ck_purchase_orders_game_day"),
        sa.CheckConstraint("source IN ('MANUAL','AUTO')", name="ck_purchase_orders_source"),
        sa.CheckConstraint(
            "status IN ('COMPLETED','PARTIAL','SKIPPED')",
            name="ck_purchase_orders_status",
        ),
        sa.CheckConstraint("total_amount >= 0", name="ck_purchase_orders_total_amount"),
        sa.CheckConstraint(
            "discount_rate >= 0 AND discount_rate < 0.5",
            name="ck_purchase_orders_discount_rate",
        ),
        sa.CheckConstraint(
            "(status = 'SKIPPED' AND operation_id IS NULL AND total_amount = 0) "
            "OR (status IN ('COMPLETED','PARTIAL') AND operation_id IS NOT NULL)",
            name="ck_purchase_orders_status_operation",
        ),
    )
    op.create_index(
        "idx_po_game_day",
        "purchase_orders",
        ["game_session_id", sa.text("game_day DESC"), sa.text("created_at DESC")],
    )

    # ------------------------------------------------------------------
    # 12. purchase_order_items
    # ------------------------------------------------------------------
    op.create_table(
        "purchase_order_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "purchase_order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("purchase_orders.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("requested_qty", sa.Integer(), nullable=False),
        sa.Column("fulfilled_qty", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(14, 2), nullable=False),
        sa.Column("line_total", sa.Numeric(14, 2), nullable=False),
        sa.UniqueConstraint("purchase_order_id", "product_id", name="uq_po_items_order_product"),
        sa.CheckConstraint("requested_qty > 0", name="ck_po_items_requested_qty"),
        sa.CheckConstraint(
            "fulfilled_qty >= 0 AND fulfilled_qty <= requested_qty",
            name="ck_po_items_fulfilled_qty",
        ),
        sa.CheckConstraint("unit_cost > 0", name="ck_po_items_unit_cost"),
        sa.CheckConstraint("line_total >= 0", name="ck_po_items_line_total"),
    )

    # ------------------------------------------------------------------
    # 13. demand_reset_logs (Append-Only #5)
    # ------------------------------------------------------------------
    op.create_table(
        "demand_reset_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("affected_product_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reputation_reset", sa.Boolean(), nullable=False),
        sa.Column("reputation_before", sa.Numeric(5, 2), nullable=False),
        sa.Column("reputation_after", sa.Numeric(5, 2), nullable=False),
        sa.Column("snapshot_before_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("game_day >= 1", name="ck_demand_reset_logs_game_day"),
        sa.CheckConstraint("scope IN ('STORE','PRODUCTS')", name="ck_demand_reset_logs_scope"),
    )
    op.create_index(
        "idx_demand_reset_game_store",
        "demand_reset_logs",
        ["game_session_id", "store_id", sa.text("created_at DESC")],
    )

    # ------------------------------------------------------------------
    # 14. daily_financial_reports (Append-Only #6)
    # ------------------------------------------------------------------
    op.create_table(
        "daily_financial_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("revenue", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("cogs", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("gross_profit", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("spoilage_loss", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("opex_total", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("net_profit", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("purchases_cash_out", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("capex_cash_out", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("owner_withdrawals_out", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("net_cash_flow", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("business_cash_end", sa.Numeric(14, 2), nullable=True),
        sa.Column("owner_wallet_end", sa.Numeric(14, 2), nullable=True),
        sa.Column("inventory_value_end", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("business_equity_end", sa.Numeric(14, 2), nullable=True),
        sa.Column("total_owner_wealth_end", sa.Numeric(14, 2), nullable=True),
        sa.Column("units_sold", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("lost_demand_units", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("reputation_end", sa.Numeric(5, 2), nullable=False),
        sa.UniqueConstraint(
            "game_session_id",
            "store_id",
            "game_day",
            name="uq_daily_financial_reports_scope_day",
            postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint("game_day >= 1", name="ck_daily_financial_reports_game_day"),
        sa.CheckConstraint("units_sold >= 0", name="ck_daily_financial_reports_units_sold"),
        sa.CheckConstraint("lost_demand_units >= 0", name="ck_daily_financial_reports_lost_demand"),
        sa.CheckConstraint(
            "(store_id IS NULL AND business_cash_end IS NOT NULL AND owner_wallet_end IS NOT NULL "
            "AND business_equity_end IS NOT NULL AND total_owner_wealth_end IS NOT NULL) "
            "OR (store_id IS NOT NULL AND business_cash_end IS NULL AND owner_wallet_end IS NULL "
            "AND business_equity_end IS NULL AND total_owner_wealth_end IS NULL "
            "AND owner_withdrawals_out = 0.00)",
            name="ck_daily_financial_reports_scope_split",
        ),
    )
    op.create_index(
        "idx_reports_game_day",
        "daily_financial_reports",
        ["game_session_id", sa.text("game_day DESC")],
    )

    # ------------------------------------------------------------------
    # 15. daily_product_metrics (Append-Only #7)
    # ------------------------------------------------------------------
    op.create_table(
        "daily_product_metrics",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("retail_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("ref_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("demanded_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("spillover_in_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("sold_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("lost_demand_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("spoiled_qty", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("revenue", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("cogs", sa.Numeric(14, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("demand_factors_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.UniqueConstraint("store_id", "product_id", "game_day", name="uq_daily_product_metrics_day"),
        sa.CheckConstraint("game_day >= 1", name="ck_daily_product_metrics_game_day"),
        sa.CheckConstraint("retail_price > 0", name="ck_daily_product_metrics_retail_price"),
        sa.CheckConstraint("ref_price > 0", name="ck_daily_product_metrics_ref_price"),
        sa.CheckConstraint("demanded_qty >= 0", name="ck_daily_product_metrics_demanded_qty"),
        sa.CheckConstraint("spillover_in_qty >= 0", name="ck_daily_product_metrics_spillover_qty"),
        sa.CheckConstraint("sold_qty >= 0", name="ck_daily_product_metrics_sold_qty"),
        sa.CheckConstraint("lost_demand_qty >= 0", name="ck_daily_product_metrics_lost_demand_qty"),
        sa.CheckConstraint("spoiled_qty >= 0", name="ck_daily_product_metrics_spoiled_qty"),
    )
    op.create_index(
        "idx_prod_metrics_game_day",
        "daily_product_metrics",
        ["game_session_id", sa.text("game_day DESC")],
    )

    # ------------------------------------------------------------------
    # 16. daily_events
    # ------------------------------------------------------------------
    op.create_table(
        "daily_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("game_day", sa.Integer(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("message", sa.String(length=255), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("game_day >= 1", name="ck_daily_events_game_day"),
        sa.CheckConstraint(
            "severity IN ('INFO','WARNING','ALERT','MILESTONE')",
            name="ck_daily_events_severity",
        ),
    )
    op.create_index(
        "idx_events_game_day",
        "daily_events",
        ["game_session_id", sa.text("game_day DESC"), sa.text("created_at DESC")],
    )

    # ------------------------------------------------------------------
    # 17. idempotency_records
    # ------------------------------------------------------------------
    op.create_table(
        "idempotency_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "game_session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("game_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("endpoint", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.CHAR(length=64), nullable=False),
        sa.Column("response_status", sa.SmallInteger(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint(
            "game_session_id",
            "idempotency_key",
            "endpoint",
            name="uq_idempotency_game_key_endpoint",
        ),
    )

    # ------------------------------------------------------------------
    # Append-Only Immutability Trigger Function + 7 Triggers
    # ------------------------------------------------------------------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_append_only_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is append-only; % operations are prohibited', TG_TABLE_NAME, TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    for table_name in APPEND_ONLY_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER trg_{table_name}_append_only
            BEFORE UPDATE OR DELETE ON {table_name}
            FOR EACH ROW
            EXECUTE FUNCTION prevent_append_only_mutation();
            """
        )

    # ------------------------------------------------------------------
    # Canonical Seed Data (2 Store Tiers, 3 Districts, 12 SKUs)
    # ------------------------------------------------------------------
    store_tiers_table = sa.table(
        "store_tiers",
        sa.column("tier", sa.SmallInteger),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("upgrade_cost", sa.Numeric),
        sa.column("open_new_cost", sa.Numeric),
        sa.column("min_reputation_required", sa.Numeric),
        sa.column("min_day_required", sa.Integer),
        sa.column("storage_capacity", sa.Integer),
        sa.column("max_sku_slots", sa.Integer),
        sa.column("daily_rent", sa.Numeric),
        sa.column("daily_salary", sa.Numeric),
        sa.column("daily_utilities", sa.Numeric),
        sa.column("foot_traffic_mult", sa.Numeric),
        sa.column("wholesale_discount_rate", sa.Numeric),
        sa.column("auto_restock_unlocked", sa.Boolean),
    )
    op.bulk_insert(
        store_tiers_table,
        [
            {
                "tier": 1,
                "code": "STALL",
                "name": "Ларёк",
                "upgrade_cost": Decimal("0.00"),
                "open_new_cost": Decimal("100000.00"),
                "min_reputation_required": Decimal("0.00"),
                "min_day_required": 1,
                "storage_capacity": 200,
                "max_sku_slots": 6,
                "daily_rent": Decimal("1500.00"),
                "daily_salary": Decimal("1800.00"),
                "daily_utilities": Decimal("500.00"),
                "foot_traffic_mult": Decimal("1.0000"),
                "wholesale_discount_rate": Decimal("0.0000"),
                "auto_restock_unlocked": True,
            },
            {
                "tier": 2,
                "code": "SHOP",
                "name": "Магазин",
                "upgrade_cost": Decimal("120000.00"),
                "open_new_cost": Decimal("220000.00"),
                "min_reputation_required": Decimal("55.00"),
                "min_day_required": 5,
                "storage_capacity": 600,
                "max_sku_slots": 12,
                "daily_rent": Decimal("4000.00"),
                "daily_salary": Decimal("4200.00"),
                "daily_utilities": Decimal("1300.00"),
                "foot_traffic_mult": Decimal("2.2000"),
                "wholesale_discount_rate": Decimal("0.0500"),
                "auto_restock_unlocked": True,
            },
        ],
    )

    location_templates_table = sa.table(
        "location_templates",
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("traffic_mult", sa.Numeric),
        sa.column("rent_mult", sa.Numeric),
        sa.column("price_sensitivity_mult", sa.Numeric),
    )
    op.bulk_insert(
        location_templates_table,
        [
            {
                "code": "RESIDENTIAL",
                "name": "Спальный район",
                "traffic_mult": Decimal("1.0000"),
                "rent_mult": Decimal("1.0000"),
                "price_sensitivity_mult": Decimal("1.0000"),
            },
            {
                "code": "SUBURB",
                "name": "Пригородный квартал",
                "traffic_mult": Decimal("0.8500"),
                "rent_mult": Decimal("0.8000"),
                "price_sensitivity_mult": Decimal("1.1500"),
            },
            {
                "code": "DOWNTOWN",
                "name": "Деловой центр",
                "traffic_mult": Decimal("1.3500"),
                "rent_mult": Decimal("1.4500"),
                "price_sensitivity_mult": Decimal("0.8500"),
            },
        ],
    )

    products_table = sa.table(
        "products",
        sa.column("sku_code", sa.String),
        sa.column("name", sa.String),
        sa.column("category", sa.String),
        sa.column("min_store_tier", sa.SmallInteger),
        sa.column("base_purchase_price", sa.Numeric),
        sa.column("base_market_price", sa.Numeric),
        sa.column("base_daily_demand", sa.Numeric),
        sa.column("price_elasticity", sa.Numeric),
        sa.column("spoilage_rate_daily", sa.Numeric),
        sa.column("is_perishable", sa.Boolean),
        sa.column("weekend_demand_mult", sa.Numeric),
        sa.column("icon_key", sa.String),
    )
    op.bulk_insert(
        products_table,
        [
            # Tier 1 — Ларёк (6 SKUs across 3 categories)
            {
                "sku_code": "DRK-WATER",
                "name": "Питьевая вода 0.5л",
                "category": "BEVERAGES",
                "min_store_tier": 1,
                "base_purchase_price": Decimal("25.00"),
                "base_market_price": Decimal("55.00"),
                "base_daily_demand": Decimal("22.00"),
                "price_elasticity": Decimal("1.100"),
                "spoilage_rate_daily": Decimal("0.0000"),
                "is_perishable": False,
                "weekend_demand_mult": Decimal("1.150"),
                "icon_key": "water_bottle",
            },
            {
                "sku_code": "DRK-SODA",
                "name": "Лимонад 0.5л",
                "category": "BEVERAGES",
                "min_store_tier": 1,
                "base_purchase_price": Decimal("40.00"),
                "base_market_price": Decimal("85.00"),
                "base_daily_demand": Decimal("16.00"),
                "price_elasticity": Decimal("1.300"),
                "spoilage_rate_daily": Decimal("0.0000"),
                "is_perishable": False,
                "weekend_demand_mult": Decimal("1.250"),
                "icon_key": "soda_can",
            },
            {
                "sku_code": "BAK-BREAD",
                "name": "Свежий батон",
                "category": "BAKERY",
                "min_store_tier": 1,
                "base_purchase_price": Decimal("30.00"),
                "base_market_price": Decimal("65.00"),
                "base_daily_demand": Decimal("20.00"),
                "price_elasticity": Decimal("0.950"),
                "spoilage_rate_daily": Decimal("0.1500"),
                "is_perishable": True,
                "weekend_demand_mult": Decimal("1.100"),
                "icon_key": "bread_loaf",
            },
            {
                "sku_code": "BAK-BUN",
                "name": "Сдобная булочка",
                "category": "BAKERY",
                "min_store_tier": 1,
                "base_purchase_price": Decimal("28.00"),
                "base_market_price": Decimal("60.00"),
                "base_daily_demand": Decimal("18.00"),
                "price_elasticity": Decimal("1.200"),
                "spoilage_rate_daily": Decimal("0.2000"),
                "is_perishable": True,
                "weekend_demand_mult": Decimal("1.200"),
                "icon_key": "sweet_bun",
            },
            {
                "sku_code": "SNK-CHIPS",
                "name": "Картофельные чипсы",
                "category": "SNACKS",
                "min_store_tier": 1,
                "base_purchase_price": Decimal("55.00"),
                "base_market_price": Decimal("120.00"),
                "base_daily_demand": Decimal("14.00"),
                "price_elasticity": Decimal("1.350"),
                "spoilage_rate_daily": Decimal("0.0000"),
                "is_perishable": False,
                "weekend_demand_mult": Decimal("1.300"),
                "icon_key": "chips_bag",
            },
            {
                "sku_code": "SNK-CHOC",
                "name": "Шоколадный батончик",
                "category": "SNACKS",
                "min_store_tier": 1,
                "base_purchase_price": Decimal("45.00"),
                "base_market_price": Decimal("95.00"),
                "base_daily_demand": Decimal("15.00"),
                "price_elasticity": Decimal("1.250"),
                "spoilage_rate_daily": Decimal("0.0000"),
                "is_perishable": False,
                "weekend_demand_mult": Decimal("1.200"),
                "icon_key": "chocolate_bar",
            },
            # Tier 2 — Магазин (6 additional SKUs, total 12 SKUs)
            {
                "sku_code": "DRK-COFFEE",
                "name": "Кофе в зёрнах 250г",
                "category": "BEVERAGES",
                "min_store_tier": 2,
                "base_purchase_price": Decimal("220.00"),
                "base_market_price": Decimal("420.00"),
                "base_daily_demand": Decimal("8.00"),
                "price_elasticity": Decimal("1.150"),
                "spoilage_rate_daily": Decimal("0.0000"),
                "is_perishable": False,
                "weekend_demand_mult": Decimal("1.100"),
                "icon_key": "coffee_pack",
            },
            {
                "sku_code": "DRY-MILK",
                "name": "Молоко 1л",
                "category": "DAIRY",
                "min_store_tier": 2,
                "base_purchase_price": Decimal("60.00"),
                "base_market_price": Decimal("110.00"),
                "base_daily_demand": Decimal("18.00"),
                "price_elasticity": Decimal("0.900"),
                "spoilage_rate_daily": Decimal("0.1200"),
                "is_perishable": True,
                "weekend_demand_mult": Decimal("1.050"),
                "icon_key": "milk_carton",
            },
            {
                "sku_code": "DRY-YOGURT",
                "name": "Йогурт фруктовый",
                "category": "DAIRY",
                "min_store_tier": 2,
                "base_purchase_price": Decimal("45.00"),
                "base_market_price": Decimal("90.00"),
                "base_daily_demand": Decimal("15.00"),
                "price_elasticity": Decimal("1.150"),
                "spoilage_rate_daily": Decimal("0.1000"),
                "is_perishable": True,
                "weekend_demand_mult": Decimal("1.100"),
                "icon_key": "yogurt_cup",
            },
            {
                "sku_code": "DRY-CHEESE",
                "name": "Сыр полутвёрдый 200г",
                "category": "DAIRY",
                "min_store_tier": 2,
                "base_purchase_price": Decimal("150.00"),
                "base_market_price": Decimal("290.00"),
                "base_daily_demand": Decimal("10.00"),
                "price_elasticity": Decimal("1.200"),
                "spoilage_rate_daily": Decimal("0.0500"),
                "is_perishable": True,
                "weekend_demand_mult": Decimal("1.150"),
                "icon_key": "cheese_wedge",
            },
            {
                "sku_code": "BAK-CROISSANT",
                "name": "Круассан с кремом",
                "category": "BAKERY",
                "min_store_tier": 2,
                "base_purchase_price": Decimal("50.00"),
                "base_market_price": Decimal("115.00"),
                "base_daily_demand": Decimal("12.00"),
                "price_elasticity": Decimal("1.300"),
                "spoilage_rate_daily": Decimal("0.2500"),
                "is_perishable": True,
                "weekend_demand_mult": Decimal("1.250"),
                "icon_key": "croissant",
            },
            {
                "sku_code": "SNK-NUTS",
                "name": "Ореховый микс 150г",
                "category": "SNACKS",
                "min_store_tier": 2,
                "base_purchase_price": Decimal("130.00"),
                "base_market_price": Decimal("260.00"),
                "base_daily_demand": Decimal("9.00"),
                "price_elasticity": Decimal("1.400"),
                "spoilage_rate_daily": Decimal("0.0000"),
                "is_perishable": False,
                "weekend_demand_mult": Decimal("1.200"),
                "icon_key": "nuts_pack",
            },
        ],
    )


def downgrade() -> None:
    for table_name in APPEND_ONLY_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_append_only ON {table_name};")
    op.execute("DROP FUNCTION IF EXISTS prevent_append_only_mutation();")

    op.drop_table("idempotency_records")
    op.drop_table("daily_events")
    op.drop_table("daily_product_metrics")
    op.drop_table("daily_financial_reports")
    op.drop_table("demand_reset_logs")
    op.drop_table("purchase_order_items")
    op.drop_table("purchase_orders")
    op.drop_table("inventory_movements")
    op.drop_table("owner_wallet_transactions")
    op.drop_table("ledger_entries")
    op.drop_table("business_operations")
    op.drop_table("store_inventory")
    op.drop_table("stores")
    op.drop_table("products")
    op.drop_table("location_templates")
    op.drop_table("store_tiers")
    op.drop_table("game_sessions")
