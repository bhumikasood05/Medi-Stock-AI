"""FastAPI endpoints for Stage 5 Phase 1: Grounded AI Decision Copilot."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.copilot import (
    CopilotAskRequest,
    CopilotAskResponse,
    CopilotStatusResponse,
)
from app.services.copilot_service import ask_copilot, get_copilot_status

router = APIRouter(prefix="/copilot", tags=["AI Decision Copilot"])


@router.get(
    "/status",
    response_model=CopilotStatusResponse,
    summary="Get AI Decision Copilot provider mode, suggested questions, and safety rules",
)
def copilot_status() -> CopilotStatusResponse:
    """Return active LLM provider mode (Gemini REST or local grounded fallback) without exposing keys."""
    return get_copilot_status()


@router.post(
    "/ask",
    response_model=CopilotAskResponse,
    summary="Ask the Grounded AI Decision Copilot a supply-chain question",
)
def copilot_ask(
    payload: CopilotAskRequest,
    db: Session = Depends(get_db),
) -> CopilotAskResponse:
    """Answer supply-chain risk/decision questions strictly grounded in live MediStock data."""
    return ask_copilot(db, payload)
