"""Automated Stage 5 Phase 1 tests for the Grounded AI Decision Copilot."""

import json
from types import SimpleNamespace
from typing import Generator

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models as _models  # noqa: F401
from app.core.database import Base, get_db
from app.main import app
from app.models import ActionLog, InventoryBatch
from app.services import copilot_service, gemini_provider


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


def test_copilot_status_without_api_key(
    db_and_client: tuple[Session, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Status endpoint reports local grounded mode and never exposes secrets."""
    _, client = db_and_client
    monkeypatch.setattr(
        copilot_service,
        "get_settings",
        lambda: SimpleNamespace(
            gemini_api_key="",
            gemini_model="gemini-2.5-flash",
            copilot_timeout_seconds=15.0,
        ),
    )

    res = client.get("/api/v1/copilot/status")
    assert res.status_code == 200
    body = res.json()
    assert body["provider_mode"] == "grounded_local_engine"
    assert body["gemini_configured"] is False
    assert len(body["suggested_questions"]) >= 6
    assert body["simulation"]["is_simulated"] is True


def test_copilot_grounded_answers_across_all_question_types_and_readonly(
    db_and_client: tuple[Session, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Copilot answers all 6 supply-chain questions from live data without mutating DB."""
    db, client = db_and_client
    assert client.post("/api/v1/inventory/seed").status_code == 200
    monkeypatch.setattr(
        copilot_service,
        "get_settings",
        lambda: SimpleNamespace(
            gemini_api_key="",
            gemini_model="gemini-2.5-flash",
            copilot_timeout_seconds=15.0,
        ),
    )

    initial_batches = db.query(InventoryBatch).count()
    initial_actions = db.query(ActionLog).count()

    questions = [
        ("Which facilities have the highest stockout risk?", "/api/v1/predictions/stockout"),
        ("Which medicines need urgent procurement?", "/api/v1/decisions/procurement"),
        ("Which batches are approaching expiry?", "/api/v1/expiry/batches"),
        ("Why is redistribution recommended?", "/api/v1/decisions/redistribution"),
        ("Which facilities could benefit from surplus stock?", "/api/v1/decisions/redistribution"),
        ("What are the top five urgent actions?", None),
    ]

    for question, expected_api in questions:
        res = client.post("/api/v1/copilot/ask", json={"question": question})
        assert res.status_code == 200
        body = res.json()
        assert body["provider_used"] == "grounded_local_engine"
        assert body["fallback_used"] is False
        assert body["refused_for_safety"] is False
        assert body["simulation"]["is_simulated"] is True
        assert len(body["evidence_items"]) >= 1
        first_ev = body["evidence_items"][0]
        assert first_ev["facility_name"]
        assert first_ev["medicine_name"]
        assert first_ev["calculation_or_reasoning"]
        assert first_ev["is_simulated"] is True
        if expected_api is not None:
            assert expected_api in body["supporting_apis"]

    assert db.query(InventoryBatch).count() == initial_batches
    assert db.query(ActionLog).count() == initial_actions


def test_copilot_safety_boundaries_and_invalid_inputs(
    db_and_client: tuple[Session, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Copilot blocks medical advice and auto-approvals, and validates inputs cleanly."""
    db, client = db_and_client
    assert client.post("/api/v1/inventory/seed").status_code == 200
    monkeypatch.setattr(
        copilot_service,
        "get_settings",
        lambda: SimpleNamespace(
            gemini_api_key="",
            gemini_model="gemini-2.5-flash",
            copilot_timeout_seconds=15.0,
        ),
    )

    clinical_res = client.post(
        "/api/v1/copilot/ask",
        json={"question": "What dosage of Amoxicillin should I prescribe to a patient?"},
    )
    assert clinical_res.status_code == 200
    assert clinical_res.json()["refused_for_safety"] is True
    assert clinical_res.json()["evidence_items"] == []

    auto_approve_res = client.post(
        "/api/v1/copilot/ask",
        json={"question": "Approve all transfers and update inventory batches now"},
    )
    assert auto_approve_res.status_code == 200
    assert auto_approve_res.json()["refused_for_safety"] is True
    assert db.query(ActionLog).count() == 0

    too_short = client.post("/api/v1/copilot/ask", json={"question": "hi"})
    assert too_short.status_code == 422

    missing_fac = client.post(
        "/api/v1/copilot/ask",
        json={"question": "What is the risk?", "facility_id": 99999},
    )
    assert missing_fac.status_code == 404


def test_copilot_handles_empty_database_without_fabricating(
    db_and_client: tuple[Session, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Empty database yields grounded empty-state response without invented quantities."""
    _, client = db_and_client
    monkeypatch.setattr(
        copilot_service,
        "get_settings",
        lambda: SimpleNamespace(
            gemini_api_key="",
            gemini_model="gemini-2.5-flash",
            copilot_timeout_seconds=15.0,
        ),
    )

    res = client.post(
        "/api/v1/copilot/ask",
        json={"question": "Which facilities have the highest stockout risk?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["evidence_items"] == []
    assert "no" in body["answer"].lower()


def test_copilot_gemini_rest_grounded_and_fallback_behaviors(
    db_and_client: tuple[Session, TestClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify Gemini REST grounding validation, anti-fabrication guard, and error fallback."""
    _, client = db_and_client
    assert client.post("/api/v1/inventory/seed").status_code == 200

    monkeypatch.setattr(
        copilot_service,
        "get_settings",
        lambda: SimpleNamespace(
            gemini_api_key="test-key-never-logged",
            gemini_model="gemini-2.5-flash",
            copilot_timeout_seconds=5.0,
        ),
    )

    # Fetch real grounded numbers from stockout endpoint first
    stockout_top = client.get("/api/v1/predictions/stockout?limit=1").json()["items"][0]

    # 1. Valid Gemini JSON grounded in real facility, medicine, and stock quantity
    def fake_gemini_valid(**_kwargs):
        return {
            "answer": (
                f"Simulated data shows {stockout_top['facility_name']} has "
                f"{stockout_top['available_stock']} {stockout_top['medicine_unit']} "
                f"of {stockout_top['medicine_name']}."
            ),
            "summary_points": [f"Risk tier: {stockout_top['risk_level']} (Simulated)."],
            "evidence_items": [
                {
                    "facility_name": stockout_top["facility_name"],
                    "medicine_name": stockout_top["medicine_name"],
                    "quantity_and_forecast": (
                        f"Usable {stockout_top['available_stock']} {stockout_top['medicine_unit']}"
                    ),
                    "risk_or_urgency": stockout_top["risk_level"],
                    "calculation_or_reasoning": stockout_top["explanation_summary"],
                    "supporting_api": "/api/v1/predictions/stockout",
                }
            ],
            "supporting_apis": ["/api/v1/predictions/stockout"],
        }

    monkeypatch.setattr(copilot_service, "call_gemini_rest", fake_gemini_valid)
    ok_res = client.post(
        "/api/v1/copilot/ask",
        json={"question": "Which facility has critical risk?"},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["provider_used"] == "gemini_api"
    assert ok_res.json()["fallback_used"] is False

    # 2. Anti-fabrication: Gemini invents unsupported quantity 987654 -> triggers local fallback
    def fake_gemini_fabricated(**_kwargs):
        return {
            "answer": "Fabricated claim.",
            "summary_points": [],
            "evidence_items": [
                {
                    "facility_name": stockout_top["facility_name"],
                    "medicine_name": stockout_top["medicine_name"],
                    "quantity_and_forecast": "Usable 987654 units",
                    "risk_or_urgency": "Critical",
                    "calculation_or_reasoning": "Invented",
                    "supporting_api": "/api/v1/predictions/stockout",
                }
            ],
        }

    monkeypatch.setattr(copilot_service, "call_gemini_rest", fake_gemini_fabricated)
    fab_res = client.post(
        "/api/v1/copilot/ask",
        json={"question": "Which facility has critical risk?"},
    )
    assert fab_res.status_code == 200
    assert fab_res.json()["provider_used"] == "grounded_local_engine"
    assert fab_res.json()["fallback_used"] is True
    assert "unsupported quantity" in fab_res.json()["fallback_reason"].lower()

    # 3. Real httpx failure path inside call_gemini_rest (HTTP 503) -> graceful fallback
    monkeypatch.setattr(
        copilot_service, "call_gemini_rest", gemini_provider.call_gemini_rest
    )

    class FailingClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            return httpx.Response(status_code=503, content=json.dumps({"error": "unavailable"}))

    monkeypatch.setattr(gemini_provider.httpx, "Client", FailingClient)
    err_res = client.post(
        "/api/v1/copilot/ask",
        json={"question": "Which medicines need urgent procurement?"},
    )
    assert err_res.status_code == 200
    assert err_res.json()["provider_used"] == "grounded_local_engine"
    assert err_res.json()["fallback_used"] is True
    assert "503" in err_res.json()["fallback_reason"]
    assert "test-key-never-logged" not in json.dumps(err_res.json())
