"""Deterministic FEFO Medicine Expiry Intelligence Service.

Explicitly separated from ML-based stockout forecasting: expiry classification,
stock value at risk, and wastage estimates rely on batch expiry dates, unit cost,
and trailing 30-day average consumption rules.
"""

from collections import defaultdict
from datetime import date
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.consumption_log import ConsumptionLog
from app.models.inventory_batch import InventoryBatch
from app.schemas.analytics import (
    ExpiryBatchAnalysisItem,
    ExpiryBucketSummary,
    ExpiryCategory,
    ExpirySummaryResponse,
)


def _classify_expiry(
    batch_status: str,
    days_until_expiry: int,
    critical_days: int,
    warning_days: int,
) -> ExpiryCategory:
    """Classify batch into deterministic expiry categories."""
    if batch_status == "EXPIRED" or days_until_expiry < 0:
        return "EXPIRED"
    if days_until_expiry <= critical_days:
        return "CRITICAL_EXPIRY"
    if days_until_expiry <= warning_days:
        return "NEAR_EXPIRY"
    return "SAFE"


def _recommend_expiry_action(
    category: ExpiryCategory,
    projected_wastage_units: int,
    days_until_expiry: int,
) -> Tuple[str, str]:
    """Return a non-clinical logistics action and transparent rule explanation."""
    if category == "EXPIRED":
        return (
            "QUARANTINE_AND_DISPOSE",
            f"Batch expired ({abs(days_until_expiry)} day(s) past expiry). Quarantine immediately and exclude from usable stock.",
        )
    if category == "CRITICAL_EXPIRY":
        if projected_wastage_units > 0:
            return (
                "PRIORITY_DISPENSE_OR_TRANSFER_CANDIDATE",
                f"Expires in {days_until_expiry} day(s); trailing consumption may leave ~{projected_wastage_units} units unused.",
            )
        return (
            "PRIORITY_DISPENSE_FEFO",
            f"Expires in {days_until_expiry} day(s); prioritize dispensing first under FEFO.",
        )
    if category == "NEAR_EXPIRY":
        if projected_wastage_units > 0:
            return (
                "MONITOR_FEFO_AND_REVIEW_SURPLUS",
                f"Expires in {days_until_expiry} day(s); ~{projected_wastage_units} units projected unused at current usage rate.",
            )
        return (
            "MONITOR_FEFO_DISPENSE",
            f"Expires in {days_until_expiry} day(s); expected to be consumed under FEFO.",
        )
    return (
        "ROUTINE_FEFO",
        f"Expires in {days_until_expiry} day(s); outside active expiry risk window.",
    )


def analyze_expiry_batches(
    db: Session,
    critical_window_days: int = 30,
    warning_window_days: int = 90,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    expiry_category: Optional[ExpiryCategory] = None,
    reference_date: Optional[date] = None,
) -> List[ExpiryBatchAnalysisItem]:
    """Analyze non-zero inventory batches for expiry risk, value at risk, and FEFO order."""
    ref_date = reference_date or date.today()

    batch_query = (
        select(InventoryBatch)
        .options(
            joinedload(InventoryBatch.facility),
            joinedload(InventoryBatch.medicine),
        )
        .where(InventoryBatch.quantity_on_hand > 0)
        .order_by(InventoryBatch.expiry_date.asc(), InventoryBatch.id.asc())
    )
    if facility_id is not None:
        batch_query = batch_query.where(InventoryBatch.facility_id == facility_id)
    if medicine_id is not None:
        batch_query = batch_query.where(InventoryBatch.medicine_id == medicine_id)

    batches = db.scalars(batch_query).all()

    # Compute trailing 30-day average daily consumption per (facility_id, medicine_id)
    window_start = date.fromordinal(ref_date.toordinal() - 30)
    log_query = select(ConsumptionLog).where(
        ConsumptionLog.log_date >= window_start,
        ConsumptionLog.log_date <= ref_date,
    )
    if facility_id is not None:
        log_query = log_query.where(ConsumptionLog.facility_id == facility_id)
    if medicine_id is not None:
        log_query = log_query.where(ConsumptionLog.medicine_id == medicine_id)
    logs = db.scalars(log_query).all()

    logs_by_pair: Dict[Tuple[int, int], List[int]] = defaultdict(list)
    for log in logs:
        logs_by_pair[(log.facility_id, log.medicine_id)].append(log.quantity_consumed)

    avg_daily_map: Dict[Tuple[int, int], float] = {
        key: sum(vals) / len(vals) for key, vals in logs_by_pair.items() if vals
    }

    # Assign FEFO rank per (facility_id, medicine_id) among non-expired batches
    fefo_counters: Dict[Tuple[int, int], int] = defaultdict(int)
    analyzed: List[ExpiryBatchAnalysisItem] = []

    for batch in batches:
        if batch.facility is None or batch.medicine is None:
            continue

        days_left = (batch.expiry_date - ref_date).days
        category = _classify_expiry(
            batch.status, days_left, critical_window_days, warning_window_days
        )

        pair_key = (batch.facility_id, batch.medicine_id)
        hist_daily = round(avg_daily_map.get(pair_key, 0.0), 2)
        unit_cost = float(batch.medicine.unit_cost_usd or 0.0)
        stock_value = round(batch.quantity_on_hand * unit_cost, 2)

        if category == "EXPIRED":
            fefo_rank = 0
            projected_consumable = 0
            projected_wastage = batch.quantity_on_hand
        else:
            fefo_counters[pair_key] += 1
            fefo_rank = fefo_counters[pair_key]
            projected_consumable = min(
                batch.quantity_on_hand,
                int(round(hist_daily * max(days_left, 0))),
            )
            projected_wastage = max(0, batch.quantity_on_hand - projected_consumable)

        wastage_value = round(projected_wastage * unit_cost, 2)
        action, explanation = _recommend_expiry_action(
            category, projected_wastage, days_left
        )

        if expiry_category is not None and category != expiry_category:
            continue

        analyzed.append(
            ExpiryBatchAnalysisItem(
                batch_id=batch.id,
                batch_number=batch.batch_number,
                facility_id=batch.facility_id,
                facility_code=batch.facility.code,
                facility_name=batch.facility.name,
                medicine_id=batch.medicine_id,
                medicine_sku=batch.medicine.sku,
                medicine_name=batch.medicine.name,
                medicine_unit=batch.medicine.unit,
                unit_cost_usd=unit_cost,
                quantity_on_hand=batch.quantity_on_hand,
                received_date=batch.received_date,
                expiry_date=batch.expiry_date,
                days_until_expiry=days_left,
                batch_status=batch.status,
                expiry_category=category,
                stock_value_at_risk_usd=stock_value,
                historical_daily_consumption=hist_daily,
                projected_consumable_before_expiry=projected_consumable,
                projected_wastage_units=projected_wastage,
                projected_wastage_value_usd=wastage_value,
                fefo_priority_rank=fefo_rank,
                recommended_action=action,
                rule_explanation=explanation,
                is_simulated=batch.is_simulated,
            )
        )

    return analyzed


def build_expiry_summary(
    db: Session,
    critical_window_days: int = 30,
    warning_window_days: int = 90,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    reference_date: Optional[date] = None,
) -> ExpirySummaryResponse:
    """Aggregate expiry risk counts, stock value at risk, and wastage across buckets."""
    ref_date = reference_date or date.today()
    items = analyze_expiry_batches(
        db=db,
        critical_window_days=critical_window_days,
        warning_window_days=warning_window_days,
        facility_id=facility_id,
        medicine_id=medicine_id,
        reference_date=ref_date,
    )

    categories: List[ExpiryCategory] = [
        "EXPIRED",
        "CRITICAL_EXPIRY",
        "NEAR_EXPIRY",
        "SAFE",
    ]
    bucket_map: Dict[ExpiryCategory, Dict[str, float]] = {
        cat: {
            "batch_count": 0,
            "total_units": 0,
            "stock_value_usd": 0.0,
            "projected_wastage_units": 0,
            "projected_wastage_value_usd": 0.0,
        }
        for cat in categories
    }

    for item in items:
        b = bucket_map[item.expiry_category]
        b["batch_count"] += 1
        b["total_units"] += item.quantity_on_hand
        b["stock_value_usd"] += item.stock_value_at_risk_usd
        b["projected_wastage_units"] += item.projected_wastage_units
        b["projected_wastage_value_usd"] += item.projected_wastage_value_usd

    buckets = [
        ExpiryBucketSummary(
            category=cat,
            batch_count=int(bucket_map[cat]["batch_count"]),
            total_units=int(bucket_map[cat]["total_units"]),
            stock_value_usd=round(bucket_map[cat]["stock_value_usd"], 2),
            projected_wastage_units=int(bucket_map[cat]["projected_wastage_units"]),
            projected_wastage_value_usd=round(
                bucket_map[cat]["projected_wastage_value_usd"], 2
            ),
        )
        for cat in categories
    ]

    at_risk_categories = {"EXPIRED", "CRITICAL_EXPIRY", "NEAR_EXPIRY"}
    at_risk_items = [i for i in items if i.expiry_category in at_risk_categories]

    return ExpirySummaryResponse(
        reference_date=ref_date,
        critical_window_days=critical_window_days,
        warning_window_days=warning_window_days,
        total_batches_analyzed=len(items),
        expired_batches_count=int(bucket_map["EXPIRED"]["batch_count"]),
        expiring_within_critical_count=int(bucket_map["CRITICAL_EXPIRY"]["batch_count"]),
        expiring_within_warning_count=int(bucket_map["NEAR_EXPIRY"]["batch_count"]),
        total_units_at_risk=sum(i.quantity_on_hand for i in at_risk_items),
        total_value_at_risk_usd=round(
            sum(i.stock_value_at_risk_usd for i in at_risk_items), 2
        ),
        total_projected_wastage_units=sum(
            i.projected_wastage_units for i in at_risk_items
        ),
        total_projected_wastage_value_usd=round(
            sum(i.projected_wastage_value_usd for i in at_risk_items), 2
        ),
        methodology_note=(
            "Rule-based FEFO expiry analysis using batch expiry_date, unit_cost_usd, "
            "and trailing 30-day historical consumption (distinct from ML stockout forecasts)."
        ),
        buckets=buckets,
    )
