from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

c = TestClient(app)
base = "/api/v1"


def key():
    return {"Idempotency-Key": str(uuid4())}


def check(r, code=200, error=None):
    assert r.status_code == code, (r.request.url, r.text[:200])
    v = r.json()
    if error:
        assert r.headers["content-type"] == "application/problem+json; charset=utf-8"
        assert v["error_code"] == error and v["status"] == code and v["request_id"]
        assert v["type"].endswith("/" + error.lower().replace("_", "-"))
        assert v["instance"] == r.request.url.path and isinstance(v["details"], dict)
    return v


def start():
    token = check(c.post(base + "/session/init", json={}))["player_token"]
    h = {"X-Player-Token": token}
    b = check(
        c.post(base + "/games", json={"name": "Уголок", "rng_seed": 12345}, headers=h),
        201,
    )
    g = base + "/games/" + b["id"]
    return h, g, g + "/stores/" + b["stores"][0]["id"]


def test_registry_and_access():
    schema = c.get("/openapi.json").json()
    assert sum(len(v) for k, v in schema["paths"].items() if k.startswith(base)) == 29
    assert len(check(c.get(base + "/catalog/reference"))["products"]) == 12
    h, g, s = start()
    check(c.get(g), 401, "UNAUTHORIZED")
    check(c.get(g, headers={"X-Player-Token": "invalid"}), 401, "UNAUTHORIZED")
    check(c.get(g, headers={"X-Player-Token": str(uuid4())}), 403, "FORBIDDEN")
    check(c.get(base + "/games/" + str(uuid4()), headers=h), 404, "NOT_FOUND")
    check(c.post(g, headers=h), 405, "METHOD_NOT_ALLOWED")
    check(c.post(s + "/purchases", headers=h, json={"items": []}), 400, "VALIDATION_ERROR")
    check(
        c.post(g + "/advance-day", headers=h, json={"expected_version": 1}),
        400,
        "VALIDATION_ERROR",
    )
    check(
        c.post(g + "/simulate", headers=h | key(), json={"expected_version": 1, "days": 31}),
        400,
        "VALIDATION_ERROR",
    )
    check(c.get(g + "/ledger?limit=201", headers=h), 400, "VALIDATION_ERROR")
    check(c.get(g + "/events?day_from=3&day_to=1", headers=h), 400, "VALIDATION_ERROR")
    check(c.get(s + "/inventory?sort=wrong", headers=h), 400, "VALIDATION_ERROR")
    for amount in (0, -1, "0.001", 0.1, "NaN", "1e40", "9999999999999.99"):
        check(
            c.post(g + "/owner-wallet/withdraw", headers=h | key(), json={"amount": amount}),
            400,
            "VALIDATION_ERROR",
        )
    for amount, err in [
        ("150000.01", "INSUFFICIENT_FUNDS"),
        ("140000.01", "RESERVE_VIOLATION"),
    ]:
        check(
            c.post(g + "/owner-wallet/withdraw", headers=h | key(), json={"amount": amount}),
            422,
            err,
        )
    check(
        c.post(s + "/upgrade", headers=h | key(), json={}),
        422,
        "TIER_REQUIREMENT_NOT_MET",
    )
    check(
        c.post(
            g + "/stores",
            headers=h | key(),
            json=dict(name="Киоск", location_id=1, initial_tier=1),
        ),
        422,
        "TIER_REQUIREMENT_NOT_MET",
    )
    for pid, qty, err in [
        (1, 201, "STORAGE_CAPACITY_EXCEEDED"),
        (7, 1, "PRODUCT_TIER_LOCKED"),
    ]:
        check(
            c.post(
                s + "/purchases",
                headers=h | key(),
                json={"items": [dict(product_id=pid, quantity=qty)]},
            ),
            422,
            err,
        )
    assert check(c.get(g, headers=h))["version"] == 1


def test_create_and_archive():
    h, g, s = start()
    headers = h | key()

    def create(_):
        return check(c.post(base + "/games", headers=headers, json={"name": "Магазин"}), 201)

    with ThreadPoolExecutor(max_workers=3) as pool:
        a, b, d = pool.map(create, range(3))
    assert a == b == d
    check(
        c.post(base + "/games", headers=headers, json={"name": "Другое"}),
        409,
        "IDEMPOTENCY_CONFLICT",
    )
    assert check(c.get(base + "/games?limit=1&offset=1", headers=h))["total"] == 2
    r = check(c.delete(g, headers=h))
    assert r["history_preserved"] and check(c.delete(g, headers=h)) == r
    assert check(c.get(base + "/games", headers=h))["total"] == 1
    assert check(c.get(base + "/games?include_archived=true", headers=h))["total"] == 2
    check(c.patch(g, headers=h, json={"name": "Фото"}), 409, "GAME_NOT_ACTIVE")
    assert check(c.get(g + "/operations", headers=h))["total"] == 1


def test_full_session():
    h, g, s = start()

    def get(path):
        return check(c.get(path, headers=h))

    def post(path, data, code=200):
        headers = h | key()
        v = check(c.post(path, headers=headers, json=data), code)
        assert v == check(c.post(path, json=data, headers=headers), code)
        return v

    assert get(g)["safe_withdrawable_amount"] == "140000.00"
    assert get(s)["inventory"][0]["avg_unit_cost"] == "0.0000"
    assert get(s + "/inventory?stock_status=out")["total"] == 6
    settings = check(
        c.patch(g, headers=h, json={"min_cash_reserve": "12000", "expected_version": 1})
    )
    assert settings["safe_withdrawable_amount"] == "138000.00"
    check(
        c.patch(g, headers=h, json={"name": "Изменение", "expected_version": 1}),
        409,
        "VERSION_CONFLICT",
    )
    shelf = s + "/inventory/1"
    assert (
        check(
            c.patch(
                shelf,
                headers=h,
                json={
                    "retail_price": "54.99",
                    "auto_restock_enabled": True,
                    "reorder_point": 25,
                },
            )
        )["version"]
        == 3
    )
    assert get(s + "/inventory?q=вода&auto_restock=true&sort=-avg_unit_cost")["total"] == 1
    r = post(
        s + "/purchases",
        {"items": [dict(product_id=1, quantity=20), dict(product_id=3, quantity=75)]},
        201,
    )
    assert r["total_amount"] == "2750.00" and r["storage_used_after"] == 95
    assert get(s + "/inventory?stock_status=low")["items"][0]["carrying_value"] == "500.00"
    v = post(
        g + "/owner-wallet/withdraw",
        {"amount": "100.50", "note": "Тест", "expected_version": 4},
        201,
    )
    assert v["owner_wallet_balance_after"] == "100.50" and not v["operating_net_profit_affected"]
    assert get(g + "/owner-wallet")["total_withdrawn"] == "100.50"
    assert (
        get(g + "/owner-wallet/transactions")["items"][0]["ledger_entry_id"] == v["ledger_entry_id"]
    )
    assert (
        get(g + "/operations/" + v["operation_id"])["owner_wallet_transaction"]["amount"]
        == "100.50"
    )
    d = post(g + "/advance-day", {"expected_version": 5})
    assert d["scene_replay"][0]["visits"] and d["scene_replay"][0]["reactions"]
    assert d["consolidated_report"]["owner_withdrawals_out"] == "100.50"
    assert get(g + "/ledger?entry_type=SALE_REVENUE&day_to=1")["total"] > 0
    assert get(g + "/inventory-movements?product_id=1&movement_type=SALE")["total"] > 0
    assert get(g + "/events?severity=WARNING")["total"] > 0
    ops = get(g + "/operations?type=PURCHASE&product_id=1&q=ВОДА&day_from=1")
    assert ops["total"] == 1
    links = get(g + "/operations/" + r["operation_id"])
    assert len(links["inventory_movements"]) == 2 and len(links["purchase_order"]["items"]) == 2
    m = get(g + "/reports/daily/1/products")
    assert "conservation" in m["items"][0]["demand_factors_json"]
    assert (
        get(g + "/reports/daily?store_id=" + s.split("/")[-1])["items"][0]["business_cash_end"]
        is None
    )
    post(
        s + "/demand-reset",
        dict(scope="PRODUCTS", product_ids=[1], reset_reputation=True),
    )
    assert get(g + "/demand-resets")["total"] == 1 and get(g + "/reports/daily/1/products") == m
    sim = post(g + "/simulate", dict(days=7, expected_version=7))
    assert sim["days_simulated"] == 7 and get(g)["version"] == 14
    assert get(g + "/reports/daily")["total"] == 8
    audit = get(g + "/audit/reconciliation?day_from=1&day_to=8")
    assert audit["status"] == "MATCH" and len(audit["checks"]) == 6
    assert audit["checks"]["business_cash_vs_ledger"]["delta"] == "0.00"


def test_upgrade_capex_and_replay():
    h, g, s = start()
    for _ in range(6):
        game = check(c.get(g, headers=h))
        shelves = game["stores"][0]["inventory"]
        items = [
            dict(product_id=i["product_id"], quantity=33 - i["quantity"])
            for i in shelves
            if i["quantity"] < 33
        ]
        r = check(c.post(s + "/purchases", headers=h | key(), json={"items": items}), 201)
        check(
            c.post(
                g + "/advance-day",
                headers=h | key(),
                json={"expected_version": r["version"]},
            )
        )
    token = h | key()
    a = check(c.post(s + "/upgrade", headers=token, json={}))
    assert a == check(c.post(s + "/upgrade", headers=token, json={}))
    assert a["unlocked_sku_count"] == 6 and a["upgrade_cost"] == "120000.00"
    r = check(
        c.post(
            g + "/advance-day",
            headers=h | key(),
            json={"expected_version": a["version"]},
        )
    )
    assert r["consolidated_report"]["capex_cash_out"] == "120000.00"
    assert check(c.get(g + "/audit/reconciliation", headers=h))["status"] == "MATCH"


def test_copy_exception_is_sanitized_and_rolled_back(monkeypatch):
    from psycopg import Cursor, OperationalError

    h, g, s = start()
    check(
        c.post(
            s + "/purchases",
            headers=h | key(),
            json={"items": [dict(product_id=i, quantity=30) for i in range(1, 7)]},
        ),
        201,
    )
    day_headers = h | key()

    def interrupt(*args, **kwargs):
        raise OperationalError("private-copy-context")

    with monkeypatch.context() as m:
        m.setattr(Cursor, "copy", interrupt)
        r = c.post(g + "/advance-day", headers=day_headers, json={"expected_version": 2})
        check(r, 503, "SERVICE_UNAVAILABLE")
        assert "private-copy-context" not in r.text
    assert check(c.get(g, headers=h))["version"] == 2
    assert (
        check(c.post(g + "/advance-day", headers=day_headers, json={"expected_version": 2}))[
            "day_completed"
        ]
        == 1
    )
