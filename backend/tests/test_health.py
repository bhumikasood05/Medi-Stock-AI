"""Stage 1 tests verifying FastAPI health, metadata, models, and OpenAPI docs."""

from fastapi.testclient import TestClient

from app import models as _models  # noqa: F401  Ensure all ORM models register on Base.metadata
from app.core.database import Base
from app.main import app

client = TestClient(app)


def test_root_endpoint() -> None:
    """Root and /api endpoints should expose documentation and health URLs."""
    for path in ("/", "/api"):
        response = client.get(path)
        assert response.status_code == 200
        payload = response.json()
        assert payload["service"] == "MediStock AI"
        assert payload["docs"] == "/docs"
        assert payload["health"] == "/api/v1/health"


def test_health_endpoint() -> None:
    """Health endpoint should respond with simulation metadata and DB state."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["simulation"]["is_simulated"] is True
    assert payload["simulation"]["clinically_validated"] is False
    assert payload["database_status"] in {"connected", "not_configured", "unavailable"}


def test_system_metadata_endpoint() -> None:
    """System metadata should list planned module stages and simulation disclaimer."""
    response = client.get("/api/v1/system/metadata")
    assert response.status_code == 200
    payload = response.json()
    assert payload["app_name"] == "MediStock AI"
    assert payload["modules"]["health_and_schema"] == "ready"
    assert payload["simulation"]["is_simulated"] is True


def test_openapi_docs_available() -> None:
    """Swagger OpenAPI schema should load cleanly."""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "MediStock AI"


def test_sqlalchemy_schema_tables_registered() -> None:
    """All 6 domain tables should be registered in SQLAlchemy metadata."""
    expected_tables = {
        "facilities",
        "suppliers",
        "medicines",
        "inventory_batches",
        "consumption_logs",
        "action_logs",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))
