"""Node 3: Agent 3 — Empathetic Clinical Intake, Care Coordination & Appointment Agent."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from backend.agents.domain_guard import validate_healthcare_response
from backend.agents.state import HospitalAgentState, IntakeExtraction
from backend.agents.tools import (
    build_patient_tools,
    parse_relative_or_natural_date,
    run_tool_augmented_turn,
    select_scoped_tools,
)
from backend.config import get_settings
from backend.database import crud
from backend.database.session import DatabaseManager
from backend.knowledge.hospital_kb import retrieve_knowledge
from backend.llm_provider import DualLLMProvider
from backend.mcp_client import MCPClientManager
from backend.security import redact_pii

_EMAIL_FIND_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_DATE_FIND_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TIME_FIND_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_AGE_FIND_RE = re.compile(r"\b(?:age\s*(?:is\s*|[:=]\s*)?|i\s*am\s*|aged\s+)(\d{1,3})\b", re.I)
_PHONE_FIND_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-()]{7,14}\d)(?!\d)")
_LABELED_PHONE_RE = re.compile(
    r"\bphone\s*(?:no\.?|number)?\s*(?:is\s*|[:=]\s*)(\+?\d[\d\s\-()]{0,16}\d|\d{1,7})\b",
    re.I,
)

TokenCallback = Callable[[str], Awaitable[None]]
StatusCallback = Callable[[str, str], Awaitable[None]]
IrreversibleCallback = Callable[[], Awaitable[None]]


_BEST_DOCTOR_FIND_RE = re.compile(
    r"\b(best\s+(?:one|doctor|physician|specialist)|top\s+(?:one|doctor|physician)|recommend\s+the\s+best)\b",
    re.I,
)
_CANCEL_BOOKING_FIND_RE = re.compile(
    r"\b(cancel\s+(?:the\s+)?(?:booking|appointment)|stop\s+booking|abort\s+booking|never\s+mind\s+booking)\b",
    re.I,
)
_FLEXIBLE_TIME_RE = re.compile(
    r"\b(whatever\s+(?:you|u)\s+(?:like|liked|prefer|want|pick|choose)|any\s+(?:available\s+)?(?:time|slot)|"
    r"earliest\s+(?:available\s+)?(?:time|slot)?|first\s+available|up\s+to\s+(?:you|u)|(?:you|u)\s+(?:pick|choose|decide))\b",
    re.I,
)
_NULL_SENTINELS = {
    "null",
    "none",
    "n/a",
    "na",
    "nil",
    "unknown",
    "unspecified",
    "not provided",
    "not specified",
}


def _clean_opt_str(val: str | None) -> str | None:
    """Strip placeholder/sentinel strings such as 'null' or 'none' emitted by LLMs."""
    if not val:
        return None
    cleaned = " ".join(str(val).split())
    if not cleaned or cleaned.lower() in _NULL_SENTINELS:
        return None
    return cleaned
def _doctor_id_of(doc: dict[str, Any] | None) -> str | int | None:
    if not doc:
        return None
    for k in ("id", "row_id", "doctor_id", "doctor_name"):
        if doc.get(k) is not None:
            return doc[k]
    return None


def _parse_natural_date(text: str) -> str | None:
    return parse_relative_or_natural_date(text)


def _parse_natural_time(text: str) -> str | None:
    m24 = _TIME_FIND_RE.search(text)
    if m24:
        return f"{int(m24.group(1)):02d}:{int(m24.group(2)):02d}"
    m12 = re.search(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(am|pm)\b", text, re.I)
    if m12:
        hh = int(m12.group(1))
        mm = int(m12.group(2) or 0)
        ampm = m12.group(3).lower()
        if ampm == "pm" and hh < 12:
            hh += 12
        elif ampm == "am" and hh == 12:
            hh = 0
        return f"{hh:02d}:{mm:02d}"
    return None


def _qualification_score(doc: dict[str, Any], target_dept: str | None) -> int:
    name = (doc.get("doctor_name") or "").upper()
    score = 0
    spec = (doc.get("speciality_name") or "").lower()
    if target_dept and spec and target_dept.lower() == spec:
        score += 10
    for cred, pts in (("DM", 6), ("MCH", 6), ("FAAN", 5), ("FACC", 5), ("PHD", 4), ("MS", 4), ("DNB", 3), ("MD", 2), ("MBBS", 1)):
        if re.search(rf"\b{cred}\b", name):
            score += pts
    return score


async def _select_best_available_doctor(
    retrieved_doctors: list[dict[str, Any]],
    rejected_doctors: list[str],
    speciality_or_issue: str | None,
    db_manager: DatabaseManager,
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """Select an eligible active physician using verified qualification & live open slot availability."""
    candidates = [
        d for d in retrieved_doctors if d.get("doctor_name") not in rejected_doctors
    ]
    if not candidates:
        return (None, None, None)

    ranked = sorted(
        candidates,
        key=lambda d: _qualification_score(d, speciality_or_issue),
        reverse=True,
    )
    check_date = (crud._hospital_today() + timedelta(days=1)).isoformat()
    async with db_manager.session_factory() as session:
        for cand in ranked[:8]:
            try:
                slots = await crud.get_available_slots(
                    session, cand["doctor_name"], check_date
                )
                open_slots = [s["time"] for s in slots if s.get("available")]
                if open_slots:
                    return (cand, check_date, open_slots[0])
            except ValueError:
                continue
    return (ranked[0], None, None)


def sanitize_patient_output(text: str, *, booking_confirmed: bool = False) -> str:
    """Enforce healthcare-safe response formatting before returning text to patients."""
    return validate_healthcare_response(text, booking_confirmed=booking_confirmed)


_ORDINAL_INDEX_MAP: list[tuple[re.Pattern[str], int]] = [
    (re.compile(r"\b(?:the\s+)?(?:first|1st)\s+(?:one|doctor|physician|specialist|option)\b", re.I), 0),
    (re.compile(r"\b(?:the\s+)?(?:second|2nd)\s+(?:one|doctor|physician|specialist|option)\b", re.I), 1),
    (re.compile(r"\b(?:the\s+)?(?:third|3rd)\s+(?:one|doctor|physician|specialist|option)\b", re.I), 2),
    (re.compile(r"\b(?:the\s+)?(?:fourth|4th)\s+(?:one|doctor|physician|specialist|option)\b", re.I), 3),
    (re.compile(r"\b(?:the\s+)?(?:fifth|5th)\s+(?:one|doctor|physician|specialist|option)\b", re.I), 4),
    (re.compile(r"\b(?:the\s+)?last\s+(?:one|doctor|physician|specialist|option)\b", re.I), -1),
]


def _resolve_ordinal_doctor(text: str, doctors: list[dict[str, Any]]) -> str | None:
    """Resolve ordinal references ('the second one', '3rd doctor') against an ordered doctor roster."""
    if not text or not doctors:
        return None
    for pat, idx in _ORDINAL_INDEX_MAP:
        if pat.search(text):
            if idx == -1:
                return doctors[-1].get("doctor_name")
            if 0 <= idx < len(doctors):
                return doctors[idx].get("doctor_name")
    return None


def _match_doctor_in_roster(
    candidate: str | None, doctors: list[dict[str, Any]]
) -> str | None:
    if not candidate:
        return None
    cand_lower = " ".join(candidate.split()).lower()
    for doc in doctors:
        name = doc.get("doctor_name", "")
        if name.lower() == cand_lower:
            return name
    matches = []
    for doc in doctors:
        name = doc.get("doctor_name", "")
        base = name.split(",")[0].replace("dr.", "").replace("Dr.", "").strip().lower()
        if cand_lower in name.lower() or (len(cand_lower) >= 4 and cand_lower in base):
            matches.append(name)
    if len(matches) == 1:
        return matches[0]
    for doc in doctors:
        name = doc.get("doctor_name", "")
        base = name.split(",")[0].replace("Dr.", "").strip().lower()
        tokens = [t for t in base.split() if len(t) >= 4]
        if any(t in cand_lower for t in tokens):
            return name
    return None


def _regex_fallback_intake(
    text: str, retrieved_doctors: list[dict[str, Any]]
) -> IntakeExtraction:
    """Deterministic fallback extractor when LLM structured output is unavailable or skipped."""
    wants_switch = bool(
        re.search(
            r"\b((?:don'?t|do\s+not)\s+want\s+(?:this|that|the)\s+doctor|other\s+doctors?|another\s+doctor|who\s+else|"
            r"different\s+doctor|switch\s+doctor|more\s+doctors|show\s+remaining|not\s+this\s+doctor)\b",
            text,
            re.I,
        )
    )
    email_m = _EMAIL_FIND_RE.search(text)
    parsed_date = _parse_natural_date(text)
    parsed_time = _parse_natural_time(text)
    age_m = _AGE_FIND_RE.search(text)
    wants_best = bool(_BEST_DOCTOR_FIND_RE.search(text))
    wants_cancel = bool(_CANCEL_BOOKING_FIND_RE.search(text))

    phone_val = None
    labeled_pm = _LABELED_PHONE_RE.search(text)
    if labeled_pm:
        phone_val = " ".join(labeled_pm.group(1).split())
    else:
        for pm in _PHONE_FIND_RE.finditer(text):
            candidate = pm.group(0).strip()
            if parsed_date and candidate == parsed_date:
                continue
            digits = re.sub(r"\D", "", candidate)
            if 8 <= len(digits) <= 15:
                phone_val = candidate
                break

    gender_val = None
    gm = re.search(r"\b(?:gender\s*(?:is\s*|[:=]\s*)?)?(male|female|non-binary|other)\b", text, re.I)
    if gm:
        gender_val = gm.group(1).capitalize()

    name_val = None
    nm = re.search(
        r"(?:my\s+name\s+is|patient\s+name\s*(?:is\s*|[:=]\s*)?|name\s*(?:is\s*|[:=]\s*))\s*"
        r"([A-Za-z][A-Za-z\s.'-]{1,60}?)"
        r"(?=,|\.|;|\b(?:and|my|age|gender|sex|phone|mobile|contact|email|e-mail|preferred|date|time|tim)\b|$)",
        text,
        re.I,
    )
    if nm:
        name_val = " ".join(nm.group(1).split())

    selected = None
    rejected: list[str] = []
    for doc in retrieved_doctors:
        dname = doc.get("doctor_name", "")
        base = dname.split(",")[0].strip()
        if base and base.lower() in text.lower():
            if wants_switch or re.search(rf"(?:don'?t\s+want|not|exclude)\s+.*{re.escape(base)}", text, re.I):
                rejected.append(dname)
            else:
                selected = dname
    if selected is None and not wants_switch and not wants_best:
        selected = _resolve_ordinal_doctor(text, retrieved_doctors)

    return IntakeExtraction(
        wants_doctor_switch=wants_switch,
        wants_best_doctor=wants_best,
        wants_cancel_booking=wants_cancel,
        rejected_doctor_names=rejected,
        selected_doctor=selected,
        full_name=name_val,
        age=int(age_m.group(1)) if age_m else None,
        gender=gender_val,
        phone=phone_val,
        email=email_m.group(0) if email_m else None,
        appointment_date=parsed_date,
        appointment_time=parsed_time,
        confirm_booking=bool(re.search(r"\b(confirm|book|schedule)\b", text, re.I)),
    )


def _apply_pending_field_extraction(
    user_input: str,
    pending_field: str | None,
    extracted: IntakeExtraction,
) -> tuple[IntakeExtraction, list[str], str | None]:
    """Use pending_field context to interpret concise single-value replies safely with validation."""
    txt = " ".join((user_input or "").split())
    low = txt.lower()
    err: str | None = None
    updated_fields: list[str] = []

    if extracted.full_name:
        updated_fields.append("full_name")
    if extracted.age is not None:
        updated_fields.append("age")
    if extracted.gender:
        updated_fields.append("gender")
    if extracted.phone:
        updated_fields.append("phone")
    if extracted.email:
        updated_fields.append("email")
    if extracted.appointment_date:
        updated_fields.append("appointment_date")
    if extracted.appointment_time:
        updated_fields.append("appointment_time")

    if pending_field == "FULL_NAME" and not extracted.full_name and txt and not extracted.wants_cancel_booking and not extracted.wants_doctor_switch:
        # Clean plain name reply like "Aryan" or "Aryan Sharma"
        if re.fullmatch(r"[A-Za-z][A-Za-z\s.'-]{1,60}", txt) and not re.search(
            r"\b(male|female|yes|no|book|schedule|cancel|today|tomorrow)\b", low
        ):
            extracted.full_name = txt
            updated_fields.append("full_name")
        elif len(txt) < 2 or re.fullmatch(r"[\d\W]+", txt):
            err = "Please provide the patient's full name (at least 2 letters, for example 'Aryan Sharma')."

    elif pending_field == "AGE" and extracted.age is None and txt:
        m_age_num = re.search(r"\b(\d{1,3})\b", txt)
        if m_age_num:
            age_val = int(m_age_num.group(1))
            if 0 <= age_val <= 120:
                extracted.age = age_val
                updated_fields.append("age")
            else:
                err = "Please enter a valid patient age between 0 and 120."
        else:
            err = "Please provide the patient's numeric age (for example, 24)."

    elif pending_field == "GENDER" and not extracted.gender and txt:
        if re.search(r"\b(m|male|man|boy)\b", low):
            extracted.gender = "Male"
            updated_fields.append("gender")
        elif re.search(r"\b(f|female|woman|girl)\b", low):
            extracted.gender = "Female"
            updated_fields.append("gender")
        elif re.search(r"\b(non-binary|nonbinary|other)\b", low):
            extracted.gender = "Other"
            updated_fields.append("gender")
        else:
            err = "Please specify gender as Male, Female, or Other."

    elif pending_field == "PHONE" and not extracted.phone and txt:
        digits = re.sub(r"\D", "", txt)
        if 8 <= len(digits) <= 15:
            extracted.phone = txt
            updated_fields.append("phone")
        else:
            err = "Please enter a valid phone number containing 8 to 15 digits (for example, +919876543210)."

    elif pending_field == "EMAIL" and not extracted.email and txt:
        em = _EMAIL_FIND_RE.search(txt)
        if em:
            extracted.email = em.group(0)
            updated_fields.append("email")
        else:
            err = "Please provide a valid email address (for example, aryan@example.com)."

    elif pending_field == "APPOINTMENT_DATE" and not extracted.appointment_date and txt:
        pd = _parse_natural_date(txt)
        if pd:
            extracted.appointment_date = pd
            updated_fields.append("appointment_date")
        else:
            err = "Please specify a valid date (for example, tomorrow, 20 December, or YYYY-MM-DD)."

    elif pending_field == "APPOINTMENT_TIME" and not extracted.appointment_time and txt:
        pt = _parse_natural_time(txt)
        if pt:
            extracted.appointment_time = pt
            updated_fields.append("appointment_time")
        else:
            err = "Please specify a valid time slot (for example, 10 AM or 14:30)."

    return (extracted, list(dict.fromkeys(updated_fields)), err)


def _format_doctors_summary(
    doctors: list[dict[str, Any]], max_inline: int = 10
) -> str:
    shown = doctors[:max_inline]
    lines: list[str] = []
    for d in shown:
        dept = d.get("speciality_name") or d.get("issue_name")
        if dept:
            lines.append(f"- **{d['doctor_name']}** ({dept})")
        else:
            lines.append(f"- **{d['doctor_name']}**")
    if len(doctors) > max_inline:
        lines.append(
            f"- *...plus {len(doctors) - max_inline} more available physicians shown in the interactive doctor cards.*"
        )
    return "\n".join(lines)


def _deterministic_followup_question(
    complaint: str, clinical_profile: dict[str, Any], suggested_q: str | None = None
) -> str:
    """Return a concise single clarifying question without repeating collected facts."""
    if suggested_q:
        return suggested_q.strip()
    missing_questions = [
        ("reported_duration", "When did these symptoms start, and have they been constant or recurring?"),
        ("reported_severity", "How severe would you rate the discomfort right now (mild, moderate, or severe)?"),
        ("associated_symptoms", "Are you experiencing any other symptoms along with this?"),
        ("reported_frequency", "How frequently does this occur, or does anything specific trigger it?"),
    ]
    for key, question in missing_questions:
        if not clinical_profile.get(key):
            return question
    return "Could you share any additional details that might help us direct your care?"


_CONCISE_STYLE_RULES = (
    "COMMUNICATION RULES:\n"
    "- Address the patient directly in 2nd person ('you'), NEVER 3rd person ('the patient').\n"
    "- Keep your response concise: 1 to 3 short, natural, warm sentences.\n"
    "- Ask at most ONE focused question.\n"
    "- NEVER repeat questions already answered, NEVER repeat warning checklists already covered, "
    "NEVER re-greet mid-conversation, and NEVER use filler like 'Your health and safety are our top priority.'\n"
    "- Never diagnose or prescribe medications."
)


def _build_conversation_messages(
    state: HospitalAgentState,
    user_input: str,
    *,
    max_turns: int = 10,
) -> list[Any]:
    """Build redacted multi-turn message history ending with the latest patient message."""
    raw_msgs = list(state.get("messages") or [])
    history: list[Any] = []
    # Exclude trailing copy of the current user_input if already appended by graph input
    trimmed = raw_msgs
    if trimmed and isinstance(trimmed[-1], HumanMessage):
        if str(getattr(trimmed[-1], "content", "") or "").strip() == user_input.strip():
            trimmed = trimmed[:-1]
    for msg in trimmed[-max_turns:]:
        content = redact_pii(str(getattr(msg, "content", "") or "")).strip()
        if not content:
            continue
        if isinstance(msg, AIMessage):
            history.append(AIMessage(content=content[:400]))
        elif isinstance(msg, HumanMessage):
            history.append(HumanMessage(content=content[:400]))
    history.append(HumanMessage(content=redact_pii(user_input)))
    return history


async def _generate_or_stream_text(
    llm_provider: DualLLMProvider,
    messages: list[Any],
    *,
    token_callback: TokenCallback | None,
    cancel_event: asyncio.Event | None,
    state: HospitalAgentState,
) -> tuple[str, dict[str, Any], bool]:
    """Run real LLM streaming when token_callback is active, else synchronous ainvoke_text."""
    if token_callback is not None:
        collected: list[str] = []
        telemetry: dict[str, Any] = {}
        async for ev in llm_provider.astream_text(messages, cancel_event=cancel_event):
            ev_type = ev.get("type")
            if ev_type == "token":
                delta = ev.get("text") or ""
                if delta:
                    collected.append(delta)
                    await token_callback(delta)
            elif ev_type == "stopped":
                raise asyncio.CancelledError("Generation stopped by user.")
            elif ev_type == "done":
                res = ev["result"]
                telemetry = {
                    "llm_provider": res.llm_provider,
                    "llm_model": res.llm_model,
                    "prompt_tokens": int(state.get("prompt_tokens") or 0) + res.prompt_tokens,
                    "completion_tokens": int(state.get("completion_tokens") or 0) + res.completion_tokens,
                    "total_tokens": int(state.get("total_tokens") or 0) + res.total_tokens,
                    "estimated_cost_usd": round(
                        float(state.get("estimated_cost_usd") or 0.0) + res.estimated_cost_usd,
                        6,
                    ),
                    "latency_ms": int(state.get("latency_ms") or 0) + res.latency_ms,
                }
        return ("".join(collected), telemetry, bool(collected))

    res = await llm_provider.ainvoke_text(messages)
    telemetry = {
        "llm_provider": res.llm_provider,
        "llm_model": res.llm_model,
        "prompt_tokens": int(state.get("prompt_tokens") or 0) + res.prompt_tokens,
        "completion_tokens": int(state.get("completion_tokens") or 0) + res.completion_tokens,
        "total_tokens": int(state.get("total_tokens") or 0) + res.total_tokens,
        "estimated_cost_usd": round(
            float(state.get("estimated_cost_usd") or 0.0) + res.estimated_cost_usd,
            6,
        ),
        "latency_ms": int(state.get("latency_ms") or 0) + res.latency_ms,
    }
    return (res.value, telemetry, False)


async def agent3_coordinator_node(
    state: HospitalAgentState,
    config: RunnableConfig | None = None,
    *,
    llm_provider: DualLLMProvider,
    db_manager: DatabaseManager,
    mcp_client: MCPClientManager | None = None,
) -> dict[str, Any]:
    """Node 3: Domain enforcement, clinical intake follow-up, multi-specialty care synthesis & booking."""
    settings = get_settings()
    configurable = (config or {}).get("configurable") or {}
    token_callback: TokenCallback | None = configurable.get("token_callback")
    status_callback: StatusCallback | None = configurable.get("status_callback")
    cancel_event: asyncio.Event | None = configurable.get("cancel_event")
    mark_irreversible: IrreversibleCallback | None = configurable.get("mark_irreversible_callback")

    user_input = (state.get("user_input") or "").strip()
    intent = state.get("intent") or "Non-medical"
    workflow_stage = state.get("workflow_stage") or "INITIAL"
    care_pathway = state.get("care_pathway") or ""
    care_type = state.get("care_type")
    speciality_or_issue = state.get("speciality_or_issue")
    chief_complaint = state.get("chief_complaint") or redact_pii(user_input)
    clinical_profile = dict(state.get("clinical_profile") or {})
    assessment = dict(state.get("clinical_assessment") or {})
    unsupported_specialties = list(state.get("unsupported_specialties") or [])
    retrieved_doctors = list(state.get("retrieved_doctors") or [])
    rejected_doctors = list(state.get("rejected_doctors") or [])
    guidance_steps = list(state.get("guidance_steps") or [])
    intake = dict(state.get("patient_intake") or {})
    selected_doctor = state.get("selected_doctor")
    fallback_triggered = bool(state.get("fallback_triggered"))
    doctor_switch_requested = bool(state.get("doctor_switch_requested"))
    asks_for_diagnosis = bool(assessment.get("asks_for_diagnosis"))

    # Case 0A: Emergency flagged by secondary LLM assessment
    if state.get("emergency_flag") or workflow_stage == "EMERGENCY_ESCALATED":
        reply = state.get("final_response") or ""
        return {
            "workflow_stage": "EMERGENCY_ESCALATED",
            "response_type": "emergency",
            "stream_emitted": False,
            "final_response": reply,
            "agent_route": state.get("agent_route") or "emergency_gate",
            "messages": [AIMessage(content=reply)],
        }

    # Case 0B: Out-of-scope / Veterinary / Adversarial rejection (ZERO unrestricted LLM call)
    if workflow_stage == "DOMAIN_RESTRICTED" or intent == "Out-of-scope" or state.get("domain_allowed") is False:
        reply = sanitize_patient_output(
            state.get("final_response")
            or (
                f"I am the Care Coordinator at **{settings.hospital_name}** and can only assist with "
                "human healthcare concerns, hospital departments, physician discovery, and appointments."
            )
        )
        return {
            "mcp_server_used": "none",
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "workflow_stage": "DOMAIN_RESTRICTED",
            "response_type": "domain_restriction",
            "stream_emitted": False,
            "final_response": reply,
            "agent_route": state.get("agent_route") or "agent3_domain_restricted",
            "messages": [AIMessage(content=reply)],
        }

    # Case 1A: Unavailable specialty department (do NOT silently substitute General Physicians!)
    if care_pathway == "unavailable_specialty" and not retrieved_doctors:
        missing_names = ", ".join(unsupported_specialties) or (speciality_or_issue or "that specialty")
        can_offer_initial_gp = bool(assessment.get("primary_care_appropriate")) or any(
            s in {"Dermatology", "ENT", "Ophthalmology", "General Surgery", "Plastic Surgery"}
            for s in unsupported_specialties
        )
        gp_note = (
            f" Our **General Medicine** team can provide an initial primary-care evaluation "
            f"(not specialist {missing_names} care), or you can call our Care Desk at **{settings.hospital_desk_phone}** for referral guidance."
            if can_offer_initial_gp
            else f" Please contact our Care Desk at **{settings.hospital_desk_phone}** for specialist referral guidance."
        )
        text = sanitize_patient_output(
            f"**{settings.hospital_name}** does not currently have **{missing_names}** physicians registered online "
            f"(our active specialist departments are Cardiology, Neurology, Orthopedics, and Gastroenterology).{gp_note}"
        )
        return {
            "workflow_stage": "CARE_PATHWAY_SELECTION",
            "response_type": "operational_error",
            "retrieved_doctors": [],
            "guidance_steps": [],
            "fallback_triggered": True,
            "stream_emitted": False,
            "final_response": text,
            "agent_route": state.get("agent_route") or "agent3_unavailable_specialty",
            "messages": [AIMessage(content=text)],
        }

    # Case 1B: Human review / hospital care-desk handoff (NEVER dump GP lists on uncertainty!)
    if fallback_triggered or care_pathway == "human_review":
        review_reason = str(state.get("human_review_reason") or "").strip()
        if not review_reason or "the patient" in review_reason.lower() or "dr." in review_reason.lower():
            review_reason = "To ensure you are directed safely, please connect with our hospital care team."
        text = sanitize_patient_output(
            f"{review_reason} Please contact our **{settings.hospital_name}** Care Desk at **{settings.hospital_desk_phone}** "
            f"for assistance, or call **{settings.hospital_emergency_phone}** immediately for urgent symptoms."
        )
        return {
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
            "retrieved_doctors": [],
            "guidance_steps": [],
            "stream_emitted": False,
            "final_response": text,
            "agent_route": state.get("agent_route") or "agent3_verified_fallback",
            "messages": [AIMessage(content=text)],
        }

    # Case 1C: Clinical Safety Screening Gate (e.g. 10/10 severity or newly emerging neuro warning signs)
    if care_pathway == "safety_screening" or workflow_stage == "SAFETY_ASSESSMENT":
        pref = state.get("patient_preference")
        pref_ack = (
            "I note your preference for a General Physician and can coordinate that once we clear urgent safety checks. "
            if pref == "general_physician"
            else ""
        )
        known_parts = [f"{k.replace('_', ' ')}: {v}" for k, v in clinical_profile.items() if v]
        known_summary = ", ".join(known_parts) if known_parts else chief_complaint
        denied_list = list(clinical_profile.get("denied_symptoms") or [])
        denied_note = f"Already denied (DO NOT ask again): {', '.join(denied_list)}.\n" if denied_list else ""
        safety_prompt = [
            SystemMessage(
                content=(
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name}.\n"
                    f"Reported context: {known_summary}. {pref_ack}\n"
                    f"{denied_note}"
                    "Ask a brief, symptom-tailored safety check for emergency warning signs "
                    "(such as sudden severe worsening, vision changes, fainting, confusion, neck stiffness with fever, or focal limb weakness) "
                    "and advise emergency care if any are present. Include the phrase 'warning signs'.\n"
                    f"{_CONCISE_STYLE_RULES}\n"
                    "Never list routine doctors in this message."
                )
            ),
            *_build_conversation_messages(state, user_input),
        ]
        streamed = False
        try:
            raw_reply, telemetry, streamed = await _generate_or_stream_text(
                llm_provider,
                safety_prompt,
                token_callback=token_callback,
                cancel_event=cancel_event,
                state=state,
            )
            reply = sanitize_patient_output(raw_reply)
        except asyncio.CancelledError:
            raise
        except Exception:
            reply = sanitize_patient_output(
                f"{pref_ack}Before scheduling a routine visit for {chief_complaint}, please confirm whether you have any emergency warning signs "
                "such as sudden severe onset, vision changes, confusion, fainting, or limb weakness. "
                f"If any apply, seek emergency care immediately or call **{settings.hospital_emergency_phone}**."
            )
            telemetry = {}
        asked_list = list(state.get("safety_questions_asked") or [])
        if "emergency_warning_signs" not in asked_list:
            asked_list.append("emergency_warning_signs")
        return {
            "mcp_server_used": "none",
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "pending_clinical_question": reply[:240],
            "safety_questions_asked": asked_list,
            "workflow_stage": "SAFETY_ASSESSMENT",
            "response_type": "safety_check",
            "stream_emitted": streamed,
            "final_response": reply,
            "agent_route": state.get("agent_route") or "agent3_safety_screening",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 1D: Specialist rejected without naming replacement -> clarify pathway preference
    if care_pathway == "preference_clarification" or workflow_stage == "WAITING_FOR_PATIENT_PREFERENCE":
        prompt = [
            SystemMessage(
                content=(
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name}.\n"
                    "The patient declined the suggested specialist department. Acknowledge respectfully without repeating the previous doctor list, "
                    "and offer our **General Physician** team, another department, or our Care Desk.\n"
                    f"{_CONCISE_STYLE_RULES}"
                )
            ),
            *_build_conversation_messages(state, user_input),
        ]
        streamed = False
        try:
            raw_reply, telemetry, streamed = await _generate_or_stream_text(
                llm_provider,
                prompt,
                token_callback=token_callback,
                cancel_event=cancel_event,
                state=state,
            )
            reply = sanitize_patient_output(raw_reply)
        except asyncio.CancelledError:
            raise
        except Exception:
            reply = sanitize_patient_output(
                "I completely understand — we won't proceed with Neurology right now. "
                "Would you prefer to look at our **General Physician** team for an initial consultation, "
                f"explore another department, or speak with our Care Desk at **{settings.hospital_desk_phone}**?"
            )
            telemetry = {}
        return {
            "mcp_server_used": "none",
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "workflow_stage": "WAITING_FOR_PATIENT_PREFERENCE",
            "response_type": "clarification",
            "stream_emitted": streamed,
            "final_response": reply,
            "agent_route": state.get("agent_route") or "agent3_preference_clarification",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 1E: Direct answer to clarification / team / hospital / appointment-status / contextual post-discovery questions
    if care_pathway == "direct_answer":
        topic = state.get("direct_question_topic") or user_input
        resp_kind = state.get("response_type") or "conversational"
        disp = state.get("care_disposition") or "ROUTINE_CARE"
        safety_answers = list(state.get("safety_answers") or [])
        pending_reqs = list(state.get("pending_requests") or [])
        ctx_parts = [f"{k.replace('_', ' ')}: {v}" for k, v in clinical_profile.items() if v]
        ctx_line = ", ".join(ctx_parts) if ctx_parts else (chief_complaint or "none")
        trace_sink: list[dict[str, Any]] = []
        kb_sink: list[dict[str, Any]] = []
        all_tools = build_patient_tools(
            mcp_client=mcp_client,
            db_manager=db_manager,
            trace_sink=trace_sink,
            kb_sink=kb_sink,
            session_context={
                "session_id": state.get("session_id"),
                "appointment_id": state.get("appointment_id"),
                "patient_email": intake.get("email"),
                "patient_phone": intake.get("phone"),
            },
        )
        task_scope, scoped_tools = select_scoped_tools(
            all_tools,
            user_input=user_input,
            has_active_appointment=bool(state.get("appointment_id")),
        )
        urgent_note = (
            "URGENT EVALUATION POLICY: Because high fever/weakness was reported (`URGENT_CLINICAL_ASSESSMENT`), "
            "do NOT imply the patient is safe or routine — clearly advise prompt same-day evaluation by a physician "
            "(and emergency care if severe warning signs develop).\n"
            if disp == "URGENT_CLINICAL_ASSESSMENT"
            else ""
        )
        docs_shown_note = (
            f"Physicians already displayed on screen: {len(retrieved_doctors)} ({speciality_or_issue or 'General Medicine'}) — "
            "tell the patient they can select a physician above to book rather than repeating the doctor list.\n"
            if retrieved_doctors
            else ""
        )
        pending_req_note = (
            f"Unresolved prior requests to mention briefly if helpful: {', '.join(pending_reqs)}.\n"
            if pending_reqs
            else ""
        )
        tool_sys = (
            f"You are the Hospital Care Coordinator at {settings.hospital_name}.\n"
            f"Patient Clinical Context: {ctx_line}\n"
            f"Recorded Safety Q&A: {safety_answers or 'None'}\n"
            f"Care Disposition: {disp}\n"
            f"{urgent_note}"
            f"{docs_shown_note}"
            f"{pending_req_note}"
            f"Active Least-Privilege Scope: {task_scope}\n"
            f"Question / Request: {redact_pii(str(topic))}\n\n"
            "INSTRUCTIONS:\n"
            "- Call `retrieve_hospital_knowledge` whenever the patient asks about visiting hours, address, phone numbers, "
            "hospital policies, GP vs specialist roles, or FAQs. Call `list_hospital_departments` for department/surgical scope.\n"
            "- Call `get_appointment_details`, `reschedule_patient_appointment`, `cancel_patient_appointment`, or "
            "`check_doctor_availability` ONLY if the user specifically asks about an Appointment ID or slot availability.\n"
            "- Do NOT invoke unnecessary tools or doctor searches for simple questions.\n"
            "- If asked why GP team was suggested or whether there is a problem with GPs, clarify directly that there is no problem with our General Physician team.\n"
            f"{_CONCISE_STYLE_RULES}"
        )
        streamed = False
        try:
            raw_reply, telemetry = await run_tool_augmented_turn(
                llm_provider=llm_provider,
                tools=scoped_tools,
                system_prompt=tool_sys,
                user_messages=_build_conversation_messages(state, user_input),
                max_tool_rounds=2,
                trace_sink=trace_sink,
            )
            has_verified_appt = bool(
                state.get("booking_confirmed")
                or any(
                    t.get("tool")
                    in {
                        "get_appointment_details",
                        "reschedule_patient_appointment",
                        "cancel_patient_appointment",
                    }
                    and t.get("status") == "ok"
                    for t in trace_sink
                )
            )
            reply = sanitize_patient_output(raw_reply, booking_confirmed=has_verified_appt)
            if token_callback is not None and not (cancel_event and cancel_event.is_set()):
                await token_callback(reply)
                streamed = True
        except asyncio.CancelledError:
            raise
        except Exception:
            fallback_docs = retrieve_knowledge(user_input, top_k=2, access_level="patient")
            for d in fallback_docs:
                kb_sink.append(d.to_metadata_dict())
            if "gp" in user_input.lower() or "general physician" in user_input.lower():
                reply = sanitize_patient_output(
                    "There is no problem with our General Physician team — they are well suited for initial evaluations and can refer you to a specialist if needed."
                )
            elif disp == "URGENT_CLINICAL_ASSESSMENT":
                reply = sanitize_patient_output(
                    "Since you have a high fever with weakness, please arrange a prompt same-day evaluation by selecting one of the physicians above "
                    f"(or seek emergency care at **{settings.hospital_emergency_phone}** if trouble breathing, stiff neck, confusion, or inability to keep fluids down develops)."
                )
            elif fallback_docs:
                reply = sanitize_patient_output(fallback_docs[0].content)
            else:
                reply = sanitize_patient_output(
                    f"**{settings.hospital_name}** is located at **{settings.hospital_location}** "
                    f"(Visiting hours: {settings.hospital_visiting_hours}). Care Desk: **{settings.hospital_desk_phone}**."
                )
            telemetry = {}
        pending_q = state.get("pending_question")
        pending_f = state.get("pending_field")
        if workflow_stage == "PATIENT_DETAILS_COLLECTION" and pending_q and not state.get("booking_confirmed"):
            reply = f"{reply}\n\n*(Continuing your appointment draft — {pending_q})*"
        return {
            "mcp_server_used": "none",
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "pending_field": pending_f,
            "pending_question": pending_q,
            "pending_clinical_question": None,
            "selected_doctor": selected_doctor,
            "selected_doctor_id": state.get("selected_doctor_id"),
            "patient_intake": intake,
            "appointment_draft_status": state.get("appointment_draft_status") or ("COLLECTING" if pending_f else None),
            "workflow_stage": state.get("workflow_stage") or "CARE_COORDINATION",
            "response_type": resp_kind,
            "stream_emitted": streamed,
            "final_response": reply,
            "tool_trace": trace_sink,
            "retrieved_knowledge_docs": kb_sink,
            "agent_route": state.get("agent_route") or "agent3_direct_answer",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 2: Hospital-scoped greetings & operational questions (Tool-augmented for info/FAQs; fast-path for greetings)
    if care_pathway in {"greeting", "hospital_info"} or (
        intent == "Non-medical" and workflow_stage != "FOLLOW_UP_REQUIRED" and not retrieved_doctors
    ):
        trace_sink_2: list[dict[str, Any]] = []
        kb_sink_2: list[dict[str, Any]] = []
        is_pure_greeting = care_pathway == "greeting" or bool(
            re.fullmatch(r"\s*(hi|hello|hey|good\s+(?:morning|afternoon|evening)|namaste|thanks|thank\s+you)[!.?\s]*", user_input, re.I)
        )
        streamed = False
        if is_pure_greeting:
            prompt = [
                SystemMessage(
                    content=(
                        f"You are the Hospital Care Coordinator at {settings.hospital_name}. "
                        "Reply warmly in 1–2 short sentences greeting the patient and asking how you can help today "
                        "(symptoms, hospital services, or appointments). Never diagnose or prescribe."
                    )
                ),
                HumanMessage(content=redact_pii(user_input)),
            ]
            try:
                raw_reply, telemetry, streamed = await _generate_or_stream_text(
                    llm_provider,
                    prompt,
                    token_callback=token_callback,
                    cancel_event=cancel_event,
                    state=state,
                )
                reply = sanitize_patient_output(raw_reply)
            except asyncio.CancelledError:
                raise
            except Exception:
                reply = (
                    f"Hello! Welcome to **{settings.hospital_name}**. How can I help you with your health concerns or appointments today?"
                )
                telemetry = {}
        else:
            all_tools_2 = build_patient_tools(
                mcp_client=mcp_client,
                db_manager=db_manager,
                trace_sink=trace_sink_2,
                kb_sink=kb_sink_2,
                session_context={
                    "session_id": state.get("session_id"),
                    "appointment_id": state.get("appointment_id"),
                    "patient_email": intake.get("email"),
                    "patient_phone": intake.get("phone"),
                },
            )
            task_scope_2, scoped_tools_2 = select_scoped_tools(
                all_tools_2,
                user_input=user_input,
                has_active_appointment=bool(state.get("appointment_id")),
            )
            tool_sys_2 = (
                f"You are the Hospital Care Coordinator at {settings.hospital_name}.\n"
                f"Active Least-Privilege Scope: {task_scope_2}\n"
                "Answer ONLY hospital-related inquiries using the provided authorized tools.\n"
                "- Use `retrieve_hospital_knowledge` for visiting hours, location, phones, policies, or FAQs.\n"
                "- Use `list_hospital_departments` when asked what departments/services are available.\n"
                "- Use `get_appointment_details` / `reschedule_patient_appointment` / `cancel_patient_appointment` when an APT-... ID is provided.\n"
                f"{_CONCISE_STYLE_RULES}"
            )
            try:
                raw_reply, telemetry = await run_tool_augmented_turn(
                    llm_provider=llm_provider,
                    tools=scoped_tools_2,
                    system_prompt=tool_sys_2,
                    user_messages=_build_conversation_messages(state, user_input),
                    max_tool_rounds=2,
                    trace_sink=trace_sink_2,
                )
                has_verified_appt_2 = bool(
                    state.get("booking_confirmed")
                    or any(
                        t.get("tool")
                        in {
                            "get_appointment_details",
                            "reschedule_patient_appointment",
                            "cancel_patient_appointment",
                        }
                        and t.get("status") == "ok"
                        for t in trace_sink_2
                    )
                )
                reply = sanitize_patient_output(raw_reply, booking_confirmed=has_verified_appt_2)
                if token_callback is not None and not (cancel_event and cancel_event.is_set()):
                    await token_callback(reply)
                    streamed = True
            except asyncio.CancelledError:
                raise
            except Exception:
                fallback_docs = retrieve_knowledge(user_input, top_k=2, access_level="patient")
                for d in fallback_docs:
                    kb_sink_2.append(d.to_metadata_dict())
                reply = sanitize_patient_output(
                    fallback_docs[0].content
                    if fallback_docs
                    else f"Welcome to **{settings.hospital_name}**. Our visiting hours are {settings.hospital_visiting_hours}. How may I assist you?"
                )
                telemetry = {}
        return {
            "mcp_server_used": "none",
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "workflow_stage": "GREETING" if care_pathway == "greeting" else "COMPLAINT_UNDERSTANDING",
            "response_type": "conversational",
            "stream_emitted": streamed,
            "final_response": reply,
            "tool_trace": trace_sink_2,
            "retrieved_knowledge_docs": kb_sink_2,
            "agent_route": "agent3_non_medical",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 3: Adaptive Clinical Intake / Service Clarification (BEFORE showing any doctors!)
    if workflow_stage == "FOLLOW_UP_REQUIRED":
        known_parts = [f"{k.replace('_', ' ')}: {v}" for k, v in clinical_profile.items() if v]
        known_summary = ", ".join(known_parts) if known_parts else "none collected yet"
        follow_ups = list(assessment.get("follow_up_questions") or [])
        suggested_q = state.get("followup_question") or (
            follow_ups[0] if follow_ups else None
        )
        if suggested_q and re.search(
            r"\b(full\s+name|your\s+name|phone\s+number|email\s+address|contact\s+number)\b",
            suggested_q,
            re.I,
        ):
            suggested_q = None
        denied_list = list(clinical_profile.get("denied_symptoms") or [])
        denied_note = (
            f"Explicitly DENIED symptoms (NEVER ask again): {', '.join(denied_list)}\n"
            if denied_list
            else ""
        )
        asked_topics = list(state.get("safety_questions_asked") or [])
        asked_note = f"Already covered safety topics: {', '.join(asked_topics)}\n" if asked_topics else ""
        pending_reqs = list(state.get("pending_requests") or [])
        pending_req_note = f"Unresolved prior requests to remember: {', '.join(pending_reqs)}\n" if pending_reqs else ""
        diag_note = (
            "The patient asked for a diagnosis — note briefly that only a physician can make a medical diagnosis.\n"
            if asks_for_diagnosis
            else ""
        )
        asks_relief = bool(
            re.search(
                r"\b(immediate\s+(?:pain\s+)?relief|pain\s+relief|steps?\s+can\s+i\s+take|"
                r"what\s+can\s+i\s+do|home\s+(?:care|remed)|ease\s+the|feel\s+better)\b",
                user_input,
                re.I,
            )
        )
        relief_note = (
            "Patient asked for relief steps: share 2 brief non-medication comfort tips (rest, hydration) before your question.\n"
            if asks_relief
            else ""
        )
        q_hint = (
            f"Targeted question to ask (NEVER ask for name/phone/email): {suggested_q}\n"
            if suggested_q
            else "Ask ONE concise question about the missing clinical detail or surgical condition (NEVER ask for name, phone, or email).\n"
        )
        followup_prompt = [
            SystemMessage(
                content=(
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name}.\n"
                    f"Current concern: {chief_complaint}\n"
                    f"Already collected (DO NOT re-ask): {known_summary}\n"
                    f"{denied_note}"
                    f"{asked_note}"
                    f"{pending_req_note}"
                    f"{diag_note}"
                    f"{relief_note}"
                    f"{q_hint}"
                    f"{_CONCISE_STYLE_RULES}\n"
                    "Do not list doctors yet."
                )
            ),
            *_build_conversation_messages(state, user_input),
        ]
        streamed = False
        try:
            raw_reply, telemetry, streamed = await _generate_or_stream_text(
                llm_provider,
                followup_prompt,
                token_callback=token_callback,
                cancel_event=cancel_event,
                state=state,
            )
            reply = sanitize_patient_output(raw_reply)
        except asyncio.CancelledError:
            raise
        except Exception:
            reply = _deterministic_followup_question(chief_complaint, clinical_profile, suggested_q)
            telemetry = {}

        if asks_for_diagnosis and "cannot" not in reply.lower() and "diagnos" not in reply.lower():
            reply = (
                "I cannot make a medical diagnosis—only a qualified physician can—so let me gather a quick detail first.\n\n"
                + reply
            )

        return {
            "mcp_server_used": "none",
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "pending_clinical_question": suggested_q or reply[:240],
            "workflow_stage": "FOLLOW_UP_REQUIRED",
            "response_type": "clarification",
            "stream_emitted": streamed,
            "final_response": reply,
            "agent_route": "agent3_clinical_intake",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 4: Active doctor list continuation (doctor switch, best-doctor, cancel, or incremental booking)
    pending_field = state.get("pending_field")
    is_continuation = (
        state.get("agent_route", "").startswith("agent1_switch")
        or state.get("agent_route", "").startswith("agent1_intake")
        or doctor_switch_requested
        or bool(pending_field)
    )
    if is_continuation and retrieved_doctors:
        active_roster = [
            d for d in retrieved_doctors if d.get("doctor_name") not in rejected_doctors
        ] or retrieved_doctors
        extracted = _regex_fallback_intake(user_input, active_roster)
        extracted, ext_fields_regex, regex_err = _apply_pending_field_extraction(
            user_input, pending_field, extracted
        )
        word_count = len(user_input.split())
        is_concise_single_reply = (
            word_count <= 4
            and bool(pending_field)
            and bool(ext_fields_regex)
        )
        need_llm_intake = (
            not extracted.wants_doctor_switch
            and not extracted.wants_cancel_booking
            and not extracted.wants_best_doctor
            and not is_concise_single_reply
        )
        intake_telemetry: dict[str, Any] = {}
        if need_llm_intake:
            try:
                today_obj = crud._hospital_today()
                today_iso = f"{today_obj.isoformat()} ({today_obj.strftime('%A')})"
                numbered_docs = ", ".join(
                    f"[{idx + 1}] {d['doctor_name']}" for idx, d in enumerate(active_roster[:25])
                )
                struct_prompt = [
                    SystemMessage(
                        content=(
                            "Extract booking intent and ALL patient intake details mentioned anywhere in the message.\n"
                            "Rules:\n"
                            "- Set wants_doctor_switch=True ONLY if the patient explicitly asks for a different/another doctor or rejects a specific doctor.\n"
                            "- If the patient refuses to enter details, says they don't want to fill them, or asks you to fill/guess/generate sample or dummy details (e.g., 'fill sample data', 'just fill yourself'), set refuses_or_asks_autofill=True, wants_doctor_switch=False, and leave personal fields null.\n"
                            "- If the patient asks a question or expresses hesitation without giving fields or switching doctors, set conversational_question and wants_doctor_switch=False.\n"
                            "- Resolve ordinals like 'the second one' using the numbered list and match exact doctor name.\n"
                            "- Extract: full_name (person's name only), age (0-120), gender (Male/Female/Other), phone, email, "
                            f"appointment_date (YYYY-MM-DD from today={today_iso}), appointment_time (HH:MM 24h), confirm_booking.\n"
                            f"Pending question field: {pending_field or 'none'}. "
                            f"Available doctors: {numbered_docs}"
                        )
                    ),
                    HumanMessage(content=user_input),
                ]
                res = await llm_provider.ainvoke_structured(
                    IntakeExtraction, struct_prompt
                )
                llm_ext: IntakeExtraction = res.value
                intake_telemetry = {
                    "llm_provider": res.llm_provider,
                    "llm_model": res.llm_model,
                    "prompt_tokens": int(state.get("prompt_tokens") or 0) + res.prompt_tokens,
                    "completion_tokens": int(state.get("completion_tokens") or 0) + res.completion_tokens,
                    "total_tokens": int(state.get("total_tokens") or 0) + res.total_tokens,
                    "estimated_cost_usd": round(
                        float(state.get("estimated_cost_usd") or 0.0) + res.estimated_cost_usd,
                        6,
                    ),
                    "latency_ms": int(state.get("latency_ms") or 0) + res.latency_ms,
                }
                clean_llm_sel = _clean_opt_str(llm_ext.selected_doctor)
                clean_llm_name = _clean_opt_str(llm_ext.full_name)
                clean_llm_gender = _clean_opt_str(llm_ext.gender)
                clean_llm_phone = _clean_opt_str(llm_ext.phone)
                clean_llm_email = _clean_opt_str(llm_ext.email)
                clean_llm_date_raw = _clean_opt_str(llm_ext.appointment_date)
                clean_llm_time_raw = _clean_opt_str(llm_ext.appointment_time)
                clean_llm_bg = _clean_opt_str(llm_ext.blood_group)
                clean_llm_ec = _clean_opt_str(llm_ext.emergency_contact)

                llm_date = (
                    parse_relative_or_natural_date(clean_llm_date_raw) or clean_llm_date_raw
                    if clean_llm_date_raw
                    else None
                )
                llm_time = (
                    _parse_natural_time(clean_llm_time_raw) or clean_llm_time_raw
                    if clean_llm_time_raw
                    else None
                )
                _has_weekday_hint = bool(
                    re.search(
                        r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b",
                        user_input,
                        re.I,
                    )
                )
                # LLM extraction takes precedence over regex on natural-language / multi-field messages,
                # except deterministic weekday calendar arithmetic where LLMs often miss the current weekday.
                extracted = IntakeExtraction(
                    wants_doctor_switch=llm_ext.wants_doctor_switch or extracted.wants_doctor_switch,
                    wants_best_doctor=llm_ext.wants_best_doctor or extracted.wants_best_doctor,
                    wants_cancel_booking=llm_ext.wants_cancel_booking or extracted.wants_cancel_booking,
                    rejected_doctor_names=llm_ext.rejected_doctor_names or extracted.rejected_doctor_names,
                    selected_doctor=clean_llm_sel or extracted.selected_doctor,
                    full_name=clean_llm_name or extracted.full_name,
                    age=llm_ext.age if llm_ext.age is not None else extracted.age,
                    gender=clean_llm_gender or extracted.gender,
                    phone=clean_llm_phone or extracted.phone,
                    email=clean_llm_email or extracted.email,
                    appointment_date=(
                        (extracted.appointment_date or llm_date)
                        if _has_weekday_hint
                        else (llm_date or extracted.appointment_date)
                    ),
                    appointment_time=llm_time or extracted.appointment_time,
                    blood_group=clean_llm_bg or extracted.blood_group,
                    emergency_contact=clean_llm_ec or extracted.emergency_contact,
                    confirm_booking=llm_ext.confirm_booking or extracted.confirm_booking,
                    refuses_or_asks_autofill=bool(llm_ext.refuses_or_asks_autofill),
                    conversational_question=_clean_opt_str(llm_ext.conversational_question),
                )
                if regex_err and (
                    clean_llm_name
                    or llm_ext.refuses_or_asks_autofill
                    or llm_ext.conversational_question
                ):
                    regex_err = None
            except Exception:
                pass

        # Handle explicit booking cancellation
        if extracted.wants_cancel_booking:
            cancel_reply = sanitize_patient_output(
                "I have cancelled your current appointment draft and cleared the temporary booking details. "
                "Let me know whenever you'd like to select a different physician or start a new request."
            )
            return {
                "selected_doctor": None,
                "selected_doctor_id": None,
                "patient_intake": {},
                "pending_field": None,
                "pending_question": None,
                "extracted_field": "cancel_booking",
                "appointment_draft_status": "CANCELLED",
                "booking_confirmed": False,
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "workflow_stage": "DOCTOR_DISCOVERY",
                "response_type": "conversational",
                "stream_emitted": False,
                "final_response": cancel_reply,
                "agent_route": "agent3_booking_cancelled",
                "messages": [AIMessage(content=cancel_reply)],
            }

        # Handle refusal/autofill/sample-data request or conversational question during active booking WITHOUT dropping selected_doctor
        no_fields_extracted = not any(
            [
                extracted.full_name,
                extracted.age is not None,
                extracted.gender,
                extracted.phone,
                extracted.email,
                extracted.appointment_date,
                extracted.appointment_time,
                extracted.selected_doctor,
                extracted.wants_best_doctor,
                extracted.wants_cancel_booking,
                extracted.confirm_booking,
            ]
        )
        if no_fields_extracted and (
            extracted.refuses_or_asks_autofill
            or (extracted.conversational_question and not extracted.wants_doctor_switch)
        ):
            missing_now: list[str] = [
                label
                for key, label in (
                    ("full_name", "Full Name"),
                    ("age", "Age"),
                    ("gender", "Gender"),
                    ("phone", "Phone Number"),
                    ("email", "Email"),
                    ("appointment_date", "Preferred Date"),
                    ("appointment_time", "Preferred Time Slot"),
                )
                if (intake.get(key) is None if key == "age" else not intake.get(key))
            ]
            if not selected_doctor:
                missing_now.insert(0, "Preferred Doctor")
            saved_summary = ", ".join(
                f"{k.replace('_', ' ').title()}: {v}"
                for k, v in (
                    ("full_name", intake.get("full_name")),
                    ("age", intake.get("age")),
                    ("gender", intake.get("gender")),
                    ("phone", intake.get("phone")),
                    ("email", intake.get("email")),
                    ("appointment_date", intake.get("appointment_date")),
                    ("appointment_time", intake.get("appointment_time")),
                )
                if v
            )
            missing_labels = ", ".join(missing_now)
            fallback_deflect = (
                "For patient safety and accurate hospital registration, I cannot make up or auto-fill personal details on your behalf. "
                + (
                    f"Your booking draft with **{selected_doctor}** ({saved_summary}) is still saved — "
                    if selected_doctor and saved_summary
                    else ""
                )
                + (
                    f"please share your remaining details ({missing_labels}), click **Select & Book** on the doctor card, or say **\"cancel\"** anytime."
                    if missing_labels
                    else "please let me know if you'd like to confirm or say **\"cancel\"**."
                )
            )
            deflect_reply = fallback_deflect
            try:
                deflect_sys = (
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name}.\n"
                    f"Active booking draft: Doctor={selected_doctor or 'unselected'}; Saved={saved_summary or 'none'}; "
                    f"Still needed={missing_labels or 'none'}.\n"
                    "The patient just declined to fill their details, asked you to auto-fill/generate sample data, or asked a question during booking.\n"
                    "Respond naturally in 2-3 concise sentences:\n"
                    "1. Clearly explain that for patient safety, privacy, and hospital registration accuracy, you cannot fabricate, guess, or provide sample/placeholder personal details.\n"
                    "2. Reassure them their current progress is saved and let them reply with their real remaining details, use Select & Book on the card, or say 'cancel' to stop.\n"
                    "NEVER output sample/dummy phone numbers, emails (like @example.com), or guessed fields, and NEVER switch or remove their selected doctor.\n"
                    f"{_CONCISE_STYLE_RULES}"
                )
                raw_deflect, deflect_tel, streamed_deflect = await _generate_or_stream_text(
                    llm_provider,
                    [SystemMessage(content=deflect_sys), *_build_conversation_messages(state, user_input)],
                    token_callback=token_callback,
                    cancel_event=cancel_event,
                    state=state,
                )
                cand_deflect = sanitize_patient_output(raw_deflect)
                if cand_deflect and not re.search(r"example\.com|123-456-7890", cand_deflect, re.I):
                    deflect_reply = cand_deflect
                    intake_telemetry = deflect_tel
            except asyncio.CancelledError:
                raise
            except Exception:
                streamed_deflect = False
            return {
                "selected_doctor": selected_doctor,
                "selected_doctor_id": state.get("selected_doctor_id"),
                "patient_intake": intake,
                "pending_field": pending_field,
                "pending_question": state.get("pending_question"),
                "extracted_field": "intake_deflection",
                "doctor_switch_requested": False,
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "workflow_stage": "PATIENT_DETAILS_COLLECTION",
                "response_type": "conversational",
                "stream_emitted": streamed_deflect if "streamed_deflect" in locals() else False,
                "final_response": deflect_reply,
                "agent_route": "agent3_intake_deflection",
                "messages": [AIMessage(content=deflect_reply)],
                **intake_telemetry,
            }

        # Handle doctor rejection / switching
        if extracted.wants_doctor_switch or extracted.rejected_doctor_names or doctor_switch_requested:
            for rej in extracted.rejected_doctor_names:
                matched_rej = _match_doctor_in_roster(rej, retrieved_doctors)
                if matched_rej and matched_rej not in rejected_doctors:
                    rejected_doctors.append(matched_rej)

            if not extracted.rejected_doctor_names:
                target_to_exclude = selected_doctor or (
                    next(
                        (
                            d["doctor_name"]
                            for d in retrieved_doctors
                            if d["doctor_name"] not in rejected_doctors
                        ),
                        None,
                    )
                )
                if target_to_exclude and target_to_exclude not in rejected_doctors:
                    rejected_doctors.append(target_to_exclude)
                    if selected_doctor == target_to_exclude:
                        selected_doctor = None

            remaining = [
                d for d in retrieved_doctors if d["doctor_name"] not in rejected_doctors
            ]
            if not remaining:
                reply = (
                    f"You have reviewed all {len(retrieved_doctors)} available physicians for "
                    f"**{speciality_or_issue}**. Would you like to reset the list, explore another department, "
                    f"or speak with our Care Desk at **{settings.hospital_desk_phone}**?"
                )
            else:
                reply = (
                    f"Of course — I have updated your **{speciality_or_issue}** physician list "
                    f"({len(remaining)} doctors remaining):\n\n"
                    f"{_format_doctors_summary(remaining)}\n\n"
                    "Please select any doctor you prefer (either by clicking their card or typing their name), "
                    "or let me know if you'd like to see more options."
                )
            reply = sanitize_patient_output(reply)
            return {
                "rejected_doctors": rejected_doctors,
                "selected_doctor": selected_doctor,
                "selected_doctor_id": state.get("selected_doctor_id") if selected_doctor else None,
                "pending_field": None,
                "pending_question": None,
                "extracted_field": "switch_doctor",
                "doctor_switch_requested": False,
                "show_doctors_in_response": True,
                "show_guidance_in_response": False,
                "workflow_stage": "DOCTOR_DISCOVERY",
                "response_type": "doctor_results",
                "stream_emitted": False,
                "final_response": reply,
                "agent_route": "agent3_doctor_switch",
                "messages": [AIMessage(content=reply)],
            }

        # Handle "Book with best one" using verified qualifications + live availability
        best_doc_note = ""
        selected_doctor_id = state.get("selected_doctor_id")
        if extracted.wants_best_doctor and not extracted.selected_doctor:
            best_doc, best_date, best_slot = await _select_best_available_doctor(
                retrieved_doctors, rejected_doctors, speciality_or_issue, db_manager
            )
            if best_doc:
                selected_doctor = best_doc["doctor_name"]
                selected_doctor_id = _doctor_id_of(best_doc)
                avail_phrase = (
                    f"with live opening on {best_date} at {best_slot}"
                    if best_date and best_slot
                    else "in the active hospital roster"
                )
                best_doc_note = (
                    f"Based on verified department match, postgraduate credentials, and live schedule availability, "
                    f"I have selected **{selected_doctor}** ({avail_phrase}; "
                    "other qualified physicians from your list remain available anytime if you prefer to switch).\n\n"
                )

        # Inline field-level validation & update without discarding previously collected details
        validation_notes: list[str] = []
        if regex_err:
            validation_notes.append(regex_err)

        saved_now: list[str] = []
        if extracted.selected_doctor:
            matched = _match_doctor_in_roster(
                extracted.selected_doctor, retrieved_doctors
            )
            if matched:
                if selected_doctor and matched != selected_doctor and intake.get("appointment_date") and intake.get("appointment_time"):
                    # Doctor changed mid-booking -> revalidate live availability before keeping old slot
                    intake.pop("appointment_time", None)
                selected_doctor = matched
                matched_obj = next(
                    (d for d in retrieved_doctors if d.get("doctor_name") == matched),
                    None,
                )
                selected_doctor_id = _doctor_id_of(matched_obj) or matched
                saved_now.append("selected_doctor")
        if extracted.full_name:
            clean_fn = " ".join(extracted.full_name.split())
            if len(clean_fn) >= 2:
                intake["full_name"] = clean_fn
                saved_now.append("full_name")
        if extracted.age is not None:
            if 0 <= int(extracted.age) <= 120:
                intake["age"] = int(extracted.age)
                saved_now.append("age")
            else:
                validation_notes.append("Please enter a valid patient age between 0 and 120.")
        if extracted.gender:
            intake["gender"] = extracted.gender
            saved_now.append("gender")
        if extracted.phone:
            digits = re.sub(r"\D", "", extracted.phone)
            if 8 <= len(digits) <= 15:
                intake["phone"] = " ".join(extracted.phone.split())
                saved_now.append("phone")
            else:
                validation_notes.append("Phone number must contain 8 to 15 digits.")
        if extracted.email:
            if _EMAIL_FIND_RE.fullmatch(extracted.email.strip()):
                intake["email"] = extracted.email.strip().lower()
                saved_now.append("email")
            else:
                validation_notes.append("Please provide a valid email address.")
        if extracted.appointment_date:
            cand_date = extracted.appointment_date.strip()
            try:
                crud._validate_slot(cand_date, "10:00", enforce_window=True)
                intake["appointment_date"] = cand_date
                saved_now.append("appointment_date")
            except ValueError as exc:
                validation_notes.append(str(exc))
        if extracted.appointment_time:
            cand_time = extracted.appointment_time.strip()
            if cand_time in crud.CLINIC_SLOTS:
                # Check live slot availability if date & doctor are already set
                slot_free = True
                if selected_doctor and intake.get("appointment_date"):
                    try:
                        async with db_manager.session_factory() as session:
                            slots = await crud.get_available_slots(
                                session, selected_doctor, intake["appointment_date"]
                            )
                        avail_set = {s["time"] for s in slots if s.get("available")}
                        if cand_time not in avail_set:
                            slot_free = False
                            validation_notes.append(
                                f"The {cand_time} slot with {selected_doctor} on {intake['appointment_date']} is already booked. "
                                f"Available slots: {', '.join(sorted(avail_set)[:6]) or 'none remaining on this date'}."
                            )
                    except ValueError as exc:
                        slot_free = False
                        validation_notes.append(str(exc))
                if slot_free:
                    intake["appointment_time"] = cand_time
                    saved_now.append("appointment_time")
            else:
                validation_notes.append(
                    f"'{cand_time}' is not a valid clinic slot. Available clinic hours: {', '.join(crud.CLINIC_SLOTS[:8])}."
                )
        if extracted.blood_group:
            intake["blood_group"] = extracted.blood_group
        if extracted.emergency_contact:
            intake["emergency_contact"] = extracted.emergency_contact

        # Auto-pick earliest verified clinic slot when user says "whatever you like" / "any slot"
        if (
            not intake.get("appointment_time")
            and _FLEXIBLE_TIME_RE.search(user_input)
            and selected_doctor
            and intake.get("appointment_date")
        ):
            try:
                async with db_manager.session_factory() as session:
                    slots = await crud.get_available_slots(
                        session, selected_doctor, intake["appointment_date"]
                    )
                open_slots = [s["time"] for s in slots if s.get("available")]
                if open_slots:
                    intake["appointment_time"] = open_slots[0]
                    saved_now.append("appointment_time")
            except ValueError:
                pass

        # Backfill previously volunteered demographics (name/age/gender) so patients are never asked to repeat
        if not intake.get("full_name") or intake.get("age") is None or not intake.get("gender"):
            for hist_msg in reversed(state.get("messages") or []):
                if isinstance(hist_msg, HumanMessage):
                    hist_ext = _regex_fallback_intake(str(hist_msg.content or ""), [])
                    if not intake.get("full_name") and hist_ext.full_name:
                        intake["full_name"] = hist_ext.full_name
                    if intake.get("age") is None and hist_ext.age is not None and 0 <= int(hist_ext.age) <= 120:
                        intake["age"] = int(hist_ext.age)
                    if not intake.get("gender") and hist_ext.gender:
                        intake["gender"] = hist_ext.gender

        # Determine single ordered next pending field & human-friendly question
        next_field: str | None = None
        next_question: str | None = None
        if not selected_doctor:
            next_field = "DOCTOR"
            next_question = "Which doctor from the list would you like to book with?"
        elif not intake.get("full_name"):
            next_field = "FULL_NAME"
            next_question = "May I have the patient's **Full Name**?"
        elif intake.get("age") is None:
            next_field = "AGE"
            next_question = f"Thank you, {intake['full_name']}. What is your **Age**?"
        elif not intake.get("gender"):
            next_field = "GENDER"
            next_question = "What is your **Gender** (Male, Female, or Other)?"
        elif not intake.get("phone"):
            next_field = "PHONE"
            next_question = "Please share your **Phone Number** (and **Email** if convenient)."
        elif not intake.get("email"):
            next_field = "EMAIL"
            next_question = "Please provide your **Email** address."
        elif not intake.get("appointment_date"):
            next_field = "APPOINTMENT_DATE"
            next_question = "Which **appointment date** within the next 30 days would you prefer?"
        elif not intake.get("appointment_time"):
            next_field = "APPOINTMENT_TIME"
            next_question = f"What **time slot** would you prefer on **{intake['appointment_date']}**?"

        missing: list[str] = []
        if not intake.get("full_name"):
            missing.append("Full Name")
        if intake.get("age") is None and not intake.get("gender"):
            missing.append("Age & Gender")
        elif intake.get("age") is None:
            missing.append("Age")
        elif not intake.get("gender"):
            missing.append("Gender")
        if not intake.get("phone") and not intake.get("email"):
            missing.append("Phone Number & Email")
        elif not intake.get("phone"):
            missing.append("Phone Number")
        elif not intake.get("email"):
            missing.append("Email")
        if not selected_doctor:
            missing.append("Preferred Doctor (choose from the displayed roster)")
        if not intake.get("appointment_date") and not intake.get("appointment_time"):
            missing.append("Preferred Date (YYYY-MM-DD) & Time Slot (HH:MM)")
        elif not intake.get("appointment_date"):
            missing.append("Preferred Date (YYYY-MM-DD)")
        elif not intake.get("appointment_time"):
            missing.append("Preferred Time Slot (HH:MM)")

        if missing:
            slot_hint = ""
            if selected_doctor and intake.get("appointment_date") and not intake.get("appointment_time"):
                if status_callback:
                    await status_callback("checking_slots", "Looking for appointment slots...")
                try:
                    async with db_manager.session_factory() as session:
                        slots = await crud.get_available_slots(
                            session, selected_doctor, intake["appointment_date"]
                        )
                    open_slots = [s["time"] for s in slots if s["available"]]
                    if open_slots:
                        slot_hint = (
                            f"\n\nAvailable slots for **{selected_doctor}** on **{intake['appointment_date']}**: "
                            + ", ".join(open_slots[:8])
                        )
                except ValueError:
                    pass

            saved_summary_line = ""
            if len(saved_now) >= 2:
                label_map = {
                    "full_name": ("Name", intake.get("full_name")),
                    "age": ("Age", intake.get("age")),
                    "gender": ("Gender", intake.get("gender")),
                    "phone": ("Phone", intake.get("phone")),
                    "email": ("Email", intake.get("email")),
                    "appointment_date": ("Date", intake.get("appointment_date")),
                    "appointment_time": ("Time", intake.get("appointment_time")),
                }
                parts = [
                    f"{label_map[k][0]}: {label_map[k][1]}"
                    for k in saved_now
                    if k in label_map and label_map[k][1] is not None
                ]
                if parts:
                    saved_summary_line = f"Got it — I have recorded {', '.join(parts)}.\n\n"

            err_prefix = (
                "Notice: " + " ".join(validation_notes) + "\n\n"
                if validation_notes
                else ""
            )
            remaining_line = "\n- ".join(missing)
            reply = sanitize_patient_output(
                f"{best_doc_note}{saved_summary_line}{err_prefix}{next_question or ''}"
                f"{slot_hint}\n\n"
                f"Remaining required details:\n- {remaining_line}\n\n"
                "You can answer one question at a time, send multiple details together, "
                "or click **Select & Book** on any doctor card."
            )
            return {
                "selected_doctor": selected_doctor,
                "selected_doctor_id": selected_doctor_id,
                "patient_intake": intake,
                "pending_field": next_field,
                "pending_question": next_question,
                "extracted_field": ",".join(saved_now) if saved_now else None,
                "appointment_draft_status": "COLLECTING",
                "booking_confirmed": False,
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "workflow_stage": "PATIENT_DETAILS_COLLECTION",
                "response_type": "appointment_options",
                "stream_emitted": False,
                "final_response": reply,
                "agent_route": "agent3_intake_prompt",
                "messages": [AIMessage(content=reply)],
                **intake_telemetry,
            }

        # All 5 requirements present -> protect transaction and persist
        if status_callback:
            await status_callback("booking_appointment", "Preparing your appointment details...")
        if mark_irreversible:
            await mark_irreversible()

        try:
            async with db_manager.session_factory() as session:
                _, appointment = await crud.book_appointment(
                    session,
                    idempotent=True,
                    full_name=intake["full_name"],
                    age=int(intake["age"]),
                    gender=intake["gender"],
                    phone=intake["phone"],
                    email=intake["email"],
                    doctor_name=str(selected_doctor),
                    speciality_or_issue=speciality_or_issue or "General Consultation",
                    care_type=care_type or "General",
                    appointment_date=intake["appointment_date"],
                    appointment_time=intake["appointment_time"],
                    symptoms_summary=intake.get("symptoms_summary") or chief_complaint,
                    blood_group=intake.get("blood_group"),
                    emergency_contact=intake.get("emergency_contact"),
                )
            reply = sanitize_patient_output(
                "Your appointment has been officially confirmed!\n\n"
                f"- **Appointment ID:** {appointment.appointment_id}\n"
                f"- **Patient:** {appointment.patient_name}\n"
                f"- **Doctor:** {appointment.doctor_name}\n"
                f"- **Department / Issue:** {appointment.speciality_or_issue} ({appointment.care_type})\n"
                f"- **Date & Time:** {appointment.appointment_date} at {appointment.appointment_time}\n"
                f"- **Status:** {appointment.status}\n\n"
                "Please arrive 15 minutes early with any prior medical records. "
                f"For changes or urgent questions, call {settings.hospital_desk_phone}.",
                booking_confirmed=True,
            )
            return {
                "selected_doctor": selected_doctor,
                "selected_doctor_id": selected_doctor_id,
                "patient_intake": intake,
                "pending_field": None,
                "pending_question": None,
                "extracted_field": "booking_confirmed",
                "appointment_draft_status": "CONFIRMED",
                "booking_confirmed": True,
                "appointment_id": appointment.appointment_id,
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "workflow_stage": "BOOKING_CONFIRMATION",
                "response_type": "booking_confirmation",
                "stream_emitted": False,
                "final_response": reply,
                "agent_route": "agent3_booking_confirmed",
                "messages": [AIMessage(content=reply)],
                **intake_telemetry,
            }
        except crud.SlotConflictError as exc:
            intake.pop("appointment_time", None)
            reply = sanitize_patient_output(
                f"{exc}\n\nPlease choose another time slot or another doctor from the available roster."
            )
            return {
                "selected_doctor": selected_doctor,
                "selected_doctor_id": selected_doctor_id,
                "patient_intake": intake,
                "pending_field": "APPOINTMENT_TIME",
                "pending_question": "What alternate time slot would you prefer?",
                "appointment_draft_status": "COLLECTING",
                "booking_confirmed": False,
                "workflow_stage": "APPOINTMENT_SELECTION",
                "response_type": "appointment_options",
                "stream_emitted": False,
                "final_response": reply,
                "agent_route": "agent3_slot_conflict",
                "messages": [AIMessage(content=reply)],
            }
        except ValueError as exc:
            reply = sanitize_patient_output(
                f"I noticed a validation issue with your booking details: {exc}\n"
                "Please review and resend your corrected details or use the guided booking form."
            )
            return {
                "selected_doctor": selected_doctor,
                "selected_doctor_id": selected_doctor_id,
                "patient_intake": intake,
                "pending_field": state.get("pending_field"),
                "pending_question": state.get("pending_question"),
                "appointment_draft_status": "COLLECTING",
                "booking_confirmed": False,
                "workflow_stage": "PATIENT_DETAILS_COLLECTION",
                "response_type": "appointment_options",
                "stream_emitted": False,
                "final_response": reply,
                "agent_route": "agent3_validation_error",
                "messages": [AIMessage(content=reply)],
            }

    # Case 5: Verified Care Coordination & Physician Discovery (Primary Care / Specialist / Multi-Specialty)
    remaining_doctors = [
        d for d in retrieved_doctors if d.get("doctor_name") not in rejected_doctors
    ]
    ctx_summary = ", ".join(
        f"{k.replace('_', ' ')}: {v}" for k, v in clinical_profile.items() if v
    )
    intake["symptoms_summary"] = redact_pii(
        f"{chief_complaint} ({ctx_summary})".strip(" ()")
    )

    disp = state.get("care_disposition") or "ROUTINE_CARE"
    pending_reqs = list(state.get("pending_requests") or [])
    ext_note = ""
    if unsupported_specialties:
        ext_names = ", ".join(unsupported_specialties)
        ext_note = (
            f" Note that **{ext_names}** is not in our online roster (our Care Desk at {settings.hospital_desk_phone} can assist with referrals if needed)."
        )
    pending_note = (
        f" When you're ready, let me know which condition your earlier {', '.join(pending_reqs)} request is for."
        if pending_reqs
        else ""
    )

    dept_display = (
        f"General Medicine ({speciality_or_issue})"
        if care_type == "General" and speciality_or_issue and speciality_or_issue != "General Medicine"
        else ("General Medicine" if care_type == "General" else (speciality_or_issue or "Clinical Care"))
    )
    rationale = (
        state.get("recommendation_rationale")
        or assessment.get("recommendation_rationale")
        or f"our {dept_display} team is an appropriate next step."
    )
    if disp == "URGENT_CLINICAL_ASSESSMENT":
        intro = (
            f"Thank you — even without current emergency warning signs, these symptoms warrant **prompt same-day evaluation** with our {dept_display} team "
            "(and immediate emergency care if severe warning signs develop)."
        )
    else:
        intro = (
            f"Based on what you've shared, consulting our **{dept_display}** team is an appropriate next step (I cannot diagnose or prescribe)."
        )
    if asks_for_diagnosis and "diagnos" not in intro.lower():
        intro = "Only a qualified clinician can make a medical diagnosis. " + intro

    streamed = False
    try:
        urgent_prompt_note = (
            "URGENCY: Disposition is URGENT_CLINICAL_ASSESSMENT — clearly recommend prompt same-day evaluation rather than implying everything is routine/safe.\n"
            if disp == "URGENT_CLINICAL_ASSESSMENT"
            else ""
        )
        synth_prompt = [
            SystemMessage(
                content=(
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name}.\n"
                    f"Verified Department: {dept_display} (care_type={care_type}). Rationale: {rationale}.\n"
                    "Always refer to the exact Verified Department above; NEVER call a specialist department 'primary care' or vice versa.\n"
                    f"{urgent_prompt_note}"
                    "The UI below this message already renders the full interactive physician cards and preparation checklist.\n"
                    "So DO NOT list doctor names or preparation bullet points in your reply — just write 2 concise, reassuring sentences "
                    "referencing the patient's symptoms, advising them to select any physician below to inspect slots or book, and noting you cannot diagnose or prescribe.\n"
                    f"{_CONCISE_STYLE_RULES}"
                )
            ),
            *_build_conversation_messages(state, user_input),
        ]
        raw_intro, telemetry, streamed = await _generate_or_stream_text(
            llm_provider,
            synth_prompt,
            token_callback=token_callback,
            cancel_event=cancel_event,
            state=state,
        )
        candidate_intro = sanitize_patient_output(raw_intro)
        if candidate_intro:
            intro = candidate_intro
    except asyncio.CancelledError:
        raise
    except Exception:
        telemetry = {}

    suffix = f"{ext_note}{pending_note}".strip()
    if streamed and token_callback is not None and suffix:
        await token_callback(" " + sanitize_patient_output(suffix))

    final_text = sanitize_patient_output(f"{intro} {suffix}".strip())
    kb_discovery = [
        d.to_metadata_dict()
        for d in retrieve_knowledge(
            f"{chief_complaint} {speciality_or_issue or ''}",
            categories=["referral_pathways", "patient_preparation"],
            top_k=2,
            access_level="patient",
        )
    ]
    mcp_tool_trace: list[dict[str, Any]] = []
    if state.get("mcp_server_used") in {"mcp_specialist_sql", "mcp_general_excel"}:
        mcp_tool_trace.append(
            {
                "tool": (
                    "get_specialists_and_guidance"
                    if state.get("mcp_server_used") == "mcp_specialist_sql"
                    else "get_general_physicians"
                ),
                "source": state.get("mcp_server_used"),
                "status": "ok",
                "count": len(remaining_doctors),
            }
        )
    return {
        "patient_intake": intake,
        "pending_field": None,
        "pending_question": None,
        "pending_clinical_question": None,
        "extracted_field": None,
        "selected_doctor_id": None,
        "appointment_draft_status": "NONE",
        "booking_confirmed": False,
        "appointment_id": None,
        "show_doctors_in_response": True,
        "show_guidance_in_response": bool(guidance_steps),
        "workflow_stage": "DOCTOR_DISCOVERY",
        "response_type": "doctor_results",
        "stream_emitted": streamed,
        "final_response": final_text,
        "tool_trace": mcp_tool_trace,
        "retrieved_knowledge_docs": kb_discovery,
        "agent_route": state.get("agent_route") or f"agent3_{care_type.lower() if care_type else 'clinical'}",
        "messages": [AIMessage(content=final_text)],
        **telemetry,
    }
