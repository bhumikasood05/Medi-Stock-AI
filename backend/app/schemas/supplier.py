"""Pydantic schemas for Supplier CRUD endpoints."""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class SupplierBase(BaseModel):
    """Shared validated attributes for medicine suppliers."""

    name: str = Field(..., min_length=2, max_length=160, examples=["MedSupply Regional Hub"])
    avg_lead_time_days: int = Field(..., ge=1, le=120, examples=[5])
    reliability_score: float = Field(default=0.9, ge=0.0, le=1.0, examples=[0.94])
    contact_region: str = Field(..., min_length=2, max_length=80, examples=["State Capital Depot"])
    is_simulated: bool = Field(default=True)


class SupplierCreate(SupplierBase):
    """Payload to create a new simulated supplier."""


class SupplierUpdate(BaseModel):
    """Payload to partially update a supplier."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    avg_lead_time_days: Optional[int] = Field(default=None, ge=1, le=120)
    reliability_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    contact_region: Optional[str] = Field(default=None, min_length=2, max_length=80)


class SupplierRead(SupplierBase):
    """Supplier representation returned by API endpoints."""

    id: int

    model_config = ConfigDict(from_attributes=True)
