"""Node 3: Agent 3 — Empathetic Response & Appointment Coordinator Agent."""

from __future__ import annotations

import re
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from backend.agents.state import HospitalAgentState, IntakeExtraction
from backend.config import get_settings
from backend.database import crud
from backend.database.session import DatabaseManager
from backend.llm_provider import DualLLMProvider
from backend.security import redact_pii

_SCHEMA_LEAK_RE = re.compile(
    r"\b(Specialist_Doctor_Mapping|Specialist_Guidance|General_Issue_Doctor_Mapping|"
    r"speciality_name|doctor_name|issue_name)\b"
)
_EMAIL_FIND_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_DATE_FIND_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TIME_FIND_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_AGE_FIND_RE = re.compile(r"\b(?:age\s*[:=]?\s*|i\s*am\s*|aged\s+)(\d{1,3})\b", re.I)
_PHONE_FIND_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-()]{7,14}\d)(?!\d)")


def sanitize_patient_output(text: str) -> str:
    """Ensure zero raw SQL/Excel schema keys, JSON dicts, or stack traces leak to patients."""
    if not text:
        return ""
    cleaned = _SCHEMA_LEAK_RE.sub("clinical record", text)
    # Strip raw Python dict / JSON array lines if accidentally generated
    lines = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if (stripped.startswith("{") and stripped.endswith("}")) or (
            stripped.startswith("[{") and stripped.endswith("}]")
        ):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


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
    # Partial match on surname/first name (requires unique or exact substring match)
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
    lines = [f"- **{d['doctor_name']}**" for d in shown]
    if len(doctors) > max_inline:
        lines.append(
            f"- *...plus {len(doctors) - max_inline} more available physicians shown in the interactive doctor cards.*"
        )
    return "\n".join(lines)


async def agent3_coordinator_node(
    state: HospitalAgentState,
    *,
    llm_provider: DualLLMProvider,
    db_manager: DatabaseManager,
) -> dict[str, Any]:
    """Node 3: Empathetic clinical guidance, doctor selection/switching, intake & booking."""
    settings = get_settings()
    user_input = (state.get("user_input") or "").strip()
    intent = state.get("intent") or "Non-medical"
    care_type = state.get("care_type")
    speciality_or_issue = state.get("speciality_or_issue")
    retrieved_doctors = list(state.get("retrieved_doctors") or [])
    rejected_doctors = list(state.get("rejected_doctors") or [])
    guidance_steps = list(state.get("guidance_steps") or [])
    intake = dict(state.get("patient_intake") or {})
    selected_doctor = state.get("selected_doctor")
    fallback_triggered = bool(state.get("fallback_triggered"))
    doctor_switch_requested = bool(state.get("doctor_switch_requested"))

    # Case 1: Verified hospital care-desk fallback (MCP unavailable / empty / hop_count >= 2)
    if fallback_triggered:
        text = (
            f"I want to make sure you receive accurate, verified care at **{settings.hospital_name}**.\n\n"
            "I could not verify a live physician roster match for your request right now. "
            "To avoid giving unverified doctor names or schedules, please contact our Hospital Care Desk directly:\n"
            f"- **Appointment & Triage Care Desk:** {settings.hospital_desk_phone}\n"
            f"- **24/7 Emergency Department:** {settings.hospital_emergency_phone}\n\n"
            "Please note that I do not diagnose medical conditions or prescribe medications. "
            "If your symptoms worsen suddenly, please call emergency services immediately."
        )
        text = sanitize_patient_output(text)
        return {
            "final_response": text,
            "agent_route": state.get("agent_route") or "agent3_verified_fallback",
            "messages": [AIMessage(content=text)],
        }

    # Case 2: Non-medical query (no MCP servers called)
    if intent == "Non-medical" and not retrieved_doctors:
        prompt = [
            SystemMessage(
                content=(
                    f"You are the Empathetic Hospital Care Coordinator for {settings.hospital_name}. "
                    "Answer this non-medical or greeting message politely and concisely. "
                    "Mention that you can help patients prepare for appointments and connect with "
                    "General Physicians or Specialists (Cardiology, Neurology, Orthopedics, Gastroenterology). "
                    "Never diagnose or prescribe."
                )
            ),
            HumanMessage(content=redact_pii(user_input)),
        ]
        try:
            res = await llm_provider.ainvoke_text(prompt)
            reply = sanitize_patient_output(res.value)
            telemetry = {
                "llm_provider": res.llm_provider,
                "llm_model": res.llm_model,
                "prompt_tokens": int(state.get("prompt_tokens") or 0) + res.prompt_tokens,
                "completion_tokens": int(state.get("completion_tokens") or 0)
                + res.completion_tokens,
                "total_tokens": int(state.get("total_tokens") or 0) + res.total_tokens,
                "estimated_cost_usd": round(
                    float(state.get("estimated_cost_usd") or 0.0)
                    + res.estimated_cost_usd,
                    6,
                ),
                "latency_ms": int(state.get("latency_ms") or 0) + res.latency_ms,
            }
        except Exception:
            reply = (
                f"Hello! Welcome to **{settings.hospital_name}**. I can help route your symptoms "
                "to our General Physicians or Specialists (Cardiology, Neurology, Orthopedics, Gastroenterology) "
                "and assist with booking an appointment. How are you feeling today?"
            )
            telemetry = {}
        return {
            "mcp_server_used": "none",
            "final_response": reply,
            "agent_route": "agent3_non_medical",
            "messages": [AIMessage(content=reply)],
            **telemetry,
        }

    # Case 3: Active doctor list continuation (doctor switch OR intake/booking)
    is_continuation = (
        state.get("agent_route", "").startswith("agent1_switch")
        or state.get("agent_route", "").startswith("agent1_intake")
        or doctor_switch_requested
    )
    if is_continuation and retrieved_doctors:
        extracted = _regex_fallback_intake(user_input, retrieved_doctors)
        # Also try structured extraction if LLM needed for complex natural-language intake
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
                # Merge non-empty values preferring regex exactness for email/date/time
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

            # If user said "I don't want this doctor" without naming one, exclude selected or first shown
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

        # Verify all 5 mandatory patient intake requirements before confirming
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

            reply = (
                "Before I can confirm your appointment, please provide the remaining required patient details:\n"
                + "\n".join(f"- {item}" for item in missing)
                + slot_hint
                + "\n\nYou can also click **Select & Book** on any doctor card to complete the guided booking form."
            )
            reply = sanitize_patient_output(reply)
            return {
                "selected_doctor": selected_doctor,
                "patient_intake": intake,
                "booking_confirmed": False,
                "final_response": reply,
                "agent_route": "agent3_intake_prompt",
                "messages": [AIMessage(content=reply)],
            }

        # All 5 requirements present -> book transactionally in hospital_ops.db
        try:
            async with db_manager.session_factory() as session:
                _, appointment = await crud.book_appointment(
                    session,
                    full_name=intake["full_name"],
                    age=int(intake["age"]),
                    gender=intake["gender"],
                    phone=intake["phone"],
                    email=intake["email"],
                    doctor_name=selected_doctor,
                    speciality_or_issue=speciality_or_issue or "General Consultation",
                    care_type=care_type or "General",
                    appointment_date=intake["appointment_date"],
                    appointment_time=intake["appointment_time"],
                    symptoms_summary=intake.get("symptoms_summary") or user_input,
                    blood_group=intake.get("blood_group"),
                    emergency_contact=intake.get("emergency_contact"),
                )
            reply = (
                "Your appointment has been officially confirmed!\n\n"
                f"- **Appointment ID:** {appointment.appointment_id}\n"
                f"- **Patient:** {appointment.patient_name}\n"
                f"- **Doctor:** {appointment.doctor_name}\n"
                f"- **Department / Issue:** {appointment.speciality_or_issue} ({appointment.care_type})\n"
                f"- **Date & Time:** {appointment.appointment_date} at {appointment.appointment_time}\n"
                f"- **Status:** {appointment.status}\n\n"
                "Please arrive 15 minutes early with any prior medical records. "
                f"For changes or urgent questions, call {settings.hospital_desk_phone}."
            )
            reply = sanitize_patient_output(reply)
            return {
                "selected_doctor": selected_doctor,
                "patient_intake": intake,
                "booking_confirmed": True,
                "appointment_id": appointment.appointment_id,
                "final_response": reply,
                "agent_route": "agent3_booking_confirmed",
                "messages": [AIMessage(content=reply)],
            }
        except crud.SlotConflictError as exc:
            reply = (
                f"{exc}\n\nPlease choose another time slot or another doctor from the available roster."
            )
            return {
                "selected_doctor": selected_doctor,
                "patient_intake": intake,
                "booking_confirmed": False,
                "final_response": sanitize_patient_output(reply),
                "agent_route": "agent3_slot_conflict",
                "messages": [AIMessage(content=reply)],
            }
        except ValueError as exc:
            reply = (
                f"I noticed a validation issue with your booking details: {exc}\n"
                "Please review and resend your corrected details or use the guided booking form."
            )
            return {
                "selected_doctor": selected_doctor,
                "patient_intake": intake,
                "booking_confirmed": False,
                "final_response": sanitize_patient_output(reply),
                "agent_route": "agent3_validation_error",
                "messages": [AIMessage(content=reply)],
            }

    # Case 4: Fresh clinical triage synthesis (Specialised or General)
    remaining_doctors = [
        d for d in retrieved_doctors if d.get("doctor_name") not in rejected_doctors
    ]
    intake["symptoms_summary"] = redact_pii(user_input)

    guidance_block = "\n".join(
        f"{idx}. {step}" for idx, step in enumerate(guidance_steps, start=1)
    )
    doctors_block = _format_doctors_summary(remaining_doctors, max_inline=10)

    # Use LLM to compose a brief, warm clinical-safety intro + clarifying question (never diagnosing/prescribing)
    intro = (
        f"Thank you for sharing what you're experiencing. While I cannot diagnose conditions or prescribe medication, "
        f"I can help prepare you for a **{speciality_or_issue}** ({care_type}) consultation at **{settings.hospital_name}**."
    )
    clarifying_q = "How long have these symptoms been present, and are there any other changes you've noticed?"

    try:
        synth_prompt = [
            SystemMessage(
                content=(
                    f"You are an empathetic Hospital Care Coordinator at {settings.hospital_name}. "
                    "Write 2 concise, reassuring sentences acknowledging the patient's symptoms and asking "
                    "1 brief clarifying clinical question (duration/severity/triggers). "
                    "STRICT RULES: Never diagnose any disease, never prescribe or recommend specific drugs, "
                    "and never invent doctor names."
                )
            ),
            HumanMessage(
                content=f"Department: {speciality_or_issue} ({care_type}). Patient message: {redact_pii(user_input)}"
            ),
        ]
        res = await llm_provider.ainvoke_text(synth_prompt)
        candidate_intro = sanitize_patient_output(res.value)
        if candidate_intro:
            intro = candidate_intro
            clarifying_q = ""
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
        telemetry = {}

    parts = [intro]
    if clarifying_q:
        parts.append(clarifying_q)
    parts.append(f"**Recommended Pre-Consultation Steps ({speciality_or_issue}):**\n{guidance_block}")
    parts.append(
        f"**Available {speciality_or_issue} Physicians ({len(remaining_doctors)} available):**\n{doctors_block}"
    )
    parts.append(
        "To schedule your appointment, click **Select & Book** on any doctor card (or tell me your preferred doctor, "
        "full name, age, gender, phone, email, date, and time). You can also say *\"show other doctors\"* anytime."
    )

    final_text = sanitize_patient_output("\n\n".join(parts))
    return {
        "patient_intake": intake,
        "booking_confirmed": False,
        "appointment_id": None,
        "final_response": final_text,
        "agent_route": f"agent3_{care_type.lower() if care_type else 'clinical'}",
        "messages": [AIMessage(content=final_text)],
        **telemetry,
    }
