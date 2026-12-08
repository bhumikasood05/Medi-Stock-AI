"""Automated Stage 2 tests for simulated seeding, CRUD, validation, and pagination."""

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


@pytest.fixture()
def test_client() -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by an isolated in-memory database per test."""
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
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=test_engine)
        test_engine.dispose()


def test_idempotent_seeding_and_simulation_labels(test_client: TestClient) -> None:
    """Seeding once populates realistic data; seeding twice adds zero duplicates."""
    first = test_client.post("/api/v1/inventory/seed")
    assert first.status_code == 200
    body1 = first.json()
    assert body1["suppliers_inserted"] == 3
    assert body1["facilities_inserted"] == 7
    assert body1["medicines_inserted"] == 10
    assert body1["batches_inserted"] >= 35
    assert body1["consumption_logs_inserted"] > 3000
    assert body1["simulation"]["is_simulated"] is True

    second = test_client.post("/api/v1/inventory/seed")
    assert second.status_code == 200
    body2 = second.json()
    assert body2["suppliers_inserted"] == 0
    assert body2["facilities_inserted"] == 0
    assert body2["medicines_inserted"] == 0
    assert body2["batches_inserted"] == 0
    assert body2["consumption_logs_inserted"] == 0
    assert body2["facilities_skipped"] == 7


def test_facilities_crud_pagination_and_conflicts(test_client: TestClient) -> None:
    """Facilities endpoints should support CRUD, pagination, filtering, and 409/404 handling."""
    payload = {
        "code": "PHC-TEST-99",
        "name": "Test Valley PHC (Simulated)",
        "facility_type": "PHC",
        "district": "Test District",
        "latitude": 18.51,
        "longitude": 73.85,
        "has_cold_chain": True,
        "is_simulated": True,
    }
    created = test_client.post("/api/v1/facilities", json=payload)
    assert created.status_code == 201
    fac_id = created.json()["id"]

    # Duplicate code -> 409 Conflict
    dup = test_client.post("/api/v1/facilities", json=payload)
    assert dup.status_code == 409

    # List with pagination & filter
    listed = test_client.get("/api/v1/facilities?skip=0&limit=10&facility_type=PHC")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["code"] == "PHC-TEST-99"
    assert listed.json()["simulation"]["is_simulated"] is True

    # Patch
    patched = test_client.patch(
        f"/api/v1/facilities/{fac_id}",
        json={"district": "Updated District"},
    )
    assert patched.status_code == 200
    assert patched.json()["district"] == "Updated District"

    # Delete and confirm 404 afterwards
    deleted = test_client.delete(f"/api/v1/facilities/{fac_id}")
    assert deleted.status_code == 204
    missing = test_client.get(f"/api/v1/facilities/{fac_id}")
    assert missing.status_code == 404


def test_suppliers_and_medicines_crud_and_validation(test_client: TestClient) -> None:
    """Suppliers and medicines CRUD should validate foreign keys and unique constraints."""
    sup_res = test_client.post(
        "/api/v1/suppliers",
        json={
            "name": "Test Depot (Simulated)",
            "avg_lead_time_days": 5,
            "reliability_score": 0.92,
            "contact_region": "Central Zone",
        },
    )
    assert sup_res.status_code == 201
    sup_id = sup_res.json()["id"]

    # Invalid supplier reference on medicine -> 404
    bad_med = test_client.post(
        "/api/v1/medicines",
        json={
            "sku": "MED-BAD-1",
            "name": "Invalid Supplier Med",
            "category": "Antibiotic",
            "unit": "tablets",
            "requires_cold_chain": False,
            "unit_cost_usd": 0.1,
            "criticality_level": "HIGH",
            "default_supplier_id": 9999,
        },
    )
    assert bad_med.status_code == 404

    med_res = test_client.post(
        "/api/v1/medicines",
        json={
            "sku": "MED-TEST-100",
            "name": "Test Vaccine (Simulated)",
            "category": "Vaccine/Biologic",
            "unit": "vials",
            "requires_cold_chain": True,
            "unit_cost_usd": 2.5,
            "criticality_level": "CRITICAL",
            "default_supplier_id": sup_id,
        },
    )
    assert med_res.status_code == 201
    med_id = med_res.json()["id"]

    # Cannot delete supplier while referenced by a medicine -> 409
    del_sup = test_client.delete(f"/api/v1/suppliers/{sup_id}")
    assert del_sup.status_code == 409

    # Cleanup medicine then supplier
    assert test_client.delete(f"/api/v1/medicines/{med_id}").status_code == 204
    assert test_client.delete(f"/api/v1/suppliers/{sup_id}").status_code == 204


def test_inventory_batch_cold_chain_and_consumption_validation(
    test_client: TestClient,
) -> None:
    """Inventory endpoints should enforce cold-chain rules, valid dates, and pagination."""
    no_cold_fac = test_client.post(
        "/api/v1/facilities",
        json={
            "code": "RC-NOCOLD",
            "name": "No Cold Clinic",
            "facility_type": "RURAL_CLINIC",
            "district": "South",
            "latitude": 18.3,
            "longitude": 73.7,
            "has_cold_chain": False,
        },
    ).json()

    cold_fac = test_client.post(
        "/api/v1/facilities",
        json={
            "code": "PHC-COLD",
            "name": "Cold Equipped PHC",
            "facility_type": "PHC",
            "district": "North",
            "latitude": 18.6,
            "longitude": 73.8,
            "has_cold_chain": True,
        },
    ).json()

    cold_med = test_client.post(
        "/api/v1/medicines",
        json={
            "sku": "MED-COLD-1",
            "name": "Cold Insulin",
            "category": "Chronic Care",
            "unit": "vials",
            "requires_cold_chain": True,
            "unit_cost_usd": 4.0,
            "criticality_level": "CRITICAL",
        },
    ).json()

    today = date.today()

    # Cold-chain medicine in non-cold-chain facility -> 400
    bad_cold = test_client.post(
        "/api/v1/inventory/batches",
        json={
            "facility_id": no_cold_fac["id"],
            "medicine_id": cold_med["id"],
            "batch_number": "BATCH-ERR-1",
            "quantity_on_hand": 25,
            "received_date": str(today - timedelta(days=5)),
            "expiry_date": str(today + timedelta(days=90)),
        },
    )
    assert bad_cold.status_code == 400

    # Expiry earlier than received date -> 422
    bad_dates = test_client.post(
        "/api/v1/inventory/batches",
        json={
            "facility_id": cold_fac["id"],
            "medicine_id": cold_med["id"],
            "batch_number": "BATCH-ERR-2",
            "quantity_on_hand": 25,
            "received_date": str(today),
            "expiry_date": str(today - timedelta(days=10)),
        },
    )
    assert bad_dates.status_code == 422

    # Valid batch creation
    created = test_client.post(
        "/api/v1/inventory/batches",
        json={
            "facility_id": cold_fac["id"],
            "medicine_id": cold_med["id"],
            "batch_number": "BATCH-OK-1",
            "quantity_on_hand": 100,
            "received_date": str(today - timedelta(days=10)),
            "expiry_date": str(today + timedelta(days=60)),
        },
    )
    assert created.status_code == 201
    batch_id = created.json()["id"]
    assert created.json()["facility_code"] == "PHC-COLD"
    assert created.json()["medicine_sku"] == "MED-COLD-1"

    # Update batch quantity
    updated = test_client.patch(
        f"/api/v1/inventory/batches/{batch_id}",
        json={"quantity_on_hand": 85},
    )
    assert updated.status_code == 200
    assert updated.json()["quantity_on_hand"] == 85

    # Log consumption + check duplicate rejection
    log_payload = {
        "facility_id": cold_fac["id"],
        "medicine_id": cold_med["id"],
        "log_date": str(today),
        "quantity_consumed": 6,
        "patient_visits": 9,
    }
    log_res = test_client.post("/api/v1/inventory/consumption", json=log_payload)
    assert log_res.status_code == 201
    dup_log = test_client.post("/api/v1/inventory/consumption", json=log_payload)
    assert dup_log.status_code == 409

    # List consumption logs with pagination
    logs_list = test_client.get(
        f"/api/v1/inventory/consumption?facility_id={cold_fac['id']}&skip=0&limit=10"
    )
    assert logs_list.status_code == 200
    assert logs_list.json()["total"] == 1
