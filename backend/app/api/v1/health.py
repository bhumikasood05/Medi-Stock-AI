"""Health and system metadata endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.database import check_database_connection
from app.schemas.common import (
    HealthResponse,
    SimulationMetadata,
    SystemMetadataResponse,
)

router = APIRouter(tags=["System & Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check API and PostgreSQL health",
)
def get_health() -> HealthResponse:
    """Return service status, PostgreSQL connectivity, and simulation disclaimer."""
    settings = get_settings()
    db_status, db_detail = check_database_connection()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        database_status=db_status,
        database_detail=db_detail,
        gemini_configured=bool(settings.gemini_api_key.strip()),
        timestamp_utc=datetime.now(timezone.utc),
        simulation=SimulationMetadata(),
    )


@router.get(
    "/system/metadata",
    response_model=SystemMetadataResponse,
    summary="Get MediStock AI module status and simulation metadata",
)
def get_system_metadata() -> SystemMetadataResponse:
    """Return explicit simulation metadata and module implementation stage."""
    settings = get_settings()
    return SystemMetadataResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        simulation=SimulationMetadata(),
        modules={
            "health_and_schema": "ready",
            "simulated_data_and_inventory": "ready",
            "predictive_stockout_ml": "ready",
            "expiry_intelligence": "ready",
            "smart_redistribution": "ready",
            "intelligent_procurement": "ready",
            "ai_decision_intelligence": "ready",
        },
    )
