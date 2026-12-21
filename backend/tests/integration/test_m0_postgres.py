import json
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.database import get_engine, get_session_factory
from app.main import app as fastapi_app
from app.models import BusinessOperation, GameSession

CANONICAL_17_TABLES = {
    "game_sessions",
    "store_tiers",
    "location_templates",
    "products",
    "stores",
    "store_inventory",
    "business_operations",
    "ledger_entries",
    "owner_wallet_transactions",
    "inventory_movements",
    "purchase_orders",
    "purchase_order_items",
    "demand_reset_logs",
    "daily_financial_reports",
    "daily_product_metrics",
    "daily_events",
    "idempotency_records",
}

APPEND_ONLY_7_TABLES = {
    "business_operations",
    "ledger_entries",
    "owner_wallet_transactions",
    "inventory_movements",
    "demand_reset_logs",
    "daily_financial_reports",
    "daily_product_metrics",
}


def test_live_health_endpoints_return_200() -> None:
    settings = get_settings()
    client = TestClient(fastapi_app)
    for path in ("/health", "/api/v1/health"):
        resp = client.get(path)
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["project_name"] == settings.project_name
        assert data["version"] == settings.project_version
        assert data["architecture_version"] == settings.architecture_version
        assert data["database"]["status"] == "connected"
        assert data["database"]["available"] is True


def test_public_schema_has_exact_17_canonical_tables() -> None:
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_type = 'BASE TABLE'
                ORDER BY table_name
                """
            )
        ).scalars().all()
    actual = set(rows)
    assert len(actual) == 17, f"Expected 17 tables, found {len(actual)}: {sorted(actual)}"
    assert actual == CANONICAL_17_TABLES


def test_all_foreign_keys_use_on_delete_restrict() -> None:
    with get_engine().connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT tc.table_name, tc.constraint_name, rc.delete_rule
                FROM information_schema.table_constraints tc
                JOIN information_schema.referential_constraints rc
                  ON tc.constraint_name = rc.constraint_name
                 AND tc.constraint_schema = rc.constraint_schema
                WHERE tc.table_schema = 'public'
                  AND tc.constraint_type = 'FOREIGN KEY'
                """
            )
        ).all()
    assert len(rows) > 0
    non_restrict = [row for row in rows if row.delete_rule != "RESTRICT"]
    assert non_restrict == [], f"Found FKs without ON DELETE RESTRICT: {non_restrict}"


def test_seed_data_is_loaded() -> None:
    with get_engine().connect() as conn:
        tiers = conn.execute(
            text(
                """
                SELECT tier, code, name, storage_capacity, max_sku_slots,
                       (daily_rent + daily_salary + daily_utilities) AS opex_total
                FROM store_tiers
                ORDER BY tier
                """
            )
        ).mappings().all()
        assert len(tiers) == 2
        assert tiers[0]["tier"] == 1
        assert tiers[0]["name"] == "Ларёк"
        assert tiers[0]["storage_capacity"] == 200
        assert tiers[0]["max_sku_slots"] == 6
        assert tiers[0]["opex_total"] == Decimal("3800.00")

        assert tiers[1]["tier"] == 2
        assert tiers[1]["name"] == "Магазин"
        assert tiers[1]["storage_capacity"] == 600
        assert tiers[1]["max_sku_slots"] == 12
        assert tiers[1]["opex_total"] == Decimal("9500.00")

        locations = conn.execute(
            text("SELECT code, name, traffic_mult FROM location_templates ORDER BY id")
        ).mappings().all()
        assert len(locations) == 3
        for loc in locations:
            assert Decimal("0.8500") <= loc["traffic_mult"] <= Decimal("1.3500")

        products_count = conn.execute(text("SELECT COUNT(*) FROM products")).scalar_one()
        tier1_products = conn.execute(
            text("SELECT COUNT(*) FROM products WHERE min_store_tier = 1")
        ).scalar_one()
        tier2_products = conn.execute(
            text("SELECT COUNT(*) FROM products WHERE min_store_tier = 2")
        ).scalar_one()
        assert products_count == 12
        assert tier1_products == 6
        assert tier2_products == 6


def test_orm_insert_business_operation_populates_seq_no() -> None:
    """Verify ORM BusinessOperation insert populates seq_no from PostgreSQL sequence (W-04)."""
    session_factory = get_session_factory()
    with get_engine().connect() as conn:
        trans = conn.begin()
        session = session_factory(bind=conn)
        try:
            game = GameSession(
                id=uuid4(),
                player_token=uuid4(),
                name="ORM Seq Test",
                status="ACTIVE",
                business_cash_balance=Decimal("150000.00"),
                rng_seed=99,
            )
            session.add(game)
            session.flush()

            op = BusinessOperation(
                id=uuid4(),
                game_session_id=game.id,
                store_id=None,
                game_day=1,
                operation_type="INITIAL_CAPITAL",
                business_cash_delta=Decimal("150000.00"),
                business_cash_after=Decimal("150000.00"),
                summary="ORM initial capital insert test",
            )
            session.add(op)
            session.flush()

            assert isinstance(op.seq_no, int)
            assert op.seq_no > 0
        finally:
            session.close()
            trans.rollback()


def test_seven_append_only_triggers_block_update_and_delete() -> None:
    with get_engine().connect() as conn:
        trigger_tables = set(
            conn.execute(
                text(
                    """
                    SELECT DISTINCT event_object_table
                    FROM information_schema.triggers
                    WHERE trigger_schema = 'public'
                      AND action_statement LIKE '%prevent_append_only_mutation%'
                    """
                )
            ).scalars().all()
        )
        assert trigger_tables == APPEND_ONLY_7_TABLES

    # Exercise actual INSERT + blocked UPDATE/DELETE inside a rolled-back transaction
    with get_engine().connect() as conn:
        trans = conn.begin()
        try:
            game_id = uuid4()
            player_token = uuid4()
            store_id = uuid4()
            op_id = uuid4()
            reset_id = uuid4()
            report_id = uuid4()
            metric_id = uuid4()

            loc_id = conn.execute(
                text("SELECT id FROM location_templates ORDER BY id LIMIT 1")
            ).scalar_one()
            prod_id = conn.execute(
                text("SELECT id FROM products ORDER BY id LIMIT 1")
            ).scalar_one()

            conn.execute(
                text(
                    """
                    INSERT INTO game_sessions (id, player_token, name, status, business_cash_balance, rng_seed)
                    VALUES (:id, :pt, 'Trigger Test', 'ACTIVE', 150000.00, 42)
                    """
                ),
                {"id": game_id, "pt": player_token},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO stores (id, game_session_id, name, tier, location_id, opened_on_day)
                    VALUES (:id, :gid, 'Ларёк #1', 1, :loc, 1)
                    """
                ),
                {"id": store_id, "gid": game_id, "loc": loc_id},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO business_operations (
                        id, game_session_id, store_id, game_day, operation_type,
                        business_cash_delta, owner_wallet_delta, business_cash_after, summary
                    )
                    VALUES (:id, :gid, :sid, 1, 'OWNER_WITHDRAWAL', -1000.00, 1000.00, 149000.00, 'Test')
                    """
                ),
                {"id": op_id, "gid": game_id, "sid": store_id},
            )
            ledger_id = conn.execute(
                text(
                    """
                    INSERT INTO ledger_entries (
                        operation_id, game_session_id, store_id, game_day,
                        entry_type, amount, balance_after, description
                    )
                    VALUES (:oid, :gid, :sid, 1, 'OWNER_WITHDRAWAL', -1000.00, 149000.00, 'Test')
                    RETURNING id
                    """
                ),
                {"oid": op_id, "gid": game_id, "sid": store_id},
            ).scalar_one()
            wallet_tx_id = conn.execute(
                text(
                    """
                    INSERT INTO owner_wallet_transactions (
                        operation_id, ledger_entry_id, game_session_id, game_day,
                        tx_type, amount, wallet_balance_after, note
                    )
                    VALUES (:oid, :lid, :gid, 1, 'WITHDRAWAL_FROM_BUSINESS', 1000.00, 1000.00, 'Test')
                    RETURNING id
                    """
                ),
                {"oid": op_id, "lid": ledger_id, "gid": game_id},
            ).scalar_one()
            inv_mov_id = conn.execute(
                text(
                    """
                    INSERT INTO inventory_movements (
                        operation_id, game_session_id, store_id, product_id, game_day,
                        movement_type, quantity_delta, balance_after_qty, unit_cost, total_cost
                    )
                    VALUES (:oid, :gid, :sid, :pid, 1, 'PURCHASE', 10, 10, 25.0000, 250.00)
                    RETURNING id
                    """
                ),
                {"oid": op_id, "gid": game_id, "sid": store_id, "pid": prod_id},
            ).scalar_one()
            conn.execute(
                text(
                    """
                    INSERT INTO demand_reset_logs (
                        id, game_session_id, store_id, game_day, scope,
                        affected_product_ids, reputation_reset, reputation_before,
                        reputation_after, snapshot_before_json
                    )
                    VALUES (
                        :id, :gid, :sid, 1, 'STORE',
                        CAST(:pids AS jsonb), false, 50.00, 50.00, CAST(:snap AS jsonb)
                    )
                    """
                ),
                {
                    "id": reset_id,
                    "gid": game_id,
                    "sid": store_id,
                    "pids": json.dumps([prod_id]),
                    "snap": json.dumps({"demand_index": "1.0000"}),
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO daily_financial_reports (
                        id, game_session_id, store_id, game_day,
                        business_cash_end, owner_wallet_end, inventory_value_end,
                        business_equity_end, total_owner_wealth_end, reputation_end
                    )
                    VALUES (:id, :gid, NULL, 1, 149000.00, 1000.00, 250.00, 149250.00, 150250.00, 50.00)
                    """
                ),
                {"id": report_id, "gid": game_id},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO daily_product_metrics (
                        id, game_session_id, store_id, product_id, game_day,
                        retail_price, ref_price, demand_factors_json
                    )
                    VALUES (:id, :gid, :sid, :pid, 1, 55.00, 55.00, CAST(:factors AS jsonb))
                    """
                ),
                {
                    "id": metric_id,
                    "gid": game_id,
                    "sid": store_id,
                    "pid": prod_id,
                    "factors": json.dumps({"base": "22.00"}),
                },
            )

            mutation_checks = [
                ("business_operations", "UPDATE business_operations SET summary = 'x' WHERE id = :id", "DELETE FROM business_operations WHERE id = :id", op_id),
                ("ledger_entries", "UPDATE ledger_entries SET description = 'x' WHERE id = :id", "DELETE FROM ledger_entries WHERE id = :id", ledger_id),
                ("owner_wallet_transactions", "UPDATE owner_wallet_transactions SET note = 'x' WHERE id = :id", "DELETE FROM owner_wallet_transactions WHERE id = :id", wallet_tx_id),
                ("inventory_movements", "UPDATE inventory_movements SET total_cost = 1.00 WHERE id = :id", "DELETE FROM inventory_movements WHERE id = :id", inv_mov_id),
                ("demand_reset_logs", "UPDATE demand_reset_logs SET reason = 'x' WHERE id = :id", "DELETE FROM demand_reset_logs WHERE id = :id", reset_id),
                ("daily_financial_reports", "UPDATE daily_financial_reports SET revenue = 1.00 WHERE id = :id", "DELETE FROM daily_financial_reports WHERE id = :id", report_id),
                ("daily_product_metrics", "UPDATE daily_product_metrics SET sold_qty = 1 WHERE id = :id", "DELETE FROM daily_product_metrics WHERE id = :id", metric_id),
            ]

            for _tbl, update_sql, delete_sql, row_id in mutation_checks:
                with pytest.raises(DBAPIError, match="append-only"):
                    with conn.begin_nested():
                        conn.execute(text(update_sql), {"id": row_id})

                with pytest.raises(DBAPIError, match="append-only"):
                    with conn.begin_nested():
                        conn.execute(text(delete_sql), {"id": row_id})

            # Also verify ON DELETE RESTRICT on parent game_sessions
            with pytest.raises(DBAPIError):
                with conn.begin_nested():
                    conn.execute(text("DELETE FROM game_sessions WHERE id = :id"), {"id": game_id})
        finally:
            trans.rollback()
