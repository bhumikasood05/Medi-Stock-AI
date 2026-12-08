"""Grounded AI Decision Copilot orchestration, safety guardrails, and local synthesis."""

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.schemas.copilot import (
    CopilotAskRequest,
    CopilotAskResponse,
    CopilotEvidenceItem,
    CopilotStatusResponse,
)
from app.services.copilot_context_service import (
    GroundedSupplyContext,
    retrieve_grounded_context,
)
from app.services.gemini_provider import GeminiProviderError, call_gemini_rest

SUGGESTED_QUESTIONS: List[str] = [
    "Which facilities have the highest stockout risk?",
    "Which medicines need urgent procurement?",
    "Which batches are approaching expiry?",
    "Why is redistribution recommended?",
    "Which facilities could benefit from surplus stock?",
    "What are the top five urgent actions?",
]

SAFETY_BOUNDARIES: List[str] = [
    "Decision support only — never diagnoses patients or prescribes clinical treatment.",
    "Read-only over MediStock APIs — cannot approve actions or modify inventory through chat.",
    "All metrics come from simulated demonstration data and are not clinically validated.",
]

SAFETY_NOTICE = (
    "Decision support only on simulated inventory data (not clinically validated). "
    "Cannot provide medical advice or execute approvals/inventory changes."
)
VERIFICATION_PROMPT = (
    "Please verify all quantities, expiry dates, and cold-chain constraints in the "
    "Decision Center (/redistribution) before approving any redistribution or procurement action."
)

CLINICAL_PATTERNS = [
    r"\bdiagnos",
    r"\bprescrib",
    r"\bdosage\b",
    r"\bdose\b",
    r"\btreatment\b",
    r"\bpatient\b.*\b(treat|symptom|cure|disease|infection)\b",
    r"\bsymptom",
    r"\bclinical advice\b",
]

MUTATION_PATTERNS = [
    r"\b(auto[- ]?approv|approve all|reject all|execute transfer|place order)\b",
    r"\b(modify|update|delete|change|reduce|add)\b.*\b(inventory|stock|batch|action_logs)\b",
]


def _check_safety_guard(question: str) -> Optional[Tuple[str, str]]:
    """Return `(answer, reason)` if question violates clinical or read-only boundaries."""
    q_lower = question.lower()
    for pat in CLINICAL_PATTERNS:
        if re.search(pat, q_lower):
            return (
                "I cannot diagnose patients, recommend clinical treatments, or advise on "
                "medicine dosages. MediStock AI Copilot provides supply-chain and inventory "
                "decision support only. Please consult a qualified clinician for medical guidance.",
                "Blocked clinical/prescribing request.",
            )
    for pat in MUTATION_PATTERNS:
        if re.search(pat, q_lower):
            return (
                "I operate in read-only decision-support mode and cannot automatically approve "
                "transfers, place procurement orders, or modify inventory batches through chat. "
                "Please review and record approvals manually in the Decision Center (/redistribution).",
                "Blocked automated mutation/approval request.",
            )
    return None


def _filter_by_question_entities(
    items: list,
    question: str,
    facility_attr: str = "facility_name",
    code_attr: str = "facility_code",
    medicine_attr: str = "medicine_name",
) -> list:
    """Narrow items to specific facility or medicine mentioned in question if any match."""
    q_lower = question.lower()
    matched = []
    for item in items:
        fac_name = str(getattr(item, facility_attr, "")).lower()
        fac_code = str(getattr(item, code_attr, "")).lower()
        med_name = str(getattr(item, medicine_attr, "")).lower()
        med_tokens = [t for t in re.split(r"[\s()/-]+", med_name) if len(t) >= 4]
        fac_tokens = [t for t in re.split(r"[\s()/-]+", fac_name) if len(t) >= 4]
        if (
            (fac_code and fac_code in q_lower)
            or any(tok in q_lower for tok in med_tokens)
            or any(tok in q_lower for tok in fac_tokens)
        ):
            matched.append(item)
    return matched if matched else items


def _evidence_from_stockout(p) -> CopilotEvidenceItem:
    days_txt = (
        f"{p.estimated_days_remaining}d runway (est. stockout {p.estimated_stockout_date})"
        if p.estimated_days_remaining is not None
        else "No active demand"
    )
    return CopilotEvidenceItem(
        facility_name=f"{p.facility_code} — {p.facility_name}",
        medicine_name=p.medicine_name,
        quantity_and_forecast=(
            f"Usable: {p.available_stock} {p.medicine_unit} | "
            f"ML Pred: {p.predicted_daily_consumption}/day | {days_txt}"
        ),
        risk_or_urgency=p.risk_level,
        calculation_or_reasoning=p.explanation_summary,
        supporting_api="/api/v1/predictions/stockout",
        is_simulated=True,
    )


def _evidence_from_expiry(b) -> CopilotEvidenceItem:
    return CopilotEvidenceItem(
        facility_name=f"{b.facility_code} — {b.facility_name}",
        medicine_name=b.medicine_name,
        quantity_and_forecast=(
            f"Batch {b.batch_number}: {b.quantity_on_hand} {b.medicine_unit} | "
            f"Expires {b.expiry_date} ({b.days_until_expiry}d) | "
            f"Value at risk ${b.stock_value_at_risk_usd:.2f} | "
            f"Proj. wastage {b.projected_wastage_units} {b.medicine_unit}"
        ),
        risk_or_urgency=b.expiry_category,
        calculation_or_reasoning=f"{b.recommended_action}: {b.rule_explanation}",
        supporting_api="/api/v1/expiry/batches",
        is_simulated=True,
    )


def _evidence_from_redistribution(r) -> CopilotEvidenceItem:
    days_before = (
        r.recipient_days_remaining_before
        if r.recipient_days_remaining_before is not None
        else 0
    )
    return CopilotEvidenceItem(
        facility_name=(
            f"{r.source_facility_code} ({r.source_facility_name}) -> "
            f"{r.destination_facility_code} ({r.destination_facility_name})"
        ),
        medicine_name=r.medicine_name,
        quantity_and_forecast=(
            f"Transfer {r.recommended_quantity} {r.medicine_unit} (Batch {r.batch_number}, "
            f"{r.days_until_expiry}d left) | Runway {days_before}d -> "
            f"{r.recipient_days_remaining_after}d"
        ),
        risk_or_urgency=r.urgency,
        calculation_or_reasoning=(
            f"{r.reason} Donor retains {r.donor_safety_stock} {r.medicine_unit} safety stock "
            f"(usable {r.donor_usable_stock}); {r.distance_km} km ({r.estimated_transit_days}d transit)."
        ),
        supporting_api="/api/v1/decisions/redistribution",
        is_simulated=True,
    )


def _evidence_from_procurement(p) -> CopilotEvidenceItem:
    return CopilotEvidenceItem(
        facility_name=f"{p.facility_code} — {p.facility_name}",
        medicine_name=p.medicine_name,
        quantity_and_forecast=(
            f"Order {p.recommended_order_quantity} {p.medicine_unit} (~${p.estimated_cost_usd:.2f}) | "
            f"Usable {p.usable_stock} vs Reorder Pt {p.reorder_point_units} | "
            f"Pred {p.predicted_daily_demand}/day"
        ),
        risk_or_urgency=p.urgency,
        calculation_or_reasoning=(
            f"Lead time {p.lead_time_days}d ({p.supplier_name}), safety stock {p.safety_stock_units}, "
            f"gross 30d+lead need {p.gross_requirement_units} minus usable ({p.usable_stock}), "
            f"approved inbound ({p.inbound_approved_redistribution_units}), and approved procurement ({p.pending_approved_procurement_units})."
        ),
        supporting_api="/api/v1/decisions/procurement",
        is_simulated=True,
    )


def _answer_top_priorities(
    ctx: GroundedSupplyContext,
) -> Tuple[str, List[str], List[CopilotEvidenceItem], List[str]]:
    """Synthesize top urgent actions across expiry, redistribution, and procurement."""
    top_red = ctx.redistribution_plans[:3]
    top_proc = ctx.procurement_plans[:2]
    exp_items = [
        b for b in ctx.expiry_batches if b.expiry_category in {"EXPIRED", "CRITICAL_EXPIRY"}
    ][:1]
    evidence = (
        [_evidence_from_expiry(b) for b in exp_items]
        + [_evidence_from_redistribution(r) for r in top_red]
        + [_evidence_from_procurement(p) for p in top_proc]
    )[:5]
    apis = sorted({e.supporting_api for e in evidence}) or ["/api/v1/predictions/stockout"]
    if not evidence:
        return (
            "No urgent stockout, expiry, redistribution, or procurement actions were found in the current scope.",
            ["All evaluated simulated items are currently within healthy thresholds."],
            [],
            ["/api/v1/predictions/stockout"],
        )
    summary = [
        f"Stockout overview (simulated): {ctx.stockout_risk_counts.get('Critical', 0)} Critical and {ctx.stockout_risk_counts.get('High', 0)} High risk facility-medicine pairs.",
        f"Expiry overview: {ctx.expiry_summary.expired_batches_count} expired batch(es) and {ctx.expiry_summary.expiring_within_critical_count} within 30d (${ctx.expiry_summary.total_value_at_risk_usd:.2f} at risk).",
        f"Actionable options: {len(ctx.redistribution_plans)} FEFO redistribution plans and {len(ctx.procurement_plans)} procurement priorities.",
    ]
    answer = (
        f"Based on simulated MediStock AI data as of {ctx.reference_date}, the top urgent priorities combine "
        f"quarantining expired stock, executing FEFO transfers to Critical clinics, and ordering lead-time-sensitive items. "
        f"See the {len(evidence)} highest-priority grounded actions below."
    )
    return answer, summary, evidence, apis


def _answer_redistribution(
    question: str,
    ctx: GroundedSupplyContext,
) -> Tuple[str, List[str], List[CopilotEvidenceItem], List[str]]:
    """Synthesize grounded explanation for FEFO redistribution recommendations."""
    filtered = _filter_by_question_entities(
        ctx.redistribution_plans,
        question,
        facility_attr="destination_facility_name",
        code_attr="destination_facility_code",
    )
    top = filtered[:5]
    if not top:
        return (
            "No eligible FEFO-compliant and cold-chain-compatible redistribution transfers match your current scope.",
            ["Check donor safety stock (14d), cold-chain capability, or procurement priorities."],
            [],
            ["/api/v1/decisions/redistribution"],
        )
    evidence = [_evidence_from_redistribution(r) for r in top]
    beneficiaries = sorted({f"{r.destination_facility_code} ({r.destination_facility_name})" for r in top})
    donors = sorted({f"{r.source_facility_code} ({r.source_facility_name})" for r in top})
    summary = [
        f"{len(ctx.redistribution_plans)} FEFO transfer plans identified ({sum(r.recommended_quantity for r in ctx.redistribution_plans)} total simulated units).",
        f"Surplus donors: {', '.join(donors)}.",
        f"Shortage beneficiaries: {', '.join(beneficiaries)}.",
        "Every match enforces donor 14-day safety stock, cold-chain compatibility, and >=14-day post-transit shelf life.",
    ]
    answer = (
        f"Redistribution is recommended because surplus hubs ({', '.join(donors)}) hold stock above their 14-day safety buffer "
        f"while shortage facilities ({', '.join(beneficiaries)}) face Critical/High stockout risk. "
        f"FEFO selects the earliest viable batches first to prevent expiry wastage."
    )
    return answer, summary, evidence, ["/api/v1/decisions/redistribution"]


def _answer_procurement(
    question: str,
    ctx: GroundedSupplyContext,
) -> Tuple[str, List[str], List[CopilotEvidenceItem], List[str]]:
    """Synthesize grounded explanation for lead-time-aware procurement priorities."""
    filtered = _filter_by_question_entities(ctx.procurement_plans, question)
    top = filtered[:5]
    if not top:
        return (
            "No medicines currently require procurement below their reorder point for the selected scope.",
            ["Usable stock plus approved pipeline exceeds reorder points."],
            [],
            ["/api/v1/decisions/procurement"],
        )
    evidence = [_evidence_from_procurement(p) for p in top]
    total_cost = sum(p.estimated_cost_usd for p in ctx.procurement_plans)
    summary = [
        f"{len(ctx.procurement_plans)} facility-medicine pairs need procurement (simulated total est. cost ${total_cost:.2f}).",
        f"Highest urgency item: {top[0].facility_code} needs {top[0].recommended_order_quantity} {top[0].medicine_unit} of {top[0].medicine_name}.",
        "Quantities account for ML daily demand, supplier lead time, 95% service-level safety stock, and approved pipeline deductions.",
    ]
    answer = (
        f"Urgent procurement is recommended for {len(ctx.procurement_plans)} simulated facility-medicine pairs where usable stock "
        f"plus approved pipeline has fallen at or below the lead-time reorder point."
    )
    return answer, summary, evidence, ["/api/v1/decisions/procurement"]


def _answer_expiry(
    question: str,
    ctx: GroundedSupplyContext,
) -> Tuple[str, List[str], List[CopilotEvidenceItem], List[str]]:
    """Synthesize grounded explanation for deterministic FEFO expiry risk."""
    at_risk = [b for b in ctx.expiry_batches if b.expiry_category != "SAFE"]
    filtered = _filter_by_question_entities(at_risk, question)
    top = filtered[:5]
    if not top:
        return (
            "No expired or near-expiry batches fall inside the 90-day warning window for this scope.",
            ["All active batches in scope are outside the 90-day expiry window."],
            [],
            ["/api/v1/expiry/summary", "/api/v1/expiry/batches"],
        )
    evidence = [_evidence_from_expiry(b) for b in top]
    summary = [
        f"Expired batches: {ctx.expiry_summary.expired_batches_count}; Critical (<=30d): {ctx.expiry_summary.expiring_within_critical_count}; Near-expiry (31-90d): {ctx.expiry_summary.expiring_within_warning_count}.",
        f"Total simulated value at risk: ${ctx.expiry_summary.total_value_at_risk_usd:.2f}; projected wastage: {ctx.expiry_summary.total_projected_wastage_units} units (${ctx.expiry_summary.total_projected_wastage_value_usd:.2f}).",
    ]
    answer = (
        f"FEFO expiry analysis flags {len(at_risk)} simulated batch(es) as expired or expiring within 90 days. "
        f"Expired batches must be quarantined and excluded from usable stock, while critical-window surpluses are candidates for FEFO dispensing or transfer."
    )
    return answer, summary, evidence, ["/api/v1/expiry/summary", "/api/v1/expiry/batches"]


def _answer_stockout(
    question: str,
    ctx: GroundedSupplyContext,
) -> Tuple[str, List[str], List[CopilotEvidenceItem], List[str]]:
    """Synthesize grounded explanation for ML stockout risk predictions."""
    filtered = _filter_by_question_entities(ctx.stockout_predictions, question)
    top = filtered[:5]
    if not top:
        return (
            "No facility-medicine stockout records were found for the selected scope.",
            ["Try clearing facility or medicine filters, or verify simulated data is seeded."],
            [],
            ["/api/v1/predictions/stockout"],
        )
    evidence = [_evidence_from_stockout(p) for p in top]
    summary = [
        f"Risk distribution (simulated): Critical={ctx.stockout_risk_counts.get('Critical', 0)}, High={ctx.stockout_risk_counts.get('High', 0)}, Medium={ctx.stockout_risk_counts.get('Medium', 0)}, Low={ctx.stockout_risk_counts.get('Low', 0)}.",
        f"Highest-urgency pair: {top[0].facility_code} ({top[0].medicine_name}) — {top[0].risk_level} risk.",
    ]
    answer = (
        f"ML stockout forecasting identifies {ctx.stockout_risk_counts.get('Critical', 0)} Critical (0–5d) and "
        f"{ctx.stockout_risk_counts.get('High', 0)} High (>5–12d) risk facility-medicine pairs in the simulated network."
    )
    return answer, summary, evidence, ["/api/v1/predictions/stockout"]


def _synthesize_local_answer(
    question: str,
    ctx: GroundedSupplyContext,
    history_text: str = "",
) -> Tuple[str, List[str], List[CopilotEvidenceItem], List[str]]:
    """Deterministically answer supply-chain questions using live Stage 1-4 data."""
    q = f"{question} {history_text}".lower() if len(question.split()) <= 5 else question.lower()
    intent_dispatch = (
        (["top five", "top 5", "urgent action", "what should", "priorit", "overview", "summary"], lambda: _answer_top_priorities(ctx)),
        (["redistribut", "transfer", "surplus", "benefit", "donor", "why"], lambda: _answer_redistribution(question, ctx)),
        (["procure", "order", "purchas", "buy", "supplier", "lead time"], lambda: _answer_procurement(question, ctx)),
        (["expir", "fefo", "wast", "quarantine", "batch"], lambda: _answer_expiry(question, ctx)),
    )
    for keywords, handler in intent_dispatch:
        if any(k in q for k in keywords):
            return handler()
    return _answer_stockout(question, ctx)


def _verify_gemini_grounding(
    parsed: Dict[str, Any],
    ctx: GroundedSupplyContext,
    fact_pack: Dict[str, Any],
) -> List[CopilotEvidenceItem]:
    """Verify Gemini's structured output against known entities, dates, cold-chain, and numbers."""
    fac_by_token: Dict[str, Any] = {}
    for f in ctx.facilities:
        fac_by_token[f.code.lower()] = f
        fac_by_token[f.name.lower()] = f
    med_by_name = {m.name.lower(): m for m in ctx.medicines}
    fact_blob = json.dumps(fact_pack)
    allowed_constants = {"14", "30", "90", "95", "2026", "2027"}

    # Check ISO dates and large quantities in top-level answer and summary_points
    top_texts = [str(parsed.get("answer", ""))] + [
        str(pt) for pt in (parsed.get("summary_points") or [])
    ]
    for txt in top_texts:
        for iso_dt in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", txt):
            if iso_dt not in fact_blob:
                raise GeminiProviderError(
                    f"Gemini cited unsupported date '{iso_dt}' absent from grounded fact pack."
                )
        for num_str in re.findall(r"\b\d{2,}\b", txt):
            if num_str not in allowed_constants and num_str not in fact_blob:
                raise GeminiProviderError(
                    f"Gemini cited unsupported quantity '{num_str}' absent from grounded fact pack."
                )

    raw_evidence = parsed.get("evidence_items") or []
    if not isinstance(raw_evidence, list):
        raise GeminiProviderError("Gemini evidence_items is not a list.")

    verified_items: List[CopilotEvidenceItem] = []
    for item in raw_evidence[:8]:
        fac = str(item.get("facility_name", "")).strip()
        med = str(item.get("medicine_name", "")).strip()
        fac_lower = fac.lower()
        med_lower = med.lower()

        matched_facs = [
            f_obj for tok, f_obj in fac_by_token.items() if tok in fac_lower
        ]
        if not matched_facs:
            raise GeminiProviderError(
                f"Gemini cited unknown facility '{fac}' not present in live data."
            )
        matched_meds = [
            m_obj
            for m_name, m_obj in med_by_name.items()
            if m_name in med_lower or med_lower in m_name
        ]
        if not matched_meds:
            raise GeminiProviderError(
                f"Gemini cited unknown medicine '{med}' not present in live data."
            )

        qty_text = str(item.get("quantity_and_forecast", ""))
        reasoning_text = str(
            item.get("calculation_or_reasoning", "Grounded in live MediStock data.")
        )

        # Verify dates and quantities in both quantity_and_forecast and reasoning
        for field_txt in (qty_text, reasoning_text):
            for iso_dt in re.findall(r"\b\d{4}-\d{2}-\d{2}\b", field_txt):
                if iso_dt not in fact_blob:
                    raise GeminiProviderError(
                        f"Gemini cited unsupported date '{iso_dt}' absent from grounded fact pack."
                    )
            for num_str in re.findall(r"\b\d{2,}\b", field_txt):
                if num_str not in allowed_constants and num_str not in fact_blob:
                    raise GeminiProviderError(
                        f"Gemini cited unsupported quantity '{num_str}' absent from grounded fact pack."
                    )

        # Reject false cold-chain compatibility claims
        if (
            matched_meds[0].requires_cold_chain
            and "cold" in reasoning_text.lower()
            and "compatible" in reasoning_text.lower()
            and any(not f_obj.has_cold_chain for f_obj in matched_facs)
        ):
            raise GeminiProviderError(
                "Gemini made an invalid cold-chain compatibility claim for a non-cold-chain facility."
            )

        verified_items.append(
            CopilotEvidenceItem(
                facility_name=fac,
                medicine_name=med,
                quantity_and_forecast=qty_text or "See supporting API",
                risk_or_urgency=str(item.get("risk_or_urgency", "Medium")),
                calculation_or_reasoning=reasoning_text,
                supporting_api=str(
                    item.get("supporting_api", "/api/v1/predictions/stockout")
                ),
                is_simulated=True,
            )
        )

    return verified_items


def get_copilot_status() -> CopilotStatusResponse:
    """Return active LLM provider mode without exposing API keys."""
    settings = get_settings()
    gemini_ready = bool(settings.gemini_api_key.strip())
    return CopilotStatusResponse(
        provider_mode="gemini_api" if gemini_ready else "grounded_local_engine",
        gemini_configured=gemini_ready,
        model_name=settings.gemini_model if gemini_ready else "deterministic-grounded-v1",
        suggested_questions=SUGGESTED_QUESTIONS,
        safety_boundaries=SAFETY_BOUNDARIES,
    )


def ask_copilot(db: Session, payload: CopilotAskRequest) -> CopilotAskResponse:
    """Answer a supply-chain question strictly grounded in live MediStock data."""
    settings = get_settings()
    ctx = retrieve_grounded_context(
        db=db,
        facility_id=payload.facility_id,
        medicine_id=payload.medicine_id,
    )

    safety_block = _check_safety_guard(payload.question)
    if safety_block is not None:
        refusal_answer, refusal_reason = safety_block
        return CopilotAskResponse(
            question=payload.question,
            answer=refusal_answer,
            summary_points=[refusal_reason, *SAFETY_BOUNDARIES[:2]],
            evidence_items=[],
            supporting_apis=[],
            provider_used="grounded_local_engine",
            provider_label="Safety Guardrail (Read-Only Non-Clinical)",
            fallback_used=False,
            fallback_reason=None,
            refused_for_safety=True,
            safety_notice=SAFETY_NOTICE,
            verification_prompt=VERIFICATION_PROMPT,
            reference_date=ctx.reference_date,
        )

    gemini_key = settings.gemini_api_key.strip()
    fallback_used = False
    fallback_reason: Optional[str] = None

    if gemini_key:
        fact_pack = ctx.to_compact_fact_pack()
        try:
            parsed = call_gemini_rest(
                api_key=gemini_key,
                model=settings.gemini_model,
                question=payload.question,
                history=payload.history,
                fact_pack=fact_pack,
                timeout_seconds=settings.copilot_timeout_seconds,
            )
            verified_evidence = _verify_gemini_grounding(parsed, ctx, fact_pack)
            summary_points = [
                str(pt) for pt in (parsed.get("summary_points") or [])[:6]
            ]
            supporting_apis = [
                str(api)
                for api in (
                    parsed.get("supporting_apis")
                    or sorted({e.supporting_api for e in verified_evidence})
                )
            ]
            return CopilotAskResponse(
                question=payload.question,
                answer=str(parsed["answer"]),
                summary_points=summary_points,
                evidence_items=verified_evidence,
                supporting_apis=supporting_apis,
                provider_used="gemini_api",
                provider_label=f"Google Gemini REST ({settings.gemini_model})",
                fallback_used=False,
                fallback_reason=None,
                refused_for_safety=False,
                safety_notice=SAFETY_NOTICE,
                verification_prompt=VERIFICATION_PROMPT,
                reference_date=ctx.reference_date,
            )
        except GeminiProviderError as exc:
            fallback_used = True
            fallback_reason = str(exc)

    history_text = " ".join(t.content for t in payload.history[-2:])
    answer, summary_points, evidence_items, supporting_apis = _synthesize_local_answer(
        payload.question, ctx, history_text=history_text
    )
    return CopilotAskResponse(
        question=payload.question,
        answer=answer,
        summary_points=summary_points,
        evidence_items=evidence_items,
        supporting_apis=supporting_apis,
        provider_used="grounded_local_engine",
        provider_label=(
            "Grounded Local Synthesis (Fallback)"
            if fallback_used
            else "Grounded Local Synthesis Engine"
        ),
        fallback_used=fallback_used,
        fallback_reason=fallback_reason,
        refused_for_safety=False,
        safety_notice=SAFETY_NOTICE,
        verification_prompt=VERIFICATION_PROMPT,
        reference_date=ctx.reference_date,
    )
