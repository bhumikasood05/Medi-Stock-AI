"""Automated Stage 3 tests for ML features, stockout edge cases, expiry FEFO, and APIs."""

from datetime import date, timedelta
from typing import Generator

from fastapi.testclient import TestClient
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models as _models  # noqa: F401
from app.core.database import Base, get_db
from app.main import app
from app.ml.feature_engineering import build_supervised_features
from app.ml.stockout_model import train_and_evaluate_models
from app.models import ConsumptionLog, Facility, InventoryBatch, Medicine
from app.services.expiry_service import analyze_expiry_batches, build_expiry_summary
from app.services.stockout_service import compute_stockout_predictions


@pytest.fixture()
def db_and_client() -> Generator[tuple[Session, TestClient], None, None]:
    """Provide an isolated SQLite session and FastAPI TestClient per test."""
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine
    )
    Base.metadata.create_all(bind=test_engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    session = TestingSessionLocal()
    try:
        yield session, TestClient(app)
    finally:
        session.close()
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


def test_feature_engineering_is_causal_and_handles_empty() -> None:
    """Features on day t must only depend on observations strictly prior to day t."""
    empty_df = build_supervised_features(pd.DataFrame())
    assert empty_df.empty

    dates = pd.date_range("2026-10-01", periods=15, freq="D")
    base_df = pd.DataFrame(
        {
            "facility_id": 1,
            "medicine_id": 1,
            "log_date": dates,
            "quantity_consumed": [10] * 14 + [50],
            "patient_visits": [20] * 15,
            "facility_type": "PHC",
        }
    )
    modified_df = base_df.copy()
    modified_df.loc[modified_df.index[-1], "quantity_consumed"] = 999

    feats_a = build_supervised_features(base_df)
    feats_b = build_supervised_features(modified_df)

    # Last row's features (lag_1, rolling_mean_7, etc.) must be identical despite target change.
    feature_cols = ["lag_1", "lag_7", "rolling_mean_7", "rolling_mean_14", "trend_ratio"]
    assert feats_a.iloc[-1][feature_cols].equals(feats_b.iloc[-1][feature_cols])
    assert feats_a.iloc[-1]["target"] == 50.0
    assert feats_b.iloc[-1]["target"] == 999.0


def test_chronological_training_no_date_overlap(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Train, validation, and test splits must be strictly ordered in time."""
    db, client = db_and_client
    seed_res = client.post("/api/v1/inventory/seed")
    assert seed_res.status_code == 200

    rows = db.query(
        ConsumptionLog.facility_id,
        ConsumptionLog.medicine_id,
        ConsumptionLog.log_date,
        ConsumptionLog.quantity_consumed,
        ConsumptionLog.patient_visits,
        Facility.facility_type,
    ).join(Facility, Facility.id == ConsumptionLog.facility_id).all()

    logs_df = pd.DataFrame(
        rows,
        columns=[
            "facility_id",
            "medicine_id",
            "log_date",
            "quantity_consumed",
            "patient_visits",
            "facility_type",
        ],
    )
    _, report = train_and_evaluate_models(logs_df, save_artifacts=False)
    split = report["split_summary"]
    assert split["train_date_range"][1] < split["validation_date_range"][0]
    assert split["validation_date_range"][1] < split["test_date_range"][0]
    assert len(report["models_compared"]) >= 4


def test_stockout_edge_cases_zero_stock_zero_usage_missing_history_and_expired(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Verify stockout behavior on zero stock, zero usage, missing history, and expired batches."""
    db, _ = db_and_client
    today = date.today()

    fac = Facility(
        code="RC-EDGE",
        name="Edge Case Clinic",
        facility_type="RURAL_CLINIC",
        district="Edge",
        latitude=18.5,
        longitude=73.8,
        has_cold_chain=False,
        is_simulated=True,
    )
    med_zero_stock = Medicine(
        sku="MED-ZERO-STK",
        name="Zero Stock Med",
        category="Antibiotic",
        unit="capsules",
        requires_cold_chain=False,
        unit_cost_usd=0.5,
        criticality_level="CRITICAL",
        is_simulated=True,
    )
    med_zero_usage = Medicine(
        sku="MED-ZERO-USE",
        name="Zero Usage Med",
        category="Analgesic",
        unit="tablets",
        requires_cold_chain=False,
        unit_cost_usd=0.2,
        criticality_level="MEDIUM",
        is_simulated=True,
    )
    med_no_hist = Medicine(
        sku="MED-NO-HIST",
        name="No History Med",
        category="Chronic Care",
        unit="tablets",
        requires_cold_chain=False,
        unit_cost_usd=0.3,
        criticality_level="HIGH",
        is_simulated=True,
    )
    db.add_all([fac, med_zero_stock, med_zero_usage, med_no_hist])
    db.flush()

    # Expired batch for med_zero_stock (must NOT count as usable stock!)
    db.add(
        InventoryBatch(
            facility_id=fac.id,
            medicine_id=med_zero_stock.id,
            batch_number="EXP-01",
            quantity_on_hand=120,
            received_date=today - timedelta(days=90),
            expiry_date=today - timedelta(days=3),
            status="EXPIRED",
            is_simulated=True,
        )
    )
    # Active stock for med_zero_usage and med_no_hist
    db.add(
        InventoryBatch(
            facility_id=fac.id,
            medicine_id=med_zero_usage.id,
            batch_number="ACT-ZU",
            quantity_on_hand=100,
            received_date=today - timedelta(days=10),
            expiry_date=today + timedelta(days=90),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    db.add(
        InventoryBatch(
            facility_id=fac.id,
            medicine_id=med_no_hist.id,
            batch_number="ACT-NH",
            quantity_on_hand=80,
            received_date=today - timedelta(days=10),
            expiry_date=today + timedelta(days=90),
            status="ACTIVE",
            is_simulated=True,
        )
    )

    # Consumption logs: 10 days of consumption=10 for zero_stock, 10 days of consumption=0 for zero_usage
    for offset in range(1, 11):
        dt = today - timedelta(days=offset)
        db.add(
            ConsumptionLog(
                facility_id=fac.id,
                medicine_id=med_zero_stock.id,
                log_date=dt,
                quantity_consumed=10,
                patient_visits=12,
                is_simulated=True,
            )
        )
        db.add(
            ConsumptionLog(
                facility_id=fac.id,
                medicine_id=med_zero_usage.id,
                log_date=dt,
                quantity_consumed=0,
                patient_visits=5,
                is_simulated=True,
            )
        )
    db.commit()

    preds = compute_stockout_predictions(db, facility_id=fac.id, reference_date=today)
    by_sku = {p.medicine_sku: p for p in preds}

    # 1. Zero usable stock (expired excluded) + demand > 0 -> Critical
    p_zs = by_sku["MED-ZERO-STK"]
    assert p_zs.available_stock == 0
    assert p_zs.expired_stock_excluded == 120
    assert p_zs.estimated_days_remaining == 0.0
    assert p_zs.risk_level == "Critical"

    # 2. Zero consumption -> Low risk, no stockout date
    p_zu = by_sku["MED-ZERO-USE"]
    assert p_zu.predicted_daily_consumption == 0.0
    assert p_zu.estimated_days_remaining is None
    assert p_zu.estimated_stockout_date is None
    assert p_zu.risk_level == "Low"

    # 3. Missing history -> Low risk, sufficient_history=False
    p_nh = by_sku["MED-NO-HIST"]
    assert p_nh.history_days_count == 0
    assert p_nh.sufficient_history is False
    assert p_nh.prediction_method == "no_consumption_history"
    assert p_nh.risk_level == "Low"


def test_expiry_fefo_ranking_value_at_risk_and_stage3_apis(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Verify FEFO ranking, wastage math, and all Stage 3 FastAPI endpoints."""
    db, client = db_and_client
    assert client.post("/api/v1/inventory/seed").status_code == 200

    today = date.today()
    summary = build_expiry_summary(db, critical_window_days=30, warning_window_days=90, reference_date=today)
    assert summary.expired_batches_count >= 1
    assert summary.total_value_at_risk_usd > 0

    batches = analyze_expiry_batches(db, critical_window_days=30, warning_window_days=90, reference_date=today)
    assert batches[0].expiry_category == "EXPIRED"
    assert batches[0].fefo_priority_rank == 0
    assert batches[0].recommended_action == "QUARANTINE_AND_DISPOSE"

    # Test API endpoints
    stockout_res = client.get("/api/v1/predictions/stockout?limit=20")
    assert stockout_res.status_code == 200
    assert stockout_res.json()["total"] > 0
    assert stockout_res.json()["simulation"]["is_simulated"] is True

    first_item = stockout_res.json()["items"][0]
    fac_res = client.get(f"/api/v1/predictions/facilities/{first_item['facility_id']}")
    assert fac_res.status_code == 200
    assert len(fac_res.json()["predictions"]) > 0

    med_res = client.get(f"/api/v1/predictions/medicines/{first_item['medicine_id']}")
    assert med_res.status_code == 200
    assert len(med_res.json()["predictions"]) > 0

    eval_res = client.get("/api/v1/predictions/model-evaluation")
    assert eval_res.status_code == 200
    assert eval_res.json()["is_simulated"] is True
    assert eval_res.json()["clinically_validated"] is False

    exp_sum = client.get("/api/v1/expiry/summary?critical_days=25&warning_days=60")
    assert exp_sum.status_code == 200
    assert exp_sum.json()["critical_window_days"] == 25

    bad_win = client.get("/api/v1/expiry/summary?critical_days=60&warning_days=20")
    assert bad_win.status_code == 422

    exp_list = client.get("/api/v1/expiry/batches?expiry_category=CRITICAL_EXPIRY")
    assert exp_list.status_code == 200
    assert all(b["expiry_category"] == "CRITICAL_EXPIRY" for b in exp_list.json()["items"])
