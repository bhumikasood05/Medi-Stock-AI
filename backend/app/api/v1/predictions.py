"""FastAPI endpoints for Predictive Stockout Intelligence and ML Evaluation."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.v1.deps import get_or_404
from app.core.database import get_db
from app.models.facility import Facility
from app.models.medicine import Medicine
from app.schemas.analytics import (
    FacilityRiskResponse,
    MedicineRiskResponse,
    ModelEvaluationResponse,
    RiskLevel,
    StockoutPredictionListResponse,
)
from app.schemas.facility import FacilityRead
from app.schemas.medicine import MedicineRead
from app.services.stockout_service import (
    compute_stockout_predictions,
    get_consumption_trend,
    get_model_evaluation_report,
    summarize_risk_counts,
)

router = APIRouter(prefix="/predictions", tags=["Predictive Stockout ML"])


@router.get(
    "/stockout",
    response_model=StockoutPredictionListResponse,
    summary="Predict stockout risk across facility-medicine combinations",
)
def list_stockout_predictions(
    skip: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum records to return"),
    facility_id: Optional[int] = Query(default=None, ge=1, description="Filter by facility ID"),
    medicine_id: Optional[int] = Query(default=None, ge=1, description="Filter by medicine ID"),
    risk_level: Optional[RiskLevel] = Query(
        default=None, description="Filter by predicted risk level (Critical, High, Medium, Low)"
    ),
    db: Session = Depends(get_db),
) -> StockoutPredictionListResponse:
    """Return paginated ML stockout predictions sorted by lowest remaining stock days."""
    if facility_id is not None:
        get_or_404(db, Facility, facility_id, "Facility")
    if medicine_id is not None:
        get_or_404(db, Medicine, medicine_id, "Medicine")

    ref_date = date.today()
    all_items = compute_stockout_predictions(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        risk_level=risk_level,
        reference_date=ref_date,
    )
    risk_counts = summarize_risk_counts(all_items)
    paged = all_items[skip : skip + limit]

    return StockoutPredictionListResponse(
        total=len(all_items),
        skip=skip,
        limit=limit,
        reference_date=ref_date,
        risk_counts=risk_counts,
        items=paged,
    )


@router.get(
    "/facilities/{facility_id}",
    response_model=FacilityRiskResponse,
    summary="Get facility-wise medicine stockout risk and consumption trend",
)
def get_facility_risk(
    facility_id: int,
    medicine_id: Optional[int] = Query(
        default=None, ge=1, description="Medicine ID to return 30-day consumption trend for"
    ),
    trend_days: int = Query(default=30, ge=7, le=90, description="Number of trend days"),
    db: Session = Depends(get_db),
) -> FacilityRiskResponse:
    """Return all medicine stockout predictions for one facility and a 30-day demand trend."""
    facility = get_or_404(db, Facility, facility_id, "Facility")
    ref_date = date.today()
    predictions = compute_stockout_predictions(
        db=db,
        facility_id=facility_id,
        reference_date=ref_date,
    )
    risk_counts = summarize_risk_counts(predictions)

    selected_med_id = medicine_id
    selected_med_name: Optional[str] = None
    if selected_med_id is not None:
        med = get_or_404(db, Medicine, selected_med_id, "Medicine")
        selected_med_name = med.name
    elif predictions:
        selected_med_id = predictions[0].medicine_id
        selected_med_name = predictions[0].medicine_name

    trend = (
        get_consumption_trend(db, facility_id, selected_med_id, days=trend_days)
        if selected_med_id is not None
        else []
    )

    return FacilityRiskResponse(
        facility=FacilityRead.model_validate(facility),
        reference_date=ref_date,
        risk_counts=risk_counts,
        predictions=predictions,
        selected_medicine_id=selected_med_id,
        selected_medicine_name=selected_med_name,
        consumption_trend=trend,
    )


@router.get(
    "/medicines/{medicine_id}",
    response_model=MedicineRiskResponse,
    summary="Get medicine-wise stockout risk across all facilities",
)
def get_medicine_risk(
    medicine_id: int,
    db: Session = Depends(get_db),
) -> MedicineRiskResponse:
    """Return stockout risk for one essential medicine across every tracked facility."""
    medicine = get_or_404(db, Medicine, medicine_id, "Medicine")
    ref_date = date.today()
    predictions = compute_stockout_predictions(
        db=db,
        medicine_id=medicine_id,
        reference_date=ref_date,
    )
    return MedicineRiskResponse(
        medicine=MedicineRead.model_validate(medicine),
        reference_date=ref_date,
        total_available_stock=sum(item.available_stock for item in predictions),
        risk_counts=summarize_risk_counts(predictions),
        predictions=predictions,
    )


@router.get(
    "/model-evaluation",
    response_model=ModelEvaluationResponse,
    summary="Get chronological ML training & evaluation metrics",
)
def get_model_evaluation() -> ModelEvaluationResponse:
    """Return baseline vs Scikit-learn validation/test metrics and actual vs predicted series."""
    try:
        report = get_model_evaluation_report()
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    return ModelEvaluationResponse(**report)
