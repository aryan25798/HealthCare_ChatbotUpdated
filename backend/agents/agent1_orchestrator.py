"""Node 1: Agent 1 — Clinical Intent Understanding, Specialty Classification & Care Pathway Orchestrator."""

from __future__ import annotations

import logging
import re
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from backend.agents.clinical_policy import evaluate_clinical_policy
from backend.agents.domain_guard import (
    build_out_of_scope_response,
    validate_domain,
)
from backend.agents.emergency_gate import build_emergency_state_update, detect_emergency
from backend.agents.state import ClinicalAssessment, HospitalAgentState
from backend.config import get_settings
from backend.llm_provider import DualLLMProvider
from backend.mcp_client import MCPClientManager, MCPServiceError
from backend.security import redact_pii

_CANONICAL_SUPPORTED_SPECIALTIES: tuple[str, ...] = (
    "Cardiology",
    "Neurology",
    "Orthopedics",
    "Gastroenterology",
)

_SPECIALTY_SYNONYMS: dict[str, str] = {
    "cardiology": "Cardiology",
    "cardiologist": "Cardiology",
    "cardiac": "Cardiology",
    "heart": "Cardiology",
    "neurology": "Neurology",
    "neurologist": "Neurology",
    "neuro": "Neurology",
    "orthopedics": "Orthopedics",
    "orthopaedics": "Orthopedics",
    "orthopedic": "Orthopedics",
    "orthopedist": "Orthopedics",
    "ortho": "Orthopedics",
    "gastroenterology": "Gastroenterology",
    "gastroenterologist": "Gastroenterology",
    "gastro": "Gastroenterology",
    "gi": "Gastroenterology",
}

_PRIMARY_CARE_LABEL_SET = {
    "general",
    "general physician",
    "general physicians",
    "general medicine",
    "general practice",
    "primary care",
    "gp",
    "family medicine",
    "family doctor",
}

_SWITCH_RE = re.compile(
    r"\b(other\s+doctors?|another\s+doctor|who\s+else|different\s+doctor|switch\s+doctor|"
    r"more\s+doctors|show\s+remaining|someone\s+else|not\s+this\s+doctor|"
    r"(?:don'?t|do\s+not)\s+want\s+this\s+doctor)\b",
    re.I,
)
_PREFERENCE_OR_QUESTION_RE = re.compile(
    r"(\?|\bwhat\s+is\b|\bwhat'?s\b|\bwhat\s+are\b|\bwhy\b|\bwhere\s+is\b|\bwhich\b|"
    r"\bgeneral\s+physician\b|\bgeneral\s+medicine\b|\bfamily\s+doctor\b|\bnormal\s+doctor\b|"
    r"\bgp\b|\b(?:don'?t|do\s+not)\s+want\s+(?:a\s+)?(?:specialist|neurologist|cardiologist|orthopedist|gastroenterologist)\b|"
    r"\binstead\b|\bno\s+neurologist\b|\bjust\s+assign\s+me\b)",
    re.I,
)
_BOOKING_SIGNAL_RE = re.compile(
    r"(\bbook\b|\bappointment\b|\bschedule\b|\bconfirm\b|\bmy\s+name\s+is\b|"
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{2}:\d{2}\b|@|\bdr\.?\s+[a-z]+)",
    re.I,
)
_BEST_DOCTOR_RE = re.compile(
    r"\b(best\s+(?:one|doctor|physician|specialist)|top\s+(?:one|doctor|physician)|recommend\s+the\s+best)\b",
    re.I,
)
_ORDINAL_DOCTOR_RE = re.compile(
    r"\b(?:the\s+)?(?:first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|last)\s+(?:one|doctor|physician|specialist|option)\b",
    re.I,
)
_CANCEL_BOOKING_RE = re.compile(
    r"\b(cancel\s+(?:the\s+)?(?:booking|appointment)|stop\s+booking|abort\s+booking|never\s+mind\s+booking)\b",
    re.I,
)
_BOOKING_ACTIVE_STAGES = {
    "DOCTOR_SELECTED",
    "APPOINTMENT_IN_PROGRESS",
    "APPOINTMENT_CONFIRMATION",
    "PATIENT_DETAILS_COLLECTION",
}
_NEW_SYMPTOM_HINT_RE = re.compile(
    r"\b(pain|ache|hedache|fever|cough|cold|vomit|nausea|dizzy|numb|fracture|swelling|swollen|"
    r"rash|itch|skin|burning|acidity|fatigue|earache|headache|migraine|palpitation|"
    r"blurred\s+vision|visual\s+disturb|chest\s+discomfort|stomach|stomch)\b",
    re.I,
)
_HUMAN_STAFF_RE = re.compile(
    r"\b(speak\s+(?:with|to)\s+(?:hospital\s+)?(?:staff|reception|a\s+person|someone|human)|"
    r"human\s+review|hospital\s+receptionist|talk\s+to\s+staff)\b",
    re.I,
)
_DIRECT_DOCTOR_REQ_RE = re.compile(
    r"\b("
    r"(?:show|find|list|recommend|check|see|need|want|looking\s+for|book|schedule)\s+"
    r"(?:me\s+|with\s+)?(?:available\s+|an?\s+|some\s+|all\s+|the\s+)?"
    r"(?:(?:cardiology|neurology|orthopedics?|gastroenterology|dermatology|ophthalmology|ent|pulmonology|urology|gynecology|endocrinology|general(?:\s+physician)?)\s+)?"
    r"(?:doctors?|physicians?|specialists?|cardiologists?|neurologists?|orthopedists?|gastroenterologists?|dermatologists?|ophthalmologists?)"
    r"|(?:i\s+need|looking\s+for|want\s+to\s+see)\s+a\s+(?:cardiologist|neurologist|orthopedist|gastroenterologist|dermatologist|ophthalmologist|doctor|physician|specialist)"
    r"|(?:check|show)\s+(?:doctor|doctors?|slot|slots)\s+availability"
    r"|recommend\s+doctors?"
    r")\b",
    re.I,
)
_REFUSES_FOLLOWUP_RE = re.compile(
    r"\b(don'?t\s+want\s+to\s+answer|prefer\s+not\s+to\s+(?:say|answer)|skip\s+(?:this|questions?)?|"
    r"just\s+show\s+(?:me\s+)?(?:the\s+)?doctors?|no\s+more\s+questions|skip\s+to\s+doctors?)\b",
    re.I,
)
_EXPLICIT_GP_PREF_RE = re.compile(
    r"\b(general\s+physician|general\s+medicine|family\s+doctor|normal\s+doctor|primary\s+care|\bgp\b)\b",
    re.I,
)
_SAFETY_CLEARANCE_REPLY_RE = re.compile(
    r"^\s*(?:no|nope|nah|none|nothing|negative|not\s+at\s+all|all\s+clear|"
    r"no\s+(?:no\s+)?(?:emergency(?:\s+(?:things?|signs?|symptoms?))?|warning\s+signs?|red\s+flags?)|"
    r"none\s+of\s+(?:those|them|these|that)|"
    r"nothing\s+(?:is\s+there|like\s+that|at\s+all)|no\s+symptoms?|i\s+don'?t\s+have\s+any)[.!?\s]*$",
    re.I,
)
_SAFETY_CLEARANCE_PHRASE_RE = re.compile(
    r"\b(no\s+(?:no\s+)?(?:emergency(?:\s+(?:things?|signs?|symptoms?))?|warning\s+signs?|red\s+flags?)|"
    r"none\s+of\s+(?:those|them|these|that)|nothing\s+(?:is\s+there|like\s+that))\b",
    re.I,
)

_AMBIGUOUS_SURGERY_RE = re.compile(r"\b(surgeon|surgery|surgical)\b", re.I)
_SPECIFIC_SURGERY_BODY_RE = re.compile(
    r"\b(knee|joint|hip|shoulder|ankle|wrist|spine|back|bone|orthoped\w*|heart|cardiac|valve|bypass|"
    r"brain|neuro\w*|stomach|abdom\w*|gallbladder|hernia|appendix|gastro\w*|plastic|cosmetic|ent|ear|"
    r"nose|sinus|eye|cataract|lasik|skin|dental|tooth|oral|urolog\w*|gynecolog\w*|kidney|thyroid)\b",
    re.I,
)

_SYMPTOM_GROUPS: dict[str, tuple[str, ...]] = {
    "cardiac": ("heart", "palpitation", "cardiac", "blood pressure", "hypertension", "chest discomfort", "skipping beats"),
    "neuro": ("headache", "hedache", "migraine", "numb", "tingling", "dizzy", "vertigo", "nerve", "vision", "visual"),
    "ortho": ("knee", "joint", "back pain", "spine", "shoulder", "ankle", "wrist", "fracture", "sprain", "swollen joint"),
    "gastro": ("stomach", "stomch", "abdom", "acidity", "reflux", "nausea", "vomit", "diarrhea", "ulcer", "liver", "digestive"),
    "respiratory_fever": ("fever", "cough", "cold", "flu", "sore throat", "chills", "earache", "runny nose"),
    "derm": ("rash", "itch", "eczema", "skin"),
}

_CLINICAL_ASSESSMENT_PROMPT = """Agent 1 — Clinical Triage & Care Coordinator for Aegis Multi-Specialty Hospital.
Evaluate LATEST message with stage, pending question, safety Q&A, unresolved requests, profile, shown doctors, and history.
- Specialists: {supported_specialties}
- Primary-Care: {supported_issues}

RULES:
1. FACTS: Put active symptoms in `active_symptoms`, negated in `denied_symptoms`, past in `historical_symptoms`, hypothetical in `hypothetical_symptoms`, missing in `missing_information`. Put temp (102, 38.9) in `temperature_value`+`temperature_unit` ('F'/'C'/'unknown'), NEVER in `reported_severity`. Set `weakness_type` ('generalized_fatigue', 'focal_limb', 'difficulty_standing_walking', 'unclear' for bare 'yes weakness', or 'none'). Answering Pending Question -> `answering_pending_question=True`, `ANSWER_TO_FOLLOW_UP`. Keep unresolved requests in `secondary_request_to_remember`.
2. INTENT:
   - Bare surgeon/surgery (no body part/condition) -> `ambiguous_service_request='surgeon'`, `secondary_request_to_remember='surgeon appointment'`, `additional_information_required=True`, `ask_followup` ('Which condition or body part do you need surgery for?'). Never `human_review`.
   - Hospital ops/clarification/post-doctor "what to do next?" -> `HOSPITAL_OPERATIONS`, `hospital_info`, `answer_question`, set `direct_question_to_answer`.
   - GP preference -> `general_physician` ONLY if explicitly requested. Rejecting specialist -> `reject_specialist`, `acknowledge_preference`.
   - `UNRELATED_QUERY` -> `domain_in_scope=False`, `out_of_scope`.
3. SAFETY: `emergency_escalation_required=True` ONLY for red flags (chest pain+dyspnea, stroke signs, focal limb weakness, difficulty standing+fever, fainting, severe bleeding, self-harm, seizures, headache+fever+neck stiffness/confusion). Uncomplicated fever/headache -> `ask_followup`. Pain 9-10/10 (NOT fever temp 102) or vision changes -> `requires_urgent_safety_screening=True`. Denial ("no"/"none"/"no emergency things") -> `safety_warning_signs_cleared=True`.
4. ROUTING: Bare symptom missing duration/temp/onset/severity -> `ask_followup` (clinical only). Brain/vision/migraine->`Neurology`; heart/palpitations->`Cardiology`; knee/joint/back/ortho->`Orthopedics`; GI/stomach->`Gastroenterology`; plastic/general/ENT/skin/eye->actual specialty name. Never diagnose."""


def _symptom_group(text: str) -> str | None:
    low = (text or "").lower()
    for grp, kws in _SYMPTOM_GROUPS.items():
        if any(k in low for k in kws):
            return grp
    return None


def _detect_complaint_change(user_input: str, prev_complaint: str | None) -> bool:
    if not prev_complaint or not user_input:
        return False
    low = user_input.lower()
    has_explicit_pivot = bool(
        re.search(r"\b(actually|instead|never\s+mind|different\s+issue|new\s+problem|another\s+issue)\b", low)
    )
    prev_grp = _symptom_group(prev_complaint)
    curr_grp = _symptom_group(user_input)
    if prev_grp and curr_grp and curr_grp != prev_grp:
        if has_explicit_pivot or not re.search(
            r"\b(since|for\s+\d+|yesterday|mild|moderate|severe|constant|intermittent|also)\b", low
        ):
            return True
    return has_explicit_pivot and bool(_NEW_SYMPTOM_HINT_RE.search(low))


def _is_continuation(
    state: HospitalAgentState,
    user_input: str,
    retrieved_doctors: list[dict[str, Any]],
    reroute_reason: str | None,
    complaint_changed: bool,
) -> tuple[bool, bool]:
    """Return (is_continuation, wants_doctor_switch) when prior doctor list or booking draft is active."""
    if reroute_reason or not retrieved_doctors or complaint_changed:
        return (False, False)

    # Edge Case #25: If appointment was already confirmed and patient introduces symptoms, start fresh triage
    if state.get("booking_confirmed") and _NEW_SYMPTOM_HINT_RE.search(user_input):
        return (False, False)

    prev_stage = state.get("workflow_stage") or "INITIAL"
    has_active_booking = (
        prev_stage in _BOOKING_ACTIVE_STAGES or bool(state.get("pending_field"))
    ) and not state.get("booking_confirmed")

    # Never hijack questions, pathway preferences (GP / specialist rejection), surgical pivots, or new symptoms!
    if (
        _PREFERENCE_OR_QUESTION_RE.search(user_input)
        or _NEW_SYMPTOM_HINT_RE.search(user_input)
        or _AMBIGUOUS_SURGERY_RE.search(user_input)
        or _SPECIFIC_SURGERY_BODY_RE.search(user_input)
        or re.search(r"\b(weak|weakness|no\s+emergency|no\s+red\s+flag)\b", user_input, re.I)
    ):
        if _SWITCH_RE.search(user_input) and not re.search(
            r"\b(general\s+physician|general\s+medicine|family\s+doctor|\bgp\b|neurologist|cardiologist|orthopedist|gastroenterologist|specialist)\b",
            user_input,
            re.I,
        ):
            return (True, True)
        return (False, False)

    if _SWITCH_RE.search(user_input):
        return (True, True)

    if re.search(r"\bAPT-[A-Z0-9-]{6,24}\b", user_input, re.I):
        return (False, False)

    if _BEST_DOCTOR_RE.search(user_input) or _ORDINAL_DOCTOR_RE.search(user_input) or _CANCEL_BOOKING_RE.search(user_input):
        return (True, False)

    if has_active_booking:
        return (True, False)

    lowered = user_input.lower()
    for doc in retrieved_doctors:
        doc_name = (doc.get("doctor_name") or "").lower()
        clean = doc_name.split(",")[0].replace("dr.", "").strip()
        parts = [p for p in clean.split() if len(p) >= 3]
        if any(part in lowered for part in parts):
            return (True, False)

    if _BOOKING_SIGNAL_RE.search(user_input):
        # Never treat "schedule with specialist" / "book a cardiologist" as booking the currently shown GP list.
        if (
            state.get("care_type") == "General"
            and re.search(
                r"\b(specialist|neurologist|cardiologist|orthopedist|gastroenterologist)\b",
                user_input,
                re.I,
            )
        ) or (
            state.get("care_type") == "Specialised"
            and re.search(
                r"\b(general\s+physician|general\s+medicine|family\s+doctor|\bgp\b)\b",
                user_input,
                re.I,
            )
        ):
            return (False, False)
        return (True, False)

    return (False, False)


_SEVERE_RATING_RE = re.compile(
    r"(?<![/\d])(?:9|10)\s*(?:/\s*10)?\b(?!\s*(?:am|pm|days?|weeks?|months?|years?|minutes?|hours?))|"
    r"\bworst\s+(?:pain|headache)\b",
    re.I,
)


def _needs_urgent_safety_screening(
    assessment: ClinicalAssessment,
    prev_profile: dict[str, Any],
    chief_complaint: str | None,
    user_input: str,
) -> bool:
    """Detect severe 9-10/10 pain or newly emerging neurological warning signs (not fever temperature)."""
    sev = str(
        assessment.reported_severity
        or prev_profile.get("reported_severity")
        or ""
    ).strip()
    temp_val = str(
        assessment.temperature_value
        or prev_profile.get("temperature_value")
        or ""
    ).strip()
    if temp_val and sev.rstrip("°fFcC ") == temp_val:
        sev = ""

    combined = f"{chief_complaint or ''} {prev_profile.get('primary_complaint') or ''} {user_input}".lower()
    has_headache_or_neuro = any(
        k in combined for k in ("headache", "hedache", "migraine", "dizzy", "vision")
    )
    has_fever_only = "fever" in combined and not has_headache_or_neuro
    if has_fever_only and assessment.weakness_type not in {"focal_limb", "difficulty_standing_walking"}:
        # Fever temperature / weakness screening is handled cleanly by Rules 3B/3C in clinical_policy.py
        return False
    if assessment.requires_urgent_safety_screening:
        return True
    if has_headache_or_neuro and (
        _SEVERE_RATING_RE.search(sev)
        or _SEVERE_RATING_RE.search(user_input)
        or (
            re.search(r"\bsevere\b", user_input, re.I)
            and not re.search(r"\bnot\s+severe\b", user_input, re.I)
        )
    ):
        return True
    return False


def _normalize_specialties(
    raw_specialties: list[str],
    supported_set: set[str],
) -> tuple[list[str], list[str]]:
    """Split requested/suggested specialties into (supported_targets, unsupported_targets)."""
    supported_lookup = {s.lower(): s for s in supported_set}
    supported_targets: list[str] = []
    unsupported_targets: list[str] = []

    for raw in raw_specialties or []:
        cleaned = " ".join((raw or "").split())
        if not cleaned:
            continue
        low = " ".join(cleaned.lower().replace("_", " ").replace("-", " ").split())
        if low in _PRIMARY_CARE_LABEL_SET:
            continue
        mapped = _SPECIALTY_SYNONYMS.get(low) or supported_lookup.get(low)
        if mapped and mapped in supported_set:
            if mapped not in supported_targets:
                supported_targets.append(mapped)
        else:
            title_name = cleaned if any(c.isupper() for c in cleaned) else cleaned.title()
            if title_name not in unsupported_targets:
                unsupported_targets.append(title_name)

    return (supported_targets, unsupported_targets)


def _format_recent_history(state: HospitalAgentState, max_turns: int = 14) -> str:
    msgs = list(state.get("messages") or [])
    if not msgs:
        return "None"
    # Exclude duplicate trailing current user message if graph just appended it before node 1
    tail = msgs[-max_turns:]
    lines: list[str] = []
    for m in tail:
        role = "Coordinator" if isinstance(m, AIMessage) else "Patient"
        content = redact_pii(str(getattr(m, "content", "") or ""))
        if content:
            lines.append(f"{role}: {content[:400]}")
    return "\n".join(lines) if lines else "None"


def _merge_list_unique(existing: list[str], incoming: list[str]) -> list[str]:
    merged = [str(x).strip() for x in existing if str(x).strip()]
    seen = {x.lower() for x in merged}
    for item in incoming or []:
        clean = str(item).strip()
        if clean and clean.lower() not in seen:
            merged.append(clean)
            seen.add(clean.lower())
    return merged


def _clean_clinical_str(val: str | None) -> str | None:
    s = (val or "").strip()
    if s.lower() in {
        "",
        "none",
        "null",
        "n/a",
        "na",
        "unknown",
        "unspecified",
        "not specified",
        "not stated",
        "not reported",
        "not mentioned",
    }:
        return None
    return s


_TEMP_UNIT_RE = re.compile(
    r"(?<![/\d.])(9[4-9](?:\.\d)?|10[0-9](?:\.\d)?|110(?:\.\d)?|3[5-9](?:\.\d)?|4[0-3](?:\.\d)?)"
    r"\s*(?:°\s*)?(f|fahrenheit|c|celsius)?\b(?!\s*(?:/\s*10|am|pm|days?|weeks?|months?|years?|minutes?|hours?))",
    re.I,
)


def _reconcile_temp_and_weakness(
    base: dict[str, Any],
    assessment: ClinicalAssessment,
    user_input: str,
    prev_pending_q: str | None,
) -> dict[str, Any]:
    """Extract/reconcile temperature, unit uncertainty, weakness type, and prevent temp-as-severity."""
    denied_low = [str(d).lower() for d in (base.get("denied_symptoms") or [])]
    if any("fever" in d for d in denied_low):
        base.pop("temperature_value", None)
        base.pop("temperature_unit", None)
    else:
        if assessment.temperature_value and _clean_clinical_str(assessment.temperature_value):
            base["temperature_value"] = str(assessment.temperature_value).strip().rstrip("°fFcC ")
        if assessment.temperature_unit in {"F", "C", "unknown"}:
            base["temperature_unit"] = assessment.temperature_unit

        has_fever_ctx = (
            "fever" in str(base.get("primary_complaint") or "").lower()
            or any("fever" in str(s).lower() for s in (base.get("active_symptoms") or []))
            or (prev_pending_q and "temperature" in prev_pending_q.lower())
        )
        if has_fever_ctx:
            m_temp = _TEMP_UNIT_RE.search(user_input or "")
            if m_temp:
                val_str = m_temp.group(1)
                raw_u = (m_temp.group(2) or "").strip().lower()
                base["temperature_value"] = val_str
                if raw_u in {"f", "fahrenheit"}:
                    base["temperature_unit"] = "F"
                elif raw_u in {"c", "celsius"}:
                    base["temperature_unit"] = "C"
                elif not base.get("temperature_unit"):
                    base["temperature_unit"] = "unknown"
            elif base.get("temperature_value") and not base.get("temperature_unit"):
                base["temperature_unit"] = "unknown"

        # If patient clarified unit alone ("yes in F", "Fahrenheit")
        if base.get("temperature_value") and re.search(r"\b(fahrenheit|°\s*f|in\s+f)\b", user_input, re.I):
            base["temperature_unit"] = "F"
        elif base.get("temperature_value") and re.search(r"\b(celsius|centigrade|°\s*c|in\s+c)\b", user_input, re.I):
            base["temperature_unit"] = "C"

    # Never store body temperature inside reported_severity (prevents temp 102 triggering 9-10 pain check)
    t_val = str(base.get("temperature_value") or "").strip()
    sev_val = str(base.get("reported_severity") or "").strip()
    if t_val and (sev_val.rstrip("°fFcC ") == t_val or sev_val == "102"):
        base.pop("reported_severity", None)
    if re.fullmatch(r"\s*(?:9[4-9]|10[0-9]|110)(?:\.\d)?\s*[.!?]?\s*", user_input or "") and sev_val in {
        user_input.strip().rstrip(".!? "),
        "10",
    }:
        base.pop("reported_severity", None)

    # Reconcile weakness_type deterministically + from LLM
    low = (user_input or "").lower()
    if any("weakness" in d for d in denied_low):
        base["weakness_type"] = "none"
    elif re.search(r"\b(arm\s+weakness|leg\s+weakness|one[\s-]?sided\s+weakness|weakness\s+on\s+one\s+side)\b", low):
        base["weakness_type"] = "focal_limb"
    elif re.search(r"\b(hard\s+to\s+stand|can'?t\s+stand|cannot\s+walk|difficulty\s+(?:standing|walking)|unable\s+to\s+stand)\b", low):
        base["weakness_type"] = "difficulty_standing_walking"
    elif re.search(r"\b(weak\s+little\s+bit|little\s+bit\s+weak|slightly\s+weak|mild\s+weakness|a\s+(?:little|bit)\s+weak|general\s+(?:tiredness|fatigue|weakness)|just\s+tired|tiredness)\b", low):
        base["weakness_type"] = "generalized_fatigue"
    elif re.search(r"\bweak(?:ness)?\b", low) and not re.search(r"\bno\s+weak(?:ness)?\b", low):
        if not base.get("weakness_type") or base.get("weakness_type") == "none":
            # Bare "Yes weakness." / "I feel weak" without mild/general/focal details must stay 'unclear' so Rule 3B clarifies it
            base["weakness_type"] = "unclear"
    elif assessment.weakness_type and assessment.weakness_type != "none":
        base["weakness_type"] = assessment.weakness_type

    if base.get("weakness_type") in {"generalized_fatigue", "unclear", "focal_limb", "difficulty_standing_walking"}:
        active = list(base.get("active_symptoms") or [])
        if not any("weak" in str(a).lower() or "fatigue" in str(a).lower() for a in active):
            active.append("weakness")
            base["active_symptoms"] = active

    # Ensure primary fever complaint stays in active_symptoms unless explicitly denied
    if (
        "fever" in str(base.get("primary_complaint") or "").lower()
        and not any("fever" in d for d in denied_low)
    ):
        active_now = list(base.get("active_symptoms") or [])
        if not any("fever" in str(a).lower() for a in active_now):
            active_now.append("fever")
            base["active_symptoms"] = active_now

    return base


def _merge_clinical_profile(
    prev_profile: dict[str, Any],
    assessment: ClinicalAssessment,
    reset: bool,
    user_input: str = "",
    prev_pending_q: str | None = None,
) -> dict[str, Any]:
    base: dict[str, Any] = {} if reset else dict(prev_profile or {})
    if assessment.primary_complaint:
        existing_pc = str(base.get("primary_complaint") or "").strip()
        if (
            not existing_pc
            or reset
            or _symptom_group(assessment.primary_complaint) is not None
            or _symptom_group(existing_pc) is None
        ):
            base["primary_complaint"] = assessment.primary_complaint

    existing_assoc = _merge_list_unique(
        list(base.get("associated_symptoms") or []), assessment.associated_symptoms
    )
    if existing_assoc:
        base["associated_symptoms"] = existing_assoc

    # Merge denied symptoms and remove any active symptoms that the patient newly denied
    denied = _merge_list_unique(
        list(base.get("denied_symptoms") or []), assessment.denied_symptoms
    )
    active = _merge_list_unique(
        list(base.get("active_symptoms") or []), assessment.active_symptoms
    )
    denied_low = [d.lower() for d in denied]
    if denied_low:
        active = [
            a
            for a in active
            if not any(d == a.lower() or d in a.lower() for d in denied_low)
        ]
        base["denied_symptoms"] = denied
    if active:
        base["active_symptoms"] = active
    elif "active_symptoms" in base:
        base["active_symptoms"] = []

    historical = _merge_list_unique(
        list(base.get("historical_symptoms") or []), assessment.historical_symptoms
    )
    if historical:
        base["historical_symptoms"] = historical

    hypothetical = _merge_list_unique(
        list(base.get("hypothetical_symptoms") or []), assessment.hypothetical_symptoms
    )
    if hypothetical:
        base["hypothetical_symptoms"] = hypothetical

    risk_factors = _merge_list_unique(
        list(base.get("relevant_risk_factors") or []), assessment.relevant_risk_factors
    )
    if risk_factors:
        base["relevant_risk_factors"] = risk_factors

    if onset_clean := _clean_clinical_str(assessment.symptom_onset):
        base["symptom_onset"] = onset_clean
    if dur_clean := _clean_clinical_str(assessment.reported_duration):
        base["reported_duration"] = dur_clean
    if freq_clean := _clean_clinical_str(assessment.reported_frequency):
        base["reported_frequency"] = freq_clean
    if sev_clean := _clean_clinical_str(assessment.reported_severity):
        base["reported_severity"] = sev_clean
    if prog_clean := _clean_clinical_str(assessment.progression):
        base["progression"] = prog_clean
    if assessment.relevant_context:
        base["relevant_context"] = assessment.relevant_context
    if assessment.missing_information:
        base["missing_information"] = list(assessment.missing_information)
    if assessment.clinical_uncertainties:
        base["clinical_uncertainties"] = list(assessment.clinical_uncertainties)
    return _reconcile_temp_and_weakness(base, assessment, user_input, prev_pending_q)


async def agent1_orchestrator_node(
    state: HospitalAgentState,
    *,
    llm_provider: DualLLMProvider,
    mcp_client: MCPClientManager | None = None,
) -> dict[str, Any]:
    """Node 1: Domain Policy -> Semantic Clinical Understanding -> Confidence-Aware Pathway Validation."""
    settings = get_settings()
    user_input = (state.get("user_input") or "").strip()
    hop_count = int(state.get("hop_count") or 0)
    reroute_reason = state.get("reroute_reason")
    retrieved_doctors = list(state.get("retrieved_doctors") or [])
    prev_stage = state.get("workflow_stage") or "INITIAL"
    prev_complaint = state.get("chief_complaint")
    prev_profile = dict(state.get("clinical_profile") or {})
    intake_turns = int(state.get("intake_turn_count") or 0)
    prev_preference = state.get("patient_preference")
    prev_safety_screened = bool(state.get("safety_screened"))
    prev_pending_clinical_q = state.get("pending_clinical_question")
    safety_questions_asked = list(state.get("safety_questions_asked") or [])
    safety_answers = list(state.get("safety_answers") or [])
    pending_requests = list(state.get("pending_requests") or [])
    last_user_msg = (state.get("last_user_message") or "").strip()
    last_doctor_pathway = state.get("last_doctor_pathway")

    # 1. Loop guard: strictly enforce hop_count <= 2 -> Human Review (NEVER General Physician)
    if hop_count >= 2:
        return {
            "fallback_triggered": True,
            "care_pathway": "human_review",
            "human_review_reason": "We could not match your request automatically and recommend speaking with our Care Desk.",
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
            "transition_reason": "hop_count_limit_reached",
            "last_user_message": user_input,
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_loop_guard",
            "reroute_reason": None,
        }

    # 2. Deterministic Domain Guard BEFORE any LLM call
    domain_res = validate_domain(
        user_input,
        active_stage=prev_stage,
        has_active_doctors=bool(retrieved_doctors),
        has_chief_complaint=bool(prev_complaint),
    )
    if not domain_res.allowed:
        return {
            "domain_allowed": False,
            "domain_category": domain_res.category,
            "conversational_intent": "UNRELATED_QUERY",
            "intent": "Out-of-scope",
            "care_pathway": "domain_restrict",
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "DOMAIN_RESTRICTED",
            "response_type": "domain_restriction",
            "transition_reason": f"domain_guard:{domain_res.category}",
            "last_user_message": user_input,
            "mcp_server_used": "none",
            "doctor_switch_requested": False,
            "fallback_triggered": False,
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "final_response": domain_res.canned_response
            or build_out_of_scope_response(domain_res.category, user_input),
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_domain_guard",
        }

    # 3. Direct request to speak with hospital staff -> Human Care Desk handoff
    if _HUMAN_STAFF_RE.search(user_input):
        return {
            "domain_allowed": True,
            "conversational_intent": "REQUEST_HUMAN_ASSISTANCE",
            "care_pathway": "human_review",
            "human_review_reason": "Patient requested direct assistance from hospital staff.",
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
            "transition_reason": "explicit_staff_handoff",
            "last_user_message": user_input,
            "fallback_triggered": True,
            "mcp_server_used": "none",
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_staff_handoff",
        }

    # 3.5 Fresh greeting / polite closing fast-path (avoids redundant structured LLM + MCP metadata calls)
    if (
        domain_res.category == "GREETING_SMALLTALK"
        and prev_stage in {"INITIAL", "GREETING", "COMPLAINT_UNDERSTANDING", "COMPLETED", "DOMAIN_RESTRICTED"}
        and not prev_complaint
        and not retrieved_doctors
        and not reroute_reason
    ):
        return {
            "domain_allowed": True,
            "domain_category": "GREETING_SMALLTALK",
            "conversational_intent": "GREETING",
            "intent": "Non-medical",
            "care_pathway": "greeting",
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "GREETING",
            "response_type": "conversational",
            "transition_reason": "fresh_greeting_fastpath",
            "last_user_message": user_input,
            "mcp_server_used": "none",
            "doctor_switch_requested": False,
            "fallback_triggered": False,
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_greeting_fastpath",
        }

    # 4. Complaint-change / active-doctor continuation check
    complaint_changed_heuristic = _detect_complaint_change(user_input, prev_complaint)
    is_cont, wants_switch = _is_continuation(
        state, user_input, retrieved_doctors, reroute_reason, complaint_changed_heuristic
    )
    if is_cont:
        if wants_switch:
            cont_intent = "REQUEST_DIFFERENT_DOCTOR"
        elif _CANCEL_BOOKING_RE.search(user_input):
            cont_intent = "CANCEL_APPOINTMENT"
        elif _BEST_DOCTOR_RE.search(user_input):
            cont_intent = "REQUEST_BEST_DOCTOR"
        elif state.get("pending_field"):
            cont_intent = "ANSWER_TO_PENDING_QUESTION"
        else:
            cont_intent = "REQUEST_APPOINTMENT"
        return {
            "domain_allowed": True,
            "conversational_intent": cont_intent,
            "doctor_switch_requested": wants_switch,
            "fallback_triggered": False,
            "prev_workflow_stage": prev_stage,
            "care_pathway": "doctor_switch" if wants_switch else "appointment_intake",
            "direct_question_topic": None,
            "pending_field": state.get("pending_field"),
            "pending_question": state.get("pending_question"),
            "workflow_stage": (
                "APPOINTMENT_SELECTION"
                if wants_switch
                else "PATIENT_DETAILS_COLLECTION"
            ),
            "transition_reason": "doctor_switch" if wants_switch else "active_booking_intake",
            "last_user_message": user_input,
            "show_doctors_in_response": wants_switch,
            "show_guidance_in_response": False,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_switch" if wants_switch else "agent1_intake",
        }

    # 5. Query live supported specialties & primary-care issues via MCP (safe cached lookup)
    supported_specialties: list[str] = list(_CANONICAL_SUPPORTED_SPECIALTIES)
    supported_issues: list[str] = []
    if mcp_client is not None:
        try:
            spec_meta = await mcp_client.list_supported_specialties()
            if spec_meta.get("specialties"):
                supported_specialties = list(spec_meta["specialties"])
        except MCPServiceError:
            pass
        try:
            issue_meta = await mcp_client.list_supported_issues()
            if issue_meta.get("issues"):
                supported_issues = list(issue_meta["issues"])
        except MCPServiceError:
            pass
    supported_set = set(supported_specialties)

    # 6. Structured Multi-Turn LLM Clinical Understanding
    safe_user_input = redact_pii(user_input)
    history_text = _format_recent_history(state)
    reroute_note = (
        f"\nREROUTE NOTE: Primary-care lookup did not match ({reroute_reason}). "
        "Re-evaluate whether a specialist department fits or human Care Desk review is safer; "
        "do NOT send back to primary care."
        if reroute_reason
        else ""
    )

    system_msg = _CLINICAL_ASSESSMENT_PROMPT.format(
        supported_specialties=", ".join(supported_specialties),
        supported_issues=", ".join(supported_issues) if supported_issues else "Fever, Headache, Common Cold, Cough, Sore Throat, Body Ache, Seasonal Flu, Mild Gastritis / Acidity, Fatigue, Allergic Rhinitis",
    )
    prompt_stage_label = (
        "INITIAL (previous turn was out-of-scope; evaluate the LATEST patient message freshly on its own merits)"
        if prev_stage == "DOMAIN_RESTRICTED"
        else prev_stage
    )
    user_payload = (
        f"Current Workflow State: {prompt_stage_label}\n"
        f"Pending Clinical Question Asked Previously: {prev_pending_clinical_q or 'None'}\n"
        f"Previously Asked Safety Topics: {safety_questions_asked or 'None'}\n"
        f"Previously Recorded Safety Q&A: {safety_answers or 'None'}\n"
        f"Unresolved Prior Requests: {pending_requests or 'None'}\n"
        f"Current Patient Preference: {prev_preference or 'none'}\n"
        f"Previously Shown Doctors ({len(retrieved_doctors)}): {state.get('speciality_or_issue') or 'None'}\n"
        f"Safety Warning Signs Cleared: {prev_safety_screened}\n"
        f"Structured Clinical Profile Collected So Far:\n{prev_profile or 'None'}\n\n"
        f"Recent Conversation:\n{history_text}\n\n"
        f"Latest Patient Message:\n{safe_user_input}"
        f"{reroute_note}"
    )

    try:
        try:
            res = await llm_provider.ainvoke_structured(
                ClinicalAssessment,
                [SystemMessage(content=system_msg), HumanMessage(content=user_payload)],
            )
        except Exception as first_exc:
            logging.getLogger("aegis.orchestrator").warning(
                "Primary ClinicalAssessment structured call failed (%s: %s); retrying once",
                type(first_exc).__name__,
                first_exc,
            )
            import asyncio
            await asyncio.sleep(0.5)
            res = await llm_provider.ainvoke_structured(
                ClinicalAssessment,
                [SystemMessage(content=system_msg), HumanMessage(content=user_payload)],
            )
        assessment: ClinicalAssessment = res.value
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
    except Exception as exc:
        logging.getLogger("aegis.orchestrator").warning(
            "ClinicalAssessment failed permanently (%s: %s); falling back safely",
            type(exc).__name__,
            exc,
        )
        # Critical Rule #8 & #13: NEVER fall back to General Physicians on LLM error or malformed output!
        # Only route cleanly if user explicitly named a supported specialty; else Human Care Desk review.
        explicit_spec = None
        for syn, canonical in _SPECIALTY_SYNONYMS.items():
            if re.search(rf"\b{re.escape(syn)}\b", user_input, re.I) and canonical in supported_set:
                explicit_spec = canonical
                break
        if explicit_spec:
            return {
                "domain_allowed": True,
                "intent": "Specialised",
                "care_pathway": "specialist",
                "target_specialties": [explicit_spec],
                "unsupported_specialties": [],
                "workflow_stage": "DOCTOR_DISCOVERY",
                "next_route": "agent2a_specialist",
                "agent_route": "agent1_explicit_spec_recovery->agent2a_specialist",
                "reroute_reason": None,
            }
        return {
            "domain_allowed": True,
            "fallback_triggered": True,
            "care_pathway": "human_review",
            "human_review_reason": "Our automated triage service is temporarily unable to classify your request safely.",
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
            "retrieved_doctors": [],
            "guidance_steps": [],
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_llm_failure_human_review",
        }

    # 7. Secondary LLM Domain Restriction Check (never let LLM override verified healthcare/hospital ops)
    if (not assessment.domain_in_scope) or assessment.intent_category == "out_of_scope":
        if domain_res.category == "HOSPITAL_OPERATIONS":
            assessment.domain_in_scope = True
            assessment.domain_category = "HOSPITAL_OPERATIONS"
            assessment.intent_category = "hospital_info"
            assessment.conversational_intent = "GENERAL_HOSPITAL_QUESTION"
            assessment.next_workflow_action = "answer_question"
            assessment.direct_question_to_answer = safe_user_input
        elif domain_res.category in {"HUMAN_HEALTHCARE", "APPOINTMENT"}:
            assessment.domain_in_scope = True
            assessment.domain_category = domain_res.category
            if assessment.intent_category == "out_of_scope":
                assessment.intent_category = (
                    "direct_doctor_request"
                    if _DIRECT_DOCTOR_REQ_RE.search(user_input)
                    else "insufficient_information"
                )
        else:
            cat = assessment.domain_category
            mapped_cat = cat if cat in {"VETERINARY", "PROGRAMMING_TECH", "ADVERSARIAL"} else "GENERAL_KNOWLEDGE"
            return {
                "domain_allowed": False,
                "domain_category": mapped_cat,
                "intent": "Out-of-scope",
                "care_pathway": "domain_restrict",
                "workflow_stage": "DOMAIN_RESTRICTED",
                "response_type": "domain_restriction",
                "mcp_server_used": "none",
                "doctor_switch_requested": False,
                "fallback_triggered": False,
                "retrieved_doctors": [],
                "guidance_steps": [],
                "selected_doctor": None,
                "final_response": build_out_of_scope_response(mapped_cat, user_input),
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_domain_guard_llm",
                **telemetry,
            }

    # 8. Deterministic Clinical Safety Policy Engine Validation (prevents BOTH over-escalation & under-escalation)
    explicit_gp_in_text = bool(_EXPLICIT_GP_PREF_RE.search(user_input))
    raw_llm_pref = assessment.patient_pathway_preference
    if raw_llm_pref == "general_physician" and not explicit_gp_in_text:
        raw_llm_pref = "none"
    pref_update = raw_llm_pref if raw_llm_pref != "none" else prev_preference

    in_safety_followup = (
        prev_stage == "SAFETY_ASSESSMENT"
        or (prev_stage == "FOLLOW_UP_REQUIRED" and bool(safety_questions_asked))
    )
    deterministic_safety_clearance = (
        in_safety_followup
        and not assessment.emergency_escalation_required
        and (
            bool(_SAFETY_CLEARANCE_REPLY_RE.match(user_input))
            or bool(_SAFETY_CLEARANCE_PHRASE_RE.search(user_input))
        )
    )
    newly_cleared_safety = bool(
        assessment.safety_warning_signs_cleared or deterministic_safety_clearance
    )
    reiterated_gp_after_safety = (
        prev_stage == "SAFETY_ASSESSMENT"
        and prev_preference == "general_physician"
        and assessment.patient_pathway_preference == "general_physician"
    )
    active_doctor_new_redflag = bool(
        retrieved_doctors and assessment.requires_urgent_safety_screening
    )
    safety_screened_now = (
        False
        if active_doctor_new_redflag
        else (prev_safety_screened or newly_cleared_safety or reiterated_gp_after_safety)
    )

    is_specific_surgical_req = bool(
        _AMBIGUOUS_SURGERY_RE.search(user_input)
        and _SPECIFIC_SURGERY_BODY_RE.search(user_input)
    )
    prev_was_service_clarification = bool(
        prev_complaint
        and _AMBIGUOUS_SURGERY_RE.search(prev_complaint)
        and not _SPECIFIC_SURGERY_BODY_RE.search(prev_complaint)
        and _symptom_group(user_input) is not None
    )
    reset_intake = bool(
        complaint_changed_heuristic
        or assessment.complaint_changed
        or prev_was_service_clarification
        or (is_specific_surgical_req and bool(prev_complaint))
        or state.get("booking_confirmed")
    )
    if reset_intake:
        intake_turns = 0
        retrieved_doctors = []
        safety_questions_asked = []
        safety_answers = []
        safety_screened_now = bool(newly_cleared_safety)
        pref_update = (
            raw_llm_pref
            if raw_llm_pref != "none"
            else None
        )

    # Record answered pending safety/clinical Q&A without discarding prior entries
    if prev_pending_clinical_q and prev_stage in {"SAFETY_ASSESSMENT", "FOLLOW_UP_REQUIRED"} and user_input:
        safety_answers = [
            *safety_answers[-7:],
            {
                "question": str(prev_pending_clinical_q)[:160],
                "answer": safe_user_input[:160],
            },
        ]

    # Track unresolved prior requests across topic changes (e.g., "surgeon appointment")
    updated_pending_requests = list(pending_requests)
    if assessment.secondary_request_to_remember:
        rem = " ".join(str(assessment.secondary_request_to_remember).split())
        if rem and rem.lower() not in {r.lower() for r in updated_pending_requests}:
            updated_pending_requests.append(rem)
    is_bare_surgical_req = (
        bool(_AMBIGUOUS_SURGERY_RE.search(user_input))
        and not is_specific_surgical_req
        and not assessment.possible_specialties
    ) or (
        bool(assessment.ambiguous_service_request)
        and not prev_complaint
        and not retrieved_doctors
        and not safety_questions_asked
        and _symptom_group(user_input) is None
        and not assessment.primary_complaint
        and not assessment.active_symptoms
    )
    if is_bare_surgical_req:
        if "surgeon appointment" not in {r.lower() for r in updated_pending_requests}:
            updated_pending_requests.append("surgeon appointment")
    elif is_specific_surgical_req:
        updated_pending_requests = [
            r for r in updated_pending_requests if "surgeon" not in r.lower()
        ]

    merged_profile = _merge_clinical_profile(
        prev_profile,
        assessment,
        reset=reset_intake,
        user_input=user_input,
        prev_pending_q=prev_pending_clinical_q,
    )
    chief_complaint = merged_profile.get("primary_complaint") or prev_complaint or safe_user_input

    llm_emerg_flag = bool(
        assessment.emergency_escalation_required
        or assessment.urgency_level == "emergency"
        or assessment.next_workflow_action == "emergency_escalate"
    )
    policy_dec = evaluate_clinical_policy(
        active_symptoms=merged_profile.get("active_symptoms") or [],
        denied_symptoms=merged_profile.get("denied_symptoms") or [],
        historical_symptoms=merged_profile.get("historical_symptoms") or [],
        hypothetical_symptoms=merged_profile.get("hypothetical_symptoms") or [],
        reported_duration=merged_profile.get("reported_duration"),
        symptom_onset=merged_profile.get("symptom_onset"),
        reported_severity=merged_profile.get("reported_severity"),
        additional_information_required=assessment.additional_information_required,
        missing_information=assessment.missing_information,
        clinical_uncertainties=assessment.clinical_uncertainties,
        llm_emergency_flag=llm_emerg_flag,
        requires_urgent_screening=_needs_urgent_safety_screening(
            assessment, merged_profile, chief_complaint, user_input
        ),
        safety_screened=safety_screened_now,
        safety_warning_signs_cleared=newly_cleared_safety,
        patient_preference=pref_update if pref_update != "none" else None,
        user_input=user_input,
        temperature_value=merged_profile.get("temperature_value"),
        temperature_unit=merged_profile.get("temperature_unit"),
        weakness_type=merged_profile.get("weakness_type"),
        safety_questions_asked=safety_questions_asked,
    )

    is_pure_info_question = (
        assessment.conversational_intent
        in {
            "ASK_CLARIFICATION",
            "REQUEST_DOCTOR_EXPLANATION",
            "GENERAL_HOSPITAL_QUESTION",
        }
        or (
            assessment.next_workflow_action == "answer_question"
            and not (prev_stage == "SAFETY_ASSESSMENT" and safety_screened_now)
        )
    ) and not llm_emerg_flag and not detect_emergency(user_input)

    if policy_dec.disposition == "EMERGENCY" and not is_pure_info_question:
        emerg_update = build_emergency_state_update(
            policy_dec.emergency_category
            or assessment.emergency_reason
            or "Urgent Clinical Warning Sign"
        )
        return {
            **emerg_update,
            **telemetry,
            "conversational_intent": "EMERGENCY_INDICATOR",
            "prev_workflow_stage": prev_stage,
            "care_disposition": "EMERGENCY",
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "transition_reason": f"policy_emergency:{policy_dec.emergency_category or 'red_flag'}",
            "last_user_message": user_input,
            "agent_route": "agent1_policy_emergency_escalation",
        }

    # 9. Patient explicitly requested human hospital staff
    if re.search(r"\bAPT-[A-Z0-9-]{6,24}\b", user_input, re.I) and not assessment.wants_human_staff:
        return {
            "domain_allowed": True,
            "care_pathway": "direct_answer",
            "conversational_intent": assessment.conversational_intent,
            "direct_question_topic": safe_user_input,
            "workflow_stage": "COMPLAINT_UNDERSTANDING",
            "response_type": "conversational",
            "fallback_triggered": False,
            "transition_reason": "direct_answer:appointment_id_tool",
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": assessment.classification_confidence,
            "safety_questions_asked": safety_questions_asked,
            "safety_answers": safety_answers,
            "pending_requests": updated_pending_requests,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_direct_answer->agent3_coordinator",
            **telemetry,
        }

    # 9.2 Ambiguous surgical / provider requests MUST clarify body part or condition instead of Care Desk dump
    if is_bare_surgical_req and not assessment.wants_human_staff:
        q_surg = (
            assessment.follow_up_questions[0]
            if assessment.follow_up_questions
            else "Certainly. Which condition or body part do you need surgery for?"
        )
        return {
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": "NEEDS_MORE_INFORMATION",
            "policy_rationale": "Clarifying surgical specialty before checking hospital departments.",
            "conversational_intent": "ASK_CLARIFICATION",
            "intent": "Specialised",
            "care_pathway": "clarification",
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": float(assessment.classification_confidence),
            "confidence_band": "MEDIUM",
            "chief_complaint": chief_complaint,
            "followup_question": q_surg,
            "pending_clinical_question": q_surg,
            "safety_questions_asked": safety_questions_asked,
            "safety_answers": safety_answers,
            "pending_requests": updated_pending_requests,
            "intake_turn_count": intake_turns + 1,
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "FOLLOW_UP_REQUIRED",
            "response_type": "clarification",
            "transition_reason": "clarify_ambiguous_service_request",
            "last_user_message": user_input,
            "mcp_server_used": "none",
            "doctor_switch_requested": False,
            "fallback_triggered": False,
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "rejected_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_service_clarification->agent3_coordinator",
            **telemetry,
        }

    if assessment.wants_human_staff or (
        assessment.next_workflow_action == "human_review"
        and not _AMBIGUOUS_SURGERY_RE.search(user_input)
        and policy_dec.disposition != "URGENT_CLINICAL_ASSESSMENT"
    ):
        return {
            "domain_allowed": True,
            "care_pathway": "human_review",
            "human_review_reason": assessment.recommendation_rationale
            or "Further review by our hospital care team is recommended.",
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": assessment.classification_confidence,
            "safety_questions_asked": safety_questions_asked,
            "safety_answers": safety_answers,
            "pending_requests": updated_pending_requests,
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
            "fallback_triggered": True,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_human_review",
            **telemetry,
        }

    # 10. Direct Question / Clarification / Hospital Info (must run EVEN if retrieved_doctors exists!)
    is_question_intent = assessment.conversational_intent in {
        "ASK_CLARIFICATION",
        "REQUEST_DOCTOR_EXPLANATION",
        "GENERAL_HOSPITAL_QUESTION",
    } or (
        assessment.next_workflow_action == "answer_question"
        and not (prev_stage == "SAFETY_ASSESSMENT" and safety_screened_now)
    )

    if (is_question_intent and not _DIRECT_DOCTOR_REQ_RE.search(user_input)) or (
        (
            assessment.intent_category == "hospital_info"
            or assessment.next_workflow_action == "hospital_info"
        )
        and not (prev_stage == "SAFETY_ASSESSMENT" and safety_screened_now)
        and not _DIRECT_DOCTOR_REQ_RE.search(user_input)
        and raw_llm_pref == "none"
    ):
        resp_kind = (
            "explanation"
            if assessment.conversational_intent
            in {"ASK_CLARIFICATION", "REQUEST_DOCTOR_EXPLANATION"}
            else "conversational"
        )
        preserving_draft = (
            prev_stage in _BOOKING_ACTIVE_STAGES or bool(state.get("pending_field"))
        ) and not state.get("booking_confirmed")
        return {
            "domain_allowed": True,
            "domain_category": "HOSPITAL_OPERATIONS",
            "conversational_intent": assessment.conversational_intent,
            "safety_screened": safety_screened_now,
            "patient_preference": pref_update,
            "intent": "Non-medical",
            "care_pathway": "direct_answer",
            "direct_question_topic": assessment.direct_question_to_answer or safe_user_input,
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": assessment.classification_confidence,
            "safety_questions_asked": safety_questions_asked,
            "safety_answers": safety_answers,
            "pending_requests": updated_pending_requests,
            "prev_workflow_stage": prev_stage,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale or "Hospital operational or clarification response.",
            "workflow_stage": (
                "PATIENT_DETAILS_COLLECTION"
                if preserving_draft
                else (
                    "COMPLAINT_UNDERSTANDING"
                    if resp_kind == "conversational"
                    else "CARE_COORDINATION"
                )
            ),
            "response_type": resp_kind,
            "transition_reason": f"direct_answer:{assessment.conversational_intent}",
            "last_user_message": user_input,
            "mcp_server_used": "none",
            "doctor_switch_requested": False,
            "fallback_triggered": False,
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "reroute_reason": None,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_direct_answer->agent3_coordinator",
            **telemetry,
        }

    # 10.5 Reconcile complaint-change reset & policy-mandated NEEDS_MORE_INFORMATION / SAFETY_ASSESSMENT
    if reset_intake:
        updated_asked = []
        updated_answers = []
    else:
        updated_asked = list(safety_questions_asked)
        updated_answers = list(safety_answers)

    reset_roster_fields: dict[str, Any] = (
        {
            "retrieved_doctors": [],
            "rejected_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "selected_doctor_id": None,
            "pending_field": None,
            "pending_question": None,
            "pending_clinical_question": None,
            "extracted_field": None,
            "appointment_draft_status": "NONE",
            "unsupported_specialties": [],
            "target_specialties": [],
            "booking_confirmed": False,
            "appointment_id": None,
        }
        if reset_intake
        else {}
    )

    if (
        policy_dec.disposition == "NEEDS_MORE_INFORMATION"
        and policy_dec.requires_safety_screening_ui
        and not safety_screened_now
    ):
        return {
            "domain_allowed": True,
            "emergency_flag": False,
            "emergency_category": None,
            "conversational_intent": assessment.conversational_intent,
            "patient_preference": pref_update,
            "safety_screened": False,
            "safety_urgency": "urgent",
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "intent": "Specialised",
            "care_pathway": "safety_screening",
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": float(assessment.classification_confidence),
            "chief_complaint": chief_complaint,
            "safety_questions_asked": updated_asked,
            "safety_answers": updated_answers,
            "pending_requests": updated_pending_requests,
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "SAFETY_ASSESSMENT",
            "response_type": "safety_check",
            "transition_reason": "urgent_clinical_safety_screening",
            "last_user_message": user_input,
            "mcp_server_used": "none",
            "fallback_triggered": False,
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_safety_screening->agent3_coordinator",
            **telemetry,
        }

    # Policy-mandated safety combination screening (e.g. Headache + Fever, fever + 102 unit/red-flags, or unclear weakness)
    if (
        policy_dec.disposition == "NEEDS_MORE_INFORMATION"
        and policy_dec.recommended_questions
    ):
        if assessment.refuses_followup or _REFUSES_FOLLOWUP_RE.search(user_input):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "conversational_intent": assessment.conversational_intent,
                "care_disposition": "NEEDS_MORE_INFORMATION",
                "policy_rationale": policy_dec.rationale,
                "policy_override": policy_dec.policy_override,
                "fallback_triggered": True,
                "care_pathway": "human_review",
                "human_review_reason": "Because safety screening questions could not be completed, speaking with our Care Desk ensures safe coordination.",
                "clinical_profile": merged_profile,
                "clinical_assessment": assessment.model_dump(),
                "classification_confidence": float(assessment.classification_confidence),
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "HANDOFF_REQUIRED",
                "response_type": "operational_error",
                "transition_reason": "policy_safety_followup_refused_human_review",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "retrieved_doctors": [],
                "guidance_steps": [],
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_policy_refuse_human_review",
                **reset_roster_fields,
                **telemetry,
            }
        new_safety_topics = [
            f for f in policy_dec.missing_safety_fields if f not in updated_asked
        ]
        if (new_safety_topics and len(updated_asked) < 4) or (
            intake_turns < settings.max_intake_followup_turns
        ):
            for f in policy_dec.missing_safety_fields:
                if f not in updated_asked:
                    updated_asked.append(f)
            policy_q = policy_dec.recommended_questions[0]
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "emergency_category": None,
                "conversational_intent": assessment.conversational_intent,
                "patient_preference": pref_update,
                "safety_screened": safety_screened_now,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "policy_override": policy_dec.policy_override,
                "intent": "General",
                "care_pathway": "clarification",
                "clinical_profile": merged_profile,
                "clinical_assessment": assessment.model_dump(),
                "classification_confidence": float(assessment.classification_confidence),
                "confidence_band": "MEDIUM",
                "chief_complaint": chief_complaint,
                "followup_question": policy_q,
                "pending_clinical_question": policy_q,
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "intake_turn_count": intake_turns + 1,
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "FOLLOW_UP_REQUIRED",
                "response_type": "clarification",
                "transition_reason": "policy_missing_safety_fields",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "doctor_switch_requested": False,
                "fallback_triggered": False,
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "reroute_reason": None,
                "retrieved_doctors": [],
                "rejected_doctors": [],
                "guidance_steps": [],
                "selected_doctor": None,
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_policy_safety_followup",
                **telemetry,
            }

    # 11.2 Doctor switch via semantic intent ("show me different doctors")
    if (
        (
            assessment.conversational_intent == "REQUEST_DIFFERENT_DOCTOR"
            or assessment.next_workflow_action == "switch_doctor"
        )
        and retrieved_doctors
        and not reset_intake
    ):
        return {
            "domain_allowed": True,
            "conversational_intent": "REQUEST_DIFFERENT_DOCTOR",
            "patient_preference": pref_update,
            "safety_screened": safety_screened_now,
            "doctor_switch_requested": True,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "fallback_triggered": False,
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "APPOINTMENT_SELECTION",
            "transition_reason": "llm_doctor_switch",
            "last_user_message": user_input,
            "show_doctors_in_response": True,
            "show_guidance_in_response": False,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_switch",
            **telemetry,
        }

    # 11.4 Patient rejected specialist without choosing an alternative yet
    if (
        assessment.patient_pathway_preference == "reject_specialist"
        and assessment.conversational_intent != "REQUEST_GENERAL_PHYSICIAN"
    ):
        return {
            "domain_allowed": True,
            "conversational_intent": "CARE_PATHWAY_PREFERENCE",
            "patient_preference": "reject_specialist",
            "safety_screened": safety_screened_now,
            "intent": "General",
            "care_pathway": "preference_clarification",
            "care_disposition": "NEEDS_MORE_INFORMATION",
            "policy_rationale": policy_dec.rationale,
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "chief_complaint": chief_complaint,
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "WAITING_FOR_PATIENT_PREFERENCE",
            "response_type": "clarification",
            "transition_reason": "specialist_rejected_clarify_preference",
            "last_user_message": user_input,
            "mcp_server_used": "none",
            "fallback_triggered": False,
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_preference_clarify->agent3_coordinator",
            **telemetry,
        }

    # 11.6 Explicit Patient Preference Override for General Physician (runs BEFORE Case A specialist!)
    gp_requested_now = (
        (
            explicit_gp_in_text
            and (
                assessment.conversational_intent == "REQUEST_GENERAL_PHYSICIAN"
                or assessment.patient_pathway_preference == "general_physician"
            )
        )
        or (
            prev_stage == "SAFETY_ASSESSMENT"
            and safety_screened_now
            and prev_preference == "general_physician"
        )
    )
    if gp_requested_now and not assessment.emergency_escalation_required:
        # Guard against repeating identical GP discovery on exact duplicate message
        if (
            last_doctor_pathway == "primary_care"
            and retrieved_doctors
            and user_input.strip().lower() == last_user_msg.lower()
            and assessment.conversational_intent != "REQUEST_ALL_DOCTORS"
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
                "patient_preference": "general_physician",
                "safety_screened": safety_screened_now,
                "clinical_profile": merged_profile,
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "care_pathway": "direct_answer",
                "direct_question_topic": "Confirm existing General Physician options",
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "WAITING_FOR_DOCTOR_SELECTION",
                "response_type": "conversational",
                "transition_reason": "duplicate_message_no_retrigger",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_duplicate_guard->agent3_coordinator",
                **telemetry,
            }

        return {
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "conversational_intent": "REQUEST_GENERAL_PHYSICIAN",
            "patient_preference": "general_physician",
            "safety_screened": safety_screened_now,
            "intent": "General",
            "care_pathway": "primary_care",
            "target_specialties": [],
            "unsupported_specialties": [],
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": float(assessment.classification_confidence),
            "confidence_band": "HIGH",
            "chief_complaint": chief_complaint,
            "safety_questions_asked": updated_asked,
            "safety_answers": updated_answers,
            "pending_requests": updated_pending_requests,
            "pending_clinical_question": None,
            "recommendation_rationale": assessment.recommendation_rationale
            or "connecting you with a verified General Physician for an initial assessment.",
            "intake_turn_count": intake_turns,
            "direct_doctor_request": True,
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "DOCTOR_DISCOVERY",
            "transition_reason": "patient_preference_general_physician",
            "last_user_message": user_input,
            "doctor_switch_requested": False,
            "fallback_triggered": False,
            "reroute_reason": None,
            "retrieved_doctors": [],
            "rejected_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "next_route": "agent2b_general",
            "agent_route": "agent1_gp_preference->agent2b_general",
            **telemetry,
        }

    # 12. Direct lookup for a specifically named doctor (e.g., "I want Dr. Aarav Sharma")
    if assessment.requested_doctor_name and mcp_client is not None:
        try:
            verified_doc = await mcp_client.verify_doctor_exists(assessment.requested_doctor_name)
        except MCPServiceError:
            verified_doc = None
        if verified_doc:
            doc_spec = verified_doc["speciality_or_issue"]
            doc_care = verified_doc["care_type"]
            doc_list = [
                {
                    "doctor_name": verified_doc["doctor_name"],
                    "speciality_name": doc_spec if doc_care == "Specialised" else None,
                    "issue_name": doc_spec if doc_care == "General" else None,
                }
            ]
            # Also retrieve full matching specialty roster so patient isn't limited to 1 card
            guidance_steps: list[str] = []
            try:
                if doc_care == "Specialised":
                    full_res = await mcp_client.get_specialists_and_guidance(doc_spec)
                    doc_list = full_res.get("doctors") or doc_list
                    guidance_steps = full_res.get("guidance_steps") or []
                else:
                    full_res = await mcp_client.get_general_physicians(doc_spec)
                    doc_list = full_res.get("doctors") or doc_list
            except MCPServiceError:
                pass
            return {
                "domain_allowed": True,
                "intent": doc_care,
                "care_type": doc_care,
                "care_pathway": "specialist" if doc_care == "Specialised" else "primary_care",
                "speciality_or_issue": doc_spec,
                "mcp_server_used": "mcp_specialist_sql" if doc_care == "Specialised" else "mcp_general_excel",
                "retrieved_doctors": doc_list,
                "selected_doctor": verified_doc["doctor_name"],
                "guidance_steps": guidance_steps,
                "clinical_profile": merged_profile,
                "clinical_assessment": assessment.model_dump(),
                "classification_confidence": assessment.classification_confidence,
                "workflow_stage": "DOCTOR_DISCOVERY",
                "response_type": "doctor_results",
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_named_doctor->agent3_coordinator",
                **telemetry,
            }

    # 13. Normalize possible specialties against LIVE supported SQL departments
    supported_targets, unsupported_targets = _normalize_specialties(
        assessment.possible_specialties, supported_set
    )

    cleared_safety_proceed = bool(
        in_safety_followup
        and safety_screened_now
        and not assessment.wants_human_staff
    )
    if cleared_safety_proceed and not supported_targets and not unsupported_targets and pref_update != "general_physician":
        prev_targets = [s for s in (state.get("target_specialties") or []) if s in supported_set]
        if prev_targets:
            supported_targets = prev_targets
        else:
            grp_to_spec = {
                "neuro": "Neurology",
                "cardiac": "Cardiology",
                "ortho": "Orthopedics",
                "gastro": "Gastroenterology",
            }
            inferred_grp = _symptom_group(chief_complaint or prev_complaint or "")
            inferred_spec = grp_to_spec.get(inferred_grp or "")
            if inferred_spec and inferred_spec in supported_set:
                supported_targets = [inferred_spec]

    conf = float(assessment.classification_confidence)
    if conf >= settings.confidence_high_threshold:
        conf_band = "HIGH"
    elif conf >= settings.confidence_medium_threshold:
        conf_band = "MEDIUM"
    else:
        conf_band = "LOW"

    direct_req = bool(
        assessment.intent_category == "direct_doctor_request"
        or _DIRECT_DOCTOR_REQ_RE.search(user_input)
        or is_specific_surgical_req
    )
    if direct_req and not supported_targets and not unsupported_targets:
        for syn, canonical in _SPECIALTY_SYNONYMS.items():
            if re.search(rf"\b{re.escape(syn)}\b", user_input, re.I):
                if canonical in supported_set:
                    supported_targets = [canonical]
                else:
                    unsupported_targets = [canonical]
                break
    if is_specific_surgical_req and not supported_targets and not unsupported_targets:
        _surgical_body_map = (
            (r"\b(knee|joint|hip|shoulder|ankle|wrist|spine|back|bone|orthoped\w*)\b", "Orthopedics"),
            (r"\b(heart|cardiac|valve|bypass)\b", "Cardiology"),
            (r"\b(brain|neuro\w*)\b", "Neurology"),
            (r"\b(stomach|abdom\w*|gallbladder|hernia|appendix|gastro\w*)\b", "Gastroenterology"),
            (r"\b(plastic|cosmetic)\b", "Plastic Surgery"),
            (r"\b(eye|cataract|lasik)\b", "Ophthalmology"),
            (r"\b(ent|ear|nose|sinus)\b", "ENT"),
            (r"\b(dental|tooth|oral)\b", "Dentistry"),
            (r"\b(kidney|urolog\w*)\b", "Urology"),
            (r"\b(skin)\b", "Dermatology"),
            (r"\b(gynecolog\w*)\b", "Gynecology"),
        )
        for pat, canonical in _surgical_body_map:
            if re.search(pat, user_input, re.I):
                if canonical in supported_set:
                    supported_targets = [canonical]
                else:
                    unsupported_targets = [canonical]
                break
    refuses_followup = bool(
        assessment.refuses_followup or _REFUSES_FOLLOWUP_RE.search(user_input)
    )
    if assessment.wants_human_staff:
        refuses_followup = False

    # Note: If patient directly requests a doctor/specialty that is supported (e.g., "I need a cardiologist"),
    # or if the complaint clearly maps ONLY to an unsupported specialty (e.g., Dermatology),
    # do not stall unnecessarily with intake questions.
    explicit_supported_direct = direct_req and (
        bool(supported_targets) or bool(unsupported_targets) or bool(assessment.primary_care_issue)
    )
    only_unsupported_specialty = bool(unsupported_targets) and not supported_targets

    # Suppress redundant follow-up when policy already cleared ROUTINE_CARE and severity + duration are present.
    has_sev_and_dur = bool(merged_profile.get("reported_severity")) and bool(
        merged_profile.get("reported_duration")
    )
    redundant_sev_question = bool(assessment.follow_up_questions) and all(
        re.search(r"scale\s+of\s+1|1[-–]10|how\s+severe|severity|when\s+did", q, re.I)
        for q in assessment.follow_up_questions
    )
    already_sufficient_routine = (
        policy_dec.disposition == "ROUTINE_CARE"
        and has_sev_and_dur
        and (bool(assessment.primary_care_appropriate) or bool(supported_targets))
        and (not assessment.follow_up_questions or redundant_sev_question)
    )

    has_any_duration = bool(
        _clean_clinical_str(merged_profile.get("reported_duration"))
        or _clean_clinical_str(merged_profile.get("symptom_onset"))
    )
    has_any_severity = bool(_clean_clinical_str(merged_profile.get("reported_severity")))
    is_bare_vague_symptom = (
        not explicit_supported_direct
        and not only_unsupported_specialty
        and not refuses_followup
        and not cleared_safety_proceed
        and intake_turns == 0
        and not has_any_duration
        and not has_any_severity
        and not supported_targets
        and len(merged_profile.get("active_symptoms") or []) <= 1
        and assessment.intent_category not in {"hospital_info", "out_of_scope", "direct_doctor_request"}
        and pref_update in {None, "none"}
    )

    has_fever_active = (
        "fever" in " ".join(str(s).lower() for s in (merged_profile.get("active_symptoms") or []))
        and not any("fever" in str(d).lower() for d in (merged_profile.get("denied_symptoms") or []))
    )
    is_fever_missing_temp = (
        has_fever_active
        and has_any_duration
        and not merged_profile.get("temperature_value")
        and not has_any_severity
        and "temperature_and_associated" not in updated_asked
        and not explicit_supported_direct
        and not refuses_followup
        and not cleared_safety_proceed
        and intake_turns < 2
        and pref_update in {None, "none"}
    )

    need_more_info = is_bare_vague_symptom or is_fever_missing_temp or (
        not explicit_supported_direct
        and not only_unsupported_specialty
        and not already_sufficient_routine
        and not cleared_safety_proceed
        and not reroute_reason
        and (
            assessment.additional_information_required
            or assessment.intent_category == "insufficient_information"
            or conf_band == "LOW"
            or (
                conf_band == "MEDIUM"
                and assessment.next_workflow_action == "ask_followup"
            )
        )
    )

    if need_more_info:
        if refuses_followup:
            # Proceed only if a clear, defensible specialty or primary-care pathway exists (not LOW uncertain)
            if not (supported_targets or unsupported_targets or (assessment.primary_care_appropriate and conf_band != "LOW")):
                return {
                    "domain_allowed": True,
                    "emergency_flag": False,
                    "care_disposition": "NEEDS_MORE_INFORMATION",
                    "policy_rationale": policy_dec.rationale,
                    "policy_override": policy_dec.policy_override,
                    "fallback_triggered": True,
                    "care_pathway": "human_review",
                    "human_review_reason": "Because symptoms remain unclear without additional context, speaking directly with our Care Desk ensures safe guidance.",
                    "clinical_profile": merged_profile,
                    "clinical_assessment": assessment.model_dump(),
                    "classification_confidence": conf,
                    "confidence_band": conf_band,
                    "safety_questions_asked": updated_asked,
                    "safety_answers": updated_answers,
                    "pending_requests": updated_pending_requests,
                    "workflow_stage": "HANDOFF_REQUIRED",
                    "response_type": "operational_error",
                    "retrieved_doctors": [],
                    "guidance_steps": [],
                    "next_route": "agent3_coordinator",
                    "agent_route": "agent1_refuse_low_conf_human_review",
                    **reset_roster_fields,
                    **telemetry,
                }
        else:
            if intake_turns < settings.max_intake_followup_turns or is_fever_missing_temp:
                followup_q: str | None
                if is_fever_missing_temp:
                    followup_q = "Have you measured your temperature, and do you have any other symptoms like cough, weakness, or body ache?"
                    if "temperature_and_associated" not in updated_asked:
                        updated_asked.append("temperature_and_associated")
                else:
                    followup_q = (
                        assessment.follow_up_questions[0]
                        if assessment.follow_up_questions
                        else None
                    )
                    if (
                        prev_was_service_clarification
                        and followup_q
                        and _AMBIGUOUS_SURGERY_RE.search(followup_q)
                    ):
                        followup_q = None
                return {
                    "domain_allowed": True,
                    "emergency_flag": False,
                    "care_disposition": "NEEDS_MORE_INFORMATION",
                    "policy_rationale": policy_dec.rationale,
                    "policy_override": policy_dec.policy_override,
                    "conversational_intent": assessment.conversational_intent,
                    "intent": "Specialised" if supported_targets else ("General" if assessment.primary_care_appropriate else "Non-medical"),
                    "care_pathway": "clarification",
                    "target_specialties": supported_targets,
                    "unsupported_specialties": unsupported_targets,
                    "clinical_profile": merged_profile,
                    "clinical_assessment": assessment.model_dump(),
                    "classification_confidence": conf,
                    "confidence_band": conf_band,
                    "chief_complaint": chief_complaint,
                    "followup_question": followup_q,
                    "pending_clinical_question": followup_q,
                    "safety_questions_asked": updated_asked,
                    "safety_answers": updated_answers,
                    "pending_requests": updated_pending_requests,
                    "recommendation_rationale": assessment.recommendation_rationale,
                    "intake_turn_count": intake_turns + 1,
                    "direct_doctor_request": direct_req,
                    "prev_workflow_stage": prev_stage,
                    "workflow_stage": "FOLLOW_UP_REQUIRED",
                    "response_type": "clarification",
                    "transition_reason": "collect_missing_clinical_context",
                    "last_user_message": user_input,
                    "mcp_server_used": "none",
                    "doctor_switch_requested": False,
                    "fallback_triggered": False,
                    "show_doctors_in_response": False,
                    "show_guidance_in_response": False,
                    "reroute_reason": None,
                    "retrieved_doctors": [],
                    "rejected_doctors": [],
                    "guidance_steps": [],
                    "selected_doctor": None,
                    "next_route": "agent3_coordinator",
                    "agent_route": "agent1->intake_followup",
                    **telemetry,
                }
            # Max follow-up turns exhausted & STILL low confidence / insufficient info -> Human Review (NEVER General Physician!)
            if conf_band == "LOW" or assessment.intent_category == "insufficient_information":
                return {
                    "domain_allowed": True,
                    "emergency_flag": False,
                    "care_disposition": "NEEDS_MORE_INFORMATION",
                    "policy_rationale": policy_dec.rationale,
                    "policy_override": policy_dec.policy_override,
                    "conversational_intent": assessment.conversational_intent,
                    "fallback_triggered": True,
                    "care_pathway": "human_review",
                    "human_review_reason": "After gathering your initial responses, a brief phone review with our Care Desk is the safest next step to direct your care accurately.",
                    "clinical_profile": merged_profile,
                    "clinical_assessment": assessment.model_dump(),
                    "classification_confidence": conf,
                    "confidence_band": conf_band,
                    "chief_complaint": chief_complaint,
                    "prev_workflow_stage": prev_stage,
                    "workflow_stage": "HANDOFF_REQUIRED",
                    "response_type": "operational_error",
                    "transition_reason": "max_intake_turns_human_review",
                    "last_user_message": user_input,
                    "show_doctors_in_response": False,
                    "show_guidance_in_response": False,
                    "retrieved_doctors": [],
                    "guidance_steps": [],
                    "next_route": "agent3_coordinator",
                    "agent_route": "agent1_max_turns_human_review",
                    **telemetry,
                }

    # 14. Validated Care Pathway Dispatch (NEVER silently substituting General Physician!)
    if reroute_reason and not supported_targets and not unsupported_targets:
        return {
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "fallback_triggered": True,
            "care_pathway": "human_review",
            "human_review_reason": f"We could not match a verified department automatically ({reroute_reason}). Our Care Desk can assist you directly.",
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": conf,
            "confidence_band": conf_band,
            "chief_complaint": chief_complaint,
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
            "retrieved_doctors": [],
            "guidance_steps": [],
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_reroute_miss_human_review",
            **telemetry,
        }

    # Case A: Supported Specialist or Multi-Specialty pathway
    is_exact_duplicate = user_input.strip().lower() == last_user_msg.lower()
    if len(supported_targets) >= 2 or (
        assessment.intent_category == "multi_specialty" and len(supported_targets) >= 1
    ):
        target_key = f"multi:{','.join(sorted(supported_targets))}"
        if (
            last_doctor_pathway == target_key
            and retrieved_doctors
            and is_exact_duplicate
            and not reset_intake
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
                "clinical_profile": merged_profile,
                "safety_screened": safety_screened_now,
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "care_pathway": "direct_answer",
                "direct_question_topic": "Confirm previously displayed specialist options",
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "WAITING_FOR_DOCTOR_SELECTION",
                "response_type": "conversational",
                "transition_reason": "duplicate_message_no_retrigger",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_duplicate_guard->agent3_coordinator",
                **telemetry,
            }
        if (
            last_doctor_pathway == target_key
            and retrieved_doctors
            and not reset_intake
            and safety_screened_now
            and not direct_req
            and not explicit_gp_in_text
            and assessment.conversational_intent
            not in {"REQUEST_ALL_DOCTORS", "REQUEST_DIFFERENT_DOCTOR", "REQUEST_SPECIALIST", "REQUEST_GENERAL_PHYSICIAN"}
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
                "clinical_profile": merged_profile,
                "clinical_assessment": assessment.model_dump(),
                "safety_screened": safety_screened_now,
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "care_pathway": "direct_answer",
                "direct_question_topic": safe_user_input or "Respond contextually without repeating displayed specialist options",
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "WAITING_FOR_DOCTOR_SELECTION",
                "response_type": "conversational",
                "transition_reason": "already_displayed_doctors_contextual_reply",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_duplicate_guard->agent3_coordinator",
                **telemetry,
            }
        return {
            **reset_roster_fields,
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "conversational_intent": assessment.conversational_intent,
            "patient_preference": pref_update,
            "safety_screened": safety_screened_now,
            "safety_questions_asked": updated_asked,
            "safety_answers": updated_answers,
            "pending_requests": updated_pending_requests,
            "pending_clinical_question": None,
            "intent": "Specialised",
            "care_pathway": "multi_specialty",
            "target_specialties": supported_targets,
            "unsupported_specialties": unsupported_targets,
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": conf,
            "confidence_band": conf_band,
            "chief_complaint": chief_complaint,
            "recommendation_rationale": assessment.recommendation_rationale,
            "intake_turn_count": intake_turns,
            "direct_doctor_request": direct_req,
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "DOCTOR_DISCOVERY",
            "transition_reason": f"route_multi_specialty:{','.join(supported_targets)}",
            "last_user_message": user_input,
            "doctor_switch_requested": False,
            "fallback_triggered": False,
            "reroute_reason": None,
            "next_route": "agent2a_specialist",
            "agent_route": "agent1->multi_specialty->agent2a_specialist",
            **telemetry,
        }

    if len(supported_targets) == 1:
        target_key = f"spec:{supported_targets[0]}"
        if (
            last_doctor_pathway == target_key
            and retrieved_doctors
            and is_exact_duplicate
            and not reset_intake
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
                "clinical_profile": merged_profile,
                "safety_screened": safety_screened_now,
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "care_pathway": "direct_answer",
                "direct_question_topic": "Confirm previously displayed specialist options",
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "WAITING_FOR_DOCTOR_SELECTION",
                "response_type": "conversational",
                "transition_reason": "duplicate_message_no_retrigger",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_duplicate_guard->agent3_coordinator",
                **telemetry,
            }
        if (
            last_doctor_pathway == target_key
            and retrieved_doctors
            and not reset_intake
            and safety_screened_now
            and not direct_req
            and not explicit_gp_in_text
            and assessment.conversational_intent
            not in {"REQUEST_ALL_DOCTORS", "REQUEST_DIFFERENT_DOCTOR", "REQUEST_SPECIALIST", "REQUEST_GENERAL_PHYSICIAN"}
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
                "clinical_profile": merged_profile,
                "clinical_assessment": assessment.model_dump(),
                "safety_screened": safety_screened_now,
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "care_pathway": "direct_answer",
                "direct_question_topic": safe_user_input or "Respond contextually without repeating displayed specialist options",
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "WAITING_FOR_DOCTOR_SELECTION",
                "response_type": "conversational",
                "transition_reason": "already_displayed_doctors_contextual_reply",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_duplicate_guard->agent3_coordinator",
                **telemetry,
            }
        return {
            **reset_roster_fields,
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "conversational_intent": assessment.conversational_intent,
            "patient_preference": pref_update,
            "safety_screened": safety_screened_now,
            "safety_questions_asked": updated_asked,
            "safety_answers": updated_answers,
            "pending_requests": updated_pending_requests,
            "pending_clinical_question": None,
            "intent": "Specialised",
            "care_pathway": "multi_specialty" if unsupported_targets else "specialist",
            "target_specialties": supported_targets,
            "unsupported_specialties": unsupported_targets,
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": conf,
            "confidence_band": conf_band,
            "chief_complaint": chief_complaint,
            "recommendation_rationale": assessment.recommendation_rationale,
            "intake_turn_count": intake_turns,
            "direct_doctor_request": direct_req,
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "DOCTOR_DISCOVERY",
            "transition_reason": f"route_specialist:{supported_targets[0]}",
            "last_user_message": user_input,
            "doctor_switch_requested": False,
            "fallback_triggered": False,
            "reroute_reason": None,
            "next_route": "agent2a_specialist",
            "agent_route": "agent1->agent2a_specialist",
            **telemetry,
        }

    # Case B: Only unsupported specialty requested (e.g. Dermatology, Ophthalmology, ENT)
    if unsupported_targets and not supported_targets:
        return {
            **reset_roster_fields,
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "intent": "Specialised",
            "care_pathway": "unavailable_specialty",
            "target_specialties": [],
            "unsupported_specialties": unsupported_targets,
            "speciality_or_issue": ", ".join(unsupported_targets),
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": conf,
            "confidence_band": conf_band,
            "chief_complaint": chief_complaint,
            "safety_questions_asked": updated_asked,
            "safety_answers": updated_answers,
            "pending_requests": updated_pending_requests,
            "pending_clinical_question": None,
            "recommendation_rationale": assessment.recommendation_rationale,
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
            "mcp_server_used": "none",
            "fallback_triggered": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_unavailable_specialty->agent3_coordinator",
            **telemetry,
        }

    saw_primary_care_alias = any(
        " ".join((s or "").lower().replace("_", " ").replace("-", " ").split())
        in _PRIMARY_CARE_LABEL_SET
        for s in (assessment.possible_specialties or [])
    )

    # Case C: Primary Care pathway (ONLY when clinically appropriate and confidence is MEDIUM/HIGH)
    if not reroute_reason and (
        assessment.intent_category == "primary_care"
        or cleared_safety_proceed
        or (saw_primary_care_alias and not supported_targets and not unsupported_targets)
        or (assessment.primary_care_appropriate and conf_band in {"HIGH", "MEDIUM"})
        or (
            policy_dec.disposition == "URGENT_CLINICAL_ASSESSMENT"
            and not supported_targets
            and not unsupported_targets
            and not assessment.wants_human_staff
        )
    ):
        if (
            last_doctor_pathway == "primary_care"
            and retrieved_doctors
            and is_exact_duplicate
            and not reset_intake
            and assessment.conversational_intent != "REQUEST_ALL_DOCTORS"
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
                "clinical_profile": merged_profile,
                "safety_screened": safety_screened_now,
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "care_pathway": "direct_answer",
                "direct_question_topic": "Confirm previously displayed primary-care options",
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "WAITING_FOR_DOCTOR_SELECTION",
                "response_type": "conversational",
                "transition_reason": "duplicate_message_no_retrigger",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_duplicate_guard->agent3_coordinator",
                **telemetry,
            }
        if (
            last_doctor_pathway == "primary_care"
            and retrieved_doctors
            and not reset_intake
            and safety_screened_now
            and not direct_req
            and not explicit_gp_in_text
            and assessment.conversational_intent
            not in {"REQUEST_ALL_DOCTORS", "REQUEST_DIFFERENT_DOCTOR", "REQUEST_SPECIALIST", "REQUEST_GENERAL_PHYSICIAN"}
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
                "clinical_profile": merged_profile,
                "clinical_assessment": assessment.model_dump(),
                "safety_screened": safety_screened_now,
                "safety_questions_asked": updated_asked,
                "safety_answers": updated_answers,
                "pending_requests": updated_pending_requests,
                "care_pathway": "direct_answer",
                "direct_question_topic": safe_user_input or "Respond contextually without repeating displayed primary-care options",
                "prev_workflow_stage": prev_stage,
                "workflow_stage": "WAITING_FOR_DOCTOR_SELECTION",
                "response_type": "conversational",
                "transition_reason": "already_displayed_doctors_contextual_reply",
                "last_user_message": user_input,
                "mcp_server_used": "none",
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "next_route": "agent3_coordinator",
                "agent_route": "agent1_duplicate_guard->agent3_coordinator",
                **telemetry,
            }
        return {
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "conversational_intent": assessment.conversational_intent,
            "patient_preference": pref_update,
            "safety_screened": safety_screened_now,
            "safety_questions_asked": updated_asked,
            "safety_answers": updated_answers,
            "pending_requests": updated_pending_requests,
            "pending_clinical_question": None,
            "intent": "General",
            "care_pathway": "primary_care",
            "target_specialties": [],
            "unsupported_specialties": [],
            "clinical_profile": merged_profile,
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": conf,
            "confidence_band": conf_band,
            "chief_complaint": chief_complaint,
            "recommendation_rationale": assessment.recommendation_rationale,
            "intake_turn_count": intake_turns,
            "direct_doctor_request": direct_req,
            "prev_workflow_stage": prev_stage,
            "workflow_stage": "DOCTOR_DISCOVERY",
            "transition_reason": "route_primary_care",
            "last_user_message": user_input,
            "doctor_switch_requested": False,
            "fallback_triggered": False,
            "reroute_reason": None,
            "next_route": "agent2b_general",
            "agent_route": "agent1->agent2b_general",
            **reset_roster_fields,
            **telemetry,
        }

    # Case D: Uncertain / low-confidence catch -> Human Review (NEVER General Physician!)
    return {
        "domain_allowed": True,
        "emergency_flag": False,
        "care_disposition": "NEEDS_MORE_INFORMATION" if policy_dec.disposition == "NEEDS_MORE_INFORMATION" else policy_dec.disposition,
        "policy_rationale": policy_dec.rationale,
        "policy_override": policy_dec.policy_override,
        "fallback_triggered": True,
        "care_pathway": "human_review",
        "human_review_reason": assessment.recommendation_rationale
        or "To ensure your concerns are directed safely, please connect with our Hospital Care Desk.",
        "clinical_profile": merged_profile,
        "clinical_assessment": assessment.model_dump(),
        "classification_confidence": conf,
        "confidence_band": conf_band,
        "chief_complaint": chief_complaint,
        "workflow_stage": "HANDOFF_REQUIRED",
        "response_type": "operational_error",
        "retrieved_doctors": [],
        "guidance_steps": [],
        "next_route": "agent3_coordinator",
        "agent_route": "agent1_uncertain_human_review",
        **reset_roster_fields,
        **telemetry,
    }
