"""Transactional CRUD, slot availability, telemetry logging, and KPI queries for hospital_ops.db."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.database.models import AdminAuditLog, AIUsageLog, Appointment, Patient

CLINIC_SLOTS: tuple[str, ...] = (
    "09:00",
    "09:30",
    "10:00",
    "10:30",
    "11:00",
    "11:30",
    "12:00",
    "12:30",
    "14:00",
    "14:30",
    "15:00",
    "15:30",
    "16:00",
    "16:30",
)

VALID_STATUSES = ("Scheduled", "Completed", "Cancelled", "Rescheduled")
VALID_CARE_TYPES = ("Specialised", "General")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME_RE = re.compile(r"^\d{2}:\d{2}$")


class SlotConflictError(Exception):
    """Raised when an appointment slot is already booked for the chosen doctor/date/time."""


class NotFoundError(Exception):
    """Raised when a requested record does not exist."""


def generate_appointment_id() -> str:
    today = datetime.now(UTC).strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:6].upper()
    return f"APT-{today}-{suffix}"


def _validate_patient_fields(
    full_name: str,
    age: int,
    gender: str,
    phone: str,
    email: str,
) -> dict[str, Any]:
    clean_name = " ".join((full_name or "").split())
    if len(clean_name) < 2:
        raise ValueError("Full name must be at least 2 characters.")
    if not isinstance(age, int) or age < 0 or age > 120:
        raise ValueError("Age must be between 0 and 120.")
    clean_gender = " ".join((gender or "").split())
    if not clean_gender:
        raise ValueError("Gender is required.")
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 7 or len(digits) > 15:
        raise ValueError("A valid phone number (7 to 15 digits) is required.")
    clean_email = (email or "").strip().lower()
    if not _EMAIL_RE.match(clean_email):
        raise ValueError("A valid email address is required.")
    return {
        "full_name": clean_name,
        "age": age,
        "gender": clean_gender,
        "phone": " ".join((phone or "").split()),
        "email": clean_email,
    }


def _hospital_today() -> date:
    """Return today's calendar date in configured hospital timezone with safe fallback."""
    cfg = get_settings()
    tz_name = cfg.hospital_timezone
    tz: tzinfo
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = (
            timezone(timedelta(hours=5, minutes=30))
            if tz_name == "Asia/Kolkata"
            else UTC
        )
    return datetime.now(tz).date()


def _validate_slot(
    appointment_date: str,
    appointment_time: str,
    *,
    enforce_window: bool = True,
    max_days: int | None = None,
) -> tuple[str, str]:
    d = (appointment_date or "").strip()
    t = (appointment_time or "").strip()
    if not _DATE_RE.match(d):
        raise ValueError("appointment_date must use YYYY-MM-DD format.")
    try:
        parsed_date = datetime.strptime(d, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("appointment_date is not a valid calendar date.") from exc

    if enforce_window:
        window = max_days if max_days is not None else get_settings().max_booking_window_days
        today = _hospital_today()
        if parsed_date < today:
            raise ValueError(
                f"appointment_date '{d}' is in the past; appointments cannot be booked prior to {today.isoformat()}."
            )
        max_allowed = today + timedelta(days=window)
        if parsed_date > max_allowed:
            raise ValueError(
                f"appointment_date '{d}' exceeds the {window}-day advance booking window (latest: {max_allowed.isoformat()})."
            )

    if not _TIME_RE.match(t):
        raise ValueError("appointment_time must use HH:MM 24-hour format.")
    if t not in CLINIC_SLOTS:
        raise ValueError(
            f"appointment_time '{t}' is outside hospital clinic slots ({', '.join(CLINIC_SLOTS)})."
        )
    return (d, t)


async def get_available_slots(
    session: AsyncSession, doctor_name: str, appointment_date: str
) -> list[dict[str, Any]]:
    """Return all clinic slots for doctor+date annotated with real booking availability."""
    d, _ = _validate_slot(appointment_date, CLINIC_SLOTS[0], enforce_window=True)

    rows = (
        await session.execute(
            select(Appointment.appointment_time).where(
                and_(
                    func.lower(Appointment.doctor_name) == doctor_name.strip().lower(),
                    Appointment.appointment_date == d,
                    Appointment.status.in_(("Scheduled", "Rescheduled")),
                )
            )
        )
    ).scalars().all()
    booked_set = set(rows)
    return [
        {"time": slot, "available": slot not in booked_set}
        for slot in CLINIC_SLOTS
    ]


async def record_admin_audit(
    session: AsyncSession,
    action: str,
    entity_type: str,
    entity_id: str,
    details: dict[str, Any] | None = None,
    actor: str = "super_admin",
) -> AdminAuditLog:
    entry = AdminAuditLog(
        audit_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details_json=json.dumps(details or {}, default=str),
    )
    session.add(entry)
    return entry


async def upsert_patient(
    session: AsyncSession,
    *,
    full_name: str,
    age: int,
    gender: str,
    phone: str,
    email: str,
    blood_group: str | None = None,
    emergency_contact: str | None = None,
) -> Patient:
    validated = _validate_patient_fields(full_name, age, gender, phone, email)
    existing = (
        await session.execute(
            select(Patient).where(
                and_(
                    Patient.phone == validated["phone"],
                    Patient.email == validated["email"],
                )
            )
        )
    ).scalar_one_or_none()

    if existing:
        existing.full_name = validated["full_name"]
        existing.age = validated["age"]
        existing.gender = validated["gender"]
        if blood_group is not None:
            existing.blood_group = blood_group.strip() or existing.blood_group
        if emergency_contact is not None:
            existing.emergency_contact = (
                emergency_contact.strip() or existing.emergency_contact
            )
        return existing

    patient = Patient(
        patient_id=f"PAT-{uuid.uuid4().hex[:10].upper()}",
        full_name=validated["full_name"],
        age=validated["age"],
        gender=validated["gender"],
        phone=validated["phone"],
        email=validated["email"],
        blood_group=blood_group.strip() if blood_group else None,
        emergency_contact=emergency_contact.strip() if emergency_contact else None,
    )
    session.add(patient)
    await session.flush()
    return patient


async def book_appointment(
    session: AsyncSession,
    *,
    full_name: str,
    age: int,
    gender: str,
    phone: str,
    email: str,
    doctor_name: str,
    speciality_or_issue: str,
    care_type: str,
    appointment_date: str,
    appointment_time: str,
    symptoms_summary: str = "",
    blood_group: str | None = None,
    emergency_contact: str | None = None,
    patient_id: str | None = None,
    status: str = "Scheduled",
    enforce_window: bool = True,
    idempotent: bool = False,
) -> tuple[Patient, Appointment]:
    """Transactionally persist Patient + Appointment with DB-level double-booking protection."""
    if care_type not in VALID_CARE_TYPES:
        raise ValueError(f"care_type must be one of {VALID_CARE_TYPES}")
    if status not in VALID_STATUSES:
        raise ValueError(f"status must be one of {VALID_STATUSES}")
    clean_doctor = " ".join((doctor_name or "").split())
    clean_spec = " ".join((speciality_or_issue or "").split())
    if not clean_doctor or not clean_spec:
        raise ValueError("doctor_name and speciality_or_issue are required.")

    d, t = _validate_slot(
        appointment_date, appointment_time, enforce_window=enforce_window
    )

    try:
        if patient_id:
            patient = await session.get(Patient, patient_id)
            if not patient:
                raise NotFoundError(f"Patient '{patient_id}' not found.")
        else:
            patient = await upsert_patient(
                session,
                full_name=full_name,
                age=age,
                gender=gender,
                phone=phone,
                email=email,
                blood_group=blood_group,
                emergency_contact=emergency_contact,
            )

        # Idempotent retry guard when explicitly requested (e.g., conversational chat retries)
        if idempotent:
            existing_same = (
                await session.execute(
                    select(Appointment).where(
                        and_(
                            Appointment.patient_id == patient.patient_id,
                            func.lower(Appointment.doctor_name) == clean_doctor.lower(),
                            Appointment.appointment_date == d,
                            Appointment.appointment_time == t,
                            Appointment.status.in_(("Scheduled", "Rescheduled")),
                        )
                    )
                )
            ).scalar_one_or_none()
            if existing_same is not None:
                return (patient, existing_same)

        appointment = Appointment(
            appointment_id=generate_appointment_id(),
            patient_id=patient.patient_id,
            patient_name=patient.full_name,
            doctor_name=clean_doctor,
            speciality_or_issue=clean_spec,
            care_type=care_type,
            appointment_date=d,
            appointment_time=t,
            symptoms_summary=(symptoms_summary or "").strip(),
            status=status,
        )
        session.add(appointment)
        await session.commit()
        await session.refresh(patient)
        await session.refresh(appointment)
        return (patient, appointment)
    except IntegrityError as exc:
        await session.rollback()
        raise SlotConflictError(
            f"Slot {d} at {t} with {clean_doctor} is already booked. Please select another time slot."
        ) from exc
    except Exception:
        await session.rollback()
        raise


async def list_appointments(
    session: AsyncSession,
    *,
    status_filter: str | None = None,
    doctor: str | None = None,
    speciality: str | None = None,
    date: str | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    filters = []
    if status_filter:
        filters.append(Appointment.status == status_filter.strip())
    if doctor:
        filters.append(func.lower(Appointment.doctor_name).contains(doctor.strip().lower()))
    if speciality:
        filters.append(
            func.lower(Appointment.speciality_or_issue).contains(speciality.strip().lower())
        )
    if date:
        filters.append(Appointment.appointment_date == date.strip())
    if search:
        term = search.strip().lower()
        filters.append(
            or_(
                func.lower(Appointment.appointment_id).contains(term),
                func.lower(Appointment.patient_name).contains(term),
                func.lower(Appointment.doctor_name).contains(term),
                func.lower(Appointment.speciality_or_issue).contains(term),
            )
        )

    count_stmt = select(func.count(Appointment.appointment_id))
    rows_stmt = select(Appointment)
    if filters:
        clause = and_(*filters)
        count_stmt = count_stmt.where(clause)
        rows_stmt = rows_stmt.where(clause)

    total = (await session.execute(count_stmt)).scalar_one()

    page = max(1, page)
    page_size = max(1, min(200, page_size))
    rows = (
        await session.execute(
            rows_stmt
            .order_by(desc(Appointment.appointment_date), desc(Appointment.created_at))
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    ).scalars().all()

    return {"items": rows, "total": total, "page": page, "page_size": page_size}


async def update_appointment(
    session: AsyncSession,
    appointment_id: str,
    updates: dict[str, Any],
    *,
    enforce_window: bool = True,
) -> Appointment:
    appt = await session.get(Appointment, appointment_id)
    if not appt:
        raise NotFoundError(f"Appointment '{appointment_id}' not found.")

    new_date = updates.get("appointment_date") or appt.appointment_date
    new_time = updates.get("appointment_time") or appt.appointment_time
    if "appointment_date" in updates or "appointment_time" in updates:
        new_date, new_time = _validate_slot(
            new_date, new_time, enforce_window=enforce_window
        )
        appt.appointment_date = new_date
        appt.appointment_time = new_time

    if updates.get("doctor_name"):
        appt.doctor_name = " ".join(updates["doctor_name"].split())
    if updates.get("speciality_or_issue"):
        appt.speciality_or_issue = " ".join(updates["speciality_or_issue"].split())
    if updates.get("care_type"):
        if updates["care_type"] not in VALID_CARE_TYPES:
            raise ValueError(f"Invalid care_type: {updates['care_type']}")
        appt.care_type = updates["care_type"]
    if updates.get("status"):
        if updates["status"] not in VALID_STATUSES:
            raise ValueError(f"Invalid status: {updates['status']}")
        appt.status = updates["status"]
    if "symptoms_summary" in updates and updates["symptoms_summary"] is not None:
        appt.symptoms_summary = updates["symptoms_summary"].strip()

    try:
        await record_admin_audit(
            session,
            action="UPDATE",
            entity_type="appointment",
            entity_id=appointment_id,
            details=updates,
        )
        await session.commit()
        await session.refresh(appt)
        return appt
    except IntegrityError as exc:
        await session.rollback()
        raise SlotConflictError(
            f"Slot {appt.appointment_date} at {appt.appointment_time} with {appt.doctor_name} is already booked."
        ) from exc


async def delete_appointment(session: AsyncSession, appointment_id: str) -> None:
    appt = await session.get(Appointment, appointment_id)
    if not appt:
        raise NotFoundError(f"Appointment '{appointment_id}' not found.")
    snapshot = {
        "patient_name": appt.patient_name,
        "doctor_name": appt.doctor_name,
        "appointment_date": appt.appointment_date,
        "appointment_time": appt.appointment_time,
    }
    await session.delete(appt)
    await record_admin_audit(
        session,
        action="DELETE",
        entity_type="appointment",
        entity_id=appointment_id,
        details=snapshot,
    )
    await session.commit()


async def list_patients(
    session: AsyncSession,
    *,
    search: str | None = None,
    page: int = 1,
    page_size: int = 25,
) -> dict[str, Any]:
    filters = []
    if search:
        term = search.strip().lower()
        filters.append(
            or_(
                func.lower(Patient.patient_id).contains(term),
                func.lower(Patient.full_name).contains(term),
                func.lower(Patient.phone).contains(term),
                func.lower(Patient.email).contains(term),
            )
        )
    count_stmt = select(func.count(Patient.patient_id))
    rows_stmt = select(Patient)
    if filters:
        clause = and_(*filters)
        count_stmt = count_stmt.where(clause)
        rows_stmt = rows_stmt.where(clause)

    total = (await session.execute(count_stmt)).scalar_one()

    page = max(1, page)
    page_size = max(1, min(200, page_size))
    rows = (
        await session.execute(
            rows_stmt
            .order_by(desc(Patient.created_at))
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    ).scalars().all()
    return {"items": rows, "total": total, "page": page, "page_size": page_size}


async def create_patient_admin(
    session: AsyncSession, payload: dict[str, Any]
) -> Patient:
    validated = _validate_patient_fields(
        payload["full_name"],
        payload["age"],
        payload["gender"],
        payload["phone"],
        payload["email"],
    )
    patient = Patient(
        patient_id=f"PAT-{uuid.uuid4().hex[:10].upper()}",
        full_name=validated["full_name"],
        age=validated["age"],
        gender=validated["gender"],
        phone=validated["phone"],
        email=validated["email"],
        blood_group=(payload.get("blood_group") or "").strip() or None,
        emergency_contact=(payload.get("emergency_contact") or "").strip() or None,
    )
    session.add(patient)
    await record_admin_audit(
        session,
        action="CREATE",
        entity_type="patient",
        entity_id=patient.patient_id,
        details={"full_name": patient.full_name},
    )
    await session.commit()
    await session.refresh(patient)
    return patient


async def update_patient_admin(
    session: AsyncSession, patient_id: str, updates: dict[str, Any]
) -> Patient:
    patient = await session.get(Patient, patient_id)
    if not patient:
        raise NotFoundError(f"Patient '{patient_id}' not found.")

    raw_age = updates.get("age")
    validated = _validate_patient_fields(
        str(updates.get("full_name") if updates.get("full_name") is not None else patient.full_name),
        int(raw_age) if raw_age is not None else patient.age,
        str(updates.get("gender") if updates.get("gender") is not None else patient.gender),
        str(updates.get("phone") if updates.get("phone") is not None else patient.phone),
        str(updates.get("email") if updates.get("email") is not None else patient.email),
    )
    patient.full_name = validated["full_name"]
    patient.age = validated["age"]
    patient.gender = validated["gender"]
    patient.phone = validated["phone"]
    patient.email = validated["email"]
    if "blood_group" in updates:
        patient.blood_group = (updates["blood_group"] or "").strip() or None
    if "emergency_contact" in updates:
        patient.emergency_contact = (updates["emergency_contact"] or "").strip() or None

    # Keep linked appointment display names synchronized
    linked = (
        await session.execute(
            select(Appointment).where(Appointment.patient_id == patient_id)
        )
    ).scalars().all()
    for appt in linked:
        appt.patient_name = patient.full_name

    await record_admin_audit(
        session,
        action="UPDATE",
        entity_type="patient",
        entity_id=patient_id,
        details={"updated_fields": list(updates.keys())},
    )
    await session.commit()
    await session.refresh(patient)
    return patient


async def delete_patient_admin(session: AsyncSession, patient_id: str) -> None:
    patient = await session.get(Patient, patient_id)
    if not patient:
        raise NotFoundError(f"Patient '{patient_id}' not found.")
    await session.delete(patient)
    await record_admin_audit(
        session,
        action="DELETE",
        entity_type="patient",
        entity_id=patient_id,
        details={"full_name": patient.full_name},
    )
    await session.commit()


async def get_patient_appointments(
    session: AsyncSession, patient_id: str
) -> list[Appointment]:
    patient = await session.get(Patient, patient_id)
    if not patient:
        raise NotFoundError(f"Patient '{patient_id}' not found.")
    rows = (
        await session.execute(
            select(Appointment)
            .where(Appointment.patient_id == patient_id)
            .order_by(desc(Appointment.appointment_date), desc(Appointment.created_at))
        )
    ).scalars().all()
    return list(rows)


async def record_ai_usage_log(
    session: AsyncSession,
    *,
    session_id: str,
    patient_name: str | None,
    llm_provider: str,
    llm_model: str,
    agent_route: str,
    intent_classified: str,
    speciality_or_issue: str | None,
    mcp_server_used: str | None,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    estimated_cost_usd: float,
    latency_ms: int,
    emergency_flag: bool,
) -> AIUsageLog:
    entry = AIUsageLog(
        log_id=f"LOG-{uuid.uuid4().hex[:12].upper()}",
        session_id=session_id,
        patient_name=patient_name,
        llm_provider=llm_provider,
        llm_model=llm_model,
        agent_route=agent_route,
        intent_classified=intent_classified,
        speciality_or_issue=speciality_or_issue,
        mcp_server_used=mcp_server_used,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=estimated_cost_usd,
        latency_ms=latency_ms,
        emergency_flag=emergency_flag,
    )
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return entry


async def list_ai_usage_logs(
    session: AsyncSession,
    *,
    intent: str | None = None,
    provider: str | None = None,
    emergency_only: bool = False,
    search: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    filters = []
    if intent:
        filters.append(AIUsageLog.intent_classified == intent.strip())
    if provider:
        filters.append(AIUsageLog.llm_provider == provider.strip())
    if emergency_only:
        filters.append(AIUsageLog.emergency_flag.is_(True))
    if search:
        term = search.strip().lower()
        filters.append(
            or_(
                func.lower(AIUsageLog.session_id).contains(term),
                func.lower(func.coalesce(AIUsageLog.patient_name, "")).contains(term),
                func.lower(func.coalesce(AIUsageLog.speciality_or_issue, "")).contains(term),
                func.lower(AIUsageLog.agent_route).contains(term),
            )
        )
    count_stmt = select(func.count(AIUsageLog.log_id))
    rows_stmt = select(AIUsageLog)
    if filters:
        clause = and_(*filters)
        count_stmt = count_stmt.where(clause)
        rows_stmt = rows_stmt.where(clause)

    total = (await session.execute(count_stmt)).scalar_one()

    page = max(1, page)
    page_size = max(1, min(500, page_size))
    rows = (
        await session.execute(
            rows_stmt
            .order_by(desc(AIUsageLog.created_at))
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    ).scalars().all()
    return {"items": rows, "total": total, "page": page, "page_size": page_size}


async def list_admin_audit_logs(
    session: AsyncSession, *, page: int = 1, page_size: int = 50
) -> dict[str, Any]:
    total = (
        await session.execute(select(func.count(AdminAuditLog.audit_id)))
    ).scalar_one()
    rows = (
        await session.execute(
            select(AdminAuditLog)
            .order_by(desc(AdminAuditLog.created_at))
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    ).scalars().all()
    return {"items": rows, "total": total, "page": page, "page_size": page_size}


async def get_admin_overview_metrics(session: AsyncSession) -> dict[str, Any]:
    """Compute real live KPIs from hospital_ops.db (no hardcoded metrics)."""
    total_patients = (
        await session.execute(select(func.count(Patient.patient_id)))
    ).scalar_one()

    appt_status_rows = (
        await session.execute(
            select(Appointment.status, func.count(Appointment.appointment_id)).group_by(
                Appointment.status
            )
        )
    ).all()
    status_counts = {s: c for s, c in appt_status_rows}
    total_appointments = sum(status_counts.values())

    ai_agg = (
        await session.execute(
            select(
                func.count(AIUsageLog.log_id),
                func.count(func.distinct(AIUsageLog.session_id)),
                func.coalesce(func.sum(AIUsageLog.prompt_tokens), 0),
                func.coalesce(func.sum(AIUsageLog.completion_tokens), 0),
                func.coalesce(func.sum(AIUsageLog.total_tokens), 0),
                func.coalesce(func.sum(AIUsageLog.estimated_cost_usd), 0.0),
                func.coalesce(func.avg(AIUsageLog.latency_ms), 0.0),
            )
        )
    ).one()

    emergency_count = (
        await session.execute(
            select(func.count(AIUsageLog.log_id)).where(AIUsageLog.emergency_flag.is_(True))
        )
    ).scalar_one()

    intent_rows = (
        await session.execute(
            select(AIUsageLog.intent_classified, func.count(AIUsageLog.log_id)).group_by(
                AIUsageLog.intent_classified
            )
        )
    ).all()

    provider_rows = (
        await session.execute(
            select(AIUsageLog.llm_provider, func.count(AIUsageLog.log_id)).group_by(
                AIUsageLog.llm_provider
            )
        )
    ).all()

    model_rows = (
        await session.execute(
            select(AIUsageLog.llm_model, func.count(AIUsageLog.log_id)).group_by(
                AIUsageLog.llm_model
            )
        )
    ).all()

    mcp_rows = (
        await session.execute(
            select(AIUsageLog.mcp_server_used, func.count(AIUsageLog.log_id)).group_by(
                AIUsageLog.mcp_server_used
            )
        )
    ).all()

    total_calls = int(ai_agg[0] or 0)
    total_convos = int(ai_agg[1] or 0)
    total_prompt_tokens = int(ai_agg[2] or 0)
    total_completion_tokens = int(ai_agg[3] or 0)
    total_tokens = int(ai_agg[4] or 0)
    total_spend = float(ai_agg[5] or 0.0)
    avg_latency = float(ai_agg[6] or 0.0)

    return {
        "total_patients": int(total_patients),
        "total_appointments": int(total_appointments),
        "scheduled_appointments": int(
            status_counts.get("Scheduled", 0) + status_counts.get("Rescheduled", 0)
        ),
        "completed_appointments": int(status_counts.get("Completed", 0)),
        "cancelled_appointments": int(status_counts.get("Cancelled", 0)),
        "total_ai_interactions": total_calls,
        "total_ai_conversations": total_convos,
        "total_prompt_tokens": total_prompt_tokens,
        "total_completion_tokens": total_completion_tokens,
        "total_tokens_consumed": total_tokens,
        "estimated_spend_usd": round(total_spend, 6),
        "avg_tokens_per_conversation": round(total_tokens / total_convos, 1) if total_convos else 0.0,
        "avg_calls_per_conversation": round(total_calls / total_convos, 2) if total_convos else 0.0,
        "cost_per_conversation_usd": round(total_spend / total_convos, 6) if total_convos else 0.0,
        "cost_per_appointment_usd": round(total_spend / total_appointments, 6)
        if total_appointments
        else 0.0,
        "avg_latency_ms": round(avg_latency, 1),
        "emergency_triggers": int(emergency_count or 0),
        "intent_distribution": {k: int(v) for k, v in intent_rows},
        "provider_distribution": {k: int(v) for k, v in provider_rows},
        "model_distribution": {k: int(v) for k, v in model_rows},
        "mcp_invocation_counts": {k: int(v) for k, v in mcp_rows},
    }
