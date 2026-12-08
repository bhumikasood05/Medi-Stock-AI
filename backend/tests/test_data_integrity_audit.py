"""Data-integrity audit tests for Stages 3, 4, and 5 Phase 1."""

from datetime import date, timedelta
from types import SimpleNamespace
from typing import Generator

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models as _models  # noqa: F401
from app.core.database import Base, get_db
from app.main import app
from app.models import ConsumptionLog, Facility, InventoryBatch, Medicine
from app.services import copilot_service
from app.services.expiry_service import analyze_expiry_batches
from app.services.redistribution_service import compute_redistribution_recommendations
from app.services.stockout_service import _classify_stockout_risk, compute_stockout_predictions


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


def test_stockout_risk_boundaries_non_overlapping() -> None:
    """Risk boundaries must be mutually exclusive across 5d, 12d, and 25d cutoffs."""
    assert _classify_stockout_risk(0, 5.0, 0.0) == "Critical"
    assert _classify_stockout_risk(25, 5.0, 5.0) == "Critical"
    assert _classify_stockout_risk(26, 5.0, 5.1) == "High"
    assert _classify_stockout_risk(60, 5.0, 12.0) == "High"
    assert _classify_stockout_risk(61, 5.0, 12.1) == "Medium"
    assert _classify_stockout_risk(125, 5.0, 25.0) == "Medium"
    assert _classify_stockout_risk(126, 5.0, 25.1) == "Low"
    assert _classify_stockout_risk(50, 0.0, None) == "Low"


def test_expiry_excludes_consumption_logs_after_reference_date(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Trailing 30d consumption in expiry analysis must ignore logs after reference_date."""
    db, _ = db_and_client
    ref = date(2026, 12, 8)
    fac = Facility(
        code="PHC-EXP",
        name="Expiry Test PHC",
        facility_type="PHC",
        district="North",
        latitude=18.5,
        longitude=73.8,
        has_cold_chain=True,
        is_simulated=True,
    )
    med = Medicine(
        sku="MED-EXP-1",
        name="Expiry Test Med",
        category="Antibiotic",
        unit="tablets",
        requires_cold_chain=False,
        unit_cost_usd=1.0,
        criticality_level="HIGH",
        is_simulated=True,
    )
    db.add_all([fac, med])
    db.flush()

    db.add(
        InventoryBatch(
            facility_id=fac.id,
            medicine_id=med.id,
            batch_number="EXP-REF-1",
            quantity_on_hand=100,
            received_date=ref - timedelta(days=30),
            expiry_date=ref + timedelta(days=10),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    # Historical log before ref = 2/day
    db.add(
        ConsumptionLog(
            facility_id=fac.id,
            medicine_id=med.id,
            log_date=ref - timedelta(days=1),
            quantity_consumed=2,
            patient_visits=4,
            is_simulated=True,
        )
    )
    # Future log after ref = 500/day (must be ignored!)
    db.add(
        ConsumptionLog(
            facility_id=fac.id,
            medicine_id=med.id,
            log_date=ref + timedelta(days=5),
            quantity_consumed=500,
            patient_visits=500,
            is_simulated=True,
        )
    )
    db.commit()

    items = analyze_expiry_batches(db, reference_date=ref)
    assert len(items) == 1
    assert items[0].historical_daily_consumption == 2.0
    assert items[0].projected_consumable_before_expiry == 20
    assert items[0].projected_wastage_units == 80


def test_stockout_excludes_consumption_logs_after_reference_date(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """ML stockout predictions must ignore consumption logs strictly after reference_date."""
    db, _ = db_and_client
    ref = date(2026, 12, 8)
    fac = Facility(
        code="PHC-STK",
        name="Stockout Boundary PHC",
        facility_type="PHC",
        district="North",
        latitude=18.5,
        longitude=73.8,
        has_cold_chain=True,
        is_simulated=True,
    )
    med = Medicine(
        sku="MED-STK-1",
        name="Stockout Boundary Med",
        category="Antibiotic",
        unit="tablets",
        requires_cold_chain=False,
        unit_cost_usd=1.0,
        criticality_level="HIGH",
        is_simulated=True,
    )
    db.add_all([fac, med])
    db.flush()

    db.add(
        InventoryBatch(
            facility_id=fac.id,
            medicine_id=med.id,
            batch_number="STK-REF-1",
            quantity_on_hand=100,
            received_date=ref - timedelta(days=30),
            expiry_date=ref + timedelta(days=90),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    for offset in range(1, 11):
        db.add(
            ConsumptionLog(
                facility_id=fac.id,
                medicine_id=med.id,
                log_date=ref - timedelta(days=offset),
                quantity_consumed=5,
                patient_visits=8,
                is_simulated=True,
            )
        )
    db.commit()

    baseline = compute_stockout_predictions(
        db, facility_id=fac.id, medicine_id=med.id, reference_date=ref
    )
    assert len(baseline) == 1

    # Add extreme future log strictly after reference_date
    db.add(
        ConsumptionLog(
            facility_id=fac.id,
            medicine_id=med.id,
            log_date=ref + timedelta(days=4),
            quantity_consumed=5000,
            patient_visits=5000,
            is_simulated=True,
        )
    )
    db.commit()

    after_future = compute_stockout_predictions(
        db, facility_id=fac.id, medicine_id=med.id, reference_date=ref
    )
    assert len(after_future) == 1
    assert after_future[0].predicted_daily_consumption == baseline[0].predicted_daily_consumption
    assert after_future[0].avg_daily_consumption_30d == baseline[0].avg_daily_consumption_30d
    assert after_future[0].history_days_count == baseline[0].history_days_count


def test_redistribution_filtered_view_matches_global_non_overlapping_allocation(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Filtered redistribution queries must never double-allocate donor surplus."""
    db, client = db_and_client
    assert client.post("/api/v1/inventory/seed").status_code == 200
    today = date.today()

    global_recs = compute_redistribution_recommendations(db, reference_date=today)
    assert len(global_recs) > 0

    # donor_excess_available must match donor_usable_stock - donor_safety_stock consistently
    for r in global_recs:
        assert r.donor_excess_available == r.donor_usable_stock - r.donor_safety_stock

    # Filtering by a specific destination must return the exact subset of global_recs
    sample_dest_id = global_recs[-1].destination_facility_id
    filtered_recs = compute_redistribution_recommendations(
        db, destination_facility_id=sample_dest_id, reference_date=today
    )
    expected_ids = [
        r.recommendation_id
        for r in global_recs
        if r.destination_facility_id == sample_dest_id
    ]
    assert [r.recommendation_id for r in filtered_recs] == expected_ids


def test_copilot_rejects_invented_dates_and_false_cold_chain_claims(
    db_and_client: tuple[Session, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Copilot must fall back locally if Gemini invents an expiry date or false cold-chain claim."""
    _, client = db_and_client
    assert client.post("/api/v1/inventory/seed").status_code == 200

    monkeypatch.setattr(
        copilot_service,
        "get_settings",
        lambda: SimpleNamespace(
            gemini_api_key="test-key-audit",
            gemini_model="gemini-2.5-flash",
            copilot_timeout_seconds=5.0,
        ),
    )

    # 1. Invented date in answer -> fallback
    monkeypatch.setattr(
        copilot_service,
        "call_gemini_rest",
        lambda **_kw: {
            "answer": "Batch expires on 2029-11-30.",
            "summary_points": [],
            "evidence_items": [],
        },
    )
    date_res = client.post(
        "/api/v1/copilot/ask",
        json={"question": "Which batches are approaching expiry?"},
    )
    assert date_res.status_code == 200
    assert date_res.json()["fallback_used"] is True
    assert "unsupported date" in date_res.json()["fallback_reason"].lower()

    # 2. Invalid cold-chain claim for RC-01 (has_cold_chain=False) + Oxytocin (requires_cold_chain=True)
    monkeypatch.setattr(
        copilot_service,
        "call_gemini_rest",
        lambda **_kw: {
            "answer": "Cold-chain check.",
            "summary_points": [],
            "evidence_items": [
                {
                    "facility_name": "RC-01 — Pinewood Rural Clinic (Simulated)",
                    "medicine_name": "Oxytocin 10 IU/mL Ampoules",
                    "quantity_and_forecast": "Transfer 42 ampoules",
                    "risk_or_urgency": "Critical",
                    "calculation_or_reasoning": "Cold-chain compatible for transfer.",
                    "supporting_api": "/api/v1/decisions/redistribution",
                }
            ],
        },
    )
    cc_res = client.post(
        "/api/v1/copilot/ask",
        json={"question": "Why is redistribution recommended?"},
    )
    assert cc_res.status_code == 200
    assert cc_res.json()["fallback_used"] is True
    assert "cold-chain" in cc_res.json()["fallback_reason"].lower()
