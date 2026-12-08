"""FastAPI endpoints for deterministic FEFO Medicine Expiry Intelligence."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import get_or_404
from app.core.database import get_db
from app.models.facility import Facility
from app.models.medicine import Medicine
from app.schemas.analytics import (
    ExpiryBatchListResponse,
    ExpiryCategory,
    ExpirySummaryResponse,
)
from app.services.expiry_service import analyze_expiry_batches, build_expiry_summary

router = APIRouter(prefix="/expiry", tags=["Medicine Expiry Intelligence"])


def _validate_windows(critical_days: int, warning_days: int) -> None:
    """Ensure configurable warning expiry window is >= critical window."""
    if warning_days < critical_days:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="warning_days must be greater than or equal to critical_days.",
        )


@router.get(
    "/summary",
    response_model=ExpirySummaryResponse,
    summary="Get FEFO medicine expiry risk and wastage summary",
)
def get_expiry_summary(
    critical_days: int = Query(
        default=30, ge=1, le=365, description="Critical expiry window in days"
    ),
    warning_days: int = Query(
        default=90, ge=1, le=730, description="Near-expiry warning window in days"
    ),
    facility_id: Optional[int] = Query(default=None, ge=1, description="Filter by facility ID"),
    medicine_id: Optional[int] = Query(default=None, ge=1, description="Filter by medicine ID"),
    db: Session = Depends(get_db),
) -> ExpirySummaryResponse:
    """Summarize expired and expiring stock quantities, USD value at risk, and projected wastage."""
    _validate_windows(critical_days, warning_days)
    if facility_id is not None:
        get_or_404(db, Facility, facility_id, "Facility")
    if medicine_id is not None:
        get_or_404(db, Medicine, medicine_id, "Medicine")

    return build_expiry_summary(
        db=db,
        critical_window_days=critical_days,
        warning_window_days=warning_days,
        facility_id=facility_id,
        medicine_id=medicine_id,
        reference_date=date.today(),
    )


@router.get(
    "/batches",
    response_model=ExpiryBatchListResponse,
    summary="List expiring and expired inventory batches prioritized by FEFO",
)
def list_expiry_batches(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    critical_days: int = Query(default=30, ge=1, le=365, description="Critical window in days"),
    warning_days: int = Query(default=90, ge=1, le=730, description="Warning window in days"),
    facility_id: Optional[int] = Query(default=None, ge=1, description="Filter by facility ID"),
    medicine_id: Optional[int] = Query(default=None, ge=1, description="Filter by medicine ID"),
    expiry_category: Optional[ExpiryCategory] = Query(
        default=None, description="Filter by expiry category"
    ),
    db: Session = Depends(get_db),
) -> ExpiryBatchListResponse:
    """Return FEFO-ordered inventory batches with expiry classification and projected wastage."""
    _validate_windows(critical_days, warning_days)
    if facility_id is not None:
        get_or_404(db, Facility, facility_id, "Facility")
    if medicine_id is not None:
        get_or_404(db, Medicine, medicine_id, "Medicine")

    ref_date = date.today()
    all_items = analyze_expiry_batches(
        db=db,
        critical_window_days=critical_days,
        warning_window_days=warning_days,
        facility_id=facility_id,
        medicine_id=medicine_id,
        expiry_category=expiry_category,
        reference_date=ref_date,
    )
    return ExpiryBatchListResponse(
        total=len(all_items),
        skip=skip,
        limit=limit,
        reference_date=ref_date,
        critical_window_days=critical_days,
        warning_window_days=warning_days,
        items=all_items[skip : skip + limit],
    )
