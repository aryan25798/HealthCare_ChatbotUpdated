"""Narrowly Scoped, Authorized LangChain/MCP Tools & Tool-Execution Loop.

STRICT ARCHITECTURAL BOUNDARY:
- Doctors & specialist guidance ALWAYS come from `MCPClientManager` (`:8001/mcp`, `:8002/mcp`).
- Live slots & appointments ALWAYS execute transactionally via `backend.database.crud`.
- Static policies, FAQs & pathways come ONLY from `backend.knowledge.hospital_kb`.
- NEVER import `sqlite3`, `pandas`, or `openpyxl` in this module.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, timedelta
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from backend.agents.permission_gateway import (
    authorize_tool_request,
    verify_appointment_ownership,
)
from backend.config import get_settings
from backend.database import crud
from backend.database.models import Appointment, Patient
from backend.database.session import DatabaseManager
from backend.knowledge.hospital_kb import retrieve_knowledge
from backend.llm_provider import DualLLMProvider
from backend.mcp_client import MCPClientManager, MCPServiceError

_MONTH_MAP: dict[str, int] = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_APPT_ID_RE = re.compile(r"^APT-[A-Z0-9-]{6,24}$")
_WORD_NUMBERS: dict[str, int] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
}
_WEEKDAY_MAP: dict[str, int] = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1, "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}


def parse_relative_or_natural_date(text: str) -> str | None:
    """Resolve ISO dates, natural dates ('20 December'), weekdays ('next Wednesday'), or offsets ('3 days later', 'tomorrow')."""
    if not text:
        return None
    iso_m = _ISO_DATE_RE.search(text)
    if iso_m:
        return iso_m.group(0)

    low = " ".join(text.lower().split())
    today = crud._hospital_today()

    if re.search(r"\bday\s+after\s+tomorrow\b", low):
        return (today + timedelta(days=2)).isoformat()
    if re.search(r"\btomorrow\b", low):
        return (today + timedelta(days=1)).isoformat()
    if re.search(r"\btoday\b", low):
        return today.isoformat()
    if re.search(r"\bnext\s+week\b", low):
        return (today + timedelta(days=7)).isoformat()

    wd_m = re.search(
        r"\b(?:(?:this|next|coming|on)\s+)?(monday|mon|tuesday|tues?|wednesday|wed|"
        r"thursday|thurs?|thur|friday|fri|saturday|sat|sunday|sun)\b",
        low,
    )
    if wd_m:
        target_wd = _WEEKDAY_MAP.get(wd_m.group(1))
        if target_wd is not None:
            days_ahead = (target_wd - today.weekday()) % 7 or 7
            return (today + timedelta(days=days_ahead)).isoformat()

    rel_days = re.search(
        r"\b(?:in\s+|after\s+)?(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen)\s+days?(?:\s+later|\s+from\s+(?:today|now))?\b",
        low,
    )
    if rel_days and (
        "later" in low or "in " in low or "after" in low or "from" in low or re.fullmatch(r"\s*(?:\d{1,2}|[a-z]+)\s+days?\s*", low)
    ):
        raw_num = rel_days.group(1)
        offset = _WORD_NUMBERS.get(raw_num, int(raw_num) if raw_num.isdigit() else 0)
        if offset > 0:
            return (today + timedelta(days=offset)).isoformat()

    rel_weeks = re.search(
        r"\b(?:in\s+|after\s+)?(\d{1,2}|one|two|three|four)\s+weeks?(?:\s+later)?\b",
        low,
    )
    if rel_weeks:
        raw_w = rel_weeks.group(1)
        w_offset = _WORD_NUMBERS.get(raw_w, int(raw_w) if raw_w.isdigit() else 0)
        if w_offset > 0:
            return (today + timedelta(days=7 * w_offset)).isoformat()

    m1 = re.search(
        r"\b(\d{1,2})\s+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+(\d{4}))?\b",
        low,
    )
    m2 = re.search(
        r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b",
        low,
    )
    day_num: int | None = None
    month_num: int | None = None
    year_num: int | None = None
    if m1:
        day_num = int(m1.group(1))
        month_num = _MONTH_MAP.get(m1.group(2))
        year_num = int(m1.group(3)) if m1.group(3) else None
    elif m2:
        month_num = _MONTH_MAP.get(m2.group(1))
        day_num = int(m2.group(2))
        year_num = int(m2.group(3)) if m2.group(3) else None

    if day_num and month_num:
        target_year = year_num or today.year
        try:
            cand = date(target_year, month_num, day_num)
            if not year_num and cand < today - timedelta(days=1):
                cand = date(target_year + 1, month_num, day_num)
            return cand.isoformat()
        except ValueError:
            return None
    return None


# --- Narrow Tool Input Schemas ---


class _KBQueryInput(BaseModel):
    query: str = Field(min_length=2, max_length=300, description="Topic or patient question to look up.")
    category: str | None = Field(
        default=None,
        description=(
            "Optional category filter: hospital_departments, referral_pathways, hospital_policies, "
            "appointment_policies, visiting_hours_contact, triage_safety_guidance, patient_preparation, approved_faqs."
        ),
    )


class _EmptyInput(BaseModel):
    pass


class _SearchSpecialistInput(BaseModel):
    speciality_name: str = Field(min_length=2, max_length=100, description="Medical specialty name (e.g., Orthopedics, Cardiology).")


class _SearchGeneralInput(BaseModel):
    issue_or_symptom: str = Field(min_length=2, max_length=120, description="Primary-care issue or symptom (e.g., Fever, Headache).")


class _CheckSlotsInput(BaseModel):
    doctor_name: str = Field(min_length=3, max_length=160, description="Full doctor name from hospital roster.")
    appointment_date: str = Field(min_length=3, max_length=60, description="Date as YYYY-MM-DD, 'tomorrow', '3 days later', etc.")


class _AppointmentIdInput(BaseModel):
    appointment_id: str = Field(min_length=6, max_length=32, description="Appointment ID (e.g., APT-1234ABCD).")


class _RescheduleInput(BaseModel):
    appointment_id: str = Field(min_length=6, max_length=32, description="Appointment ID (e.g., APT-1234ABCD).")
    new_date: str = Field(min_length=3, max_length=60, description="New preferred date (YYYY-MM-DD or natural/relative).")
    new_time: str = Field(min_length=4, max_length=10, description="New clinic time slot in HH:MM 24h format.")


class _EscalateInput(BaseModel):
    reason: str = Field(min_length=3, max_length=300, description="Brief reason for transferring to Care Desk staff.")


def build_patient_tools(
    *,
    mcp_client: MCPClientManager | None,
    db_manager: DatabaseManager,
    trace_sink: list[dict[str, Any]],
    kb_sink: list[dict[str, Any]],
    session_context: dict[str, Any] | None = None,
) -> list[StructuredTool]:
    """Construct narrowly scoped, authorized tools for model-directed retrieval & live operations."""
    sctx = dict(session_context or {})

    def _record(
        tool_name: str,
        source: str,
        t0: float,
        status: str,
        arg_keys: list[str],
        auth_result: str = "ALLOWED",
    ) -> None:
        trace_sink.append(
            {
                "tool": tool_name,
                "source": source,
                "arg_keys": arg_keys,
                "status": status,
                "authorization_result": auth_result,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
            }
        )

    def _check_perm(tool_name: str, arg_keys: list[str], t0: float) -> str | None:
        dec = authorize_tool_request(role="patient", tool_name=tool_name, arg_keys=arg_keys)
        if not dec.allowed:
            _record(tool_name, "permission_gateway", t0, "denied", arg_keys, auth_result="DENIED")
            return json.dumps({"authorized": False, "error": dec.reason})
        return None

    async def _log_ownership_denial(db: Any, tool_name: str, clean_id: str, reason: str) -> None:
        await crud.record_admin_audit(
            db,
            action="TOOL_DENIED",
            entity_type="tool_permission",
            entity_id=clean_id,
            details={
                "tool": tool_name,
                "reason": reason,
                "session_id": sctx.get("session_id"),
            },
            actor="patient_ai_gateway",
        )
        await db.commit()

    async def _tool_retrieve_kb(query: str, category: str | None = None) -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("retrieve_hospital_knowledge", ["query", "category"], t0):
            return denied
        cats = [category] if category else None
        docs = retrieve_knowledge(query, categories=cats, top_k=3, access_level="patient")
        if not docs and cats:
            docs = retrieve_knowledge(query, categories=None, top_k=2, access_level="patient")
        for d in docs:
            meta = d.to_metadata_dict()
            if meta not in kb_sink:
                kb_sink.append(meta)
        _record("retrieve_hospital_knowledge", "knowledge_store", t0, "ok", ["query", "category"])
        return json.dumps(
            {
                "found": bool(docs),
                "documents": [
                    {
                        "doc_id": d.doc_id,
                        "category": d.category,
                        "title": d.title,
                        "version": d.version,
                        "content": d.content,
                    }
                    for d in docs
                ],
            }
        )

    async def _tool_list_departments() -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("list_hospital_departments", [], t0):
            return denied
        if mcp_client is None:
            _record("list_hospital_departments", "mcp_unavailable", t0, "error", [])
            return json.dumps({"error": "Department lookup service is unavailable."})
        try:
            spec_res = await mcp_client.list_supported_specialties()
            issue_res = await mcp_client.list_supported_issues()
            _record("list_hospital_departments", "mcp_specialist_and_excel", t0, "ok", [])
            return json.dumps(
                {
                    "specialist_departments": spec_res.get("specialties") or [],
                    "general_medicine_issues": issue_res.get("issues") or [],
                }
            )
        except MCPServiceError as exc:
            _record("list_hospital_departments", "mcp_error", t0, "error", [])
            return json.dumps({"error": str(exc)})

    async def _tool_search_specialists(speciality_name: str) -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("search_specialist_doctors", ["speciality_name"], t0):
            return denied
        if mcp_client is None:
            _record("search_specialist_doctors", "mcp_unavailable", t0, "error", ["speciality_name"])
            return json.dumps({"found": False, "error": "Specialist roster service unavailable."})
        try:
            res = await mcp_client.get_specialists_and_guidance(speciality_name)
            _record("search_specialist_doctors", "mcp_specialist_sql", t0, "ok", ["speciality_name"])
            docs = res.get("doctors") or []
            return json.dumps(
                {
                    "found": bool(res.get("found")),
                    "speciality_name": res.get("speciality_name"),
                    "count": len(docs),
                    "doctors": [d.get("doctor_name") for d in docs[:10]],
                    "guidance_steps": res.get("guidance_steps") or [],
                }
            )
        except MCPServiceError as exc:
            _record("search_specialist_doctors", "mcp_error", t0, "error", ["speciality_name"])
            return json.dumps({"found": False, "error": str(exc)})

    async def _tool_search_general(issue_or_symptom: str) -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("search_general_physicians", ["issue_or_symptom"], t0):
            return denied
        if mcp_client is None:
            _record("search_general_physicians", "mcp_unavailable", t0, "error", ["issue_or_symptom"])
            return json.dumps({"matched": False, "error": "General Medicine roster unavailable."})
        try:
            res = await mcp_client.get_general_physicians(issue_or_symptom)
            _record("search_general_physicians", "mcp_general_excel", t0, "ok", ["issue_or_symptom"])
            docs = res.get("doctors") or []
            return json.dumps(
                {
                    "matched": bool(res.get("matched")),
                    "department": "General Medicine",
                    "issue_category": res.get("issue_name"),
                    "count": len(docs),
                    "doctors": [d.get("doctor_name") for d in docs[:10]],
                }
            )
        except MCPServiceError as exc:
            _record("search_general_physicians", "mcp_error", t0, "error", ["issue_or_symptom"])
            return json.dumps({"matched": False, "error": str(exc)})

    async def _tool_check_slots(doctor_name: str, appointment_date: str) -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("check_doctor_availability", ["doctor_name", "appointment_date"], t0):
            return denied
        resolved_date = parse_relative_or_natural_date(appointment_date) or appointment_date.strip()
        try:
            async with db_manager.session_factory() as db:
                slots = await crud.get_available_slots(db, doctor_name, resolved_date)
            open_slots = [s["time"] for s in slots if s.get("available")]
            _record("check_doctor_availability", "hospital_ops_db", t0, "ok", ["doctor_name", "appointment_date"])
            return json.dumps(
                {
                    "doctor_name": doctor_name,
                    "appointment_date": resolved_date,
                    "available_slots": open_slots,
                }
            )
        except ValueError as exc:
            _record("check_doctor_availability", "hospital_ops_db", t0, "validation_error", ["doctor_name", "appointment_date"])
            return json.dumps({"error": str(exc)})

    async def _tool_get_appointment(appointment_id: str) -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("get_appointment_details", ["appointment_id"], t0):
            return denied
        clean_id = (appointment_id or "").strip().upper()
        if not _APPT_ID_RE.match(clean_id):
            _record("get_appointment_details", "validation", t0, "validation_error", ["appointment_id"])
            return json.dumps({"found": False, "error": "Invalid Appointment ID format (expected APT-...)."})
        async with db_manager.session_factory() as db:
            appt = await db.get(Appointment, clean_id)
            if not appt:
                _record("get_appointment_details", "hospital_ops_db", t0, "not_found", ["appointment_id"])
                return json.dumps({"found": False, "error": "No matching appointment found."})
            patient = await db.get(Patient, appt.patient_id)
            own = verify_appointment_ownership(
                session_appointment_id=sctx.get("appointment_id"),
                session_email=sctx.get("patient_email"),
                session_phone=sctx.get("patient_phone"),
                appointment_id=clean_id,
                owner_email=patient.email if patient else None,
                owner_phone=patient.phone if patient else None,
            )
            if not own.allowed:
                await _log_ownership_denial(db, "get_appointment_details", clean_id, own.reason)
                _record("get_appointment_details", "permission_gateway", t0, "denied", ["appointment_id"], auth_result="DENIED")
                return json.dumps({"found": False, "authorized": False, "error": own.reason})
        _record("get_appointment_details", "hospital_ops_db", t0, "ok", ["appointment_id"])
        return json.dumps(
            {
                "found": True,
                "appointment_id": appt.appointment_id,
                "doctor_name": appt.doctor_name,
                "department": appt.speciality_or_issue,
                "care_type": appt.care_type,
                "appointment_date": appt.appointment_date,
                "appointment_time": appt.appointment_time,
                "status": appt.status,
            }
        )

    async def _tool_reschedule_appointment(appointment_id: str, new_date: str, new_time: str) -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("reschedule_patient_appointment", ["appointment_id", "new_date", "new_time"], t0):
            return denied
        clean_id = (appointment_id or "").strip().upper()
        if not _APPT_ID_RE.match(clean_id):
            _record("reschedule_patient_appointment", "validation", t0, "validation_error", ["appointment_id"])
            return json.dumps({"success": False, "error": "Invalid Appointment ID format."})
        resolved_date = parse_relative_or_natural_date(new_date) or new_date.strip()
        try:
            async with db_manager.session_factory() as db:
                appt = await db.get(Appointment, clean_id)
                if not appt:
                    _record("reschedule_patient_appointment", "hospital_ops_db", t0, "not_found", ["appointment_id", "new_date", "new_time"])
                    return json.dumps({"success": False, "error": "Appointment not found."})
                patient = await db.get(Patient, appt.patient_id)
                own = verify_appointment_ownership(
                    session_appointment_id=sctx.get("appointment_id"),
                    session_email=sctx.get("patient_email"),
                    session_phone=sctx.get("patient_phone"),
                    appointment_id=clean_id,
                    owner_email=patient.email if patient else None,
                    owner_phone=patient.phone if patient else None,
                )
                if not own.allowed:
                    await _log_ownership_denial(db, "reschedule_patient_appointment", clean_id, own.reason)
                    _record("reschedule_patient_appointment", "permission_gateway", t0, "denied", ["appointment_id", "new_date", "new_time"], auth_result="DENIED")
                    return json.dumps({"success": False, "authorized": False, "error": own.reason})
                updated = await crud.update_appointment(
                    db,
                    clean_id,
                    {
                        "appointment_date": resolved_date,
                        "appointment_time": new_time.strip(),
                        "status": "Rescheduled",
                    },
                )
            _record("reschedule_patient_appointment", "hospital_ops_db", t0, "ok", ["appointment_id", "new_date", "new_time"])
            return json.dumps(
                {
                    "success": True,
                    "appointment_id": updated.appointment_id,
                    "doctor_name": updated.doctor_name,
                    "appointment_date": updated.appointment_date,
                    "appointment_time": updated.appointment_time,
                    "status": updated.status,
                }
            )
        except crud.NotFoundError:
            _record("reschedule_patient_appointment", "hospital_ops_db", t0, "not_found", ["appointment_id", "new_date", "new_time"])
            return json.dumps({"success": False, "error": "Appointment not found."})
        except (ValueError, crud.SlotConflictError) as exc:
            _record("reschedule_patient_appointment", "hospital_ops_db", t0, "validation_error", ["appointment_id", "new_date", "new_time"])
            return json.dumps({"success": False, "error": str(exc)})

    async def _tool_cancel_appointment(appointment_id: str) -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("cancel_patient_appointment", ["appointment_id"], t0):
            return denied
        clean_id = (appointment_id or "").strip().upper()
        if not _APPT_ID_RE.match(clean_id):
            _record("cancel_patient_appointment", "validation", t0, "validation_error", ["appointment_id"])
            return json.dumps({"success": False, "error": "Invalid Appointment ID format."})
        try:
            async with db_manager.session_factory() as db:
                appt = await db.get(Appointment, clean_id)
                if not appt:
                    _record("cancel_patient_appointment", "hospital_ops_db", t0, "not_found", ["appointment_id"])
                    return json.dumps({"success": False, "error": "Appointment not found."})
                patient = await db.get(Patient, appt.patient_id)
                own = verify_appointment_ownership(
                    session_appointment_id=sctx.get("appointment_id"),
                    session_email=sctx.get("patient_email"),
                    session_phone=sctx.get("patient_phone"),
                    appointment_id=clean_id,
                    owner_email=patient.email if patient else None,
                    owner_phone=patient.phone if patient else None,
                )
                if not own.allowed:
                    await _log_ownership_denial(db, "cancel_patient_appointment", clean_id, own.reason)
                    _record("cancel_patient_appointment", "permission_gateway", t0, "denied", ["appointment_id"], auth_result="DENIED")
                    return json.dumps({"success": False, "authorized": False, "error": own.reason})
                updated = await crud.update_appointment(db, clean_id, {"status": "Cancelled"})
            _record("cancel_patient_appointment", "hospital_ops_db", t0, "ok", ["appointment_id"])
            return json.dumps(
                {
                    "success": True,
                    "appointment_id": updated.appointment_id,
                    "doctor_name": updated.doctor_name,
                    "appointment_date": updated.appointment_date,
                    "appointment_time": updated.appointment_time,
                    "status": updated.status,
                }
            )
        except crud.NotFoundError:
            _record("cancel_patient_appointment", "hospital_ops_db", t0, "not_found", ["appointment_id"])
            return json.dumps({"success": False, "error": "Appointment not found."})
        except ValueError as exc:
            _record("cancel_patient_appointment", "hospital_ops_db", t0, "validation_error", ["appointment_id"])
            return json.dumps({"success": False, "error": str(exc)})

    async def _tool_escalate_staff(reason: str) -> str:
        t0 = time.perf_counter()
        if denied := _check_perm("escalate_to_human_staff", ["reason"], t0):
            return denied
        cfg = get_settings()
        _record("escalate_to_human_staff", "hospital_ops", t0, "ok", ["reason"])
        return json.dumps(
            {
                "escalated": True,
                "care_desk_phone": cfg.hospital_desk_phone,
                "emergency_phone": cfg.hospital_emergency_phone,
                "reason": reason,
            }
        )

    return [
        StructuredTool.from_function(
            coroutine=_tool_retrieve_kb,
            name="retrieve_hospital_knowledge",
            description=(
                "Retrieve verified hospital visiting hours, address, phone numbers, departments, "
                "appointment policies, care pathways, or consultation preparation steps."
            ),
            args_schema=_KBQueryInput,
        ),
        StructuredTool.from_function(
            coroutine=_tool_list_departments,
            name="list_hospital_departments",
            description="List live supported specialist departments and General Medicine categories from hospital systems.",
            args_schema=_EmptyInput,
        ),
        StructuredTool.from_function(
            coroutine=_tool_search_specialists,
            name="search_specialist_doctors",
            description="Search verified specialist doctors and pre-consultation guidance for a specialty.",
            args_schema=_SearchSpecialistInput,
        ),
        StructuredTool.from_function(
            coroutine=_tool_search_general,
            name="search_general_physicians",
            description="Search verified General Medicine physicians for a primary-care symptom/issue.",
            args_schema=_SearchGeneralInput,
        ),
        StructuredTool.from_function(
            coroutine=_tool_check_slots,
            name="check_doctor_availability",
            description="Check real open appointment time slots for a verified doctor on a date (supports 'tomorrow', '3 days later', YYYY-MM-DD).",
            args_schema=_CheckSlotsInput,
        ),
        StructuredTool.from_function(
            coroutine=_tool_get_appointment,
            name="get_appointment_details",
            description="Retrieve verified details for an existing appointment by exact Appointment ID (APT-...).",
            args_schema=_AppointmentIdInput,
        ),
        StructuredTool.from_function(
            coroutine=_tool_reschedule_appointment,
            name="reschedule_patient_appointment",
            description="Reschedule an existing appointment (by APT-... ID) to a new date and clinic HH:MM slot.",
            args_schema=_RescheduleInput,
        ),
        StructuredTool.from_function(
            coroutine=_tool_cancel_appointment,
            name="cancel_patient_appointment",
            description="Cancel an existing confirmed appointment by exact Appointment ID (APT-...).",
            args_schema=_AppointmentIdInput,
        ),
        StructuredTool.from_function(
            coroutine=_tool_escalate_staff,
            name="escalate_to_human_staff",
            description="Provide verified Hospital Care Desk handoff contact when human staff assistance is required.",
            args_schema=_EscalateInput,
        ),
    ]


_SCOPE_APPT_RE = re.compile(r"\bAPT-[A-Z0-9-]{6,24}\b", re.I)
_SCOPE_APPT_ACT_RE = re.compile(r"\b(reschedule|cancel|appointment\s+details|my\s+appointment|booking\s+status)\b", re.I)
_SCOPE_DEPT_RE = re.compile(
    r"\b(departments?|what\s+services|services\s+available|specialties\s+(?:available|offered)|"
    r"surgeon|surgery|surgical)\b",
    re.I,
)
_SCOPE_AVAIL_RE = re.compile(r"\b(available\s+slots?|open\s+slots?|slot\s+availability|slots?\s+(?:for|on)|free\s+on)\b", re.I)


def select_scoped_tools(
    all_tools: list[StructuredTool],
    *,
    user_input: str,
    has_active_appointment: bool = False,
) -> tuple[str, list[StructuredTool]]:
    """Apply least-privilege contextual filtering so the LLM only sees tools needed for the current task."""
    text = (user_input or "").strip()
    if _SCOPE_APPT_RE.search(text) or (has_active_appointment and _SCOPE_APPT_ACT_RE.search(text)):
        scope = "appointment_management"
        allowed = {
            "get_appointment_details",
            "reschedule_patient_appointment",
            "cancel_patient_appointment",
            "check_doctor_availability",
        }
    elif _SCOPE_DEPT_RE.search(text):
        scope = "department_discovery"
        allowed = {"list_hospital_departments", "retrieve_hospital_knowledge"}
    elif _SCOPE_AVAIL_RE.search(text):
        scope = "availability_check"
        allowed = {"check_doctor_availability", "retrieve_hospital_knowledge"}
    else:
        scope = "hospital_knowledge_only"
        allowed = {"retrieve_hospital_knowledge", "escalate_to_human_staff"}

    return (scope, [t for t in all_tools if t.name in allowed])


async def run_tool_augmented_turn(
    *,
    llm_provider: DualLLMProvider,
    tools: list[StructuredTool],
    system_prompt: str,
    user_messages: list[BaseMessage],
    max_tool_rounds: int = 2,
    trace_sink: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Run model-directed tool-calling loop and return (final_text, aggregated_telemetry)."""
    tool_map = {t.name: t for t in tools}
    conversation: list[BaseMessage] = [SystemMessage(content=system_prompt), *user_messages]

    total_prompt = 0
    total_comp = 0
    total_tokens = 0
    total_cost = 0.0
    total_latency = 0
    used_provider = ""
    used_model = ""

    for _ in range(max_tool_rounds + 1):
        res = await llm_provider.ainvoke_with_tools(tools, conversation)
        msg: AIMessage = res.value
        total_prompt += res.prompt_tokens
        total_comp += res.completion_tokens
        total_tokens += res.total_tokens
        total_cost += res.estimated_cost_usd
        total_latency += res.latency_ms
        used_provider = res.llm_provider
        used_model = res.llm_model

        tool_calls = getattr(msg, "tool_calls", None) or []
        conversation.append(msg)

        if not tool_calls:
            content = getattr(msg, "content", "") or ""
            if isinstance(content, list):
                content = "\n".join(
                    str(p.get("text", p) if isinstance(p, dict) else p) for p in content
                )
            return (
                str(content).strip(),
                {
                    "llm_provider": used_provider,
                    "llm_model": used_model,
                    "prompt_tokens": total_prompt,
                    "completion_tokens": total_comp,
                    "total_tokens": total_tokens,
                    "estimated_cost_usd": round(total_cost, 6),
                    "latency_ms": total_latency,
                },
            )

        for tc in tool_calls:
            tc_name = tc.get("name", "")
            tc_args = tc.get("args") or {}
            tc_id = tc.get("id") or f"call_{tc_name}"
            tool_obj = tool_map.get(tc_name)
            if tool_obj is None:
                if trace_sink is not None:
                    trace_sink.append(
                        {
                            "tool": tc_name,
                            "source": "permission_gateway",
                            "arg_keys": sorted(str(k) for k in tc_args.keys()),
                            "status": "denied",
                            "authorization_result": "DENIED",
                            "latency_ms": 0,
                        }
                    )
                tool_out = json.dumps({"authorized": False, "error": f"Unauthorized or unknown tool: {tc_name}"})
            else:
                try:
                    raw_out = await tool_obj.ainvoke(tc_args)
                    tool_out = str(raw_out)
                except Exception as exc:
                    tool_out = json.dumps({"error": f"Tool execution error: {exc}"})
            conversation.append(ToolMessage(content=tool_out, tool_call_id=tc_id))

    # Synthesize final prose if model exhausted tool rounds without final text
    final_res = await llm_provider.ainvoke_text(conversation)
    return (
        str(final_res.value).strip(),
        {
            "llm_provider": final_res.llm_provider or used_provider,
            "llm_model": final_res.llm_model or used_model,
            "prompt_tokens": total_prompt + final_res.prompt_tokens,
            "completion_tokens": total_comp + final_res.completion_tokens,
            "total_tokens": total_tokens + final_res.total_tokens,
            "estimated_cost_usd": round(total_cost + final_res.estimated_cost_usd, 6),
            "latency_ms": total_latency + final_res.latency_ms,
        },
    )
