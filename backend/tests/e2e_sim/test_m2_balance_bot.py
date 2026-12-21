"""Persistent multi-session acceptance. Timings are measured outside instrumentation."""

import pytest

from .balance_bot import run_all


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    return run_all(tmp_path_factory.mktemp("balance") / "telemetry.json")


def test_growth_and_sensitivity(result):
    wins = 0
    for seed in ("20260201", "20260211", "20260221"):
        run = result[seed]
        last = run["days"][-1]
        assert all(d["reconciliation_status"] == "MATCH" for d in run["days"])
        if run["outcome"] == "WON":
            wins += 1
            assert last["day"] <= 35 and last["stores"] == 3 and last["wealth"] >= 1000000
            assert last["avg_rep"] >= 70 and last["profit_streak"] >= 5
        else:
            assert last["day"] == 35 and any(run["gaps"].values())
    assert wins >= 2


def test_full_35_days(result):
    run = result["20260202"]
    assert len(run["days"]) == 35
    e = run["evidence"]
    assert {str(d) for d in e["discounts"]} == {"0.0000", "0.0500", "0.0800", "0.1000"}
    assert len(e["mixed"]) == 4 and all(count > 0 for _, count in e["mixed"])
    assert set(e["operations"]) == {
        "INITIAL_CAPITAL",
        "SALE",
        "PURCHASE",
        "AUTO_PURCHASE",
        "SPOILAGE",
        "OPEX",
        "UPGRADE",
        "STORE_OPENING",
        "OWNER_WITHDRAWAL",
    }
    assert {status for status, _, _ in e["auto"]} == {"PARTIAL", "COMPLETED", "SKIPPED"}
    assert {"INSUFFICIENT_CASH", "STORAGE_FULL"} <= {reason for _, reason, _ in e["auto"]}
    assert all(
        0 <= d["avg_rep"] <= 100 and d["reconciliation_status"] == "MATCH" for d in run["days"]
    )


def test_wallet_protection(result):
    for k in ("S3a", "S3b"):
        assert result[k]["days"][-1]["wallet"] == 135000
        assert result[k]["days"][-1]["status"] == "BANKRUPT"
    assert result["S3a"]["stop_reason"] != result["S3b"]["stop_reason"]


def test_persistent_equivalence(result):
    r = result["S4"]
    assert r["bulk"]["operations"] >= 100 and r["single"]["calls"] == 7 and r["bulk"]["calls"] == 1
    assert r["month"]["operations"] > r["bulk"]["operations"]
