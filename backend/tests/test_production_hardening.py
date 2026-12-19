"""Regression tests for security hardening, managed Postgres URLs, and ML batch parity."""

from fastapi.testclient import TestClient
import pandas as pd
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool, QueuePool, StaticPool

from app.core.config import Settings, normalize_database_url
from app.core.database import build_engine, get_db
from app.main import app
from app.ml.stockout_model import (
    load_saved_model,
    predict_next_day_demand,
    predict_next_day_demand_batch,
)

client = TestClient(app)


def test_managed_postgres_url_normalization() -> None:
    """Cloud Postgres URLs must normalize cleanly to psycopg v3 driver."""
    assert (
        normalize_database_url("postgres://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        normalize_database_url("postgresql+psycopg://user:pass@host:5432/db")
        == "postgresql+psycopg://user:pass@host:5432/db"
    )
    assert (
        normalize_database_url(
            "postgresql://user:pass@ep-demo.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
        )
        == "postgresql+psycopg://user:pass@ep-demo.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert normalize_database_url("sqlite://") == "sqlite://"
    assert normalize_database_url("   ") == ""

    settings = Settings(
        cors_origins="https://medistock-ai.vercel.app/ , http://localhost:5173/"
    )
    assert settings.cors_origin_list == [
        "https://medistock-ai.vercel.app",
        "http://localhost:5173",
    ]


def test_sanitized_validation_error_and_restricted_cors() -> None:
    """Validation errors must be readable and CORS must not expose wildcard methods."""
    def override_get_db():
        # Request validation rejects the payload before the route uses the session.
        yield None

    app.dependency_overrides[get_db] = override_get_db
    try:
        res = client.post("/api/v1/copilot/ask", json={"question": "hi"})
        assert res.status_code == 422
        body = res.json()
        assert body["error"] == "validation_error"
        assert "question:" in body["detail"]
        assert "[{" not in body["detail"]
    finally:
        app.dependency_overrides.clear()

    preflight = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"
    allowed_methods = preflight.headers.get("access-control-allow-methods", "")
    assert "*" not in allowed_methods
    assert "GET" in allowed_methods


def test_ml_model_cache_and_batch_prediction_parity() -> None:
    """Batched ML inference must match single-row inference identically and cache bundle."""
    bundle_1 = load_saved_model()
    bundle_2 = load_saved_model()
    assert bundle_1 is not None
    assert bundle_1 is bundle_2

    dates = pd.date_range("2026-11-20", periods=15, freq="D")
    series_a = pd.DataFrame(
        {
            "log_date": dates,
            "quantity_consumed": [10, 12, 11, 14, 15, 9, 8, 11, 13, 12, 14, 16, 10, 9, 13],
            "patient_visits": [15] * 15,
        }
    )
    series_b = pd.DataFrame(
        {
            "log_date": dates,
            "quantity_consumed": [40, 42, 38, 45, 44, 35, 30, 41, 43, 46, 48, 50, 39, 32, 47],
            "patient_visits": [60] * 15,
        }
    )
    series_short = series_a.tail(4).copy()
    series_zero = pd.DataFrame(
        {"log_date": dates, "quantity_consumed": [0] * 15, "patient_visits": [5] * 15}
    )

    target_ts = pd.Timestamp("2026-12-08")
    inputs = [
        (series_a, "PHC"),
        (series_b, "DISTRICT_HOSPITAL"),
        (series_short, "RURAL_CLINIC"),
        (series_zero, "PHC"),
    ]
    batched = predict_next_day_demand_batch(inputs, target_ts, model_bundle=bundle_1)
    singles = [
        predict_next_day_demand(df, ftype, target_ts, model_bundle=bundle_1)
        for df, ftype in inputs
    ]
    assert batched == singles


def test_serverless_engine_uses_nullpool(monkeypatch: pytest.MonkeyPatch) -> None:
    """Vercel serverless runtime must use NullPool while non-serverless uses QueuePool."""
    monkeypatch.delenv("VERCEL", raising=False)
    standard_engine = build_engine("postgresql://user:pass@host:5432/db")
    assert standard_engine is not None
    assert isinstance(standard_engine.pool, QueuePool)
    standard_engine.dispose()

    monkeypatch.setenv("VERCEL", "1")
    serverless_engine = build_engine("postgresql://user:pass@host:5432/db")
    assert serverless_engine is not None
    assert isinstance(serverless_engine.pool, NullPool)
    serverless_engine.dispose()


def test_seed_initializes_missing_tables_without_touching_unrelated_tables() -> None:
    """POST /inventory/seed must create missing MediStock tables and preserve existing tables."""
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    with test_engine.begin() as conn:
        conn.execute(text("CREATE TABLE unrelated_notes (id INTEGER PRIMARY KEY, note TEXT)"))
        conn.execute(text("INSERT INTO unrelated_notes (id, note) VALUES (1, 'keep-me')"))

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        res = client.post("/api/v1/inventory/seed")
        assert res.status_code == 200
        tables = set(inspect(test_engine).get_table_names())
        assert {
            "unrelated_notes",
            "facilities",
            "suppliers",
            "medicines",
            "inventory_batches",
            "consumption_logs",
            "action_logs",
        }.issubset(tables)
        with test_engine.connect() as conn:
            kept = conn.execute(text("SELECT note FROM unrelated_notes WHERE id = 1")).scalar_one()
            assert kept == "keep-me"
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
