"""Intelligent Procurement Planning Engine using demand forecasts, lead times, and safety stock."""

from collections import defaultdict
from datetime import date, timedelta
import math
from typing import Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.action_log import ActionLog
from app.models.consumption_log import ConsumptionLog
from app.models.medicine import Medicine
from app.models.supplier import Supplier
from app.schemas.decisions import (
    DecisionStatus,
    ProcurementRecommendation,
    UrgencyLevel,
)
from app.services.stockout_service import compute_stockout_predictions


def _procurement_urgency(
    usable_stock: int,
    reorder_point: int,
    estimated_days_remaining: Optional[float],
    lead_time_days: int,
) -> UrgencyLevel:
    """Classify procurement priority relative to supplier lead time."""
    if usable_stock <= 0 or (
        estimated_days_remaining is not None and estimated_days_remaining <= lead_time_days
    ):
        return "Critical"
    if (
        estimated_days_remaining is not None
        and estimated_days_remaining <= lead_time_days + 7
    ):
        return "High"
    if usable_stock <= reorder_point:
        return "Medium"
    return "Low"


def _load_trailing_logs(
    db: Session,
    window_start: date,
    ref_date: date,
) -> Dict[Tuple[int, int], List[int]]:
    """Load chronological trailing consumption quantities up to `ref_date`."""
    log_rows = db.scalars(
        select(ConsumptionLog)
        .where(
            ConsumptionLog.log_date >= window_start,
            ConsumptionLog.log_date <= ref_date,
        )
        .order_by(ConsumptionLog.log_date.asc())
    ).all()
    logs_by_pair: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for row in log_rows:
        logs_by_pair[(row.facility_id, row.medicine_id)].append(row.quantity_consumed)
    return logs_by_pair


def _load_approved_pipeline(
    db: Session,
) -> Tuple[Dict[Tuple[int, int], int], Dict[Tuple[int, int], int], Dict[Tuple[int, int], ActionLog]]:
    """Aggregate approved inbound transfers, pending procurements, and latest decisions."""
    actions = db.scalars(
        select(ActionLog).order_by(ActionLog.created_at.desc(), ActionLog.id.desc())
    ).all()
    inbound_approved_redist: Dict[Tuple[int, int], int] = defaultdict(int)
    pending_approved_proc: Dict[Tuple[int, int], int] = defaultdict(int)
    latest_proc_action: Dict[Tuple[int, int], ActionLog] = {}

    for act in actions:
        pair = (act.target_facility_id, act.medicine_id)
        if act.action_type == "REDISTRIBUTION" and act.status == "APPROVED":
            inbound_approved_redist[pair] += act.quantity
        elif act.action_type == "PROCUREMENT":
            if act.status == "APPROVED":
                pending_approved_proc[pair] += act.quantity
            if pair not in latest_proc_action:
                latest_proc_action[pair] = act
    return inbound_approved_redist, pending_approved_proc, latest_proc_action


def _evaluate_procurement_for_pair(
    pred,
    med: Medicine,
    supplier: Optional[Supplier],
    recent_vals: List[int],
    inbound_redist: int,
    approved_proc: int,
    logged_act: Optional[ActionLog],
    target_coverage_days: int,
    service_level_z: float,
    include_healthy: bool,
    urgency: Optional[UrgencyLevel],
    ref_date: date,
) -> Optional[ProcurementRecommendation]:
    """Evaluate reorder point, safety stock, and order sizing for one pair."""
    lead_time_days = supplier.avg_lead_time_days if supplier else 7
    supplier_name = supplier.name if supplier else "Default Regional Supplier (Simulated)"

    std_7d = float(np.std(recent_vals, ddof=1)) if len(recent_vals) >= 2 else 0.0

    # Statistical safety stock + minimum half-lead-time buffer
    stat_safety = math.ceil(service_level_z * std_7d * math.sqrt(lead_time_days))
    min_safety = math.ceil(0.5 * pred.predicted_daily_consumption * lead_time_days)
    safety_stock = max(stat_safety, min_safety)

    reorder_point = math.ceil(
        pred.predicted_daily_consumption * lead_time_days + safety_stock
    )
    gross_requirement = math.ceil(
        pred.predicted_daily_consumption * (lead_time_days + target_coverage_days)
        + safety_stock
    )

    effective_stock = pred.available_stock + inbound_redist + approved_proc
    needs_order = effective_stock <= reorder_point
    recommended_qty = max(0, gross_requirement - effective_stock) if needs_order else 0

    if not include_healthy and recommended_qty <= 0:
        return None

    item_urgency = _procurement_urgency(
        usable_stock=pred.available_stock,
        reorder_point=reorder_point,
        estimated_days_remaining=pred.estimated_days_remaining,
        lead_time_days=lead_time_days,
    )
    if urgency is not None and item_urgency != urgency:
        return None

    if pred.estimated_days_remaining is not None:
        days_until_order_deadline = max(
            0, math.floor(pred.estimated_days_remaining - lead_time_days)
        )
        order_by = ref_date + timedelta(days=days_until_order_deadline)
    else:
        order_by = None

    est_cost = round(recommended_qty * med.unit_cost_usd, 2)
    decision_status: DecisionStatus = (
        logged_act.status if logged_act is not None else "RECOMMENDED"  # type: ignore[assignment]
    )

    reason = (
        f"Order {recommended_qty} {med.unit} of {med.name} for {pred.facility_code} "
        f"(usable stock {pred.available_stock} <= reorder point {reorder_point}, "
        f"supplier lead time {lead_time_days}d)."
        if recommended_qty > 0
        else f"No purchase needed for {pred.facility_code}: effective stock ({effective_stock}) exceeds reorder point ({reorder_point})."
    )
    breakdown = [
        f"Predicted demand = {pred.predicted_daily_consumption:.2f} {med.unit}/day (7d std dev = {std_7d:.2f}).",
        f"Safety stock = max(ceil({service_level_z} * {std_7d:.2f} * sqrt({lead_time_days})), ceil(0.5 * demand * {lead_time_days}d)) = {safety_stock} {med.unit}.",
        f"Reorder point = ceil({pred.predicted_daily_consumption:.2f} * {lead_time_days}d + {safety_stock}) = {reorder_point} {med.unit}.",
        f"Gross requirement ({lead_time_days}d lead + {target_coverage_days}d target + safety) = {gross_requirement} {med.unit}.",
        f"Net deductions: usable stock ({pred.available_stock}) + approved inbound transfers ({inbound_redist}) + approved procurement ({approved_proc}) = {effective_stock} {med.unit}.",
    ]

    return ProcurementRecommendation(
        recommendation_id=f"PROC-{pred.facility_id}-{pred.medicine_id}",
        facility_id=pred.facility_id,
        facility_code=pred.facility_code,
        facility_name=pred.facility_name,
        facility_type=pred.facility_type,
        medicine_id=pred.medicine_id,
        medicine_sku=med.sku,
        medicine_name=med.name,
        medicine_unit=med.unit,
        criticality_level=med.criticality_level,
        supplier_id=supplier.id if supplier else None,
        supplier_name=supplier_name,
        lead_time_days=lead_time_days,
        usable_stock=pred.available_stock,
        predicted_daily_demand=pred.predicted_daily_consumption,
        demand_std_7d=round(std_7d, 2),
        safety_stock_units=safety_stock,
        reorder_point_units=reorder_point,
        target_coverage_days=target_coverage_days,
        gross_requirement_units=gross_requirement,
        inbound_approved_redistribution_units=inbound_redist,
        pending_approved_procurement_units=approved_proc,
        recommended_order_quantity=recommended_qty,
        estimated_cost_usd=est_cost,
        urgency=item_urgency,
        order_by_date=order_by,
        reason=reason,
        calculation_breakdown=breakdown,
        decision_status=decision_status,
        logged_action_id=logged_act.id if logged_act else None,
        is_simulated=True,
    )


def compute_procurement_recommendations(
    db: Session,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    urgency: Optional[UrgencyLevel] = None,
    target_coverage_days: int = 30,
    service_level_z: float = 1.65,
    include_healthy: bool = False,
    reference_date: Optional[date] = None,
) -> List[ProcurementRecommendation]:
    """Calculate procurement quantities considering lead time, safety stock, and approved pipeline.

    Prevents duplicate/unnecessary orders by deducting:
    1. Usable non-expired stock on hand
    2. Approved inbound redistribution transfers in `action_logs`
    3. Already approved procurement orders in `action_logs`
    """
    ref_date = reference_date or date.today()
    predictions = compute_stockout_predictions(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        reference_date=ref_date,
    )
    medicines = {m.id: m for m in db.scalars(select(Medicine)).all()}
    suppliers = {s.id: s for s in db.scalars(select(Supplier)).all()}
    logs_by_pair = _load_trailing_logs(db, ref_date - timedelta(days=14), ref_date)
    inbound_approved_redist, pending_approved_proc, latest_proc_action = (
        _load_approved_pipeline(db)
    )

    recommendations: List[ProcurementRecommendation] = []
    for pred in predictions:
        if pred.predicted_daily_consumption <= 0:
            continue
        med = medicines.get(pred.medicine_id)
        if med is None:
            continue
        supplier = (
            suppliers.get(med.default_supplier_id)
            if med.default_supplier_id is not None
            else None
        )
        pair_key = (pred.facility_id, pred.medicine_id)
        item = _evaluate_procurement_for_pair(
            pred=pred,
            med=med,
            supplier=supplier,
            recent_vals=logs_by_pair.get(pair_key, [])[-7:],
            inbound_redist=inbound_approved_redist.get(pair_key, 0),
            approved_proc=pending_approved_proc.get(pair_key, 0),
            logged_act=latest_proc_action.get(pair_key),
            target_coverage_days=target_coverage_days,
            service_level_z=service_level_z,
            include_healthy=include_healthy,
            urgency=urgency,
            ref_date=ref_date,
        )
        if item is not None:
            recommendations.append(item)

    urgency_rank = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    recommendations.sort(
        key=lambda r: (
            urgency_rank[r.urgency],
            -r.recommended_order_quantity,
            r.facility_code,
        )
    )
    return recommendations
