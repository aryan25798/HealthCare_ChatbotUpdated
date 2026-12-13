"""Node 1: Agent 1 — Clinical Intent Understanding, Specialty Classification & Care Pathway Orchestrator."""

from __future__ import annotations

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
    r"no\s+warning\s+signs?|none\s+of\s+(?:those|them|these)|"
    r"nothing\s+(?:is\s+there|like\s+that|at\s+all)|no\s+symptoms?|i\s+don'?t\s+have\s+any)[.!?\s]*$",
    re.I,
)
_SAFETY_CLEARANCE_PHRASE_RE = re.compile(
    r"\b(no\s+warning\s+signs?|none\s+of\s+(?:those|them|these)|nothing\s+(?:is\s+there|like\s+that))\b",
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

_CLINICAL_ASSESSMENT_PROMPT = """Agent 1 — Clinical Triage & Care-Coordination Engine for Aegis Multi-Specialty Hospital.
Evaluate the LATEST patient message in full context (stage, profile, shown doctors, history).
- Specialist Departments: {supported_specialties}
- Primary-Care Categories: {supported_issues}

RULES:
1. FACTS: Put current symptoms in `active_symptoms`, negated ones in `denied_symptoms`, resolved history in `historical_symptoms`, hypotheticals in `hypothetical_symptoms`. Put unknown clinical facts in `missing_information`.
2. INTENT & SCOPE:
   - `ASK_CLARIFICATION` / `REQUEST_DOCTOR_EXPLANATION` / `GENERAL_HOSPITAL_QUESTION`: hospital hours, departments/services, address/phone, policies, `APT-...` queries, or GP/specialty explanations -> ALWAYS IN-SCOPE: `domain_in_scope=True`, `domain_category='HOSPITAL_OPERATIONS'`, `intent_category='hospital_info'`, `next_workflow_action='answer_question'`, set `direct_question_to_answer`.
   - GP / normal / family doctor preference -> `patient_pathway_preference='general_physician'`, `next_workflow_action='route_primary_care'`. Rejecting specialist only -> `patient_pathway_preference='reject_specialist'`, `next_workflow_action='acknowledge_preference'`.
   - `UNRELATED_QUERY`: vet/animal, coding, weather, politics, trivia -> `domain_in_scope=False`, `intent_category='out_of_scope'`.
3. SAFETY: `emergency_escalation_required=True` ONLY for red flags (chest pain+dyspnea, stroke signs, fainting, severe bleeding, suicidal crisis, seizures, headache+fever+neck stiffness/confusion). Uncomplicated headache+fever -> `ask_followup`. Qualitative severity or `1-10` suffices; never re-ask `1-10`. Severe 9-10/10 or vision changes -> `requires_urgent_safety_screening=True`. After SAFETY_ASSESSMENT, "no"/"none"/"nothing" -> `safety_warning_signs_cleared=True`, `conversational_intent='ANSWER_TO_FOLLOW_UP'`.
4. SPECIALTIES & FOLLOW-UP: If a bare non-emergency symptom lacks duration/onset/severity (e.g. "I have knee pain") without asking to show doctors, set `additional_information_required=True` and `next_workflow_action='ask_followup'` first. Follow-up questions must ask ONLY clinical details (duration/severity/associated symptoms), never name/phone/email. Else: migraine/vision -> `Neurology`; palpitations -> `Cardiology`; knee/joint/back -> `Orthopedics`; GI -> `Gastroenterology`; mild uncomplicated -> `primary_care`. Skin/rash -> `Dermatology`, ear/sinus -> `ENT`, eye -> `Ophthalmology` (`additional_information_required=False`). Never diagnose."""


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

    # Never hijack questions, pathway preferences (GP / specialist rejection), or new warning symptoms!
    if _PREFERENCE_OR_QUESTION_RE.search(user_input) or _NEW_SYMPTOM_HINT_RE.search(user_input):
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
    """Detect severe 9-10/10 symptoms or newly emerging neurological warning signs."""
    if assessment.requires_urgent_safety_screening:
        return True
    sev = str(
        assessment.reported_severity
        or prev_profile.get("reported_severity")
        or ""
    ).strip()
    combined = f"{chief_complaint or ''} {prev_profile.get('primary_complaint') or ''} {user_input}".lower()
    has_headache_or_neuro = any(
        k in combined for k in ("headache", "hedache", "migraine", "dizzy", "vision")
    )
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


def _format_recent_history(state: HospitalAgentState, max_turns: int = 8) -> str:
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
            lines.append(f"{role}: {content[:350]}")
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


def _merge_clinical_profile(
    prev_profile: dict[str, Any], assessment: ClinicalAssessment, reset: bool
) -> dict[str, Any]:
    base: dict[str, Any] = {} if reset else dict(prev_profile or {})
    if assessment.primary_complaint:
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
    return base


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
        f"Current Patient Preference: {prev_preference or 'none'}\n"
        f"Previously Shown Doctors ({len(retrieved_doctors)}): {state.get('speciality_or_issue') or 'None'}\n"
        f"Safety Warning Signs Cleared: {prev_safety_screened}\n"
        f"Structured Clinical Profile Collected So Far:\n{prev_profile or 'None'}\n\n"
        f"Recent Conversation:\n{history_text}\n\n"
        f"Latest Patient Message:\n{safe_user_input}"
        f"{reroute_note}"
    )

    try:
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
    except Exception:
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
    raw_llm_pref = assessment.patient_pathway_preference
    if raw_llm_pref == "general_physician" and not _EXPLICIT_GP_PREF_RE.search(user_input):
        raw_llm_pref = "none"
    pref_update = raw_llm_pref if raw_llm_pref != "none" else prev_preference
    deterministic_safety_clearance = (
        prev_stage == "SAFETY_ASSESSMENT"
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

    reset_intake = bool(
        complaint_changed_heuristic
        or assessment.complaint_changed
        or state.get("booking_confirmed")
    )
    if reset_intake:
        intake_turns = 0
        retrieved_doctors = []
        safety_screened_now = bool(newly_cleared_safety)
        pref_update = (
            assessment.patient_pathway_preference
            if assessment.patient_pathway_preference != "none"
            else None
        )
    merged_profile = _merge_clinical_profile(prev_profile, assessment, reset=reset_intake)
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
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": assessment.classification_confidence,
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_direct_answer->agent3_coordinator",
            **telemetry,
        }

    if assessment.wants_human_staff or assessment.next_workflow_action == "human_review":
        return {
            "domain_allowed": True,
            "care_pathway": "human_review",
            "human_review_reason": assessment.recommendation_rationale
            or "Further review by our hospital care team is recommended.",
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": assessment.classification_confidence,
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
        and assessment.patient_pathway_preference == "none"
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
            "clinical_assessment": assessment.model_dump(),
            "classification_confidence": assessment.classification_confidence,
            "prev_workflow_stage": prev_stage,
            "care_disposition": "ROUTINE_CARE",
            "policy_rationale": "Hospital operational or clarification response.",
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
    reset_roster_fields: dict[str, Any] = (
        {
            "retrieved_doctors": [],
            "rejected_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "selected_doctor_id": None,
            "pending_field": None,
            "pending_question": None,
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

    # Policy-mandated safety combination screening (e.g. Headache + Fever missing neck stiffness / onset / confusion)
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
        if intake_turns < settings.max_intake_followup_turns:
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
                "followup_question": policy_dec.recommended_questions[0],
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
        assessment.conversational_intent == "REQUEST_GENERAL_PHYSICIAN"
        or assessment.patient_pathway_preference == "general_physician"
        or (
            prev_stage == "SAFETY_ASSESSMENT"
            and safety_screened_now
            and pref_update == "general_physician"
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
        prev_stage == "SAFETY_ASSESSMENT"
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
    )
    if direct_req and not supported_targets and not unsupported_targets:
        for syn, canonical in _SPECIALTY_SYNONYMS.items():
            if re.search(rf"\b{re.escape(syn)}\b", user_input, re.I):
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

    need_more_info = is_bare_vague_symptom or (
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
            if intake_turns < settings.max_intake_followup_turns:
                followup_q = (
                    assessment.follow_up_questions[0]
                    if assessment.follow_up_questions
                    else None
                )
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
    if len(supported_targets) >= 2 or (
        assessment.intent_category == "multi_specialty" and len(supported_targets) >= 1
    ):
        target_key = f"multi:{','.join(sorted(supported_targets))}"
        if (
            last_doctor_pathway == target_key
            and retrieved_doctors
            and user_input.strip().lower() == last_user_msg.lower()
            and not reset_intake
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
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
        return {
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "conversational_intent": assessment.conversational_intent,
            "patient_preference": pref_update,
            "safety_screened": safety_screened_now,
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
            **reset_roster_fields,
            **telemetry,
        }

    if len(supported_targets) == 1:
        target_key = f"spec:{supported_targets[0]}"
        if (
            last_doctor_pathway == target_key
            and retrieved_doctors
            and user_input.strip().lower() == last_user_msg.lower()
            and not reset_intake
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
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
        return {
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "conversational_intent": assessment.conversational_intent,
            "patient_preference": pref_update,
            "safety_screened": safety_screened_now,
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
            **reset_roster_fields,
            **telemetry,
        }

    # Case B: Only unsupported specialty requested (e.g. Dermatology, Ophthalmology, ENT)
    if unsupported_targets and not supported_targets:
        return {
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
            "recommendation_rationale": assessment.recommendation_rationale,
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
            "mcp_server_used": "none",
            "fallback_triggered": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "next_route": "agent3_coordinator",
            "agent_route": "agent1_unavailable_specialty->agent3_coordinator",
            **reset_roster_fields,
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
    ):
        if (
            last_doctor_pathway == "primary_care"
            and retrieved_doctors
            and user_input.strip().lower() == last_user_msg.lower()
            and not reset_intake
        ):
            return {
                "domain_allowed": True,
                "emergency_flag": False,
                "care_disposition": policy_dec.disposition,
                "policy_rationale": policy_dec.rationale,
                "conversational_intent": assessment.conversational_intent,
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
        return {
            "domain_allowed": True,
            "emergency_flag": False,
            "care_disposition": policy_dec.disposition,
            "policy_rationale": policy_dec.rationale,
            "policy_override": policy_dec.policy_override,
            "conversational_intent": assessment.conversational_intent,
            "patient_preference": pref_update,
            "safety_screened": safety_screened_now,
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
