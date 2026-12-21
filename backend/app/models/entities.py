from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base


class GameSession(Base):
    __tablename__ = "game_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE','WON','BANKRUPT','ARCHIVED')",
            name="ck_game_sessions_status",
        ),
        CheckConstraint("current_day >= 1", name="ck_game_sessions_current_day"),
        CheckConstraint("owner_wallet_balance >= 0", name="ck_game_sessions_owner_wallet"),
        CheckConstraint("min_cash_reserve >= 0", name="ck_game_sessions_min_cash_reserve"),
        CheckConstraint(
            "consecutive_negative_cash_days >= 0",
            name="ck_game_sessions_neg_cash_days",
        ),
        CheckConstraint(
            "consecutive_profitable_days >= 0",
            name="ck_game_sessions_profitable_days",
        ),
        CheckConstraint("version >= 1", name="ck_game_sessions_version"),
        CheckConstraint(
            "(status = 'ARCHIVED' AND archived_at IS NOT NULL) "
            "OR (status <> 'ARCHIVED' AND archived_at IS NULL)",
            name="ck_game_sessions_archived_consistency",
        ),
        Index("idx_game_sessions_player", "player_token", text("updated_at DESC")),
        Index(
            "idx_game_sessions_active",
            "player_token",
            postgresql_where=text("status <> 'ARCHIVED'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    player_token: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    currency_code: Mapped[str] = mapped_column(CHAR(3), nullable=False, server_default=text("'RUB'"))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    current_day: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    business_cash_balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    owner_wallet_balance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    min_cash_reserve: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("10000.00")
    )
    consecutive_negative_cash_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    consecutive_profitable_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    rng_seed: Mapped[int] = mapped_column(BigInteger, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StoreTier(Base):
    __tablename__ = "store_tiers"
    __table_args__ = (
        UniqueConstraint("code", name="uq_store_tiers_code"),
        CheckConstraint("tier BETWEEN 1 AND 4", name="ck_store_tiers_tier"),
        CheckConstraint("upgrade_cost >= 0", name="ck_store_tiers_upgrade_cost"),
        CheckConstraint("open_new_cost >= 0", name="ck_store_tiers_open_new_cost"),
        CheckConstraint("storage_capacity > 0", name="ck_store_tiers_storage_capacity"),
        CheckConstraint("max_sku_slots > 0", name="ck_store_tiers_max_sku_slots"),
        CheckConstraint("daily_rent >= 0", name="ck_store_tiers_daily_rent"),
        CheckConstraint("daily_salary >= 0", name="ck_store_tiers_daily_salary"),
        CheckConstraint("daily_utilities >= 0", name="ck_store_tiers_daily_utilities"),
        CheckConstraint("foot_traffic_mult > 0", name="ck_store_tiers_foot_traffic_mult"),
        CheckConstraint(
            "wholesale_discount_rate >= 0 AND wholesale_discount_rate < 0.5",
            name="ck_store_tiers_wholesale_discount_rate",
        ),
    )

    tier: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    upgrade_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    open_new_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    min_reputation_required: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, server_default=text("0")
    )
    min_day_required: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    storage_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    max_sku_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    daily_rent: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    daily_salary: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    daily_utilities: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    foot_traffic_mult: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    wholesale_discount_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    auto_restock_unlocked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )


class LocationTemplate(Base):
    __tablename__ = "location_templates"
    __table_args__ = (
        UniqueConstraint("code", name="uq_location_templates_code"),
        CheckConstraint("traffic_mult > 0", name="ck_location_templates_traffic_mult"),
        CheckConstraint("rent_mult > 0", name="ck_location_templates_rent_mult"),
        CheckConstraint(
            "price_sensitivity_mult > 0",
            name="ck_location_templates_price_sensitivity_mult",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    traffic_mult: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    rent_mult: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    price_sensitivity_mult: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), nullable=False, server_default=text("1.0000")
    )


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("sku_code", name="uq_products_sku_code"),
        CheckConstraint("base_purchase_price > 0", name="ck_products_base_purchase_price"),
        CheckConstraint("base_market_price > 0", name="ck_products_base_market_price"),
        CheckConstraint("base_daily_demand > 0", name="ck_products_base_daily_demand"),
        CheckConstraint("price_elasticity > 0", name="ck_products_price_elasticity"),
        CheckConstraint(
            "spoilage_rate_daily >= 0 AND spoilage_rate_daily <= 0.5",
            name="ck_products_spoilage_rate_daily",
        ),
        CheckConstraint("weekend_demand_mult > 0", name="ck_products_weekend_demand_mult"),
        Index("idx_products_category", "category"),
        Index("idx_products_name_lower", text("lower(name)")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sku_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    min_store_tier: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("store_tiers.tier", ondelete="RESTRICT"),
        nullable=False,
    )
    base_purchase_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    base_market_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    base_daily_demand: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    price_elasticity: Mapped[Decimal] = mapped_column(Numeric(5, 3), nullable=False)
    spoilage_rate_daily: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, server_default=text("0")
    )
    is_perishable: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    weekend_demand_mult: Mapped[Decimal] = mapped_column(
        Numeric(5, 3), nullable=False, server_default=text("1.000")
    )
    icon_key: Mapped[str] = mapped_column(String(32), nullable=False)


class Store(Base):
    __tablename__ = "stores"
    __table_args__ = (
        CheckConstraint("reputation BETWEEN 0 AND 100", name="ck_stores_reputation"),
        CheckConstraint("opened_on_day >= 1", name="ck_stores_opened_on_day"),
        Index("idx_stores_game", "game_session_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    tier: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("store_tiers.tier", ondelete="RESTRICT"),
        nullable=False,
    )
    location_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("location_templates.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reputation: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, server_default=text("50.00")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    opened_on_day: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class StoreInventory(Base):
    __tablename__ = "store_inventory"
    __table_args__ = (
        UniqueConstraint("store_id", "product_id", name="uq_store_inventory_store_product"),
        CheckConstraint("quantity >= 0", name="ck_store_inventory_quantity"),
        CheckConstraint("carrying_value >= 0", name="ck_store_inventory_carrying_value"),
        CheckConstraint("cost_pool_qty >= 0", name="ck_store_inventory_cost_pool_qty"),
        CheckConstraint("cost_pool_value >= 0", name="ck_store_inventory_cost_pool_value"),
        CheckConstraint("(quantity = 0 AND carrying_value = 0.00 AND avg_unit_cost = 0.0000 AND cost_pool_qty = 0 AND cost_pool_value = 0.00) OR (quantity > 0 AND cost_pool_qty >= quantity AND cost_pool_value >= carrying_value)", name="ck_store_inventory_empty_pool_consistency"),
        CheckConstraint("avg_unit_cost >= 0", name="ck_store_inventory_avg_unit_cost"),
        CheckConstraint("retail_price > 0", name="ck_store_inventory_retail_price"),
        CheckConstraint(
            "demand_index BETWEEN 0.4000 AND 1.8000",
            name="ck_store_inventory_demand_index",
        ),
        CheckConstraint(
            "perceived_ref_price > 0",
            name="ck_store_inventory_perceived_ref_price",
        ),
        CheckConstraint("reorder_point >= 0", name="ck_store_inventory_reorder_point"),
        CheckConstraint("reorder_quantity >= 0", name="ck_store_inventory_reorder_quantity"),
        CheckConstraint(
            "consecutive_stockout_days >= 0",
            name="ck_store_inventory_stockout_days",
        ),
        Index(
            "idx_store_inventory_auto",
            "store_id",
            postgresql_where=text("auto_restock_enabled = true"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    store_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_listed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    carrying_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default=text("0.00"))
    cost_pool_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    cost_pool_value: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default=text("0.00"))
    avg_unit_cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 4), nullable=False, server_default=text("0.0000")
    )
    retail_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    demand_index: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), nullable=False, server_default=text("1.0000")
    )
    perceived_ref_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    auto_restock_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("10"))
    reorder_quantity: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("25"))
    consecutive_stockout_days: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )


class BusinessOperation(Base):
    __tablename__ = "business_operations"
    __table_args__ = (
        UniqueConstraint("seq_no", name="uq_business_operations_seq_no"),
        CheckConstraint("game_day >= 1", name="ck_business_operations_game_day"),
        CheckConstraint(
            "operation_type IN ('INITIAL_CAPITAL','SALE','PURCHASE','AUTO_PURCHASE',"
            "'SPOILAGE','OPEX','UPGRADE','STORE_OPENING','OWNER_WITHDRAWAL')",
            name="ck_business_operations_type",
        ),
        Index(
            "idx_ops_game_day_seq",
            "game_session_id",
            text("game_day DESC"),
            text("seq_no DESC"),
        ),
        Index(
            "idx_ops_game_type_day",
            "game_session_id",
            "operation_type",
            text("game_day DESC"),
        ),
        Index(
            "idx_ops_game_store_day",
            "game_session_id",
            "store_id",
            text("game_day DESC"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    seq_no: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        server_default=text("nextval('business_operations_seq_no_seq'::regclass)"),
    )
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    store_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=True,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    operation_type: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    total_units_delta: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    business_cash_delta: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    owner_wallet_delta: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    inventory_cost_delta: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    business_cash_after: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    summary: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("game_day >= 1", name="ck_ledger_entries_game_day"),
        CheckConstraint(
            "entry_type IN ('INITIAL_CAPITAL','SALE_REVENUE','PURCHASE_EXPENSE',"
            "'AUTO_PURCHASE_EXPENSE','RENT_EXPENSE','SALARY_EXPENSE','UTILITY_EXPENSE',"
            "'UPGRADE_COST','STORE_OPENING_COST','OWNER_WITHDRAWAL')",
            name="ck_ledger_entries_type",
        ),
        CheckConstraint("amount <> 0", name="ck_ledger_entries_amount_nonzero"),
        Index("idx_ledger_op", "operation_id"),
        Index("idx_ledger_game_day", "game_session_id", text("game_day DESC"), text("id DESC")),
        Index("idx_ledger_game_type_day", "game_session_id", "entry_type", "game_day"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    operation_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("business_operations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    store_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=True,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    entry_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OwnerWalletTransaction(Base):
    __tablename__ = "owner_wallet_transactions"
    __table_args__ = (
        UniqueConstraint("operation_id", name="uq_owner_wallet_tx_operation_id"),
        UniqueConstraint("ledger_entry_id", name="uq_owner_wallet_tx_ledger_entry_id"),
        CheckConstraint("game_day >= 1", name="ck_owner_wallet_tx_game_day"),
        CheckConstraint("tx_type IN ('WITHDRAWAL_FROM_BUSINESS')", name="ck_owner_wallet_tx_type"),
        CheckConstraint("amount > 0", name="ck_owner_wallet_tx_amount"),
        CheckConstraint("wallet_balance_after >= 0", name="ck_owner_wallet_tx_balance_after"),
        Index(
            "idx_owner_wallet_game_day",
            "game_session_id",
            text("game_day DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    operation_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("business_operations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ledger_entry_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("ledger_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    tx_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    wallet_balance_after: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        CheckConstraint("game_day >= 1", name="ck_inventory_movements_game_day"),
        CheckConstraint(
            "movement_type IN ('PURCHASE','AUTO_PURCHASE','SALE','SPOILAGE')",
            name="ck_inventory_movements_type",
        ),
        CheckConstraint("quantity_delta <> 0", name="ck_inventory_movements_qty_delta"),
        CheckConstraint("balance_after_qty >= 0", name="ck_inventory_movements_balance_qty"),
        CheckConstraint("unit_cost >= 0", name="ck_inventory_movements_unit_cost"),
        CheckConstraint("total_cost >= 0", name="ck_inventory_movements_total_cost"),
        CheckConstraint(
            "unit_retail_price IS NULL OR unit_retail_price > 0",
            name="ck_inventory_movements_retail_price",
        ),
        Index("idx_inv_mov_op", "operation_id"),
        Index("idx_inv_mov_store_prod", "store_id", "product_id", text("id DESC")),
        Index("idx_inv_mov_game_day", "game_session_id", text("game_day DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    operation_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("business_operations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    store_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    movement_type: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    total_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    unit_retail_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    line_revenue: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("operation_id", name="uq_purchase_orders_operation_id"),
        CheckConstraint("game_day >= 1", name="ck_purchase_orders_game_day"),
        CheckConstraint("source IN ('MANUAL','AUTO')", name="ck_purchase_orders_source"),
        CheckConstraint(
            "status IN ('COMPLETED','PARTIAL','SKIPPED')",
            name="ck_purchase_orders_status",
        ),
        CheckConstraint("total_amount >= 0", name="ck_purchase_orders_total_amount"),
        CheckConstraint(
            "discount_rate >= 0 AND discount_rate < 0.5",
            name="ck_purchase_orders_discount_rate",
        ),
        CheckConstraint(
            "(status = 'SKIPPED' AND operation_id IS NULL AND total_amount = 0) "
            "OR (status IN ('COMPLETED','PARTIAL') AND operation_id IS NOT NULL)",
            name="ck_purchase_orders_status_operation",
        ),
        Index(
            "idx_po_game_day",
            "game_session_id",
            text("game_day DESC"),
            text("created_at DESC"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    operation_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("business_operations.id", ondelete="RESTRICT"),
        nullable=True,
    )
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    store_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    skip_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    discount_rate: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False, server_default=text("0")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"
    __table_args__ = (
        UniqueConstraint("purchase_order_id", "product_id", name="uq_po_items_order_product"),
        CheckConstraint("requested_qty > 0", name="ck_po_items_requested_qty"),
        CheckConstraint(
            "fulfilled_qty >= 0 AND fulfilled_qty <= requested_qty",
            name="ck_po_items_fulfilled_qty",
        ),
        CheckConstraint("unit_cost > 0", name="ck_po_items_unit_cost"),
        CheckConstraint("line_total >= 0", name="ck_po_items_line_total"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    purchase_order_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("purchase_orders.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    requested_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    fulfilled_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)


class DemandResetLog(Base):
    __tablename__ = "demand_reset_logs"
    __table_args__ = (
        CheckConstraint("game_day >= 1", name="ck_demand_reset_logs_game_day"),
        CheckConstraint("scope IN ('STORE','PRODUCTS')", name="ck_demand_reset_logs_scope"),
        Index(
            "idx_demand_reset_game_store",
            "game_session_id",
            "store_id",
            text("created_at DESC"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    store_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    affected_product_ids: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    reputation_reset: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reputation_before: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    reputation_after: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    snapshot_before_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class DailyFinancialReport(Base):
    __tablename__ = "daily_financial_reports"
    __table_args__ = (
        UniqueConstraint(
            "game_session_id",
            "store_id",
            "game_day",
            name="uq_daily_financial_reports_scope_day",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("game_day >= 1", name="ck_daily_financial_reports_game_day"),
        CheckConstraint("units_sold >= 0", name="ck_daily_financial_reports_units_sold"),
        CheckConstraint("lost_demand_units >= 0", name="ck_daily_financial_reports_lost_demand"),
        CheckConstraint(
            "(store_id IS NULL AND business_cash_end IS NOT NULL AND owner_wallet_end IS NOT NULL "
            "AND business_equity_end IS NOT NULL AND total_owner_wealth_end IS NOT NULL) "
            "OR (store_id IS NOT NULL AND business_cash_end IS NULL AND owner_wallet_end IS NULL "
            "AND business_equity_end IS NULL AND total_owner_wealth_end IS NULL "
            "AND owner_withdrawals_out = 0.00)",
            name="ck_daily_financial_reports_scope_split",
        ),
        Index("idx_reports_game_day", "game_session_id", text("game_day DESC")),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    store_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=True,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default=text("0.00"))
    cogs: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default=text("0.00"))
    gross_profit: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    spoilage_loss: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    opex_total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    net_profit: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    purchases_cash_out: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    capex_cash_out: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    owner_withdrawals_out: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    net_cash_flow: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    business_cash_end: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    owner_wallet_end: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    inventory_value_end: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, server_default=text("0.00")
    )
    business_equity_end: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    total_owner_wealth_end: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    units_sold: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    lost_demand_units: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    reputation_end: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)


class DailyProductMetric(Base):
    __tablename__ = "daily_product_metrics"
    __table_args__ = (
        UniqueConstraint("store_id", "product_id", "game_day", name="uq_daily_product_metrics_day"),
        CheckConstraint("game_day >= 1", name="ck_daily_product_metrics_game_day"),
        CheckConstraint("retail_price > 0", name="ck_daily_product_metrics_retail_price"),
        CheckConstraint("ref_price > 0", name="ck_daily_product_metrics_ref_price"),
        CheckConstraint("demanded_qty >= 0", name="ck_daily_product_metrics_demanded_qty"),
        CheckConstraint("spillover_in_qty >= 0", name="ck_daily_product_metrics_spillover_qty"),
        CheckConstraint("sold_qty >= 0", name="ck_daily_product_metrics_sold_qty"),
        CheckConstraint("lost_demand_qty >= 0", name="ck_daily_product_metrics_lost_demand_qty"),
        CheckConstraint("spoiled_qty >= 0", name="ck_daily_product_metrics_spoiled_qty"),
        Index("idx_prod_metrics_game_day", "game_session_id", text("game_day DESC")),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    store_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
    )
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    retail_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    ref_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    demanded_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    spillover_in_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    sold_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    lost_demand_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    spoiled_qty: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default=text("0.00"))
    cogs: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, server_default=text("0.00"))
    demand_factors_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class DailyEvent(Base):
    __tablename__ = "daily_events"
    __table_args__ = (
        CheckConstraint("game_day >= 1", name="ck_daily_events_game_day"),
        CheckConstraint(
            "severity IN ('INFO','WARNING','ALERT','MILESTONE')",
            name="ck_daily_events_severity",
        ),
        Index(
            "idx_events_game_day",
            "game_session_id",
            text("game_day DESC"),
            text("created_at DESC"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    store_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=True,
    )
    game_day: Mapped[int] = mapped_column(Integer, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(String(255), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint(
            "game_session_id",
            "idempotency_key",
            "endpoint",
            name="uq_idempotency_game_key_endpoint",
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    game_session_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("game_sessions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    response_status: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
