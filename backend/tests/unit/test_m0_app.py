import logging

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

import app.models  # noqa: F401
from app.core.base import Base
from app.core.config import ConfigurationError, get_settings, load_settings
from app.core.database import check_database_health
from app.main import app as fastapi_app
from app.main import create_app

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


def test_orm_metadata_has_exact_17_canonical_tables() -> None:
    registered = set(Base.metadata.tables.keys())
    assert len(registered) == 17
    assert registered == CANONICAL_17_TABLES


def test_health_returns_503_rfc7807_plain_uri_without_db_error_disclosure(
    monkeypatch, caplog
) -> None:
    class _BrokenEngine:
        def connect(self):
            raise RuntimeError(
                "FATAL: password authentication failed for "
                "postgresql+psycopg://u:LEAKED_DB_CRED_999@db:5432/secretdb"
            )

    monkeypatch.setattr("app.core.database.get_engine", lambda: _BrokenEngine())

    with caplog.at_level(logging.WARNING, logger="app.core.database"):
        client = TestClient(fastapi_app)
        response = client.get("/health")

    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")

    body = response.json()
    assert body["status"] == 503
    assert body["error_code"] == "SERVICE_UNAVAILABLE"
    assert body["type"] == "https://fullstack-500.local/problems/service-unavailable"
    # Ensure RFC 7807 `type` is a plain URI, not a Markdown link
    assert "[" not in body["type"] and "](" not in body["type"]
    assert body["details"]["database"] == {"status": "unavailable", "available": False}

    # Ensure raw DB error and credentials never leak to HTTP response or logs (W-02)
    assert "LEAKED_DB_CRED_999" not in response.text
    assert "postgresql+psycopg://" not in response.text
    assert "password authentication failed" not in response.text
    for record in caplog.records:
        assert "LEAKED_DB_CRED_999" not in record.getMessage()
        assert "postgresql+psycopg://" not in record.getMessage()
        assert "RuntimeError" in record.getMessage()


def test_check_database_health_returns_safe_code_on_exception(caplog) -> None:
    class _FailingEngine:
        def connect(self):
            raise ConnectionError("could not connect to postgresql://u:SUPER_SECRET_X@host/db")

    with caplog.at_level(logging.WARNING, logger="app.core.database"):
        ok, err_code = check_database_health(db_engine=_FailingEngine())  # type: ignore[arg-type]

    assert ok is False
    assert err_code == "database_unavailable"
    assert all("SUPER_SECRET_X" not in r.getMessage() for r in caplog.records)


def test_http_404_returns_rfc7807_problem_json() -> None:
    client = TestClient(fastapi_app)
    response = client.get("/non-existent-route-m02")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")

    body = response.json()
    assert body["status"] == 404
    assert body["error_code"] == "NOT_FOUND"
    assert body["type"] == "https://fullstack-500.local/problems/not-found"
    assert body["instance"] == "/non-existent-route-m02"


def test_http_405_returns_rfc7807_and_preserves_allow_header() -> None:
    client = TestClient(fastapi_app)
    response = client.post("/health")
    assert response.status_code == 405
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "allow" in response.headers
    assert "GET" in response.headers["allow"]

    body = response.json()
    assert body["status"] == 405
    assert body["error_code"] == "METHOD_NOT_ALLOWED"
    assert body["type"] == "https://fullstack-500.local/problems/method-not-allowed"
    assert body["instance"] == "/health"


def test_validation_error_is_json_safe_and_omits_sensitive_input() -> None:
    test_app = create_app()

    class _SamplePayload(BaseModel):
        secret_code: str

        @field_validator("secret_code")
        @classmethod
        def _must_be_digits(cls, value: str) -> str:
            if not value.isdigit():
                raise ValueError("must contain digits only")
            return value

    @test_app.post("/_test/validate")
    def _validate_endpoint(payload: _SamplePayload) -> dict[str, str]:
        return {"ok": payload.secret_code}

    client = TestClient(test_app)
    response = client.post("/_test/validate", json={"secret_code": "SENSITIVE_INPUT_TOKEN_777"})

    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "SENSITIVE_INPUT_TOKEN_777" not in response.text

    body = response.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert body["type"] == "https://fullstack-500.local/problems/validation-error"
    assert len(body["details"]["errors"]) == 1
    err = body["details"]["errors"][0]
    assert set(err.keys()) == {"loc", "msg", "type"}
    assert err["loc"] == ["body", "secret_code"]


def test_missing_database_url_raises_clear_configuration_error(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ConfigurationError, match="database_url"):
        load_settings(env_file=None)


@pytest.mark.parametrize(
    "valid_url",
    [
        "postgresql+psycopg://user:pass@db:5432/fullstack500",
        "postgresql://user:pass@127.0.0.1:5432/fullstack500",
        "  postgresql+psycopg://user:pass@localhost:5432/fullstack500  ",
    ],
)
def test_database_url_validation_accepts_supported_postgres_urls(
    monkeypatch, valid_url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", valid_url)
    settings = load_settings(env_file=None)
    assert settings.database_url == valid_url.strip()


@pytest.mark.parametrize(
    "invalid_url",
    [
        "",
        "   \t  ",
        "not-a-valid-url",
        "sqlite:///tmp/local.db",
        "mysql://user:SENSITIVE_PW_888@db:3306/app",
        "postgresql+psycopg://user:SENSITIVE_PW_888@db:5432",
        "postgresql+psycopg:///only_db_no_host",
    ],
)
def test_database_url_validation_rejects_invalid_urls_without_leaking_value(
    monkeypatch, invalid_url: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", invalid_url)
    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(env_file=None)
    assert "SENSITIVE_PW_888" not in str(exc_info.value)


def test_app_lifespan_validates_required_config_on_startup(monkeypatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr("app.core.config.load_settings", lambda: load_settings(env_file=None))
    get_settings.cache_clear()
    try:
        with pytest.raises(ConfigurationError):
            with TestClient(create_app()):
                pass
    finally:
        get_settings.cache_clear()
