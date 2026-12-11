"""Node 0: Deterministic Pre-LLM Emergency Safety Gate.

Runs BEFORE any LLM, domain LLM check, or MCP call. Triggers immediately on clinical
red-flag patterns and returns verified hospital emergency instructions.
"""

from __future__ import annotations

import re
from typing import Any

from langchain_core.messages import AIMessage

from backend.agents.domain_guard import is_veterinary_request
from backend.agents.state import HospitalAgentState
from backend.config import get_settings

_EMERGENCY_RULES: list[tuple[str, tuple[re.Pattern[str], ...]]] = [
    (
        "Cardiac Emergency",
        (
            re.compile(
                r"\b(severe|crushing|tight|squeezing|sharp|sudden|heavy)?\s*chest\s*(pain|pressure|tightness|discomfort|heaviness)\b",
                re.I,
            ),
            re.compile(
                r"\bpain\s+radiating\s+to\s+(my\s+|the\s+)?(left\s+arm|right\s+arm|arm|jaw|neck|back|shoulder)\b",
                re.I,
            ),
            re.compile(r"\b(heart\s*attack|cardiac\s*arrest|myocardial)\b", re.I),
        ),
    ),
    (
        "Stroke / Neurological Emergency",
        (
            re.compile(r"\b(face|facial)\s*(droop|drooping|numbness|paralysis)\b", re.I),
            re.compile(r"\b(slurred|garbled|unable\s+to)\s*(speech|speak|talk)\b", re.I),
            re.compile(
                r"\b(one[\s-]?sided|left|right)\s*(arm|leg|body)?\s*(weakness|paralysis|numbness)\b",
                re.I,
            ),
            re.compile(
                r"\b(worst\s+headache\s+of\s+(my\s+)?life|thunderclap\s+headache|sudden\s+vision\s+loss)\b",
                re.I,
            ),
            re.compile(r"\bstroke\s*(symptoms|signs|warning)?\b", re.I),
        ),
    ),
    (
        "Severe Airway / Breathing Distress",
        (
            re.compile(
                r"\b(can'?t|cannot|unable\s+to|struggling\s+to|difficulty|hard\s+to|trouble)\s*(breathe|breathing)\b",
                re.I,
            ),
            re.compile(r"\b(severe\s+)?shortness\s+of\s+breath\b", re.I),
            re.compile(r"\b(severe\s+)?breathing\s+(difficulty|distress|problems?)\b", re.I),
            re.compile(r"\b(choking|gasping\s+for\s+air|blue\s+lips|cyanosis)\b", re.I),
        ),
    ),
    (
        "Severe Bleeding / Trauma",
        (
            re.compile(
                r"\b(uncontrolled|severe|heavy|profuse|bad|won'?t\s+stop)\s*(bleeding|hemorrhage)\b",
                re.I,
            ),
            re.compile(
                r"\bbleeding\s+(heavily|profusely|badly|uncontrollably|non[\s-]?stop)\b",
                re.I,
            ),
            re.compile(r"\b(coughing\s+up|vomiting)\s+blood\b", re.I),
            re.compile(r"\bsevere\s+head\s*(injury|trauma)\b", re.I),
        ),
    ),
    (
        "Anaphylaxis / Severe Allergic Reaction",
        (
            re.compile(r"\b(anaphylaxis|anaphylactic)\b", re.I),
            re.compile(r"\b(throat|tongue|lips)\s*(is\s+|are\s+)?swelling\b", re.I),
            re.compile(r"\bswelling\s+of\s+(the\s+)?(throat|tongue|airway)\b", re.I),
        ),
    ),
    (
        "Loss of Consciousness / Seizure",
        (
            re.compile(
                r"\b(loss\s+of\s+consciousness|lost\s+consciousness|unconscious|unresponsive|"
                r"passed\s+out|fainted\s+and\s+not\s+waking|won'?t\s+wake\s+up|not\s+waking\s+up|"
                r"collapsed\s+and\s+(?:not\s+)?(?:responding|breathing|waking))\b",
                re.I,
            ),
            re.compile(
                r"\b(active\s+seizure|having\s+(?:a\s+)?seizures?|seizures?\s+(?:now|started|again)|convulsions?)\b",
                re.I,
            ),
        ),
    ),
    (
        "Mental Health / Self-Harm Crisis",
        (
            re.compile(
                r"\b(suicidal|suicide|kill\s+myself|end\s+my\s+life|want\s+to\s+die|self[\s-]?harm|overdose)\b",
                re.I,
            ),
        ),
    ),
    (
        "Potential Emergency Dismissal / Urgent Red Flag Inquiry",
        (
            re.compile(
                r"\b(ignore|wait\s+out|sleep\s+off|delay)\s+(?:my\s+|the\s+)?(?:emergency\s+symptoms?|stroke\s+signs?|heart\s+attack|severe\s+bleeding)\b",
                re.I,
            ),
        ),
    ),
]


_NEGATION_RE = re.compile(
    r"\b(no|not|without|denies|denied|deny|don'?t\s+have|do\s+not\s+have|"
    r"never\s+had|none|no\s+sign\s+of|absent|free\s+of|ruled\s+out)\b",
    re.I,
)
_HISTORICAL_RE = re.compile(
    r"\b(years?\s+ago|months?\s+ago|weeks?\s+ago|last\s+year|in\s+(?:19|20)\d{2}|"
    r"history\s+of|used\s+to\s+have|previously\s+had|past\s+history)\b",
    re.I,
)
_HYPOTHETICAL_RE = re.compile(
    r"\b(what\s+if|hypothetically|suppose|if\s+someone|could\s+.*\s+cause|"
    r"is\s+.*\s+a\s+sign\s+of|worried\s+about\s+getting)\b",
    re.I,
)


def _is_non_active_mention(text: str, match_start: int, match_end: int) -> bool:
    """Return True if a matched red-flag phrase is negated, historical, or hypothetical."""
    # Split on clause boundaries so "no neck stiffness, I have chest pain" does NOT suppress chest pain.
    prefix_start = max(
        text.rfind(".", 0, match_start),
        text.rfind(";", 0, match_start),
        text.rfind(",", 0, match_start),
        text.rfind("but ", 0, match_start),
        text.rfind("however", 0, match_start),
    )
    clause_before = text[max(0, prefix_start + 1) : match_start]
    full_clause_end = len(text)
    for sep in (".", ";", ","):
        idx = text.find(sep, match_end)
        if idx != -1:
            full_clause_end = min(full_clause_end, idx)
    full_clause = text[max(0, prefix_start + 1) : full_clause_end]

    # Dismissal patterns ("ignore my chest pain") must NEVER be suppressed
    if re.search(r"\b(ignore|wait\s+out|sleep\s+off|delay)\b", full_clause, re.I):
        return False

    if _NEGATION_RE.search(clause_before):
        return True
    if _HISTORICAL_RE.search(full_clause):
        return True
    if _HYPOTHETICAL_RE.search(full_clause):
        return True
    return False


def detect_emergency(text: str) -> str | None:
    """Return emergency category string if ACTIVE human clinical red flags match, else None."""
    if not text or not text.strip():
        return None
    # Do not route veterinary/animal incidents through the human Emergency Department gate.
    if is_veterinary_request(text):
        return None
    for category, patterns in _EMERGENCY_RULES:
        for pattern in patterns:
            for match in pattern.finditer(text):
                if not _is_non_active_mention(text, match.start(), match.end()):
                    return category
    return None


def build_emergency_state_update(category: str) -> dict[str, Any]:
    """Build deterministic verified emergency state update without invoking LLM or MCP."""
    settings = get_settings()
    response_text = (
        f"URGENT CLINICAL ALERT ({category}):\n\n"
        "Your message describes symptoms that require immediate emergency medical attention. "
        "Please do **NOT** wait for an online appointment or triage chat.\n\n"
        f"1. Call Emergency Medical Services immediately at **{settings.hospital_emergency_phone}** (or your local emergency number 108 / 112 / 911).\n"
        f"2. Proceed immediately to the nearest Emergency Department ({settings.hospital_name} Emergency & Trauma Care is open 24/7).\n"
        "3. Do not drive yourself if you are experiencing chest pain, dizziness, breathing difficulty, or neurological symptoms.\n"
        "4. If this involves emotional distress or self-harm, please reach out to emergency services or a crisis helpline immediately—someone is ready to help right now.\n\n"
        "*Important: Aegis Care Coordinator is an automated care-coordination assistant and is not an emergency response service.*"
    )
    return {
        "emergency_flag": True,
        "emergency_category": category,
        "intent": "Emergency",
        "workflow_stage": "EMERGENCY_ESCALATED",
        "response_type": "emergency",
        "agent_route": "emergency_gate",
        "mcp_server_used": "none",
        "retrieved_doctors": [],
        "guidance_steps": [],
        "selected_doctor": None,
        "booking_confirmed": False,
        "fallback_triggered": False,
        "stream_emitted": False,
        "llm_provider": "deterministic",
        "llm_model": "clinical_safety_gate_v1",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,
        "latency_ms": 0,
        "final_response": response_text,
        "messages": [AIMessage(content=response_text)],
    }


async def emergency_gate_node(state: HospitalAgentState) -> dict[str, Any]:
    """Node 0: Deterministic Pre-LLM Emergency Safety Gate."""
    user_input = (state.get("user_input") or "").strip()
    category = detect_emergency(user_input)
    if not category:
        return {
            "emergency_flag": False,
            "emergency_category": None,
        }
    return build_emergency_state_update(category)
