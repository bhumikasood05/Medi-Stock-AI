"""Pydantic schemas for Stage 5 Phase 1: Grounded AI Decision Copilot."""

from datetime import date
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.common import SimulationMetadata

CopilotProviderMode = Literal["gemini_api", "grounded_local_engine"]
TurnRole = Literal["user", "assistant"]


class CopilotTurn(BaseModel):
    """One turn in the current session conversation history."""

    role: TurnRole
    content: str = Field(..., min_length=1, max_length=2000)


class CopilotEvidenceItem(BaseModel):
    """Structured explainability item grounded directly in MediStock AI APIs."""

    facility_name: str
    medicine_name: str
    quantity_and_forecast: str
    risk_or_urgency: str
    calculation_or_reasoning: str
    supporting_api: str
    is_simulated: bool = True


class CopilotAskRequest(BaseModel):
    """Request payload for asking the Grounded AI Decision Copilot."""

    question: str = Field(
        ...,
        min_length=3,
        max_length=600,
        description="Supply-chain decision question grounded in live MediStock data.",
    )
    history: List[CopilotTurn] = Field(
        default_factory=list,
        max_length=12,
        description="Recent session conversation turns for multi-turn context.",
    )
    facility_id: Optional[int] = Field(
        default=None, ge=1, description="Optional facility scope filter"
    )
    medicine_id: Optional[int] = Field(
        default=None, ge=1, description="Optional medicine scope filter"
    )


class CopilotAskResponse(BaseModel):
    """Validated, explainable response from the Grounded AI Decision Copilot."""

    question: str
    answer: str
    summary_points: List[str]
    evidence_items: List[CopilotEvidenceItem]
    supporting_apis: List[str]
    provider_used: CopilotProviderMode
    provider_label: str
    fallback_used: bool
    fallback_reason: Optional[str] = None
    refused_for_safety: bool = False
    safety_notice: str
    verification_prompt: str
    reference_date: date
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)


class CopilotStatusResponse(BaseModel):
    """Status and suggested prompts for the AI Decision Copilot."""

    provider_mode: CopilotProviderMode
    gemini_configured: bool
    model_name: str
    suggested_questions: List[str]
    safety_boundaries: List[str]
    simulation: SimulationMetadata = Field(default_factory=SimulationMetadata)
