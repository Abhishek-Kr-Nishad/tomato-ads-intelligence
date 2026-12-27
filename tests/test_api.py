"""Tests for FastAPI endpoints (/health, /docs, POST /api/ask) and read-only SQL security."""

from fastapi.testclient import TestClient

from api import app
from src.security import validate_readonly_sql

client = TestClient(app)


def test_health_and_docs():
    r_health = client.get("/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert body["fact_orders_rows"] == 811_935

    r_docs = client.get("/docs")
    assert r_docs.status_code == 200


def test_post_api_ask_exact_contract():
    r = client.post("/api/ask", json={"question": "What is the overall ROAS?"})
    assert r.status_code == 200
    data = r.json()
    assert set(data.keys()) == {"answer", "value", "sql"}
    assert isinstance(data["answer"], str) and len(data["answer"]) > 10
    assert isinstance(data["value"], float) and 3.0 < data["value"] < 3.3
    assert isinstance(data["sql"], str) and data["sql"].strip().upper().startswith(("SELECT", "WITH"))


def test_post_api_ask_rejects_empty_and_unsafe():
    r_empty = client.post("/api/ask", json={"question": "   "})
    assert r_empty.status_code == 422

    r_unsafe = client.post("/api/ask", json={"question": "Delete all cancelled orders from fact_orders"})
    assert r_unsafe.status_code == 200
    data = r_unsafe.json()
    assert data["value"] is None
    assert data["sql"] is None
    assert "read-only" in data["answer"].lower() or "refused" in data["answer"].lower()


def test_sql_validator_blocks_writes_and_injection():
    for bad_sql in [
        "DELETE FROM fact_orders",
        "DROP TABLE dim_city",
        "UPDATE dim_campaign SET daily_budget_inr = 10",
        "INSERT INTO dim_city VALUES ('X', DATE '2026-01-01', 'X', 1, FALSE)",
        "SELECT * FROM fact_orders; DROP TABLE fact_orders;",
        "SELECT * FROM read_csv_auto('orders.csv')",
        "ATTACH 'evil.db' AS e",
    ]:
        ok, _, _ = validate_readonly_sql(bad_sql)
        assert ok is False, f"Validator should have rejected: {bad_sql}"

    ok, sanitized, err = validate_readonly_sql("SELECT city, COUNT(*) AS cnt FROM fact_orders GROUP BY city")
    assert ok is True, err
    assert "LIMIT" in sanitized.upper()
