"""Shared Pydantic schemas for system health, metadata, and error responses."""

from datetime import datetime
from typing import Dict, Generic, List, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class SimulationMetadata(BaseModel):
    """Explicit transparency metadata indicating simulated dataset status."""

    is_simulated: bool = True
    clinically_validated: bool = False
    disclaimer: str = Field(
        default=(
            "SIMULATED HEALTHCARE DATA: All facility, inventory, and consumption "
            "records are simulated for hackathon demonstration and are not clinically validated."
        )
    )


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated response wrapper including simulation metadata."""

    total: int
    skip: int
    limit: int
    items: List[T]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class HealthResponse(BaseModel):
    """Response model for API and database health checks."""

    status: str
    app_name: str
    version: str
    environment: str
    database_status: str
    database_detail: str
    gemini_configured: bool
    timestamp_utc: datetime
    simulation: SimulationMetadata


class SystemMetadataResponse(BaseModel):
    """Response model describing active modules and configuration flags."""

    app_name: str
    version: str
    simulation: SimulationMetadata
    modules: Dict[str, str]


class ErrorResponse(BaseModel):
    """Standardized API error payload."""

    error: str
    detail: str
