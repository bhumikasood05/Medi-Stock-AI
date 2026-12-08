"""Pydantic schemas for InventoryBatch, ConsumptionLog, and Seeding responses."""

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import SimulationMetadata

BatchStatus = Literal["ACTIVE", "QUARANTINED", "DEPLETED", "EXPIRED"]


class InventoryBatchBase(BaseModel):
    """Shared validated attributes for a batch of medicine stock."""

    facility_id: int = Field(..., ge=1)
    medicine_id: int = Field(..., ge=1)
    batch_number: str = Field(..., min_length=2, max_length=64, examples=["BATCH-AMOX-2026A"])
    quantity_on_hand: int = Field(..., ge=0, examples=[500])
    expiry_date: date
    received_date: date
    status: BatchStatus = Field(default="ACTIVE")
    is_simulated: bool = Field(default=True)

    @model_validator(mode="after")
    def validate_dates(self) -> "InventoryBatchBase":
        """Ensure batch expiry date is not earlier than received date."""
        if self.expiry_date < self.received_date:
            raise ValueError("expiry_date cannot be earlier than received_date.")
        return self


class InventoryBatchCreate(InventoryBatchBase):
    """Payload to receive a new simulated inventory batch."""


class InventoryBatchUpdate(BaseModel):
    """Payload to update batch quantity, expiry, or status."""

    quantity_on_hand: Optional[int] = Field(default=None, ge=0)
    expiry_date: Optional[date] = None
    status: Optional[BatchStatus] = None


class InventoryBatchRead(InventoryBatchBase):
    """Inventory batch returned by API endpoints, enriched with names when available."""

    id: int
    facility_name: Optional[str] = None
    facility_code: Optional[str] = None
    medicine_name: Optional[str] = None
    medicine_sku: Optional[str] = None
    medicine_unit: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ConsumptionLogCreate(BaseModel):
    """Payload to record daily medicine consumption at a facility."""

    facility_id: int = Field(..., ge=1)
    medicine_id: int = Field(..., ge=1)
    log_date: date
    quantity_consumed: int = Field(..., ge=0)
    patient_visits: int = Field(default=0, ge=0)
    is_simulated: bool = Field(default=True)


class ConsumptionLogRead(ConsumptionLogCreate):
    """Daily consumption record returned by API endpoints."""

    id: int

    model_config = ConfigDict(from_attributes=True)


class SeedSummaryResponse(BaseModel):
    """Summary of an idempotent simulated dataset seeding run."""

    facilities_inserted: int
    facilities_skipped: int
    suppliers_inserted: int
    suppliers_skipped: int
    medicines_inserted: int
    medicines_skipped: int
    batches_inserted: int
    batches_skipped: int
    consumption_logs_inserted: int
    consumption_logs_skipped: int
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)
