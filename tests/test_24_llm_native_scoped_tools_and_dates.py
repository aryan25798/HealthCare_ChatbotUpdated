"""Regression Suite 24: Least-Privilege Contextual Tool Scoping, Weekday Date Resolution & Idempotency."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from httpx import AsyncClient

from backend.agents.tools import (
    build_patient_tools,
    parse_relative_or_natural_date,
    select_scoped_tools,
)
from backend.config import get_settings
from backend.database import crud
from backend.database.session import DatabaseManager


def _hospital_today():
    tz_name = get_settings().hospital_timezone
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=5, minutes=30)) if tz_name == "Asia/Kolkata" else UTC
    return datetime.now(tz).date()


def test_least_privilege_select_scoped_tools(tmp_path: Path):
    """Verify contextual least-privilege tool scoping exposes ONLY task-appropriate tools."""
    db = DatabaseManager(tmp_path / "ops_scope.db")
    all_tools = build_patient_tools(
        mcp_client=None,
        db_manager=db,
        trace_sink=[],
        kb_sink=[],
    )

    scope_kb, tools_kb = select_scoped_tools(all_tools, user_input="What are your visiting hours?")
    assert scope_kb == "hospital_knowledge_only"
    assert {t.name for t in tools_kb} == {"retrieve_hospital_knowledge", "escalate_to_human_staff"}

    scope_dept, tools_dept = select_scoped_tools(all_tools, user_input="What hospital departments are available?")
    assert scope_dept == "department_discovery"
    assert {t.name for t in tools_dept} == {"list_hospital_departments", "retrieve_hospital_knowledge"}

    scope_apt, tools_apt = select_scoped_tools(
        all_tools,
        user_input="Please reschedule APT-20261213-ABCDEF to next Wednesday at 14:00",
    )
    assert scope_apt == "appointment_management"
    assert {t.name for t in tools_apt} == {
        "get_appointment_details",
        "reschedule_patient_appointment",
        "cancel_patient_appointment",
        "check_doctor_availability",
    }


def test_weekday_and_word_number_date_resolution():
    """Verify weekday names ('next Wednesday', 'this Friday') and spelled offsets ('three days later')."""
    today = _hospital_today()
    expected_wed = today + timedelta(days=(2 - today.weekday()) % 7 or 7)
    expected_fri = today + timedelta(days=(4 - today.weekday()) % 7 or 7)

    assert parse_relative_or_natural_date("next Wednesday") == expected_wed.isoformat()
    assert parse_relative_or_natural_date("this Friday") == expected_fri.isoformat()
    assert parse_relative_or_natural_date("three days later") == (today + timedelta(days=3)).isoformat()
    assert parse_relative_or_natural_date("day after tomorrow") == (today + timedelta(days=2)).isoformat()


@pytest.mark.asyncio
async def test_idempotent_duplicate_booking_and_cross_patient_conflict(tmp_path: Path):
    """Same patient retrying exact doctor/date/time is idempotent; different patient gets SlotConflictError."""
    db = DatabaseManager(tmp_path / "ops_idem.db")
    await db.init_db()
    tomorrow = (_hospital_today() + timedelta(days=1)).isoformat()

    try:
        async with db.session_factory() as session:
            _, a1 = await crud.book_appointment(
                session,
                full_name="Aryan",
                age=23,
                gender="Male",
                phone="+919876543210",
                email="aryan@example.com",
                doctor_name="Dr. Suryaprakash Reddy, MS (Ortho), DNB",
                speciality_or_issue="Orthopedics",
                care_type="Specialised",
                appointment_date=tomorrow,
                appointment_time="10:00",
            )
            _, a1_retry = await crud.book_appointment(
                session,
                idempotent=True,
                full_name="Aryan",
                age=23,
                gender="Male",
                phone="+919876543210",
                email="aryan@example.com",
                doctor_name="Dr. Suryaprakash Reddy, MS (Ortho), DNB",
                speciality_or_issue="Orthopedics",
                care_type="Specialised",
                appointment_date=tomorrow,
                appointment_time="10:00",
            )
            assert a1_retry.appointment_id == a1.appointment_id

            # Default idempotent=False raises SlotConflictError (preserving HTTP 409 semantics)
            with pytest.raises(crud.SlotConflictError):
                await crud.book_appointment(
                    session,
                    idempotent=False,
                    full_name="Aryan",
                    age=23,
                    gender="Male",
                    phone="+919876543210",
                    email="aryan@example.com",
                    doctor_name="Dr. Suryaprakash Reddy, MS (Ortho), DNB",
                    speciality_or_issue="Orthopedics",
                    care_type="Specialised",
                    appointment_date=tomorrow,
                    appointment_time="10:00",
                )

            with pytest.raises(crud.SlotConflictError):
                await crud.book_appointment(
                    session,
                    idempotent=True,
                    full_name="Other Patient",
                    age=30,
                    gender="Female",
                    phone="+919999999999",
                    email="other@example.com",
                    doctor_name="Dr. Suryaprakash Reddy, MS (Ortho), DNB",
                    speciality_or_issue="Orthopedics",
                    care_type="Specialised",
                    appointment_date=tomorrow,
                    appointment_time="10:00",
                )
    finally:
        await db.dispose()


@pytest.mark.asyncio
async def test_end_to_end_weekday_booking_with_mid_flow_visiting_hours_interruption(test_app_context):
    """Verify 'next Wednesday' resolves via hospital timezone and mid-booking visiting hours preserves draft."""
    client: AsyncClient = test_app_context["client"]
    today = _hospital_today()
    expected_wed = (today + timedelta(days=(2 - today.weekday()) % 7 or 7)).isoformat()

    r0 = await client.post("/api/chat", json={"message": "Show available Orthopedics doctors."})
    sid = r0.json()["session_id"]

    await client.post("/api/chat", json={"session_id": sid, "message": "Book with the second one"})
    r_mid = await client.post("/api/chat", json={"session_id": sid, "message": "What are your visiting hours?"})
    bm = r_mid.json()
    assert "10:00 AM" in bm["reply"]
    assert any(t["tool"] == "retrieve_hospital_knowledge" for t in bm["tool_trace"])
    assert bm["pending_field"] == "FULL_NAME"

    r_book = await client.post(
        "/api/chat",
        json={
            "session_id": sid,
            "message": "my name is Aryan age is 23 gender is male phone +919876543210 email aryan@gmail.com preferred date is next Wednesday time 10 am",
        },
    )
    assert r_book.status_code == 200
    bb = r_book.json()
    assert bb["booking_confirmed"] is True
    assert expected_wed in bb["reply"]
    assert "10:00" in bb["reply"]
