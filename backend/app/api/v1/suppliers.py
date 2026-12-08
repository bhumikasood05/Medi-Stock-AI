"""CRUD API endpoints for medicine suppliers."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.deps import get_or_404
from app.core.database import get_db
from app.models.medicine import Medicine
from app.models.supplier import Supplier
from app.schemas.common import PaginatedResponse
from app.schemas.supplier import SupplierCreate, SupplierRead, SupplierUpdate

router = APIRouter(prefix="/suppliers", tags=["Suppliers"])


@router.get(
    "",
    response_model=PaginatedResponse[SupplierRead],
    summary="List simulated medicine suppliers",
)
def list_suppliers(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    db: Session = Depends(get_db),
) -> PaginatedResponse[SupplierRead]:
    """Return a paginated list of simulated suppliers and lead times."""
    total = db.scalar(select(func.count(Supplier.id))) or 0
    rows = db.scalars(select(Supplier).order_by(Supplier.id).offset(skip).limit(limit)).all()
    return PaginatedResponse[SupplierRead](
        total=total,
        skip=skip,
        limit=limit,
        items=[SupplierRead.model_validate(row) for row in rows],
    )


@router.get(
    "/{supplier_id}",
    response_model=SupplierRead,
    summary="Get a supplier by ID",
)
def get_supplier(supplier_id: int, db: Session = Depends(get_db)) -> SupplierRead:
    """Fetch a single simulated supplier by ID."""
    supplier = get_or_404(db, Supplier, supplier_id, "Supplier")
    return SupplierRead.model_validate(supplier)


@router.post(
    "",
    response_model=SupplierRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new simulated supplier",
)
def create_supplier(
    payload: SupplierCreate, db: Session = Depends(get_db)
) -> SupplierRead:
    """Create a simulated supplier while rejecting duplicate names."""
    existing = db.scalar(select(Supplier).where(Supplier.name == payload.name))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Supplier '{payload.name}' already exists.",
        )
    supplier = Supplier(**payload.model_dump())
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return SupplierRead.model_validate(supplier)


@router.patch(
    "/{supplier_id}",
    response_model=SupplierRead,
    summary="Update a simulated supplier",
)
def update_supplier(
    supplier_id: int, payload: SupplierUpdate, db: Session = Depends(get_db)
) -> SupplierRead:
    """Partially update an existing simulated supplier."""
    supplier = get_or_404(db, Supplier, supplier_id, "Supplier")
    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"] != supplier.name:
        dup = db.scalar(select(Supplier).where(Supplier.name == updates["name"]))
        if dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Supplier '{updates['name']}' already exists.",
            )
    for field, value in updates.items():
        setattr(supplier, field, value)
    db.commit()
    db.refresh(supplier)
    return SupplierRead.model_validate(supplier)


@router.delete(
    "/{supplier_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a simulated supplier",
)
def delete_supplier(supplier_id: int, db: Session = Depends(get_db)) -> None:
    """Delete a supplier if no medicines reference it as default supplier."""
    supplier = get_or_404(db, Supplier, supplier_id, "Supplier")
    linked_med = db.scalar(
        select(Medicine.id).where(Medicine.default_supplier_id == supplier_id).limit(1)
    )
    if linked_med is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete supplier because it is assigned to one or more medicines.",
        )
    try:
        db.delete(supplier)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete supplier because it is assigned to one or more medicines.",
        ) from exc
