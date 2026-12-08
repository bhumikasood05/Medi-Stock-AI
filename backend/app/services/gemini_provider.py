"""Google Gemini REST API adapter using the existing `httpx` client."""

import json
from typing import Any, Dict, List

import httpx

from app.schemas.copilot import CopilotTurn

GEMINI_ENDPOINT_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


class GeminiProviderError(Exception):
    """Raised when the external Gemini REST call fails or returns invalid output."""


def build_grounded_system_prompt() -> str:
    """Build strict grounding and safety instructions for Gemini."""
    return (
        "You are MediStock AI Decision Copilot, an analytical supply-chain decision-support "
        "assistant for last-mile healthcare inventory administrators.\n"
        "STRICT RULES:\n"
        "1. Base EVERY fact, facility name, medicine name, quantity, forecast, cost, and "
        "calculation strictly on the provided GROUNDED_FACT_PACK JSON. Never invent numbers or records.\n"
        "2. All data in GROUNDED_FACT_PACK is SIMULATED (is_simulated=true, clinically_validated=false). "
        "State clearly that figures come from simulated demonstration data.\n"
        "3. You are NOT a medical advisor: never diagnose patients or recommend clinical treatments/dosages.\n"
        "4. You are READ-ONLY: never claim to approve, reject, or execute transfers/orders.\n"
        "5. Respond ONLY with valid JSON matching this schema:\n"
        "{\n"
        '  "answer": "Clear, concise executive explanation grounded in the facts.",\n'
        '  "summary_points": ["bullet 1", "bullet 2"],\n'
        '  "evidence_items": [\n'
        "    {\n"
        '      "facility_name": "Exact facility name from fact pack",\n'
        '      "medicine_name": "Exact medicine name from fact pack",\n'
        '      "quantity_and_forecast": "Exact quantities/forecast values",\n'
        '      "risk_or_urgency": "Critical | High | Medium | Low | EXPIRED | CRITICAL_EXPIRY",\n'
        '      "calculation_or_reasoning": "Exact reasoning/calculation from fact pack",\n'
        '      "supporting_api": "/api/v1/..."\n'
        "    }\n"
        "  ],\n"
        '  "supporting_apis": ["/api/v1/..."]\n'
        "}"
    )


def call_gemini_rest(
    *,
    api_key: str,
    model: str,
    question: str,
    history: List[CopilotTurn],
    fact_pack: Dict[str, Any],
    timeout_seconds: float = 15.0,
) -> Dict[str, Any]:
    """Call Google Gemini REST `generateContent` using server-side API key only."""
    if not api_key.strip():
        raise GeminiProviderError("GEMINI_API_KEY is not configured.")

    url = GEMINI_ENDPOINT_TEMPLATE.format(model=model)
    history_text = "\n".join(
        f"{turn.role.upper()}: {turn.content}" for turn in history[-6:]
    )
    user_prompt = (
        f"SESSION_HISTORY:\n{history_text or '(none)'}\n\n"
        f"GROUNDED_FACT_PACK:\n{json.dumps(fact_pack, separators=(',', ':'))}\n\n"
        f"USER_QUESTION:\n{question}"
    )

    payload = {
        "system_instruction": {"parts": [{"text": build_grounded_system_prompt()}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            response = client.post(
                url,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key.strip(),
                },
                json=payload,
            )
    except httpx.TimeoutException as exc:
        raise GeminiProviderError(
            f"Gemini REST request timed out after {timeout_seconds}s."
        ) from exc
    except httpx.HTTPError as exc:
        raise GeminiProviderError(
            f"Gemini REST network error ({type(exc).__name__})."
        ) from exc

    if response.status_code != 200:
        raise GeminiProviderError(
            f"Gemini REST returned HTTP {response.status_code}."
        )

    try:
        body = response.json()
        raw_text = body["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(raw_text)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise GeminiProviderError(
            "Gemini REST returned an unexpected or non-JSON payload."
        ) from exc

    if not isinstance(parsed, dict) or not parsed.get("answer"):
        raise GeminiProviderError("Gemini JSON payload missing required 'answer' field.")

    return parsed
