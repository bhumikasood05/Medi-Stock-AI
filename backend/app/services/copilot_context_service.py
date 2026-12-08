"""Read-only context retriever grounding the Copilot in live Stage 1-4 backend data."""

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_or_404
from app.models.facility import Facility
from app.models.medicine import Medicine
from app.schemas.analytics import (
    ExpiryBatchAnalysisItem,
    ExpirySummaryResponse,
    StockoutPredictionItem,
)
from app.schemas.decisions import (
    ActionLogRead,
    ProcurementRecommendation,
    RedistributionRecommendation,
)
from app.services.decision_action_service import list_action_logs
from app.services.expiry_service import analyze_expiry_batches, build_expiry_summary
from app.services.procurement_service import compute_procurement_recommendations
from app.services.redistribution_service import compute_redistribution_recommendations
from app.services.stockout_service import (
    compute_stockout_predictions,
    summarize_risk_counts,
)


@dataclass
class GroundedSupplyContext:
    """In-memory snapshot of live Stage 1-4 outputs for read-only Copilot reasoning."""

    reference_date: date
    scoped_facility: Optional[Facility]
    scoped_medicine: Optional[Medicine]
    facilities: List[Facility]
    medicines: List[Medicine]
    stockout_predictions: List[StockoutPredictionItem]
    stockout_risk_counts: Dict[str, int]
    expiry_summary: ExpirySummaryResponse
    expiry_batches: List[ExpiryBatchAnalysisItem]
    redistribution_plans: List[RedistributionRecommendation]
    procurement_plans: List[ProcurementRecommendation]
    recent_actions: List[ActionLogRead]
    total_logged_actions: int

    def to_compact_fact_pack(self) -> Dict[str, Any]:
        """Build a compact JSON-serializable fact pack for structured LLM prompts."""
        return {
            "reference_date": str(self.reference_date),
            "is_simulated": True,
            "clinically_validated": False,
            "scope": {
                "facility": self.scoped_facility.name if self.scoped_facility else "All",
                "medicine": self.scoped_medicine.name if self.scoped_medicine else "All",
            },
            "counts": {
                "facilities": len(self.facilities),
                "medicines": len(self.medicines),
                "stockout_risk_counts": self.stockout_risk_counts,
                "expiry": {
                    "expired_batches": self.expiry_summary.expired_batches_count,
                    "critical_window_batches": self.expiry_summary.expiring_within_critical_count,
                    "warning_window_batches": self.expiry_summary.expiring_within_warning_count,
                    "total_value_at_risk_usd": self.expiry_summary.total_value_at_risk_usd,
                    "projected_wastage_units": self.expiry_summary.total_projected_wastage_units,
                    "projected_wastage_value_usd": self.expiry_summary.total_projected_wastage_value_usd,
                },
                "redistribution_recommendations": len(self.redistribution_plans),
                "procurement_recommendations": len(self.procurement_plans),
                "logged_actions_total": self.total_logged_actions,
            },
            "top_stockout_risks": [
                {
                    "facility_code": p.facility_code,
                    "facility_name": p.facility_name,
                    "medicine_name": p.medicine_name,
                    "medicine_unit": p.medicine_unit,
                    "available_stock": p.available_stock,
                    "predicted_daily_consumption": p.predicted_daily_consumption,
                    "estimated_days_remaining": p.estimated_days_remaining,
                    "estimated_stockout_date": str(p.estimated_stockout_date)
                    if p.estimated_stockout_date
                    else None,
                    "risk_level": p.risk_level,
                    "explanation_summary": p.explanation_summary,
                }
                for p in self.stockout_predictions[:12]
            ],
            "top_expiry_batches": [
                {
                    "batch_number": b.batch_number,
                    "facility_code": b.facility_code,
                    "facility_name": b.facility_name,
                    "medicine_name": b.medicine_name,
                    "medicine_unit": b.medicine_unit,
                    "quantity_on_hand": b.quantity_on_hand,
                    "expiry_date": str(b.expiry_date),
                    "days_until_expiry": b.days_until_expiry,
                    "expiry_category": b.expiry_category,
                    "stock_value_at_risk_usd": b.stock_value_at_risk_usd,
                    "projected_wastage_units": b.projected_wastage_units,
                    "recommended_action": b.recommended_action,
                    "rule_explanation": b.rule_explanation,
                }
                for b in self.expiry_batches[:12]
                if b.expiry_category != "SAFE"
            ],
            "top_redistribution_plans": [
                {
                    "source_facility_code": r.source_facility_code,
                    "source_facility_name": r.source_facility_name,
                    "destination_facility_code": r.destination_facility_code,
                    "destination_facility_name": r.destination_facility_name,
                    "medicine_name": r.medicine_name,
                    "medicine_unit": r.medicine_unit,
                    "batch_number": r.batch_number,
                    "days_until_expiry": r.days_until_expiry,
                    "recommended_quantity": r.recommended_quantity,
                    "donor_usable_stock": r.donor_usable_stock,
                    "donor_safety_stock": r.donor_safety_stock,
                    "recipient_days_remaining_before": r.recipient_days_remaining_before,
                    "recipient_days_remaining_after": r.recipient_days_remaining_after,
                    "distance_km": r.distance_km,
                    "urgency": r.urgency,
                    "decision_status": r.decision_status,
                    "reason": r.reason,
                }
                for r in self.redistribution_plans[:12]
            ],
            "top_procurement_plans": [
                {
                    "facility_code": p.facility_code,
                    "facility_name": p.facility_name,
                    "medicine_name": p.medicine_name,
                    "medicine_unit": p.medicine_unit,
                    "usable_stock": p.usable_stock,
                    "reorder_point_units": p.reorder_point_units,
                    "safety_stock_units": p.safety_stock_units,
                    "lead_time_days": p.lead_time_days,
                    "supplier_name": p.supplier_name,
                    "recommended_order_quantity": p.recommended_order_quantity,
                    "estimated_cost_usd": p.estimated_cost_usd,
                    "urgency": p.urgency,
                    "decision_status": p.decision_status,
                    "reason": p.reason,
                }
                for p in self.procurement_plans[:12]
            ],
        }


def retrieve_grounded_context(
    db: Session,
    facility_id: Optional[int] = None,
    medicine_id: Optional[int] = None,
    reference_date: Optional[date] = None,
) -> GroundedSupplyContext:
    """Gather read-only live supply chain intelligence across Stages 1-4."""
    ref_date = reference_date or date.today()
    scoped_facility = (
        get_or_404(db, Facility, facility_id, "Facility")
        if facility_id is not None
        else None
    )
    scoped_medicine = (
        get_or_404(db, Medicine, medicine_id, "Medicine")
        if medicine_id is not None
        else None
    )

    facilities = list(db.scalars(select(Facility).order_by(Facility.id)).all())
    medicines = list(db.scalars(select(Medicine).order_by(Medicine.id)).all())

    stockout_preds = compute_stockout_predictions(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        reference_date=ref_date,
    )
    risk_counts = summarize_risk_counts(stockout_preds)

    expiry_summary = build_expiry_summary(
        db=db,
        critical_window_days=30,
        warning_window_days=90,
        facility_id=facility_id,
        medicine_id=medicine_id,
        reference_date=ref_date,
    )
    expiry_batches = analyze_expiry_batches(
        db=db,
        critical_window_days=30,
        warning_window_days=90,
        facility_id=facility_id,
        medicine_id=medicine_id,
        reference_date=ref_date,
    )

    redistribution_plans = compute_redistribution_recommendations(
        db=db,
        medicine_id=medicine_id,
        destination_facility_id=facility_id,
        reference_date=ref_date,
    )
    # If facility_id is filtered and has surplus as a source too, include outbound transfers
    if facility_id is not None:
        outbound = compute_redistribution_recommendations(
            db=db,
            medicine_id=medicine_id,
            source_facility_id=facility_id,
            reference_date=ref_date,
        )
        seen_ids = {r.recommendation_id for r in redistribution_plans}
        for r in outbound:
            if r.recommendation_id not in seen_ids:
                redistribution_plans.append(r)

    procurement_plans = compute_procurement_recommendations(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        reference_date=ref_date,
    )
    total_actions, recent_actions = list_action_logs(db=db, skip=0, limit=10)

    return GroundedSupplyContext(
        reference_date=ref_date,
        scoped_facility=scoped_facility,
        scoped_medicine=scoped_medicine,
        facilities=facilities,
        medicines=medicines,
        stockout_predictions=stockout_preds,
        stockout_risk_counts=risk_counts,
        expiry_summary=expiry_summary,
        expiry_batches=expiry_batches,
        redistribution_plans=redistribution_plans,
        procurement_plans=procurement_plans,
        recent_actions=recent_actions,
        total_logged_actions=total_actions,
    )
