"""Decision Approval & Rejection Audit Service (persists to `action_logs` only)."""

from datetime import date
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_or_404
from app.models.action_log import ActionLog
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.decisions import ActionLogRead, DecisionActionRequest


def _serialize_action_log(
    action: ActionLog,
    facilities: dict[int, Facility],
    medicines: dict[int, Medicine],
) -> ActionLogRead:
    """Serialize an ActionLog row with facility and medicine labels."""
    src = (
        facilities.get(action.source_facility_id)
        if action.source_facility_id is not None
        else None
    )
    dst = facilities.get(action.target_facility_id)
    med = medicines.get(action.medicine_id)
    return ActionLogRead(
        id=action.id,
        action_type=action.action_type,
        source_facility_id=action.source_facility_id,
        source_facility_code=src.code if src else None,
        source_facility_name=src.name if src else None,
        target_facility_id=action.target_facility_id,
        target_facility_code=dst.code if dst else None,
        target_facility_name=dst.name if dst else None,
        medicine_id=action.medicine_id,
        medicine_sku=med.sku if med else None,
        medicine_name=med.name if med else None,
        medicine_unit=med.unit if med else None,
        quantity=action.quantity,
        status=action.status,
        rationale=action.rationale,
        created_at=action.created_at,
        inventory_auto_modified=False,
        is_simulated=action.is_simulated,
    )


def record_decision_action(
    db: Session, payload: DecisionActionRequest
) -> ActionLogRead:
    """Record an APPROVED or REJECTED decision in `action_logs` without mutating inventory."""
    target_fac = get_or_404(db, Facility, payload.target_facility_id, "Target Facility")
    medicine = get_or_404(db, Medicine, payload.medicine_id, "Medicine")

    source_fac: Optional[Facility] = None
    if payload.source_facility_id is not None:
        source_fac = get_or_404(
            db, Facility, payload.source_facility_id, "Source Facility"
        )

    if payload.action_type == "REDISTRIBUTION" and payload.decision == "APPROVED":
        if medicine.requires_cold_chain and (
            not source_fac or not source_fac.has_cold_chain or not target_fac.has_cold_chain
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cold-chain compatibility failed for approved transfer.",
            )

        if payload.batch_id is not None:
            batch = get_or_404(db, InventoryBatch, payload.batch_id, "InventoryBatch")
            if (
                batch.facility_id != payload.source_facility_id
                or batch.medicine_id != payload.medicine_id
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Specified batch does not belong to the source facility and medicine.",
                )
            if batch.status != "ACTIVE" or batch.expiry_date < date.today():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Cannot approve transfer from an expired or non-active batch.",
                )
            if payload.quantity > batch.quantity_on_hand:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Approved quantity exceeds batch quantity_on_hand.",
                )

    # Prevent duplicate identical APPROVED entries
    if payload.decision == "APPROVED":
        existing_dup = db.scalar(
            select(ActionLog).where(
                ActionLog.action_type == payload.action_type,
                ActionLog.source_facility_id == payload.source_facility_id,
                ActionLog.target_facility_id == payload.target_facility_id,
                ActionLog.medicine_id == payload.medicine_id,
                ActionLog.quantity == payload.quantity,
                ActionLog.status == "APPROVED",
            )
        )
        if existing_dup is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An identical APPROVED decision is already recorded in action_logs.",
            )

    action = ActionLog(
        action_type=payload.action_type,
        source_facility_id=payload.source_facility_id,
        target_facility_id=payload.target_facility_id,
        medicine_id=payload.medicine_id,
        quantity=payload.quantity,
        status=payload.decision,
        rationale=payload.rationale,
        is_simulated=True,
    )
    db.add(action)
    db.commit()
    db.refresh(action)

    facilities = {f.id: f for f in db.scalars(select(Facility)).all()}
    medicines = {m.id: m for m in db.scalars(select(Medicine)).all()}
    return _serialize_action_log(action, facilities, medicines)


def list_action_logs(
    db: Session,
    skip: int = 0,
    limit: int = 50,
    action_type: Optional[str] = None,
    decision_status: Optional[str] = None,
) -> Tuple[int, List[ActionLogRead]]:
    """Return paginated audit entries from `action_logs`."""
    filters = []
    if action_type is not None:
        filters.append(ActionLog.action_type == action_type)
    if decision_status is not None:
        filters.append(ActionLog.status == decision_status)

    total = db.scalar(select(func.count(ActionLog.id)).where(*filters)) or 0
    rows = db.scalars(
        select(ActionLog)
        .where(*filters)
        .order_by(ActionLog.created_at.desc(), ActionLog.id.desc())
        .offset(skip)
        .limit(limit)
    ).all()

    facilities = {f.id: f for f in db.scalars(select(Facility)).all()}
    medicines = {m.id: m for m in db.scalars(select(Medicine)).all()}
    return total, [_serialize_action_log(r, facilities, medicines) for r in rows]
