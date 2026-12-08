"""Pydantic schemas for Facility CRUD endpoints."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FacilityType = Literal["DISTRICT_HOSPITAL", "PHC", "RURAL_CLINIC"]


class FacilityBase(BaseModel):
    """Shared validated attributes for a last-mile healthcare facility."""

    code: str = Field(..., min_length=2, max_length=32, examples=["PHC-04"])
    name: str = Field(..., min_length=2, max_length=160, examples=["Oakridge Primary Health Center"])
    facility_type: FacilityType = Field(..., examples=["PHC"])
    district: str = Field(..., min_length=2, max_length=80, examples=["North District"])
    latitude: float = Field(..., ge=-90.0, le=90.0, examples=[18.5204])
    longitude: float = Field(..., ge=-180.0, le=180.0, examples=[73.8567])
    has_cold_chain: bool = Field(default=False)
    is_simulated: bool = Field(
        default=True,
        description="Explicit marker confirming this record represents simulated data.",
    )


class FacilityCreate(FacilityBase):
    """Payload to create a new simulated facility."""


class FacilityUpdate(BaseModel):
    """Payload to partially update a facility."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    facility_type: Optional[FacilityType] = None
    district: Optional[str] = Field(default=None, min_length=2, max_length=80)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    has_cold_chain: Optional[bool] = None


class FacilityRead(FacilityBase):
    """Facility representation returned by API endpoints."""

    id: int

    model_config = ConfigDict(from_attributes=True)
