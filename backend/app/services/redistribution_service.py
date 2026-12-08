"""FEFO-Aware Smart Resource Redistribution Recommendation Engine."""

from collections import defaultdict
from datetime import date
import math
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.action_log import ActionLog
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.decisions import (
    DecisionStatus,
    RedistributionRecommendation,
    UrgencyLevel,
)
from app.services.stockout_service import compute_stockout_predictions
from app.utils.geo import estimate_transit_days, haversine_km


def _urgency_from_days(days_remaining: Optional[float]) -> UrgencyLevel:
    """Map recipient stock runway to transfer urgency."""
    if days_remaining is None or days_remaining <= 5.0:
        return "Critical"
    if days_remaining <= 12.0:
        return "High"
    return "Medium"


def _load_active_batches_by_pair(
    db: Session,
    ref_date: date,
    medicine_id: Optional[int],
) -> Tuple[Dict[Tuple[int, int], List[InventoryBatch]], Dict[int, int]]:
    """Load usable non-expired ACTIVE batches sorted earliest expiry first (FEFO)."""
    batch_query = (
        select(InventoryBatch)
        .where(
            InventoryBatch.status == "ACTIVE",
            InventoryBatch.quantity_on_hand > 0,
            InventoryBatch.expiry_date >= ref_date,
        )
        .order_by(InventoryBatch.expiry_date.asc(), InventoryBatch.id.asc())
    )
    if medicine_id is not None:
        batch_query = batch_query.where(InventoryBatch.medicine_id == medicine_id)
    batches = db.scalars(batch_query).all()

    batches_by_pair: Dict[Tuple[int, int], List[InventoryBatch]] = defaultdict(list)
    batch_remaining: Dict[int, int] = {}
    for b in batches:
        batches_by_pair[(b.facility_id, b.medicine_id)].append(b)
        batch_remaining[b.id] = b.quantity_on_hand
    return batches_by_pair, batch_remaining


def _load_logged_redistribution_decisions(
    db: Session,
) -> Dict[Tuple[int, int, int], ActionLog]:
    """Map latest logged REDISTRIBUTION decisions per (source, target, medicine)."""
    action_rows = db.scalars(
        select(ActionLog)
        .where(ActionLog.action_type == "REDISTRIBUTION")
        .order_by(ActionLog.created_at.desc(), ActionLog.id.desc())
    ).all()
    logged_decision_map: Dict[Tuple[int, int, int], ActionLog] = {}
    for act in action_rows:
        if act.source_facility_id is None:
            continue
        key = (act.source_facility_id, act.target_facility_id, act.medicine_id)
        if key not in logged_decision_map:
            logged_decision_map[key] = act
    return logged_decision_map


def _identify_surplus_donors(
    med_preds: list,
    facilities: Dict[int, Facility],
    med: Medicine,
    safety_stock_days: int,
) -> Tuple[List[Facility], Dict[int, int], Dict[int, int], Dict[int, int], Dict[int, object]]:
    """Identify cold-chain-compatible donor facilities holding surplus above safety stock."""
    donors: List[Facility] = []
    donor_initial_excess: Dict[int, int] = {}
    donor_excess_pool: Dict[int, int] = {}
    donor_safety_map: Dict[int, int] = {}
    donor_pred_map: Dict[int, object] = {}

    for p in med_preds:
        fac = facilities.get(p.facility_id)
        if fac is None:
            continue
        if med.requires_cold_chain and not fac.has_cold_chain:
            continue
        safety_units = (
            math.ceil(p.predicted_daily_consumption * safety_stock_days)
            if p.predicted_daily_consumption > 0
            else 0
        )
        excess = max(0, p.available_stock - safety_units)
        if excess > 0 and (
            p.estimated_days_remaining is None
            or p.estimated_days_remaining > safety_stock_days
        ):
            donors.append(fac)
            donor_initial_excess[fac.id] = excess
            donor_excess_pool[fac.id] = excess
            donor_safety_map[fac.id] = safety_units
            donor_pred_map[fac.id] = p

    return donors, donor_initial_excess, donor_excess_pool, donor_safety_map, donor_pred_map


def _build_redistribution_recommendation(
    donor_fac: Facility,
    dest_fac: Facility,
    med: Medicine,
    batch: InventoryBatch,
    qty: int,
    days_to_expiry: int,
    usable_days_at_dest: int,
    min_post_transfer_shelf_life_days: int,
    dist_km: float,
    transit_days: int,
    donor_pred,
    donor_safety: int,
    donor_initial_excess: int,
    donor_post_days: float,
    safety_stock_days: int,
    rec_pred,
    days_before: Optional[float],
    days_after: float,
    max_absorbable: int,
    logged_act: Optional[ActionLog],
) -> RedistributionRecommendation:
    """Construct a structured FEFO redistribution recommendation payload."""
    rec_urgency = _urgency_from_days(days_before)
    donor_consumable = donor_pred.predicted_daily_consumption * days_to_expiry
    saves_wastage = donor_pred.available_stock > donor_consumable
    decision_status: DecisionStatus = (
        logged_act.status if logged_act is not None else "RECOMMENDED"  # type: ignore[assignment]
    )

    reason = (
        f"Transfer {qty} {med.unit} of {med.name} (Batch {batch.batch_number}, "
        f"expires in {days_to_expiry}d) from {donor_fac.code} to {dest_fac.code} "
        f"({dist_km:.1f} km, ~{transit_days}d transit) to extend runway from "
        f"{days_before if days_before is not None else 0:.1f}d to {days_after:.1f}d."
    )
    breakdown = [
        f"FEFO batch selected: {batch.batch_number} (expires {batch.expiry_date}, {days_to_expiry}d remaining; post-transit shelf life {usable_days_at_dest}d >= {min_post_transfer_shelf_life_days}d minimum).",
        f"Donor {donor_fac.code} holds {donor_pred.available_stock} usable {med.unit}; safety stock ({safety_stock_days}d) = {donor_safety} {med.unit}; post-transfer coverage = {donor_post_days:.1f}d.",
        f"Recipient {dest_fac.code} demand = {rec_pred.predicted_daily_consumption:.1f}/day; max absorbable before expiry = {max_absorbable} {med.unit}.",
        f"Cold-chain check: {'Compatible (both equipped)' if med.requires_cold_chain else 'Ambient storage (compatible)'}.",
    ]

    return RedistributionRecommendation(
        recommendation_id=f"REDIST-{donor_fac.id}-{dest_fac.id}-{med.id}-{batch.id}",
        source_facility_id=donor_fac.id,
        source_facility_code=donor_fac.code,
        source_facility_name=donor_fac.name,
        destination_facility_id=dest_fac.id,
        destination_facility_code=dest_fac.code,
        destination_facility_name=dest_fac.name,
        medicine_id=med.id,
        medicine_sku=med.sku,
        medicine_name=med.name,
        medicine_unit=med.unit,
        requires_cold_chain=med.requires_cold_chain,
        batch_id=batch.id,
        batch_number=batch.batch_number,
        batch_expiry_date=batch.expiry_date,
        days_until_expiry=days_to_expiry,
        recommended_quantity=qty,
        donor_usable_stock=donor_pred.available_stock,
        donor_safety_stock=donor_safety,
        donor_excess_available=donor_initial_excess,
        donor_post_transfer_days=donor_post_days,
        recipient_usable_stock=rec_pred.available_stock,
        recipient_predicted_daily_demand=rec_pred.predicted_daily_consumption,
        recipient_days_remaining_before=days_before,
        recipient_days_remaining_after=days_after,
        distance_km=dist_km,
        estimated_transit_days=transit_days,
        cold_chain_compatible=True,
        urgency=rec_urgency,
        saves_expiry_wastage=saves_wastage,
        reason=reason,
        calculation_breakdown=breakdown,
        decision_status=decision_status,
        logged_action_id=logged_act.id if logged_act else None,
        is_simulated=True,
    )


def _allocate_medicine_transfers(
    med: Medicine,
    med_preds: list,
    facilities: Dict[int, Facility],
    batches_by_pair: Dict[Tuple[int, int], List[InventoryBatch]],
    batch_remaining: Dict[int, int],
    logged_decision_map: Dict[Tuple[int, int, int], ActionLog],
    ref_date: date,
    safety_stock_days: int,
    recipient_target_days: int,
    min_post_transfer_shelf_life_days: int,
) -> List[RedistributionRecommendation]:
    """Allocate donor FEFO batches to deficit facilities for one medicine."""
    (
        donors,
        donor_initial_excess,
        donor_excess_pool,
        donor_safety_map,
        donor_pred_map,
    ) = _identify_surplus_donors(med_preds, facilities, med, safety_stock_days)
    if not donors:
        return []

    recipients = [
        p
        for p in med_preds
        if p.risk_level in {"Critical", "High"} and p.predicted_daily_consumption > 0
    ]
    recipients.sort(
        key=lambda p: (
            p.estimated_days_remaining if p.estimated_days_remaining is not None else 0.0,
            -p.predicted_daily_consumption,
        )
    )

    med_recs: List[RedistributionRecommendation] = []
    for rec_pred in recipients:
        dest_fac = facilities.get(rec_pred.facility_id)
        if dest_fac is None or (med.requires_cold_chain and not dest_fac.has_cold_chain):
            continue

        target_units = math.ceil(rec_pred.predicted_daily_consumption * recipient_target_days)
        needed = max(0, target_units - rec_pred.available_stock)
        if needed <= 0:
            continue

        ranked_donors = sorted(
            donors,
            key=lambda d: haversine_km(
                d.latitude, d.longitude, dest_fac.latitude, dest_fac.longitude
            ),
        )
        recipient_running_stock = rec_pred.available_stock

        for donor_fac in ranked_donors:
            if needed <= 0:
                break
            if donor_fac.id == dest_fac.id or donor_excess_pool.get(donor_fac.id, 0) <= 0:
                continue

            dist_km = haversine_km(
                donor_fac.latitude, donor_fac.longitude, dest_fac.latitude, dest_fac.longitude
            )
            transit_days = estimate_transit_days(dist_km)
            donor_pred = donor_pred_map[donor_fac.id]

            for batch in batches_by_pair.get((donor_fac.id, med.id), []):
                if needed <= 0 or donor_excess_pool[donor_fac.id] <= 0:
                    break
                b_avail = batch_remaining.get(batch.id, 0)
                if b_avail <= 0:
                    continue

                days_to_expiry = (batch.expiry_date - ref_date).days
                usable_days_at_dest = days_to_expiry - transit_days
                if usable_days_at_dest < min_post_transfer_shelf_life_days:
                    continue

                max_absorbable = math.floor(
                    rec_pred.predicted_daily_consumption * usable_days_at_dest
                )
                qty = min(needed, donor_excess_pool[donor_fac.id], b_avail, max_absorbable)
                if qty <= 0:
                    continue

                donor_excess_pool[donor_fac.id] -= qty
                batch_remaining[batch.id] -= qty
                needed -= qty

                donor_post_stock = (
                    donor_safety_map[donor_fac.id] + donor_excess_pool[donor_fac.id]
                )
                donor_post_days = (
                    round(donor_post_stock / donor_pred.predicted_daily_consumption, 1)
                    if donor_pred.predicted_daily_consumption > 0
                    else 999.0
                )
                recipient_running_stock += qty
                days_after = round(
                    recipient_running_stock / rec_pred.predicted_daily_consumption, 1
                )

                med_recs.append(
                    _build_redistribution_recommendation(
                        donor_fac=donor_fac,
                        dest_fac=dest_fac,
                        med=med,
                        batch=batch,
                        qty=qty,
                        days_to_expiry=days_to_expiry,
                        usable_days_at_dest=usable_days_at_dest,
                        min_post_transfer_shelf_life_days=min_post_transfer_shelf_life_days,
                        dist_km=dist_km,
                        transit_days=transit_days,
                        donor_pred=donor_pred,
                        donor_safety=donor_safety_map[donor_fac.id],
                        donor_initial_excess=donor_initial_excess[donor_fac.id],
                        donor_post_days=donor_post_days,
                        safety_stock_days=safety_stock_days,
                        rec_pred=rec_pred,
                        days_before=rec_pred.estimated_days_remaining,
                        days_after=days_after,
                        max_absorbable=max_absorbable,
                        logged_act=logged_decision_map.get(
                            (donor_fac.id, dest_fac.id, med.id)
                        ),
                    )
                )

    return med_recs


def compute_redistribution_recommendations(
    db: Session,
    medicine_id: Optional[int] = None,
    source_facility_id: Optional[int] = None,
    destination_facility_id: Optional[int] = None,
    urgency: Optional[UrgencyLevel] = None,
    safety_stock_days: int = 14,
    recipient_target_days: int = 14,
    min_post_transfer_shelf_life_days: int = 14,
    reference_date: Optional[date] = None,
) -> List[RedistributionRecommendation]:
    """Recommend FEFO, cold-chain, and safety-stock-compliant medicine transfers.

    Guarantees:
    - Never recommends expired or non-ACTIVE batches.
    - Never recommends cold-chain transfers when either facility lacks cold chain.
    - Never exceeds a donor's eligible surplus above its safety stock or batch qty.
    - Caps transfer quantities so recipients can consume stock before expiry.
    """
    ref_date = reference_date or date.today()
    predictions = compute_stockout_predictions(
        db=db,
        medicine_id=medicine_id,
        reference_date=ref_date,
    )
    facilities = {f.id: f for f in db.scalars(select(Facility)).all()}
    medicines = {m.id: m for m in db.scalars(select(Medicine)).all()}
    batches_by_pair, batch_remaining = _load_active_batches_by_pair(
        db, ref_date, medicine_id
    )
    logged_decision_map = _load_logged_redistribution_decisions(db)

    preds_by_med: Dict[int, list] = defaultdict(list)
    for pred in predictions:
        preds_by_med[pred.medicine_id].append(pred)

    recommendations: List[RedistributionRecommendation] = []
    for med_id, med_preds in preds_by_med.items():
        med = medicines.get(med_id)
        if med is None:
            continue
        recommendations.extend(
            _allocate_medicine_transfers(
                med=med,
                med_preds=med_preds,
                facilities=facilities,
                batches_by_pair=batches_by_pair,
                batch_remaining=batch_remaining,
                logged_decision_map=logged_decision_map,
                ref_date=ref_date,
                safety_stock_days=safety_stock_days,
                recipient_target_days=recipient_target_days,
                min_post_transfer_shelf_life_days=min_post_transfer_shelf_life_days,
            )
        )

    if source_facility_id is not None:
        recommendations = [
            r for r in recommendations if r.source_facility_id == source_facility_id
        ]
    if destination_facility_id is not None:
        recommendations = [
            r
            for r in recommendations
            if r.destination_facility_id == destination_facility_id
        ]
    if urgency is not None:
        recommendations = [r for r in recommendations if r.urgency == urgency]

    urgency_rank = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    recommendations.sort(
        key=lambda r: (
            urgency_rank[r.urgency],
            0 if r.saves_expiry_wastage else 1,
            r.days_until_expiry,
            r.distance_km,
        )
    )
    return recommendations
