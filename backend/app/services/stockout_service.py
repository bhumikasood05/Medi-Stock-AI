"""Stockout Prediction Service combining PostgreSQL inventory with Scikit-learn demand forecasts."""

from collections import defaultdict
from datetime import date, timedelta
import math
from typing import Dict, List, Optional, Tuple

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ml.stockout_model import (
    load_saved_evaluation,
    load_saved_model,
    predict_next_day_demand_batch,
)
from app.models.consumption_log import ConsumptionLog
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.analytics import (
    ConsumptionTrendPoint,
    RiskLevel,
    StockoutPredictionItem,
)

RISK_ORDER: Dict[str, int] = {
    "Critical": 0,
    "High": 1,
    "Medium": 2,
    "Low": 3,
}


def _classify_stockout_risk(
    available_stock: int,
    predicted_daily_demand: float,
    estimated_days_remaining: Optional[float],
) -> RiskLevel:
    """Assign transparent risk category from stock and ML-predicted daily demand."""
    if available_stock <= 0 and predicted_daily_demand > 0:
        return "Critical"
    if estimated_days_remaining is None or predicted_daily_demand <= 0:
        return "Low"
    if estimated_days_remaining <= 5.0:
        return "Critical"
    if estimated_days_remaining <= 12.0:
        return "High"
    if estimated_days_remaining <= 25.0:
        return "Medium"
    return "Low"


def _build_explanation(
    facility: Facility,
    medicine: Medicine,
    available_stock: int,
    expired_excluded: int,
    avg_30d: float,
    recent_7d: float,
    trend_pct: float,
    predicted_daily: float,
    estimated_days: Optional[float],
    risk_level: RiskLevel,
    history_days: int,
    prediction_method: str,
) -> Tuple[str, List[str]]:
    """Generate transparent, human-readable factors explaining a stockout prediction."""
    factors: List[str] = []

    if expired_excluded > 0:
        factors.append(
            f"Usable stock is {available_stock} {medicine.unit} "
            f"({expired_excluded} expired/non-active {medicine.unit} excluded)."
        )
    else:
        factors.append(f"Usable active stock on hand: {available_stock} {medicine.unit}.")

    if history_days == 0:
        factors.append("No historical consumption logs recorded for this facility-medicine pair.")
    elif predicted_daily <= 0:
        factors.append(
            f"Average consumption over {history_days} logged days is 0.0 {medicine.unit}/day."
        )
    else:
        direction = "above" if trend_pct >= 0 else "below"
        factors.append(
            f"Recent 7-day average ({recent_7d:.1f}/day) is {abs(trend_pct):.1f}% {direction} "
            f"the 30-day average ({avg_30d:.1f}/day)."
        )
        factors.append(
            f"Forecasted daily consumption is {predicted_daily:.1f} {medicine.unit}/day "
            f"(method: {prediction_method}, {history_days}d history)."
        )

    if available_stock == 0 and predicted_daily > 0:
        factors.append("Stockout already active: zero usable stock with ongoing demand.")
    elif estimated_days is not None:
        factors.append(
            f"Estimated {estimated_days:.1f} days of stock remaining -> {risk_level} risk tier."
        )
    else:
        factors.append("Estimated stockout date not applicable due to zero active demand.")

    if medicine.criticality_level == "CRITICAL":
        factors.append("Medicine criticality level is CRITICAL (essential care item).")

    if risk_level == "Critical" and available_stock == 0:
        summary = (
            f"Immediate stockout at {facility.code}: 0 usable {medicine.unit} vs "
            f"{predicted_daily:.1f}/day predicted demand."
        )
    elif estimated_days is not None:
        summary = (
            f"{risk_level} risk at {facility.code}: ~{estimated_days:.1f} days remaining "
            f"({available_stock} {medicine.unit} at {predicted_daily:.1f}/day)."
        )
    else:
        summary = (
            f"Low risk at {facility.code}: {available_stock} {medicine.unit} on hand "
            f"with no active consumption demand."
        )

    return summary, factors


def _collect_stock_and_logs(
    db: Session,
    ref_date: date,
    facility_id: Optional[int],
    medicine_id: Optional[int],
) -> Tuple[
    set[Tuple[int, int]],
    Dict[Tuple[int, int], int],
    Dict[Tuple[int, int], int],
    Dict[Tuple[int, int], List[dict]],
]:
    """Query active/expired batch totals and consumption logs up to `ref_date`."""
    batch_query = select(InventoryBatch)
    log_query = select(ConsumptionLog).where(ConsumptionLog.log_date <= ref_date)
    if facility_id is not None:
        batch_query = batch_query.where(InventoryBatch.facility_id == facility_id)
        log_query = log_query.where(ConsumptionLog.facility_id == facility_id)
    if medicine_id is not None:
        batch_query = batch_query.where(InventoryBatch.medicine_id == medicine_id)
        log_query = log_query.where(ConsumptionLog.medicine_id == medicine_id)

    usable_stock_map: Dict[Tuple[int, int], int] = defaultdict(int)
    expired_stock_map: Dict[Tuple[int, int], int] = defaultdict(int)
    pairs: set[Tuple[int, int]] = set()

    for b in db.scalars(batch_query).all():
        key = (b.facility_id, b.medicine_id)
        pairs.add(key)
        if b.status == "ACTIVE" and b.expiry_date >= ref_date:
            usable_stock_map[key] += b.quantity_on_hand
        else:
            expired_stock_map[key] += b.quantity_on_hand

    logs_by_pair: Dict[Tuple[int, int], List[dict]] = defaultdict(list)
    for log in db.scalars(log_query).all():
        key = (log.facility_id, log.medicine_id)
        pairs.add(key)
        logs_by_pair[key].append(
            {
                "log_date": log.log_date,
                "quantity_consumed": log.quantity_consumed,
                "patient_visits": log.patient_visits,
            }
        )

    return pairs, usable_stock_map, expired_stock_map, logs_by_pair


def _build_prediction_item(
    facility: Facility,
    medicine: Medicine,
    available_stock: int,
    expired_excluded: int,
    history_days: int,
    avg_30d: float,
    recent_7d: float,
    trend_pct: float,
    predicted_daily: float,
    pred_method: str,
    ref_date: date,
    risk_level: Optional[RiskLevel],
) -> Optional[StockoutPredictionItem]:
    """Build and filter one StockoutPredictionItem from aggregated stats and forecast."""
    sufficient_history = history_days >= 7
    if available_stock <= 0 and predicted_daily > 0:
        est_days: Optional[float] = 0.0
        est_date: Optional[date] = ref_date
    elif predicted_daily > 0:
        est_days = round(available_stock / predicted_daily, 1)
        est_date = (
            ref_date + timedelta(days=int(math.floor(est_days)))
            if sufficient_history
            else None
        )
    else:
        est_days = None
        est_date = None

    computed_risk = _classify_stockout_risk(
        available_stock, predicted_daily, est_days
    )
    if risk_level is not None and computed_risk != risk_level:
        return None

    summary, factors = _build_explanation(
        facility=facility,
        medicine=medicine,
        available_stock=available_stock,
        expired_excluded=expired_excluded,
        avg_30d=avg_30d,
        recent_7d=recent_7d,
        trend_pct=trend_pct,
        predicted_daily=predicted_daily,
        estimated_days=est_days,
        risk_level=computed_risk,
        history_days=history_days,
        prediction_method=pred_method,
    )

    return StockoutPredictionItem(
        facility_id=facility.id,
        facility_code=facility.code,
        facility_name=facility.name,
        facility_type=facility.facility_type,
        medicine_id=medicine.id,
        medicine_sku=medicine.sku,
        medicine_name=medicine.name,
        medicine_unit=medicine.unit,
        criticality_level=medicine.criticality_level,
        available_stock=available_stock,
        expired_stock_excluded=expired_excluded,
        avg_daily_consumption_30d=round(avg_30d, 2),
        recent_7d_avg=round(recent_7d, 2),
        trend_pct=round(trend_pct, 1),
        predicted_daily_consumption=predicted_daily,
        prediction_method=pred_method,
        estimated_days_remaining=est_days,
        estimated_stockout_date=est_date,
        risk_level=computed_risk,
        history_days_count=history_days,
        sufficient_history=sufficient_history,
        explanation_summary=summary,
        explanation_factors=factors,
        is_simulated=True,
    )


def compute_stockout_predictions(
    db: Session,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    risk_level: Optional[RiskLevel] = None,
    reference_date: Optional[date] = None,
) -> List[StockoutPredictionItem]:
    """Compute ML-based stockout predictions across matching facility-medicine pairs."""
    ref_date = reference_date or date.today()
    model_bundle = load_saved_model()

    facilities = {f.id: f for f in db.scalars(select(Facility)).all()}
    medicines = {m.id: m for m in db.scalars(select(Medicine)).all()}
    pairs, usable_stock_map, expired_stock_map, logs_by_pair = _collect_stock_and_logs(
        db, ref_date, facility_id, medicine_id
    )

    target_ts = pd.Timestamp(ref_date)
    valid_pairs: List[Tuple[int, int]] = []
    pair_stats: Dict[Tuple[int, int], Tuple[int, int, int, float, float, float]] = {}
    batch_inputs: List[Tuple[pd.DataFrame, str]] = []
    batch_pair_indices: Dict[Tuple[int, int], int] = {}

    for fac_id, med_id in sorted(pairs):
        facility = facilities.get(fac_id)
        medicine = medicines.get(med_id)
        if facility is None or medicine is None:
            continue
        valid_pairs.append((fac_id, med_id))

        available_stock = usable_stock_map.get((fac_id, med_id), 0)
        expired_excluded = expired_stock_map.get((fac_id, med_id), 0)
        pair_logs = logs_by_pair.get((fac_id, med_id), [])
        history_days = len(pair_logs)

        if pair_logs:
            series_df = pd.DataFrame(pair_logs).sort_values("log_date")
            avg_30d = float(series_df["quantity_consumed"].tail(30).mean())
            recent_7d = float(series_df["quantity_consumed"].tail(7).mean())
            trend_pct = (
                ((recent_7d - avg_30d) / avg_30d) * 100.0 if avg_30d > 0 else 0.0
            )
            batch_pair_indices[(fac_id, med_id)] = len(batch_inputs)
            batch_inputs.append((series_df, facility.facility_type))
        else:
            avg_30d = 0.0
            recent_7d = 0.0
            trend_pct = 0.0

        pair_stats[(fac_id, med_id)] = (
            available_stock,
            expired_excluded,
            history_days,
            avg_30d,
            recent_7d,
            trend_pct,
        )

    batch_predictions = (
        predict_next_day_demand_batch(
            batch_inputs, target_date=target_ts, model_bundle=model_bundle
        )
        if batch_inputs
        else []
    )

    results: List[StockoutPredictionItem] = []
    for fac_id, med_id in valid_pairs:
        (
            available_stock,
            expired_excluded,
            history_days,
            avg_30d,
            recent_7d,
            trend_pct,
        ) = pair_stats[(fac_id, med_id)]
        if (fac_id, med_id) in batch_pair_indices:
            predicted_daily, pred_method = batch_predictions[
                batch_pair_indices[(fac_id, med_id)]
            ]
        else:
            predicted_daily = 0.0
            pred_method = "no_consumption_history"

        item = _build_prediction_item(
            facility=facilities[fac_id],
            medicine=medicines[med_id],
            available_stock=available_stock,
            expired_excluded=expired_excluded,
            history_days=history_days,
            avg_30d=avg_30d,
            recent_7d=recent_7d,
            trend_pct=trend_pct,
            predicted_daily=predicted_daily,
            pred_method=pred_method,
            ref_date=ref_date,
            risk_level=risk_level,
        )
        if item is not None:
            results.append(item)

    results.sort(
        key=lambda item: (
            RISK_ORDER[item.risk_level],
            item.estimated_days_remaining if item.estimated_days_remaining is not None else 99999.0,
            -item.predicted_daily_consumption,
        )
    )
    return results


def summarize_risk_counts(items: List[StockoutPredictionItem]) -> Dict[str, int]:
    """Count predictions across Critical, High, Medium, and Low risk tiers."""
    counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for item in items:
        counts[item.risk_level] += 1
    return counts


def get_consumption_trend(
    db: Session,
    facility_id: int,
    medicine_id: int,
    days: int = 30,
) -> List[ConsumptionTrendPoint]:
    """Return recent daily consumption and 7-day rolling mean for charting."""
    rows = db.scalars(
        select(ConsumptionLog)
        .where(
            ConsumptionLog.facility_id == facility_id,
            ConsumptionLog.medicine_id == medicine_id,
        )
        .order_by(ConsumptionLog.log_date.asc())
    ).all()
    if not rows:
        return []

    df = pd.DataFrame(
        [{"log_date": r.log_date, "quantity_consumed": r.quantity_consumed} for r in rows]
    )
    df["rolling_7d_avg"] = df["quantity_consumed"].rolling(window=7, min_periods=1).mean()
    recent = df.tail(days)
    return [
        ConsumptionTrendPoint(
            date=row["log_date"].strftime("%Y-%m-%d"),
            quantity_consumed=int(row["quantity_consumed"]),
            rolling_7d_avg=round(float(row["rolling_7d_avg"]), 2),
        )
        for _, row in recent.iterrows()
    ]


def get_model_evaluation_report() -> Dict:
    """Return persisted chronological ML evaluation metrics if trained."""
    report = load_saved_evaluation()
    if report is None:
        raise FileNotFoundError(
            "Model evaluation artifact not found. Run `python -m scripts.train_stockout_model` first."
        )
    return report
