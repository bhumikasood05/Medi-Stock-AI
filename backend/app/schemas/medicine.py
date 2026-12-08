"""Pydantic schemas for Medicine catalog CRUD endpoints."""

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

CriticalityLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class MedicineBase(BaseModel):
    """Shared validated attributes for essential medicines."""

    sku: str = Field(..., min_length=2, max_length=40, examples=["MED-AMOX-500"])
    name: str = Field(..., min_length=2, max_length=160, examples=["Amoxicillin 500mg Capsules"])
    category: str = Field(..., min_length=2, max_length=64, examples=["Antibiotic"])
    unit: str = Field(..., min_length=1, max_length=32, examples=["capsules"])
    requires_cold_chain: bool = Field(default=False)
    unit_cost_usd: float = Field(..., gt=0.0, examples=[0.08])
    criticality_level: CriticalityLevel = Field(default="HIGH")
    default_supplier_id: Optional[int] = Field(default=None, ge=1)
    is_simulated: bool = Field(default=True)


class MedicineCreate(MedicineBase):
    """Payload to create a new simulated medicine."""


class MedicineUpdate(BaseModel):
    """Payload to partially update a medicine."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    category: Optional[str] = Field(default=None, min_length=2, max_length=64)
    unit: Optional[str] = Field(default=None, min_length=1, max_length=32)
    requires_cold_chain: Optional[bool] = None
    unit_cost_usd: Optional[float] = Field(default=None, gt=0.0)
    criticality_level: Optional[CriticalityLevel] = None
    default_supplier_id: Optional[int] = Field(default=None, ge=1)


class MedicineRead(MedicineBase):
    """Medicine representation returned by API endpoints."""

    id: int

    model_config = ConfigDict(from_attributes=True)
