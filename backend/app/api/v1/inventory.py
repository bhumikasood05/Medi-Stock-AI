"""CRUD API endpoints for inventory batches, daily consumption logs, and seeding."""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session, joinedload

from app.api.v1.deps import get_or_404
from app.core.database import get_db, init_db_tables
from app.models.consumption_log import ConsumptionLog
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.common import PaginatedResponse
from app.schemas.inventory import (
    BatchStatus,
    ConsumptionLogCreate,
    ConsumptionLogRead,
    InventoryBatchCreate,
    InventoryBatchRead,
    InventoryBatchUpdate,
    SeedSummaryResponse,
)
from app.services.seed_service import seed_simulated_data

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/inventory", tags=["Inventory & Consumption"])


def _serialize_batch(batch: InventoryBatch) -> InventoryBatchRead:
    """Convert an InventoryBatch ORM row into an enriched response schema."""
    return InventoryBatchRead(
        id=batch.id,
        facility_id=batch.facility_id,
        medicine_id=batch.medicine_id,
        batch_number=batch.batch_number,
        quantity_on_hand=batch.quantity_on_hand,
        expiry_date=batch.expiry_date,
        received_date=batch.received_date,
        status=batch.status,
        is_simulated=batch.is_simulated,
        facility_name=batch.facility.name if batch.facility else None,
        facility_code=batch.facility.code if batch.facility else None,
        medicine_name=batch.medicine.name if batch.medicine else None,
        medicine_sku=batch.medicine.sku if batch.medicine else None,
        medicine_unit=batch.medicine.unit if batch.medicine else None,
    )


@router.get(
    "/batches",
    response_model=PaginatedResponse[InventoryBatchRead],
    summary="List inventory batches with pagination and filters",
)
def list_batches(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    facility_id: Optional[int] = Query(default=None, ge=1, description="Filter by facility"),
    medicine_id: Optional[int] = Query(default=None, ge=1, description="Filter by medicine"),
    batch_status: Optional[BatchStatus] = Query(
        default=None, alias="status", description="Filter by batch status"
    ),
    db: Session = Depends(get_db),
) -> PaginatedResponse[InventoryBatchRead]:
    """List simulated inventory batches ordered by earliest expiry date (FEFO)."""
    filters = []
    if facility_id is not None:
        filters.append(InventoryBatch.facility_id == facility_id)
    if medicine_id is not None:
        filters.append(InventoryBatch.medicine_id == medicine_id)
    if batch_status is not None:
        filters.append(InventoryBatch.status == batch_status)

    total = db.scalar(select(func.count(InventoryBatch.id)).where(*filters)) or 0
    rows = (
        db.scalars(
            select(InventoryBatch)
            .options(
                joinedload(InventoryBatch.facility),
                joinedload(InventoryBatch.medicine),
            )
            .where(*filters)
            .order_by(InventoryBatch.expiry_date.asc(), InventoryBatch.id.asc())
            .offset(skip)
            .limit(limit)
        )
        .all()
    )
    return PaginatedResponse[InventoryBatchRead](
        total=total,
        skip=skip,
        limit=limit,
        items=[_serialize_batch(row) for row in rows],
    )


@router.get(
    "/batches/{batch_id}",
    response_model=InventoryBatchRead,
    summary="Get an inventory batch by ID",
)
def get_batch(batch_id: int, db: Session = Depends(get_db)) -> InventoryBatchRead:
    """Fetch a single inventory batch with facility and medicine details."""
    batch = db.scalar(
        select(InventoryBatch)
        .options(
            joinedload(InventoryBatch.facility),
            joinedload(InventoryBatch.medicine),
        )
        .where(InventoryBatch.id == batch_id)
    )
    if batch is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"InventoryBatch with id={batch_id} was not found.",
        )
    return _serialize_batch(batch)


@router.post(
    "/batches",
    response_model=InventoryBatchRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new simulated inventory batch",
)
def create_batch(
    payload: InventoryBatchCreate, db: Session = Depends(get_db)
) -> InventoryBatchRead:
    """Record a new medicine batch while validating cold-chain compatibility and uniqueness."""
    facility = get_or_404(db, Facility, payload.facility_id, "Facility")
    medicine = get_or_404(db, Medicine, payload.medicine_id, "Medicine")

    if medicine.requires_cold_chain and not facility.has_cold_chain:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cold-chain constraint violation: '{medicine.name}' requires cold-chain "
                f"storage, which '{facility.name}' does not have."
            ),
        )

    existing = db.scalar(
        select(InventoryBatch).where(
            InventoryBatch.facility_id == payload.facility_id,
            InventoryBatch.medicine_id == payload.medicine_id,
            InventoryBatch.batch_number == payload.batch_number,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Batch '{payload.batch_number}' already exists for this "
                f"facility and medicine."
            ),
        )

    batch = InventoryBatch(**payload.model_dump())
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return get_batch(batch.id, db)


@router.patch(
    "/batches/{batch_id}",
    response_model=InventoryBatchRead,
    summary="Update an inventory batch",
)
def update_batch(
    batch_id: int, payload: InventoryBatchUpdate, db: Session = Depends(get_db)
) -> InventoryBatchRead:
    """Update quantity on hand, expiry date, or status for an inventory batch."""
    batch = get_or_404(db, InventoryBatch, batch_id, "InventoryBatch")
    updates = payload.model_dump(exclude_unset=True)
    if "expiry_date" in updates and updates["expiry_date"] < batch.received_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expiry_date cannot be earlier than received_date.",
        )
    for field, value in updates.items():
        setattr(batch, field, value)
    db.commit()
    return get_batch(batch.id, db)


@router.delete(
    "/batches/{batch_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an inventory batch",
)
def delete_batch(batch_id: int, db: Session = Depends(get_db)) -> None:
    """Delete an inventory batch by ID."""
    batch = get_or_404(db, InventoryBatch, batch_id, "InventoryBatch")
    db.delete(batch)
    db.commit()


@router.get(
    "/consumption",
    response_model=PaginatedResponse[ConsumptionLogRead],
    summary="List historical daily consumption logs",
)
def list_consumption_logs(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    facility_id: Optional[int] = Query(default=None, ge=1),
    medicine_id: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ConsumptionLogRead]:
    """Return paginated simulated daily medicine consumption records."""
    filters = []
    if facility_id is not None:
        filters.append(ConsumptionLog.facility_id == facility_id)
    if medicine_id is not None:
        filters.append(ConsumptionLog.medicine_id == medicine_id)

    total = db.scalar(select(func.count(ConsumptionLog.id)).where(*filters)) or 0
    rows = db.scalars(
        select(ConsumptionLog)
        .where(*filters)
        .order_by(ConsumptionLog.log_date.desc(), ConsumptionLog.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()
    return PaginatedResponse[ConsumptionLogRead](
        total=total,
        skip=skip,
        limit=limit,
        items=[ConsumptionLogRead.model_validate(row) for row in rows],
    )


@router.post(
    "/consumption",
    response_model=ConsumptionLogRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record a daily medicine consumption log",
)
def create_consumption_log(
    payload: ConsumptionLogCreate, db: Session = Depends(get_db)
) -> ConsumptionLogRead:
    """Insert a daily consumption log for a valid facility and medicine pair."""
    get_or_404(db, Facility, payload.facility_id, "Facility")
    get_or_404(db, Medicine, payload.medicine_id, "Medicine")

    existing = db.scalar(
        select(ConsumptionLog).where(
            ConsumptionLog.facility_id == payload.facility_id,
            ConsumptionLog.medicine_id == payload.medicine_id,
            ConsumptionLog.log_date == payload.log_date,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A consumption log already exists for this facility, medicine, and date.",
        )

    log_entry = ConsumptionLog(**payload.model_dump())
    db.add(log_entry)
    db.commit()
    db.refresh(log_entry)
    return ConsumptionLogRead.model_validate(log_entry)


@router.post(
    "/seed",
    response_model=SeedSummaryResponse,
    summary="Idempotently seed realistic simulated healthcare data",
)
def run_simulated_seed(db: Session = Depends(get_db)) -> SeedSummaryResponse:
    """Safely initialize missing MediStock tables and idempotently seed simulated data."""
    bind = db.get_bind()
    existing_tables = sorted(inspect(bind).get_table_names())
    logger.info("Database tables before MediStock initialization: %s", existing_tables)
    init_db_tables(bind_engine=bind)
    return seed_simulated_data(db)
