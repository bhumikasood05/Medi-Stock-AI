"""Pydantic schemas for Stage 4 Redistribution, Procurement, and Decision Approval."""

from datetime import date, datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import SimulationMetadata

UrgencyLevel = Literal["Critical", "High", "Medium", "Low"]
DecisionStatus = Literal["RECOMMENDED", "APPROVED", "REJECTED"]
ActionType = Literal["REDISTRIBUTION", "PROCUREMENT"]
RecordedDecision = Literal["APPROVED", "REJECTED"]


class RedistributionRecommendation(BaseModel):
    """FEFO-aware medicine transfer recommendation between two simulated facilities."""

    recommendation_id: str
    source_facility_id: int
    source_facility_code: str
    source_facility_name: str
    destination_facility_id: int
    destination_facility_code: str
    destination_facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_unit: str
    requires_cold_chain: bool
    batch_id: int
    batch_number: str
    batch_expiry_date: date
    days_until_expiry: int
    recommended_quantity: int
    donor_usable_stock: int
    donor_safety_stock: int
    donor_excess_available: int
    donor_post_transfer_days: float
    recipient_usable_stock: int
    recipient_predicted_daily_demand: float
    recipient_days_remaining_before: Optional[float] = None
    recipient_days_remaining_after: Optional[float] = None
    distance_km: float
    estimated_transit_days: int
    cold_chain_compatible: bool
    urgency: UrgencyLevel
    saves_expiry_wastage: bool
    reason: str
    calculation_breakdown: List[str]
    decision_status: DecisionStatus = "RECOMMENDED"
    logged_action_id: Optional[int] = None
    is_simulated: bool = True


class RedistributionListResponse(BaseModel):
    """Paginated FEFO redistribution recommendations with summary totals."""

    total: int
    skip: int
    limit: int
    reference_date: date
    safety_stock_days: int
    min_post_transfer_shelf_life_days: int
    total_recommended_units: int
    urgency_counts: Dict[str, int]
    items: List[RedistributionRecommendation]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class ProcurementRecommendation(BaseModel):
    """Lead-time and safety-stock procurement recommendation for a facility-medicine pair."""

    recommendation_id: str
    facility_id: int
    facility_code: str
    facility_name: str
    facility_type: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_unit: str
    criticality_level: str
    supplier_id: Optional[int] = None
    supplier_name: str
    lead_time_days: int
    usable_stock: int
    predicted_daily_demand: float
    demand_std_7d: float
    safety_stock_units: int
    reorder_point_units: int
    target_coverage_days: int
    gross_requirement_units: int
    inbound_approved_redistribution_units: int
    pending_approved_procurement_units: int
    recommended_order_quantity: int
    estimated_cost_usd: float
    urgency: UrgencyLevel
    order_by_date: Optional[date] = None
    reason: str
    calculation_breakdown: List[str]
    decision_status: DecisionStatus = "RECOMMENDED"
    logged_action_id: Optional[int] = None
    is_simulated: bool = True


class ProcurementListResponse(BaseModel):
    """Paginated procurement recommendations with budget estimate summary."""

    total: int
    skip: int
    limit: int
    reference_date: date
    target_coverage_days: int
    total_recommended_units: int
    total_estimated_cost_usd: float
    urgency_counts: Dict[str, int]
    items: List[ProcurementRecommendation]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class DecisionActionRequest(BaseModel):
    """Request payload to approve or reject a redistribution or procurement recommendation."""

    action_type: ActionType
    decision: RecordedDecision
    source_facility_id: Optional[int] = Field(default=None, ge=1)
    target_facility_id: int = Field(..., ge=1)
    medicine_id: int = Field(..., ge=1)
    quantity: int = Field(..., gt=0)
    batch_id: Optional[int] = Field(default=None, ge=1)
    rationale: str = Field(..., min_length=5, max_length=1000)

    @model_validator(mode="after")
    def validate_action_fields(self) -> "DecisionActionRequest":
        """Enforce facility rules depending on action_type."""
        if self.action_type == "REDISTRIBUTION":
            if self.source_facility_id is None:
                raise ValueError(
                    "source_facility_id is required for REDISTRIBUTION decisions."
                )
            if self.source_facility_id == self.target_facility_id:
                raise ValueError(
                    "source_facility_id and target_facility_id must be different."
                )
        elif self.action_type == "PROCUREMENT" and self.source_facility_id is not None:
            raise ValueError(
                "source_facility_id must be omitted for PROCUREMENT decisions."
            )
        return self


class ActionLogRead(BaseModel):
    """Recorded decision entry persisted in `action_logs` (no auto-stock mutation)."""

    id: int
    action_type: str
    source_facility_id: Optional[int] = None
    source_facility_code: Optional[str] = None
    source_facility_name: Optional[str] = None
    target_facility_id: int
    target_facility_code: Optional[str] = None
    target_facility_name: Optional[str] = None
    medicine_id: int
    medicine_sku: Optional[str] = None
    medicine_name: Optional[str] = None
    medicine_unit: Optional[str] = None
    quantity: int
    status: str
    rationale: str
    created_at: datetime
    inventory_auto_modified: bool = False
    is_simulated: bool = True

    model_config = ConfigDict(from_attributes=True)


class ActionLogListResponse(BaseModel):
    """Paginated audit log of recorded recommendation approvals and rejections."""

    total: int
    skip: int
    limit: int
    items: List[ActionLogRead]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)
