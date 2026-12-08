"""CRUD API endpoints for healthcare facilities."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.deps import get_or_404
from app.core.database import get_db
from app.models.consumption_log import ConsumptionLog
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.schemas.common import PaginatedResponse
from app.schemas.facility import (
    FacilityCreate,
    FacilityRead,
    FacilityType,
    FacilityUpdate,
)

router = APIRouter(prefix="/facilities", tags=["Facilities"])


@router.get(
    "",
    response_model=PaginatedResponse[FacilityRead],
    summary="List simulated healthcare facilities",
)
def list_facilities(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    facility_type: Optional[FacilityType] = Query(
        default=None, description="Filter by facility tier"
    ),
    has_cold_chain: Optional[bool] = Query(
        default=None, description="Filter by cold-chain storage availability"
    ),
    db: Session = Depends(get_db),
) -> PaginatedResponse[FacilityRead]:
    """Return a paginated list of simulated last-mile healthcare facilities."""
    filters = []
    if facility_type is not None:
        filters.append(Facility.facility_type == facility_type)
    if has_cold_chain is not None:
        filters.append(Facility.has_cold_chain == has_cold_chain)

    total = db.scalar(select(func.count(Facility.id)).where(*filters)) or 0
    rows = (
        db.scalars(
            select(Facility)
            .where(*filters)
            .order_by(Facility.id)
            .offset(skip)
            .limit(limit)
        )
        .all()
    )
    return PaginatedResponse[FacilityRead](
        total=total,
        skip=skip,
        limit=limit,
        items=[FacilityRead.model_validate(row) for row in rows],
    )


@router.get(
    "/{facility_id}",
    response_model=FacilityRead,
    summary="Get a facility by ID",
)
def get_facility(facility_id: int, db: Session = Depends(get_db)) -> FacilityRead:
    """Fetch a single simulated healthcare facility by ID."""
    facility = get_or_404(db, Facility, facility_id, "Facility")
    return FacilityRead.model_validate(facility)


@router.post(
    "",
    response_model=FacilityRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new simulated facility",
)
def create_facility(
    payload: FacilityCreate, db: Session = Depends(get_db)
) -> FacilityRead:
    """Create a simulated healthcare facility with unique code validation."""
    existing = db.scalar(select(Facility).where(Facility.code == payload.code))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Facility with code '{payload.code}' already exists.",
        )
    facility = Facility(**payload.model_dump())
    db.add(facility)
    db.commit()
    db.refresh(facility)
    return FacilityRead.model_validate(facility)


@router.patch(
    "/{facility_id}",
    response_model=FacilityRead,
    summary="Update a simulated facility",
)
def update_facility(
    facility_id: int, payload: FacilityUpdate, db: Session = Depends(get_db)
) -> FacilityRead:
    """Partially update an existing simulated healthcare facility."""
    facility = get_or_404(db, Facility, facility_id, "Facility")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(facility, field, value)
    db.commit()
    db.refresh(facility)
    return FacilityRead.model_validate(facility)


@router.delete(
    "/{facility_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a simulated facility",
)
def delete_facility(facility_id: int, db: Session = Depends(get_db)) -> None:
    """Delete a facility if it has no dependent inventory or consumption records."""
    facility = get_or_404(db, Facility, facility_id, "Facility")
    has_batch = db.scalar(
        select(InventoryBatch.id).where(InventoryBatch.facility_id == facility_id).limit(1)
    )
    has_log = db.scalar(
        select(ConsumptionLog.id).where(ConsumptionLog.facility_id == facility_id).limit(1)
    )
    if has_batch is not None or has_log is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete facility because it has linked inventory batches or logs.",
        )
    try:
        db.delete(facility)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete facility because it has linked inventory batches or logs.",
        ) from exc
