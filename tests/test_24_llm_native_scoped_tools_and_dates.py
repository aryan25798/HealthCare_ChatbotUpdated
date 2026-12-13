"""Regression Suite 24: Least-Privilege Contextual Tool Scoping, Weekday Date Resolution & Idempotency."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from httpx import AsyncClient

from backend.agents.agent1_orchestrator import agent1_orchestrator_node
from backend.agents.agent3_coordinator import IntakeExtraction, agent3_coordinator_node
from backend.agents.state import ClinicalAssessment
from backend.agents.tools import (
    build_patient_tools,
    parse_relative_or_natural_date,
    select_scoped_tools,
)
from backend.config import get_settings
from backend.database import crud
from backend.database.session import DatabaseManager
from backend.llm_provider import LLMCallResult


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

    # Also verify same-session APT-<id> cancellation works cleanly via appointment_management scope
    apt_id = bb["appointment_id"]
    r_cancel = await client.post("/api/chat", json={"session_id": sid, "message": f"Please cancel {apt_id}"})
    assert r_cancel.status_code == 200
    bc = r_cancel.json()
    assert bc["care_pathway"] == "direct_answer"
    assert any(t.get("tool") == "cancel_patient_appointment" for t in bc["tool_trace"])
    assert "cancel" in bc["reply"].lower()


@pytest.mark.asyncio
async def test_deterministic_next_wednesday_beats_wrong_llm_date(tmp_path: Path):
    """Even when the LLM miscalculates 'next Wednesday' as '2026-12-21', deterministic date wins."""
    db = DatabaseManager(tmp_path / "ops_date_override.db")
    await db.init_db()
    today = _hospital_today()
    expected_wed = (today + timedelta(days=(2 - today.weekday()) % 7 or 7)).isoformat()

    class _WrongDateLLM:
        async def ainvoke_structured(self, schema, messages, **kwargs):
            return LLMCallResult(
                value=IntakeExtraction(
                    full_name="Aryan",
                    age=23,
                    gender="Male",
                    phone="+919876543210",
                    email="aryan@gmail.com",
                    appointment_date="2026-12-21",
                    appointment_time="10:00",
                    confirm_booking=True,
                ),
                llm_provider="openai",
                llm_model="gpt-4o-mini",
                prompt_tokens=100,
                completion_tokens=20,
                total_tokens=120,
                estimated_cost_usd=0.0,
                latency_ms=10,
            )

        async def ainvoke_text(self, messages, **kwargs):
            return LLMCallResult(
                value="Confirmed.",
                llm_provider="openai",
                llm_model="gpt-4o-mini",
                prompt_tokens=50,
                completion_tokens=10,
                total_tokens=60,
                estimated_cost_usd=0.0,
                latency_ms=5,
            )

        async def astream_text(self, messages, **kwargs):
            yield ("Confirmed.", {"llm_provider": "openai", "llm_model": "gpt-4o-mini"})

    try:
        doctor = "Dr. Suryaprakash Reddy, MS (Ortho), DNB"
        state = {
            "session_id": "test-date-override",
            "user_input": (
                "my name is Aryan age is 23 gender is male phone +919876543210 "
                "email aryan@gmail.com preferred date is next Wednesday time 10 am"
            ),
            "care_pathway": "specialist",
            "care_type": "Specialised",
            "speciality_or_issue": "Orthopedics",
            "workflow_stage": "COLLECTING_PATIENT_DETAILS",
            "pending_field": "FULL_NAME",
            "selected_doctor": doctor,
            "retrieved_doctors": [
                {
                    "id": 2,
                    "doctor_name": doctor,
                    "speciality": "Orthopedics",
                    "care_type": "Specialised",
                }
            ],
            "patient_intake": {},
            "rejected_doctors": [],
            "guidance_steps": [],
            "messages": [],
        }
        out = await agent3_coordinator_node(
            state,
            llm_provider=_WrongDateLLM(),
            db_manager=db,
            mcp_client=None,
        )
        assert out["booking_confirmed"] is True
        assert out["patient_intake"]["appointment_date"] == expected_wed
        assert expected_wed in out["final_response"]
        if expected_wed != "2026-12-21":
            assert "2026-12-21" not in out["final_response"]
        assert "10:00" in out["final_response"]
    finally:
        await db.dispose()


@pytest.mark.asyncio
async def test_cancel_apt_id_routes_to_direct_answer_even_if_llm_suggests_human_review():
    """'Please cancel APT-...' must route to direct_answer tool flow even if LLM sets human_review."""

    class _MisroutingCancelLLM:
        async def ainvoke_structured(self, schema, messages, **kwargs):
            return LLMCallResult(
                value=ClinicalAssessment(
                    domain_in_scope=True,
                    domain_category="APPOINTMENT",
                    intent_category="hospital_info",
                    conversational_intent="CANCEL_APPOINTMENT",
                    next_workflow_action="human_review",
                    wants_human_staff=False,
                    classification_confidence=0.92,
                    recommendation_rationale="Simulated wrong human_review action.",
                ),
                llm_provider="openai",
                llm_model="gpt-4o-mini",
                prompt_tokens=100,
                completion_tokens=20,
                total_tokens=120,
                estimated_cost_usd=0.0,
                latency_ms=10,
            )

    state = {
        "session_id": "test-cancel-route",
        "user_input": "Please cancel APT-20261213-50AE6B",
        "messages": [],
        "clinical_profile": {},
        "rejected_doctors": [],
        "retrieved_doctors": [],
    }
    out = await agent1_orchestrator_node(state, llm_provider=_MisroutingCancelLLM(), mcp_client=None)
    assert out["domain_allowed"] is True
    assert out["care_pathway"] == "direct_answer"
    assert out["transition_reason"] == "direct_answer:appointment_id_tool"
    assert out["next_route"] == "agent3_coordinator"
    assert out["workflow_stage"] == "COMPLAINT_UNDERSTANDING"
