"""Automated Stage 4 tests for FEFO redistribution, procurement, cold-chain, and approvals."""

import math
from datetime import date, timedelta
from typing import Generator

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models as _models  # noqa: F401
from app.core.database import Base, get_db
from app.main import app
from app.models import (
    ActionLog,
    ConsumptionLog,
    Facility,
    InventoryBatch,
    Medicine,
    Supplier,
)
from app.services.procurement_service import compute_procurement_recommendations
from app.services.redistribution_service import compute_redistribution_recommendations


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


def _seed_logs(
    db: Session, facility_id: int, medicine_id: int, daily_qty: int, days: int = 14
) -> None:
    """Insert deterministic consumption logs for the past `days` days."""
    today = date.today()
    for offset in range(1, days + 1):
        db.add(
            ConsumptionLog(
                facility_id=facility_id,
                medicine_id=medicine_id,
                log_date=today - timedelta(days=offset),
                quantity_consumed=daily_qty,
                patient_visits=daily_qty + 3,
                is_simulated=True,
            )
        )


def test_fefo_redistribution_respects_safety_stock_and_excludes_expired(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """FEFO picks earliest viable batch, skips expired/too-short batches, and never exceeds excess."""
    db, _ = db_and_client
    today = date.today()

    donor = Facility(
        code="DH-SURP",
        name="Surplus Hub",
        facility_type="DISTRICT_HOSPITAL",
        district="Central",
        latitude=18.52,
        longitude=73.85,
        has_cold_chain=True,
        is_simulated=True,
    )
    recipient = Facility(
        code="RC-SHORT",
        name="Shortage Clinic",
        facility_type="RURAL_CLINIC",
        district="South",
        latitude=18.55,
        longitude=73.88,
        has_cold_chain=False,
        is_simulated=True,
    )
    med = Medicine(
        sku="MED-FEFO-1",
        name="Test Amoxicillin",
        category="Antibiotic",
        unit="capsules",
        requires_cold_chain=False,
        unit_cost_usd=0.10,
        criticality_level="HIGH",
        is_simulated=True,
    )
    db.add_all([donor, recipient, med])
    db.flush()

    # Donor demand = 10/day -> 14d safety stock = 140 units
    _seed_logs(db, donor.id, med.id, daily_qty=10)
    # Recipient demand = 10/day, current stock = 10 -> 1d runway -> needs 130 units for 14d target
    _seed_logs(db, recipient.id, med.id, daily_qty=10)

    # Batch 1: Expired (must be ignored)
    db.add(
        InventoryBatch(
            facility_id=donor.id,
            medicine_id=med.id,
            batch_number="B-EXPIRED",
            quantity_on_hand=200,
            received_date=today - timedelta(days=100),
            expiry_date=today - timedelta(days=2),
            status="EXPIRED",
            is_simulated=True,
        )
    )
    # Batch 2: Too close to expiry (8 days left < 1d transit + 14d min shelf life)
    db.add(
        InventoryBatch(
            facility_id=donor.id,
            medicine_id=med.id,
            batch_number="B-TOO-SHORT",
            quantity_on_hand=100,
            received_date=today - timedelta(days=60),
            expiry_date=today + timedelta(days=8),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    # Batch 3: Earliest viable FEFO batch (30 days left)
    db.add(
        InventoryBatch(
            facility_id=donor.id,
            medicine_id=med.id,
            batch_number="B-FEFO-FIRST",
            quantity_on_hand=80,
            received_date=today - timedelta(days=40),
            expiry_date=today + timedelta(days=30),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    # Batch 4: Longer expiry batch (120 days left)
    db.add(
        InventoryBatch(
            facility_id=donor.id,
            medicine_id=med.id,
            batch_number="B-FEFO-SECOND",
            quantity_on_hand=200,
            received_date=today - timedelta(days=10),
            expiry_date=today + timedelta(days=120),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    # Recipient low stock
    db.add(
        InventoryBatch(
            facility_id=recipient.id,
            medicine_id=med.id,
            batch_number="B-REC-LOW",
            quantity_on_hand=10,
            received_date=today - timedelta(days=10),
            expiry_date=today + timedelta(days=90),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    db.commit()

    recs = compute_redistribution_recommendations(db, reference_date=today)
    # Donor usable stock = 100 + 80 + 200 = 380.
    # Should draw 80 from B-FEFO-FIRST then remainder from B-FEFO-SECOND to hit 14d target.
    assert len(recs) == 2
    assert recs[0].batch_number == "B-FEFO-FIRST"
    assert recs[0].recommended_quantity == 80
    assert recs[1].batch_number == "B-FEFO-SECOND"
    expected_need = math.ceil(recs[0].recipient_predicted_daily_demand * 14) - 10
    total_recommended = sum(r.recommended_quantity for r in recs)
    assert total_recommended == expected_need
    assert total_recommended <= recs[0].donor_usable_stock - recs[0].donor_safety_stock
    assert all(r.batch_number not in {"B-EXPIRED", "B-TOO-SHORT"} for r in recs)


def test_cold_chain_blocks_incompatible_redistribution(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Cold-chain medicines must never be recommended to facilities without cold chain."""
    db, client = db_and_client
    today = date.today()

    donor = Facility(
        code="DH-CC",
        name="Cold Hub",
        facility_type="DISTRICT_HOSPITAL",
        district="North",
        latitude=18.5,
        longitude=73.8,
        has_cold_chain=True,
        is_simulated=True,
    )
    no_cold_dest = Facility(
        code="RC-NOCC",
        name="No Cold Clinic",
        facility_type="RURAL_CLINIC",
        district="West",
        latitude=18.52,
        longitude=73.82,
        has_cold_chain=False,
        is_simulated=True,
    )
    cold_med = Medicine(
        sku="MED-OXY-CC",
        name="Cold Oxytocin",
        category="Maternal Health",
        unit="ampoules",
        requires_cold_chain=True,
        unit_cost_usd=1.0,
        criticality_level="CRITICAL",
        is_simulated=True,
    )
    db.add_all([donor, no_cold_dest, cold_med])
    db.flush()

    _seed_logs(db, donor.id, cold_med.id, daily_qty=5)
    _seed_logs(db, no_cold_dest.id, cold_med.id, daily_qty=5)
    db.add(
        InventoryBatch(
            facility_id=donor.id,
            medicine_id=cold_med.id,
            batch_number="CC-SURPLUS",
            quantity_on_hand=300,
            received_date=today - timedelta(days=10),
            expiry_date=today + timedelta(days=90),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    db.commit()

    recs = compute_redistribution_recommendations(db, reference_date=today)
    assert recs == []

    # Submitting an approval for incompatible cold-chain transfer must return 400
    bad_action = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "REDISTRIBUTION",
            "decision": "APPROVED",
            "source_facility_id": donor.id,
            "target_facility_id": no_cold_dest.id,
            "medicine_id": cold_med.id,
            "quantity": 20,
            "rationale": "Attempted transfer to non-cold-chain clinic.",
        },
    )
    assert bad_action.status_code == 400


def test_procurement_deducts_approved_pipeline_and_approvals_do_not_mutate_stock(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Approvals/rejections log to action_logs without altering inventory, and prevent duplicate procurement."""
    db, client = db_and_client
    today = date.today()

    supplier = Supplier(
        name="Fast Supplier",
        avg_lead_time_days=5,
        reliability_score=0.95,
        contact_region="Capital",
        is_simulated=True,
    )
    db.add(supplier)
    db.flush()

    fac = Facility(
        code="PHC-PROC",
        name="Procurement PHC",
        facility_type="PHC",
        district="East",
        latitude=18.6,
        longitude=73.9,
        has_cold_chain=True,
        is_simulated=True,
    )
    med = Medicine(
        sku="MED-PROC-1",
        name="Essential ORS",
        category="IV Fluid/ORS",
        unit="sachets",
        requires_cold_chain=False,
        unit_cost_usd=0.20,
        criticality_level="CRITICAL",
        default_supplier_id=supplier.id,
        is_simulated=True,
    )
    db.add_all([fac, med])
    db.flush()

    _seed_logs(db, fac.id, med.id, daily_qty=20)
    batch = InventoryBatch(
        facility_id=fac.id,
        medicine_id=med.id,
        batch_number="PROC-B1",
        quantity_on_hand=30,
        received_date=today - timedelta(days=5),
        expiry_date=today + timedelta(days=100),
        status="ACTIVE",
        is_simulated=True,
    )
    db.add(batch)
    db.commit()

    # Initial procurement recommendation
    proc_before = compute_procurement_recommendations(db, facility_id=fac.id, reference_date=today)
    assert len(proc_before) == 1
    rec = proc_before[0]
    assert rec.recommended_order_quantity > 0
    assert rec.decision_status == "RECOMMENDED"

    # Approve procurement via API
    approve_res = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "PROCUREMENT",
            "decision": "APPROVED",
            "target_facility_id": fac.id,
            "medicine_id": med.id,
            "quantity": rec.recommended_order_quantity,
            "rationale": rec.reason,
        },
    )
    assert approve_res.status_code == 201
    assert approve_res.json()["status"] == "APPROVED"
    assert approve_res.json()["inventory_auto_modified"] is False

    # Duplicate identical APPROVED action -> 409 Conflict
    dup_res = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "PROCUREMENT",
            "decision": "APPROVED",
            "target_facility_id": fac.id,
            "medicine_id": med.id,
            "quantity": rec.recommended_order_quantity,
            "rationale": rec.reason,
        },
    )
    assert dup_res.status_code == 409

    # Verify inventory batch quantity_on_hand was NOT mutated!
    db.refresh(batch)
    assert batch.quantity_on_hand == 30

    # Verify duplicate procurement recommendation is now suppressed!
    proc_after = compute_procurement_recommendations(db, facility_id=fac.id, reference_date=today)
    assert proc_after == []

    # Also test rejection logging via API
    rej_res = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "PROCUREMENT",
            "decision": "REJECTED",
            "target_facility_id": fac.id,
            "medicine_id": med.id,
            "quantity": 50,
            "rationale": "Rejected supplemental test order.",
        },
    )
    assert rej_res.status_code == 201
    assert rej_res.json()["status"] == "REJECTED"

    audit_res = client.get("/api/v1/decisions/actions")
    assert audit_res.status_code == 200
    assert audit_res.json()["total"] == 2
    assert db.query(ActionLog).count() == 2


def test_stage4_endpoints_with_seeded_dataset(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Seeded dataset should produce valid redistribution and procurement API responses."""
    _, client = db_and_client
    assert client.post("/api/v1/inventory/seed").status_code == 200

    red_res = client.get("/api/v1/decisions/redistribution?limit=50")
    assert red_res.status_code == 200
    red_body = red_res.json()
    assert red_body["total"] > 0
    assert red_body["simulation"]["is_simulated"] is True
    for item in red_body["items"]:
        assert item["recommended_quantity"] <= item["donor_excess_available"]
        assert item["cold_chain_compatible"] is True
        assert item["decision_status"] == "RECOMMENDED"

    proc_res = client.get("/api/v1/decisions/procurement?limit=50")
    assert proc_res.status_code == 200
    proc_body = proc_res.json()
    assert proc_body["total"] > 0
    assert proc_body["total_estimated_cost_usd"] > 0
    assert proc_body["simulation"]["is_simulated"] is True


def test_procurement_ignores_consumption_logs_after_reference_date(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Trailing 14d consumption variance in procurement must ignore logs after reference_date."""
    db, _ = db_and_client
    today = date(2026, 12, 8)
    sup = Supplier(
        name="Boundary Supplier (Simulated)",
        avg_lead_time_days=5,
        reliability_score=0.9,
        contact_region="District",
        is_simulated=True,
    )
    fac = Facility(
        code="PHC-BND",
        name="Boundary PHC (Simulated)",
        facility_type="PHC",
        district="Central",
        latitude=18.5,
        longitude=73.8,
        has_cold_chain=True,
        is_simulated=True,
    )
    db.add_all([sup, fac])
    db.flush()

    med = Medicine(
        sku="MED-BND-1",
        name="Boundary Med",
        category="Essential",
        unit="tablets",
        requires_cold_chain=False,
        unit_cost_usd=1.0,
        criticality_level="HIGH",
        default_supplier_id=sup.id,
        is_simulated=True,
    )
    db.add(med)
    db.flush()

    db.add(
        InventoryBatch(
            facility_id=fac.id,
            medicine_id=med.id,
            batch_number="BND-1",
            quantity_on_hand=20,
            received_date=today - timedelta(days=30),
            expiry_date=today + timedelta(days=90),
            status="ACTIVE",
            is_simulated=True,
        )
    )
    for offset in range(1, 11):
        db.add(
            ConsumptionLog(
                facility_id=fac.id,
                medicine_id=med.id,
                log_date=today - timedelta(days=offset),
                quantity_consumed=10,
                patient_visits=12,
                is_simulated=True,
            )
        )
    db.commit()

    baseline = compute_procurement_recommendations(
        db, facility_id=fac.id, medicine_id=med.id, reference_date=today
    )
    assert len(baseline) == 1

    # Add extreme future consumption log strictly after reference_date
    db.add(
        ConsumptionLog(
            facility_id=fac.id,
            medicine_id=med.id,
            log_date=today + timedelta(days=3),
            quantity_consumed=5000,
            patient_visits=5000,
            is_simulated=True,
        )
    )
    db.commit()

    after_future_log = compute_procurement_recommendations(
        db, facility_id=fac.id, medicine_id=med.id, reference_date=today
    )
    assert len(after_future_log) == 1
    assert after_future_log[0].demand_std_7d == baseline[0].demand_std_7d
    assert after_future_log[0].demand_std_7d == 0.0
    assert after_future_log[0].safety_stock_units == baseline[0].safety_stock_units
    assert (
        after_future_log[0].recommended_order_quantity
        == baseline[0].recommended_order_quantity
    )


def test_decision_actions_rejection_duplicate_and_batch_validation_edges(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Audit endpoint must reject expired/oversized batch approvals, suppress dupes, and allow reject->approve."""
    db, client = db_and_client
    today = date.today()
    donor = Facility(
        code="DH-EDGE",
        name="Donor Edge Hospital (Simulated)",
        facility_type="DISTRICT_HOSPITAL",
        district="Central",
        latitude=18.5,
        longitude=73.8,
        has_cold_chain=True,
        is_simulated=True,
    )
    dest = Facility(
        code="PHC-EDGE",
        name="Target Edge PHC (Simulated)",
        facility_type="PHC",
        district="East",
        latitude=18.6,
        longitude=73.9,
        has_cold_chain=True,
        is_simulated=True,
    )
    med = Medicine(
        sku="MED-EDGE-1",
        name="Edge Antibiotic",
        category="Antibiotic",
        unit="tablets",
        requires_cold_chain=False,
        unit_cost_usd=1.0,
        criticality_level="HIGH",
        is_simulated=True,
    )
    db.add_all([donor, dest, med])
    db.flush()

    active_batch = InventoryBatch(
        facility_id=donor.id,
        medicine_id=med.id,
        batch_number="EDGE-ACT",
        quantity_on_hand=50,
        received_date=today - timedelta(days=20),
        expiry_date=today + timedelta(days=90),
        status="ACTIVE",
        is_simulated=True,
    )
    expired_batch = InventoryBatch(
        facility_id=donor.id,
        medicine_id=med.id,
        batch_number="EDGE-EXP",
        quantity_on_hand=50,
        received_date=today - timedelta(days=120),
        expiry_date=today - timedelta(days=2),
        status="EXPIRED",
        is_simulated=True,
    )
    db.add_all([active_batch, expired_batch])
    db.commit()

    # 1. Expired batch approval blocked (400)
    exp_res = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "REDISTRIBUTION",
            "decision": "APPROVED",
            "source_facility_id": donor.id,
            "target_facility_id": dest.id,
            "medicine_id": med.id,
            "quantity": 10,
            "batch_id": expired_batch.id,
            "rationale": "Should fail due to expired batch.",
        },
    )
    assert exp_res.status_code == 400

    # 2. Quantity exceeding batch quantity_on_hand blocked (400)
    qty_res = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "REDISTRIBUTION",
            "decision": "APPROVED",
            "source_facility_id": donor.id,
            "target_facility_id": dest.id,
            "medicine_id": med.id,
            "quantity": 999,
            "batch_id": active_batch.id,
            "rationale": "Should fail due to quantity exceeding batch.",
        },
    )
    assert qty_res.status_code == 400

    # 3. Rejecting first still allows subsequent approval, while duplicate approval returns 409
    rej = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "REDISTRIBUTION",
            "decision": "REJECTED",
            "source_facility_id": donor.id,
            "target_facility_id": dest.id,
            "medicine_id": med.id,
            "quantity": 25,
            "batch_id": active_batch.id,
            "rationale": "Initial deferment.",
        },
    )
    assert rej.status_code == 201

    app1 = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "REDISTRIBUTION",
            "decision": "APPROVED",
            "source_facility_id": donor.id,
            "target_facility_id": dest.id,
            "medicine_id": med.id,
            "quantity": 25,
            "batch_id": active_batch.id,
            "rationale": "Approved on re-review.",
        },
    )
    assert app1.status_code == 201

    app_dup = client.post(
        "/api/v1/decisions/actions",
        json={
            "action_type": "REDISTRIBUTION",
            "decision": "APPROVED",
            "source_facility_id": donor.id,
            "target_facility_id": dest.id,
            "medicine_id": med.id,
            "quantity": 25,
            "batch_id": active_batch.id,
            "rationale": "Duplicate approval attempt.",
        },
    )
    assert app_dup.status_code == 409


def test_expiry_and_decisions_query_validation_edges(
    db_and_client: tuple[Session, TestClient],
) -> None:
    """Invalid expiry windows and out-of-range pagination bounds must return clean 422 responses."""
    _, client = db_and_client

    bad_window = client.get("/api/v1/expiry/summary?critical_days=90&warning_days=30")
    assert bad_window.status_code == 422

    bad_limit = client.get("/api/v1/decisions/redistribution?limit=500")
    assert bad_limit.status_code == 422
    assert bad_limit.json()["error"] == "validation_error"
