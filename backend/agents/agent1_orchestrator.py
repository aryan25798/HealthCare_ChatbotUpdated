"""Node 1: Agent 1 — Intent Classification & Multi-Agent Orchestrator (hop_count <= 2)."""

from __future__ import annotations

import re
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from backend.agents.state import HospitalAgentState, IntentDecision
from backend.llm_provider import DualLLMProvider
from backend.security import redact_pii

_SWITCH_RE = re.compile(
    r"\b(don'?t\s+want|do\s+not\s+want|other\s+doctors?|another\s+doctor|who\s+else|"
    r"different\s+doctor|switch\s+doctor|more\s+doctors|show\s+remaining|someone\s+else|not\s+this\s+doctor)\b",
    re.I,
)
_BOOKING_SIGNAL_RE = re.compile(
    r"(\bbook\b|\bappointment\b|\bschedule\b|\bconfirm\b|\bmy\s+name\s+is\b|"
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{2}:\d{2}\b|@|\bdr\.\s+[a-z]+)",
    re.I,
)
_NEW_SYMPTOM_HINT_RE = re.compile(
    r"\b(pain|ache|fever|cough|cold|vomit|nausea|dizzy|numb|fracture|swelling|rash|burning|acidity|fatigue)\b",
    re.I,
)

_SYSTEM_PROMPT = (
    "You are Agent 1, the Clinical Triage Orchestrator for a multi-specialty hospital.\n"
    "Classify the patient's message strictly into ONE intent:\n"
    "- 'Specialised': Symptoms or requests belonging to Cardiology (heart palpitations, "
    "high blood pressure, irregular heartbeat, cardiac follow-up), Neurology (migraine, numbness, "
    "tingling, tremor, dizziness/vertigo, nerve pain, memory issues), Orthopedics (joint/knee/back/"
    "shoulder pain, sprain, fracture follow-up, arthritis, spine stiffness), or Gastroenterology "
    "(persistent abdominal pain, severe acid reflux/GERD, ulcers, liver/gallbladder, chronic nausea, IBS).\n"
    "- 'General': Common primary-care issues such as Fever, mild Headache, Common Cold, Cough, "
    "Sore Throat, Body Ache, Seasonal Flu, Mild Gastritis / Acidity, Fatigue, or Allergic Rhinitis.\n"
    "- 'Non-medical': Greetings, thank you, hospital visiting hours, general administrative questions, "
    "or non-medical chat.\n\n"
    "Never diagnose or prescribe. Return only the structured classification."
)


def _is_continuation(
    user_input: str, retrieved_doctors: list[dict[str, Any]], reroute_reason: str | None
) -> tuple[bool, bool]:
    """Return (is_continuation, wants_doctor_switch) when prior doctor list is active."""
    if reroute_reason or not retrieved_doctors:
        return (False, False)

    if _SWITCH_RE.search(user_input):
        return (True, True)

    lowered = user_input.lower()
    for doc in retrieved_doctors:
        doc_name = (doc.get("doctor_name") or "").lower()
        # Match surname or "dr. <first>" token
        clean = doc_name.split(",")[0].replace("dr.", "").strip()
        parts = [p for p in clean.split() if len(p) >= 3]
        if any(part in lowered for part in parts):
            return (True, False)

    if _BOOKING_SIGNAL_RE.search(user_input) and not _NEW_SYMPTOM_HINT_RE.search(user_input):
        return (True, False)

    return (False, False)


async def agent1_orchestrator_node(
    state: HospitalAgentState,
    *,
    llm_provider: DualLLMProvider,
) -> dict[str, Any]:
    """Node 1: Classify intent or route safely within hop_count <= 2."""
    user_input = (state.get("user_input") or "").strip()
    hop_count = int(state.get("hop_count") or 0)
    reroute_reason = state.get("reroute_reason")
    retrieved_doctors = state.get("retrieved_doctors") or []

    # Loop guard: strictly enforce hop_count <= 2
    if hop_count >= 2:
        return {
            "fallback_triggered": True,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_loop_guard",
            "reroute_reason": None,
        }

    # Check doctor-switch / intake continuation when not rerouting from Agent 2B
    is_cont, wants_switch = _is_continuation(
        user_input, retrieved_doctors, reroute_reason
    )
    if is_cont:
        return {
            "doctor_switch_requested": wants_switch,
            "fallback_triggered": False,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_switch" if wants_switch else "agent1_intake",
        }

    # Redact accidental PII before sending clinical text to LLM
    safe_clinical_text = redact_pii(user_input)
    context_note = ""
    if reroute_reason:
        context_note = (
            f"\nNote: General primary-care lookup did not match ({reroute_reason}). "
            "Reclassify to 'Specialised' if clinical symptoms fit Cardiology, Neurology, "
            "Orthopedics, or Gastroenterology, otherwise 'Non-medical'."
        )

    messages = [
        SystemMessage(content=_SYSTEM_PROMPT + context_note),
        HumanMessage(content=safe_clinical_text),
    ]

    try:
        res = await llm_provider.ainvoke_structured(IntentDecision, messages)
        decision: IntentDecision = res.value
        intent = decision.intent
        telemetry = {
            "llm_provider": res.llm_provider,
            "llm_model": res.llm_model,
            "prompt_tokens": int(state.get("prompt_tokens") or 0) + res.prompt_tokens,
            "completion_tokens": int(state.get("completion_tokens") or 0)
            + res.completion_tokens,
            "total_tokens": int(state.get("total_tokens") or 0) + res.total_tokens,
            "estimated_cost_usd": round(
                float(state.get("estimated_cost_usd") or 0.0) + res.estimated_cost_usd,
                6,
            ),
            "latency_ms": int(state.get("latency_ms") or 0) + res.latency_ms,
        }
    except Exception:
        # Safe deterministic fallback if LLM call fails completely
        intent = "Specialised" if reroute_reason else "General"
        telemetry = {
            "llm_provider": state.get("llm_provider") or "fallback",
            "llm_model": state.get("llm_model") or "rule_guard",
            "prompt_tokens": int(state.get("prompt_tokens") or 0),
            "completion_tokens": int(state.get("completion_tokens") or 0),
            "total_tokens": int(state.get("total_tokens") or 0),
            "estimated_cost_usd": float(state.get("estimated_cost_usd") or 0.0),
            "latency_ms": int(state.get("latency_ms") or 0),
        }

    # Prevent bouncing back to Agent 2B on a reroute
    if reroute_reason and intent == "General":
        intent = "Specialised"

    if intent == "Specialised":
        next_route = "agent2a_specialist"
    elif intent == "General":
        next_route = "agent2b_general"
    else:
        next_route = "agent3_coordinator"

    return {
        "intent": intent,
        "doctor_switch_requested": False,
        "fallback_triggered": False,
        "reroute_reason": None,
        "next_route": next_route,
        "agent_route": f"agent1->{next_route}",
        **telemetry,
    }
