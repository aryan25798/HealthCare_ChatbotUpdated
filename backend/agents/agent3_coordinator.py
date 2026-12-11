"""Node 3: Agent 3 — Empathetic Clinical Intake, Care Coordination & Appointment Agent."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from backend.agents.domain_guard import validate_healthcare_response
from backend.agents.state import HospitalAgentState, IntakeExtraction
from backend.config import get_settings
from backend.database import crud
from backend.database.session import DatabaseManager
from backend.llm_provider import DualLLMProvider
from backend.security import redact_pii

_EMAIL_FIND_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_DATE_FIND_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TIME_FIND_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_AGE_FIND_RE = re.compile(r"\b(?:age\s*[:=]?\s*|i\s*am\s*|aged\s+)(\d{1,3})\b", re.I)
_PHONE_FIND_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-()]{7,14}\d)(?!\d)")

TokenCallback = Callable[[str], Awaitable[None]]
StatusCallback = Callable[[str, str], Awaitable[None]]
IrreversibleCallback = Callable[[], Awaitable[None]]


def sanitize_patient_output(text: str, *, booking_confirmed: bool = False) -> str:
    """Enforce healthcare-safe response formatting before returning text to patients."""
    return validate_healthcare_response(text, booking_confirmed=booking_confirmed)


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
            r"\b(don'?t\s+want|do\s+not\s+want|other\s+doctors?|another\s+doctor|who\s+else|"
            r"different\s+doctor|switch\s+doctor|more\s+doctors|show\s+remaining|not\s+this\s+doctor)\b",
            text,
            re.I,
        )
    )
    email_m = _EMAIL_FIND_RE.search(text)
    date_m = _DATE_FIND_RE.search(text)
    time_m = _TIME_FIND_RE.search(text)
    age_m = _AGE_FIND_RE.search(text)

    phone_val = None
    for pm in _PHONE_FIND_RE.finditer(text):
        candidate = pm.group(0).strip()
        if date_m and candidate == date_m.group(0):
            continue
        digits = re.sub(r"\D", "", candidate)
        if 8 <= len(digits) <= 15:
            phone_val = candidate
            break

    gender_val = None
    gm = re.search(r"\b(male|female|non-binary|other)\b", text, re.I)
    if gm:
        gender_val = gm.group(1).capitalize()

    name_val = None
    nm = re.search(
        r"(?:my\s+name\s+is|patient\s+name\s*[:=]?|name\s*[:=])\s*([A-Za-z][A-Za-z\s.'-]{1,60}?)(?=,|\.|;|\bage\b|\bphone\b|\bemail\b|$)",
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

    time_str = None
    if time_m:
        hh, mm = int(time_m.group(1)), int(time_m.group(2))
        time_str = f"{hh:02d}:{mm:02d}"

    return IntakeExtraction(
        wants_doctor_switch=wants_switch,
        rejected_doctor_names=rejected,
        selected_doctor=selected,
        full_name=name_val,
        age=int(age_m.group(1)) if age_m else None,
        gender=gender_val,
        phone=phone_val,
        email=email_m.group(0) if email_m else None,
        appointment_date=date_m.group(0) if date_m else None,
        appointment_time=time_str,
        confirm_booking=bool(re.search(r"\b(confirm|book|schedule)\b", text, re.I)),
    )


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
    """Return targeted clarifying question without repeating collected facts."""
    if suggested_q:
        return (
            f"Thank you for sharing what you're experiencing. To help coordinate the right care for you:\n\n"
            f"**{suggested_q}**"
        )
    missing_questions = [
        ("reported_duration", "When did these symptoms start, and have they been constant or recurring?"),
        ("reported_severity", "How severe would you rate the discomfort right now (mild, moderate, or severe)?"),
        ("associated_symptoms", "Are you experiencing any associated symptoms along with this (such as vision changes, nausea, swelling, dizziness, or fever)?"),
        ("reported_frequency", "How frequently does this occur, or does anything specific trigger or worsen it?"),
    ]
    for key, question in missing_questions:
        if not clinical_profile.get(key):
            return (
                f"I understand you are dealing with {complaint.lower() if len(complaint) < 60 else 'these symptoms'}. "
                "To ensure you are connected with the most appropriate department:\n\n"
                f"**{question}**"
            )
    return (
        "Thank you for sharing your symptoms. Could you share any other details that might help our care team direct your consultation?"
    )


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

    # Case 1A: Unavailable specialty department (do NOT silently substitute General Physicians or Cardiology!)
    if care_pathway == "unavailable_specialty" and not retrieved_doctors:
        missing_names = ", ".join(unsupported_specialties) or (speciality_or_issue or "that specialty")
        gp_note = (
            " If you would like an initial primary-care evaluation while arranging external specialist care, "
            "just let me know and I can check our available General Physicians."
            if assessment.get("primary_care_appropriate")
            else ""
        )
        text = sanitize_patient_output(
            f"Based on your concern, evaluation by a **{missing_names}** specialist may be appropriate.\n\n"
            f"However, **{settings.hospital_name}** does not currently have **{missing_names}** physicians "
            "registered in our online booking roster (our active specialist departments are "
            "Cardiology, Neurology, Orthopedics, and Gastroenterology).\n\n"
            f"To avoid offering an unverified physician, please contact our Hospital Care Desk at "
            f"**{settings.hospital_desk_phone}** for specialist referral guidance.{gp_note}\n\n"
            "Please note that I do not diagnose conditions or prescribe medications. "
            f"For urgent symptoms, call **{settings.hospital_emergency_phone}** immediately."
        )
        return {
            "workflow_stage": "HANDOFF_REQUIRED",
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
        review_reason = state.get("human_review_reason") or (
            "I could not verify a live physician match or high-confidence department pathway right now."
        )
        text = sanitize_patient_output(
            f"I want to make sure you receive accurate, verified care at **{settings.hospital_name}**.\n\n"
            f"{review_reason}\n\n"
            "Rather than guessing or steering you to an unverified physician, please connect with our Hospital Care Desk directly:\n"
            f"- **Appointment & Triage Care Desk:** {settings.hospital_desk_phone}\n"
            f"- **24/7 Emergency Department:** {settings.hospital_emergency_phone}\n\n"
            "Please note that I do not diagnose medical conditions or prescribe medications. "
            "If your symptoms worsen suddenly, please call emergency services immediately."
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
            "I hear your preference to consult a General Physician, and I can help coordinate that once we ensure it is safe. "
            if pref == "general_physician"
            else ""
        )
        known_parts = [f"{k.replace('_', ' ')}: {v}" for k, v in clinical_profile.items() if v]
        known_summary = ", ".join(known_parts) if known_parts else chief_complaint
        safety_prompt = [
            SystemMessage(
                content=(
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name}.\n"
                    f"Reported context: {known_summary}. {pref_ack}\n"
                    "Because severe (9–10/10) symptoms or new neurological changes can sometimes indicate an urgent condition, "
                    "conduct a focused, calm clinical safety check BEFORE scheduling any routine appointment.\n"
                    "1. Briefly acknowledge their reported severity/concern (and their GP preference if noted).\n"
                    "2. Ask clearly whether they are currently experiencing ANY emergency warning signs right now: "
                    "sudden explosive onset, fever with neck stiffness, blurred or lost vision, confusion, fainting, limb weakness/numbness, or recent head injury.\n"
                    "3. Remind them clearly: if any of these warning signs are present, seek immediate emergency care rather than waiting for a routine appointment.\n"
                    "Never diagnose, prescribe, or list routine doctors in this message."
                )
            ),
            HumanMessage(content=redact_pii(user_input)),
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
                f"{pref_ack}Because you reported severe symptoms ({chief_complaint}), urgent clinical assessment may be warranted "
                "before proceeding with routine appointment scheduling.\n\n"
                "Could you please let me know if you are experiencing any warning signs right now — such as sudden explosive onset, "
                "fever with neck stiffness, blurred vision, confusion, fainting, limb weakness or numbness, or a recent head injury?\n\n"
                f"If any of these are present, please seek immediate emergency evaluation or call **{settings.hospital_emergency_phone}**. "
                "If none apply, let me know so we can proceed safely."
            )
            telemetry = {}
        return {
            "mcp_server_used": "none",
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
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
                    "The patient declined the previously suggested specialist department. Acknowledge their preference respectfully without arguing or repeating the previous doctor list.\n"
                    f"Offer clear next options: connecting with our **General Physician** team for an initial primary-care evaluation, exploring another department, or speaking with our Care Desk ({settings.hospital_desk_phone}).\n"
                    "Ask which option they would prefer. Keep it concise (2–3 sentences)."
                )
            ),
            HumanMessage(content=redact_pii(user_input)),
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

    # Case 1E: Direct answer to clarification / team / hospital questions (do NOT replay doctor cards!)
    if care_pathway == "direct_answer":
        topic = state.get("direct_question_topic") or user_input
        resp_kind = state.get("response_type") or "conversational"
        ctx_parts = [f"{k.replace('_', ' ')}: {v}" for k, v in clinical_profile.items() if v]
        ctx_line = ", ".join(ctx_parts) if ctx_parts else (chief_complaint or "none")
        prompt = [
            SystemMessage(
                content=(
                    f"You are the Hospital Care Coordinator at {settings.hospital_name}.\n"
                    f"Verified Hospital Facts:\n"
                    f"- Location / Address: {settings.hospital_location}\n"
                    f"- Visiting Hours: {settings.hospital_visiting_hours}\n"
                    f"- Care Desk Phone: {settings.hospital_desk_phone}\n"
                    f"- 24/7 Emergency Phone: {settings.hospital_emergency_phone}\n"
                    f"- Active Specialist Departments: Cardiology, Neurology, Orthopedics, Gastroenterology (plus General Medicine / General Physicians).\n"
                    f"Patient Clinical Context: {ctx_line}\n"
                    f"Question / Request to address directly: {redact_pii(str(topic))}\n\n"
                    "RULES:\n"
                    "- Answer the patient's exact question directly, warmly, and concisely.\n"
                    "- If they ask about our General Physician team (e.g. 'what is wrong with GP team?'), reassure them clearly that there is no problem with our General Physician team — a General Physician can evaluate general concerns and guide referrals when needed, though urgent or persistent/severe symptoms may warrant safety checks or specialist input.\n"
                    "- If they ask about hospital location or hours, provide the verified location/hours above.\n"
                    "- NEVER repeat doctor lists or pre-consultation preparation steps here, never invent facts, and never diagnose or prescribe."
                )
            ),
            HumanMessage(content=redact_pii(user_input)),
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
            if "gp" in user_input.lower() or "general physician" in user_input.lower():
                reply = sanitize_patient_output(
                    "There is no problem with our General Physician team. A General Physician is a reasonable starting point "
                    "for many health concerns and can help coordinate specialist care when appropriate. However, severe or persistent "
                    "symptoms warrant careful safety screening first. Would you like me to check General Physician options once we confirm there are no warning signs?"
                )
            else:
                reply = sanitize_patient_output(
                    f"**{settings.hospital_name}** is located at **{settings.hospital_location}** "
                    f"(Visiting hours: {settings.hospital_visiting_hours}). For direct assistance, call our Care Desk at **{settings.hospital_desk_phone}**."
                )
            telemetry = {}
        return {
            "mcp_server_used": "none",
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "workflow_stage": state.get("workflow_stage") or "CARE_COORDINATION",
            "response_type": resp_kind,
            "stream_emitted": streamed,
            "final_response": reply,
            "agent_route": state.get("agent_route") or "agent3_direct_answer",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 2: Hospital-scoped greetings & operational questions (No MCP servers called)
    if care_pathway in {"greeting", "hospital_info"} or (
        intent == "Non-medical" and workflow_stage != "FOLLOW_UP_REQUIRED" and not retrieved_doctors
    ):
        prompt = [
            SystemMessage(
                content=(
                    f"You are the Empathetic Hospital Care Coordinator for {settings.hospital_name}.\n"
                    f"Location: {settings.hospital_location}. Visiting hours: {settings.hospital_visiting_hours}.\n"
                    f"Hospital Care Desk: {settings.hospital_desk_phone}. 24/7 Emergency: {settings.hospital_emergency_phone}.\n"
                    "Answer ONLY hospital-related operational inquiries (location, visiting hours, "
                    "how appointment booking works, active departments: General Medicine, Cardiology, Neurology, "
                    "Orthopedics, Gastroenterology) or respond warmly to polite greetings.\n"
                    "STRICT DOMAIN POLICY: Never answer politics, general trivia, weather, finance/crypto, coding/Python, "
                    "jokes, or animal/veterinary questions.\n"
                    "Never diagnose conditions or prescribe medications."
                )
            ),
            HumanMessage(content=redact_pii(user_input)),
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
            reply = (
                f"Hello! Welcome to **{settings.hospital_name}**. I can help understand your symptoms, "
                "guide you before a consultation, and connect you with our General Physicians or Specialists "
                "(Cardiology, Neurology, Orthopedics, Gastroenterology). How are you feeling today?"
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
            "agent_route": "agent3_non_medical",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 3: Adaptive Clinical Intake Follow-Up (BEFORE showing any doctors!)
    if workflow_stage == "FOLLOW_UP_REQUIRED":
        known_parts = [f"{k.replace('_', ' ')}: {v}" for k, v in clinical_profile.items() if v]
        known_summary = ", ".join(known_parts) if known_parts else "none collected yet"
        follow_ups = list(assessment.get("follow_up_questions") or [])
        suggested_q = state.get("followup_question") or (
            follow_ups[0] if follow_ups else None
        )
        denied_list = list(clinical_profile.get("denied_symptoms") or [])
        denied_note = (
            f"Patient explicitly DENIED these symptoms (DO NOT assume present and DO NOT ask again): {', '.join(denied_list)}\n"
            if denied_list
            else ""
        )
        diag_note = (
            "The patient asked for a medical diagnosis—begin by gently clarifying that as a care coordinator "
            "you cannot provide a medical diagnosis, and that a qualified physician must evaluate them.\n"
            if asks_for_diagnosis
            else ""
        )
        q_hint = (
            f"Recommended targeted question to ask: {suggested_q}\n"
            if suggested_q
            else "Ask ONE clear, context-relevant question about missing onset/duration, severity, frequency, or associated symptoms.\n"
        )
        followup_prompt = [
            SystemMessage(
                content=(
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name} performing Stage 1–2 patient intake.\n"
                    f"Chief complaint reported so far: {chief_complaint}\n"
                    f"Details already collected (DO NOT ask for these again): {known_summary}\n"
                    f"{denied_note}"
                    f"{diag_note}"
                    f"{q_hint}"
                    "Respond naturally in 2 concise parts:\n"
                    "1. Briefly acknowledge the patient's complaint with empathy (1 sentence).\n"
                    "2. Ask that single clear follow-up question targeting only missing information.\n"
                    "STRICT RULES: Never list or recommend doctors yet, never diagnose any disease, never prescribe."
                )
            ),
            HumanMessage(content=redact_pii(user_input)),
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
                "While I cannot provide a medical diagnosis, I can help gather key details to connect you with the right physician.\n\n"
                + reply
            )

        return {
            "mcp_server_used": "none",
            "retrieved_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "workflow_stage": "FOLLOW_UP_REQUIRED",
            "response_type": "clarification",
            "stream_emitted": streamed,
            "final_response": reply,
            "agent_route": "agent3_clinical_intake",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 4: Active doctor list continuation (doctor switch OR intake/booking)
    is_continuation = (
        state.get("agent_route", "").startswith("agent1_switch")
        or state.get("agent_route", "").startswith("agent1_intake")
        or doctor_switch_requested
    )
    if is_continuation and retrieved_doctors:
        extracted = _regex_fallback_intake(user_input, retrieved_doctors)
        if not extracted.wants_doctor_switch and not (
            extracted.full_name and extracted.phone and extracted.email
        ):
            try:
                struct_prompt = [
                    SystemMessage(
                        content=(
                            "Extract any doctor switch request, rejected doctor names, selected doctor name "
                            "(must match one of the provided doctors), or patient intake details "
                            "(full_name, age, gender, phone, email, appointment_date YYYY-MM-DD, "
                            "appointment_time HH:MM, confirm_booking). "
                            f"Available doctors: {', '.join(d['doctor_name'] for d in retrieved_doctors[:25])}"
                        )
                    ),
                    HumanMessage(content=user_input),
                ]
                res = await llm_provider.ainvoke_structured(
                    IntakeExtraction, struct_prompt
                )
                llm_ext: IntakeExtraction = res.value
                extracted = IntakeExtraction(
                    wants_doctor_switch=extracted.wants_doctor_switch
                    or llm_ext.wants_doctor_switch,
                    rejected_doctor_names=extracted.rejected_doctor_names
                    or llm_ext.rejected_doctor_names,
                    selected_doctor=extracted.selected_doctor
                    or llm_ext.selected_doctor,
                    full_name=extracted.full_name or llm_ext.full_name,
                    age=extracted.age if extracted.age is not None else llm_ext.age,
                    gender=extracted.gender or llm_ext.gender,
                    phone=extracted.phone or llm_ext.phone,
                    email=extracted.email or llm_ext.email,
                    appointment_date=extracted.appointment_date
                    or llm_ext.appointment_date,
                    appointment_time=extracted.appointment_time
                    or llm_ext.appointment_time,
                    blood_group=extracted.blood_group or llm_ext.blood_group,
                    emergency_contact=extracted.emergency_contact
                    or llm_ext.emergency_contact,
                    confirm_booking=extracted.confirm_booking or llm_ext.confirm_booking,
                )
            except Exception:
                pass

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

        # Update patient intake fields
        if extracted.selected_doctor:
            matched = _match_doctor_in_roster(
                extracted.selected_doctor, retrieved_doctors
            )
            if matched:
                selected_doctor = matched
        if extracted.full_name:
            intake["full_name"] = extracted.full_name
        if extracted.age is not None:
            intake["age"] = extracted.age
        if extracted.gender:
            intake["gender"] = extracted.gender
        if extracted.phone:
            intake["phone"] = extracted.phone
        if extracted.email:
            intake["email"] = extracted.email
        if extracted.appointment_date:
            intake["appointment_date"] = extracted.appointment_date
        if extracted.appointment_time:
            intake["appointment_time"] = extracted.appointment_time
        if extracted.blood_group:
            intake["blood_group"] = extracted.blood_group
        if extracted.emergency_contact:
            intake["emergency_contact"] = extracted.emergency_contact

        missing: list[str] = []
        if not intake.get("full_name"):
            missing.append("Full Name")
        if intake.get("age") is None or not intake.get("gender"):
            missing.append("Age & Gender")
        if not intake.get("phone") or not intake.get("email"):
            missing.append("Phone Number & Email")
        if not selected_doctor:
            missing.append("Preferred Doctor (choose from the displayed roster)")
        if not intake.get("appointment_date") or not intake.get("appointment_time"):
            missing.append("Preferred Date (YYYY-MM-DD) & Time Slot (HH:MM)")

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

            reply = sanitize_patient_output(
                "Before I can confirm your appointment, please provide the remaining required patient details:\n"
                + "\n".join(f"- {item}" for item in missing)
                + slot_hint
                + "\n\nYou can also click **Select & Book** on any doctor card to complete the guided booking form."
            )
            return {
                "selected_doctor": selected_doctor,
                "patient_intake": intake,
                "booking_confirmed": False,
                "show_doctors_in_response": False,
                "show_guidance_in_response": False,
                "workflow_stage": "PATIENT_DETAILS_COLLECTION",
                "response_type": "appointment_options",
                "stream_emitted": False,
                "final_response": reply,
                "agent_route": "agent3_intake_prompt",
                "messages": [AIMessage(content=reply)],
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
                "patient_intake": intake,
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
            }
        except crud.SlotConflictError as exc:
            reply = sanitize_patient_output(
                f"{exc}\n\nPlease choose another time slot or another doctor from the available roster."
            )
            return {
                "selected_doctor": selected_doctor,
                "patient_intake": intake,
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
                "patient_intake": intake,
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

    guidance_block = "\n".join(
        f"{idx}. {step}" for idx, step in enumerate(guidance_steps, start=1)
    )
    doctors_block = _format_doctors_summary(remaining_doctors, max_inline=10)

    ext_note = ""
    if unsupported_specialties:
        ext_names = ", ".join(unsupported_specialties)
        ext_note = (
            f"\n\n*Note on external specialties:* Your presentation also touches upon **{ext_names}**, "
            f"which is not currently available in our online roster; our Care Desk ({settings.hospital_desk_phone}) "
            "can assist with dedicated referrals if your consulting physician advises it."
        )

    footer_sections = (
        f"**Recommended Pre-Consultation Steps ({speciality_or_issue}):**\n{guidance_block}\n\n"
        f"**Available {speciality_or_issue} Physicians ({len(remaining_doctors)} available):**\n{doctors_block}"
        f"{ext_note}\n\n"
        "To schedule your appointment, click **Select & Book** on any doctor card (or tell me your preferred doctor, "
        "full name, age, gender, phone, email, date, and time). You can also say *\"show other doctors\"* anytime."
    )

    rationale = (
        state.get("recommendation_rationale")
        or assessment.get("recommendation_rationale")
        or f"evaluating these symptoms with our {speciality_or_issue} team is a reasonable next step."
    )
    intro = (
        f"Thank you for sharing those details. While I cannot provide a medical diagnosis or prescribe medication, "
        f"based on what you've described, {rationale}"
    )
    if asks_for_diagnosis and "cannot" not in intro.lower():
        intro = "Please remember that only a qualified clinician can make a medical diagnosis. " + intro

    streamed = False
    try:
        synth_prompt = [
            SystemMessage(
                content=(
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name}. "
                    "Write 2 concise, reassuring sentences summarizing what the patient reported and explaining "
                    f"why consulting with our {speciality_or_issue} ({care_type}) team is an appropriate non-diagnostic care step. "
                    "Mention that you cannot establish a medical diagnosis or prescribe medication, and never invent doctor names."
                )
            ),
            HumanMessage(
                content=(
                    f"Department: {speciality_or_issue} ({care_type}). Rationale: {rationale}. "
                    f"Chief complaint: {chief_complaint}. Clinical profile: {ctx_summary or 'initial presentation'}. "
                    f"Latest patient message: {redact_pii(user_input)}"
                )
            ),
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

    if streamed and token_callback is not None:
        sanitized_footer = sanitize_patient_output(footer_sections)
        await token_callback("\n\n" + sanitized_footer)

    final_text = sanitize_patient_output(f"{intro}\n\n{footer_sections}")
    return {
        "patient_intake": intake,
        "booking_confirmed": False,
        "appointment_id": None,
        "show_doctors_in_response": True,
        "show_guidance_in_response": bool(guidance_steps),
        "workflow_stage": "DOCTOR_DISCOVERY",
        "response_type": "doctor_results",
        "stream_emitted": streamed,
        "final_response": final_text,
        "agent_route": state.get("agent_route") or f"agent3_{care_type.lower() if care_type else 'clinical'}",
        "messages": [AIMessage(content=final_text)],
        **telemetry,
    }
