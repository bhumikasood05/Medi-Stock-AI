"""FastAPI endpoints for Stage 4 Redistribution, Procurement, and Decision Approvals."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import get_or_404
from app.core.database import get_db
from app.models.facility import Facility
from app.models.medicine import Medicine
from app.schemas.decisions import (
    ActionLogListResponse,
    ActionLogRead,
    ActionType,
    DecisionActionRequest,
    ProcurementListResponse,
    RecordedDecision,
    RedistributionListResponse,
    UrgencyLevel,
)
from app.services.decision_action_service import list_action_logs, record_decision_action
from app.services.procurement_service import compute_procurement_recommendations
from app.services.redistribution_service import compute_redistribution_recommendations

router = APIRouter(prefix="/decisions", tags=["Redistribution & Procurement"])


@router.get(
    "/redistribution",
    response_model=RedistributionListResponse,
    summary="Get FEFO-aware medicine redistribution recommendations",
)
def get_redistribution_recommendations(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    medicine_id: Optional[int] = Query(default=None, ge=1),
    source_facility_id: Optional[int] = Query(default=None, ge=1),
    destination_facility_id: Optional[int] = Query(default=None, ge=1),
    urgency: Optional[UrgencyLevel] = Query(default=None),
    safety_stock_days: int = Query(default=14, ge=3, le=60),
    min_post_transfer_shelf_life_days: int = Query(default=14, ge=1, le=180),
    db: Session = Depends(get_db),
) -> RedistributionListResponse:
    """Recommend safe, FEFO-prioritized, cold-chain-compatible transfers from surplus to shortage facilities."""
    if medicine_id is not None:
        get_or_404(db, Medicine, medicine_id, "Medicine")
    if source_facility_id is not None:
        get_or_404(db, Facility, source_facility_id, "Source Facility")
    if destination_facility_id is not None:
        get_or_404(db, Facility, destination_facility_id, "Destination Facility")

    ref_date = date.today()
    items = compute_redistribution_recommendations(
        db=db,
        medicine_id=medicine_id,
        source_facility_id=source_facility_id,
        destination_facility_id=destination_facility_id,
        urgency=urgency,
        safety_stock_days=safety_stock_days,
        min_post_transfer_shelf_life_days=min_post_transfer_shelf_life_days,
        reference_date=ref_date,
    )

    urgency_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for item in items:
        urgency_counts[item.urgency] += 1

    return RedistributionListResponse(
        total=len(items),
        skip=skip,
        limit=limit,
        reference_date=ref_date,
        safety_stock_days=safety_stock_days,
        min_post_transfer_shelf_life_days=min_post_transfer_shelf_life_days,
        total_recommended_units=sum(i.recommended_quantity for i in items),
        urgency_counts=urgency_counts,
        items=items[skip : skip + limit],
    )


@router.get(
    "/procurement",
    response_model=ProcurementListResponse,
    summary="Get lead-time and safety-stock procurement recommendations",
)
def get_procurement_recommendations(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    facility_id: Optional[int] = Query(default=None, ge=1),
    medicine_id: Optional[int] = Query(default=None, ge=1),
    urgency: Optional[UrgencyLevel] = Query(default=None),
    target_coverage_days: int = Query(default=30, ge=7, le=120),
    include_healthy: bool = Query(
        default=False, description="Include items above reorder point with 0 order qty"
    ),
    db: Session = Depends(get_db),
) -> ProcurementListResponse:
    """Compute suggested purchase quantities deducting usable stock and approved pipeline."""
    if facility_id is not None:
        get_or_404(db, Facility, facility_id, "Facility")
    if medicine_id is not None:
        get_or_404(db, Medicine, medicine_id, "Medicine")

    ref_date = date.today()
    items = compute_procurement_recommendations(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        urgency=urgency,
        target_coverage_days=target_coverage_days,
        include_healthy=include_healthy,
        reference_date=ref_date,
    )

    urgency_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for item in items:
        urgency_counts[item.urgency] += 1

    return ProcurementListResponse(
        total=len(items),
        skip=skip,
        limit=limit,
        reference_date=ref_date,
        target_coverage_days=target_coverage_days,
        total_recommended_units=sum(i.recommended_order_quantity for i in items),
        total_estimated_cost_usd=round(sum(i.estimated_cost_usd for i in items), 2),
        urgency_counts=urgency_counts,
        items=items[skip : skip + limit],
    )


@router.post(
    "/actions",
    response_model=ActionLogRead,
    status_code=status.HTTP_201_CREATED,
    summary="Approve or reject a redistribution or procurement recommendation",
)
def submit_decision_action(
    payload: DecisionActionRequest,
    db: Session = Depends(get_db),
) -> ActionLogRead:
    """Record a human approval or rejection in `action_logs` without mutating inventory."""
    return record_decision_action(db, payload)


@router.get(
    "/actions",
    response_model=ActionLogListResponse,
    summary="List logged recommendation approvals and rejections",
)
def get_decision_actions(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    action_type: Optional[ActionType] = Query(default=None),
    decision_status: Optional[RecordedDecision] = Query(
        default=None, alias="status"
    ),
    db: Session = Depends(get_db),
) -> ActionLogListResponse:
    """Return paginated audit log of recorded redistribution and procurement decisions."""
    total, items = list_action_logs(
        db=db,
        skip=skip,
        limit=limit,
        action_type=action_type,
        decision_status=decision_status,
    )
    return ActionLogListResponse(
        total=total,
        skip=skip,
        limit=limit,
        items=items,
    )
