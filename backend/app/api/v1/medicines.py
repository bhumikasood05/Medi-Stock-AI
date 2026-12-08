"""CRUD API endpoints for the essential medicines catalog."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.deps import get_or_404
from app.core.database import get_db
from app.models.consumption_log import ConsumptionLog
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.models.supplier import Supplier
from app.schemas.common import PaginatedResponse
from app.schemas.medicine import (
    CriticalityLevel,
    MedicineCreate,
    MedicineRead,
    MedicineUpdate,
)

router = APIRouter(prefix="/medicines", tags=["Medicines"])


@router.get(
    "",
    response_model=PaginatedResponse[MedicineRead],
    summary="List simulated essential medicines",
)
def list_medicines(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    category: Optional[str] = Query(default=None, description="Filter by therapeutic category"),
    requires_cold_chain: Optional[bool] = Query(
        default=None, description="Filter by cold-chain requirement"
    ),
    criticality_level: Optional[CriticalityLevel] = Query(
        default=None, description="Filter by clinical criticality tier"
    ),
    db: Session = Depends(get_db),
) -> PaginatedResponse[MedicineRead]:
    """Return a paginated list of simulated essential medicines."""
    filters = []
    if category is not None:
        filters.append(Medicine.category == category)
    if requires_cold_chain is not None:
        filters.append(Medicine.requires_cold_chain == requires_cold_chain)
    if criticality_level is not None:
        filters.append(Medicine.criticality_level == criticality_level)

    total = db.scalar(select(func.count(Medicine.id)).where(*filters)) or 0
    rows = db.scalars(
        select(Medicine).where(*filters).order_by(Medicine.id).offset(skip).limit(limit)
    ).all()
    return PaginatedResponse[MedicineRead](
        total=total,
        skip=skip,
        limit=limit,
        items=[MedicineRead.model_validate(row) for row in rows],
    )


@router.get(
    "/{medicine_id}",
    response_model=MedicineRead,
    summary="Get a medicine by ID",
)
def get_medicine(medicine_id: int, db: Session = Depends(get_db)) -> MedicineRead:
    """Fetch a single simulated medicine by ID."""
    medicine = get_or_404(db, Medicine, medicine_id, "Medicine")
    return MedicineRead.model_validate(medicine)


@router.post(
    "",
    response_model=MedicineRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new simulated medicine",
)
def create_medicine(
    payload: MedicineCreate, db: Session = Depends(get_db)
) -> MedicineRead:
    """Add an essential medicine while validating SKU uniqueness and supplier reference."""
    existing = db.scalar(select(Medicine).where(Medicine.sku == payload.sku))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Medicine with SKU '{payload.sku}' already exists.",
        )
    if payload.default_supplier_id is not None:
        get_or_404(db, Supplier, payload.default_supplier_id, "Supplier")

    medicine = Medicine(**payload.model_dump())
    db.add(medicine)
    db.commit()
    db.refresh(medicine)
    return MedicineRead.model_validate(medicine)


@router.patch(
    "/{medicine_id}",
    response_model=MedicineRead,
    summary="Update a simulated medicine",
)
def update_medicine(
    medicine_id: int, payload: MedicineUpdate, db: Session = Depends(get_db)
) -> MedicineRead:
    """Partially update an existing simulated medicine."""
    medicine = get_or_404(db, Medicine, medicine_id, "Medicine")
    updates = payload.model_dump(exclude_unset=True)
    if updates.get("default_supplier_id") is not None:
        get_or_404(db, Supplier, updates["default_supplier_id"], "Supplier")
    for field, value in updates.items():
        setattr(medicine, field, value)
    db.commit()
    db.refresh(medicine)
    return MedicineRead.model_validate(medicine)


@router.delete(
    "/{medicine_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a simulated medicine",
)
def delete_medicine(medicine_id: int, db: Session = Depends(get_db)) -> None:
    """Delete a medicine if no inventory batches or logs reference it."""
    medicine = get_or_404(db, Medicine, medicine_id, "Medicine")
    has_batch = db.scalar(
        select(InventoryBatch.id).where(InventoryBatch.medicine_id == medicine_id).limit(1)
    )
    has_log = db.scalar(
        select(ConsumptionLog.id).where(ConsumptionLog.medicine_id == medicine_id).limit(1)
    )
    if has_batch is not None or has_log is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete medicine because it has linked inventory batches or logs.",
        )
    try:
        db.delete(medicine)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete medicine because it has linked inventory batches or logs.",
        ) from exc
