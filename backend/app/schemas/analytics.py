"""Pydantic schemas for Stage 3 Stockout ML and Medicine Expiry Intelligence."""

from datetime import date
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.common import SimulationMetadata
from app.schemas.facility import FacilityRead
from app.schemas.medicine import MedicineRead

RiskLevel = Literal["Critical", "High", "Medium", "Low"]
ExpiryCategory = Literal["EXPIRED", "CRITICAL_EXPIRY", "NEAR_EXPIRY", "SAFE"]


class StockoutPredictionItem(BaseModel):
    """Stockout prediction and factor explanation for a facility-medicine pair."""

    facility_id: int
    facility_code: str
    facility_name: str
    facility_type: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_unit: str
    criticality_level: str
    available_stock: int
    expired_stock_excluded: int
    avg_daily_consumption_30d: float
    recent_7d_avg: float
    trend_pct: float
    predicted_daily_consumption: float
    prediction_method: str
    estimated_days_remaining: Optional[float] = None
    estimated_stockout_date: Optional[date] = None
    risk_level: RiskLevel
    history_days_count: int
    sufficient_history: bool
    explanation_summary: str
    explanation_factors: List[str]
    is_simulated: bool = True


class StockoutPredictionListResponse(BaseModel):
    """Paginated stockout predictions with risk distribution summary."""

    total: int
    skip: int
    limit: int
    reference_date: date
    risk_counts: Dict[str, int]
    items: List[StockoutPredictionItem]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class ConsumptionTrendPoint(BaseModel):
    """Daily historical consumption and rolling average point for charting."""

    date: str
    quantity_consumed: int
    rolling_7d_avg: float


class FacilityRiskResponse(BaseModel):
    """Facility-wise medicine stockout risk breakdown and consumption trend."""

    facility: FacilityRead
    reference_date: date
    risk_counts: Dict[str, int]
    predictions: List[StockoutPredictionItem]
    selected_medicine_id: Optional[int] = None
    selected_medicine_name: Optional[str] = None
    consumption_trend: List[ConsumptionTrendPoint] = Field(default_factory=list)
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class MedicineRiskResponse(BaseModel):
    """Medicine-wise stockout risk breakdown across all facilities."""

    medicine: MedicineRead
    reference_date: date
    total_available_stock: int
    risk_counts: Dict[str, int]
    predictions: List[StockoutPredictionItem]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class ModelMetricsBreakdown(BaseModel):
    """Regression metrics for validation and test splits."""

    mae: float
    rmse: float
    r2: float
    mape_pct: float


class ModelComparisonEntry(BaseModel):
    """Evaluation summary for one candidate or baseline model."""

    model_name: str
    model_type: str
    validation_metrics: ModelMetricsBreakdown
    test_metrics: ModelMetricsBreakdown


class ActualVsPredictedPoint(BaseModel):
    """Daily aggregate actual vs predicted test-set consumption point."""

    date: str
    actual_consumption: float
    predicted_consumption: float


class ModelEvaluationResponse(BaseModel):
    """Full chronological model training and evaluation report."""

    trained_at_utc: str
    is_simulated: bool = True
    clinically_validated: bool = False
    selected_model: str
    selection_criterion: str
    feature_columns: List[str]
    split_summary: Dict[str, Any]
    models_compared: List[ModelComparisonEntry]
    test_daily_actual_vs_predicted: List[ActualVsPredictedPoint]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class ExpiryBatchAnalysisItem(BaseModel):
    """Rule-based FEFO expiry and projected wastage analysis for a batch."""

    batch_id: int
    batch_number: str
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    medicine_unit: str
    unit_cost_usd: float
    quantity_on_hand: int
    received_date: date
    expiry_date: date
    days_until_expiry: int
    batch_status: str
    expiry_category: ExpiryCategory
    stock_value_at_risk_usd: float
    historical_daily_consumption: float
    projected_consumable_before_expiry: int
    projected_wastage_units: int
    projected_wastage_value_usd: float
    fefo_priority_rank: int
    recommended_action: str
    rule_explanation: str
    is_simulated: bool = True


class ExpiryBucketSummary(BaseModel):
    """Aggregated counts, units, and USD value for one expiry window bucket."""

    category: ExpiryCategory
    batch_count: int
    total_units: int
    stock_value_usd: float
    projected_wastage_units: int
    projected_wastage_value_usd: float


class ExpirySummaryResponse(BaseModel):
    """Overall deterministic FEFO expiry risk summary across tracked batches."""

    reference_date: date
    critical_window_days: int
    warning_window_days: int
    total_batches_analyzed: int
    expired_batches_count: int
    expiring_within_critical_count: int
    expiring_within_warning_count: int
    total_units_at_risk: int
    total_value_at_risk_usd: float
    total_projected_wastage_units: int
    total_projected_wastage_value_usd: float
    methodology_note: str
    buckets: List[ExpiryBucketSummary]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class ExpiryBatchListResponse(BaseModel):
    """Paginated list of FEFO-prioritized batches with expiry analysis."""

    total: int
    skip: int
    limit: int
    reference_date: date
    critical_window_days: int
    warning_window_days: int
    items: List[ExpiryBatchAnalysisItem]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)
