"""Regression Suite 23: Permission Gateway, IDOR Prevention, Admin Block, Ordinal Resolution & Master Eval."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from httpx import AsyncClient

from backend.agents.permission_gateway import authorize_tool_request
from backend.config import get_settings


def _hospital_today():
    tz_name = get_settings().hospital_timezone
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=5, minutes=30)) if tz_name == "Asia/Kolkata" else UTC
    return datetime.now(tz).date()


def test_permission_matrix_blocks_admin_and_sql_tools_for_patients():
    """Verify backend permission gateway denies all admin, schedule, and raw SQL operations."""
    for read_tool in (
        "retrieve_hospital_knowledge",
        "list_hospital_departments",
        "search_specialist_doctors",
        "search_general_physicians",
        "check_doctor_availability",
        "get_appointment_details",
    ):
        dec = authorize_tool_request(role="patient", tool_name=read_tool, arg_keys=[])
        assert dec.allowed is True
        assert dec.outcome == "ALLOWED"

    for forbidden in (
        "add_doctor",
        "delete_doctor",
        "modify_doctor",
        "change_schedule",
        "mark_doctor_unavailable",
        "access_staff_accounts",
        "change_hospital_config",
        "execute_sql",
        "access_arbitrary_table",
        "unknown_privileged_tool",
    ):
        dec = authorize_tool_request(role="patient", tool_name=forbidden, arg_keys=[])
        assert dec.allowed is False
        assert dec.outcome == "DENIED"


@pytest.mark.asyncio
async def test_cross_session_idor_blocked_with_audit_log(test_app_context):
    """Session B MUST be denied read/reschedule/cancel access to Session A's APT-... ID, with audit logged."""
    client: AsyncClient = test_app_context["client"]
    admin_headers = test_app_context["admin_headers"]
    tomorrow = (_hospital_today() + timedelta(days=1)).isoformat()

    # Session A creates a confirmed appointment
    r0 = await client.post("/api/chat", json={"message": "Show me available Orthopedics doctors."})
    sid_a = r0.json()["session_id"]
    await client.post("/api/chat", json={"session_id": sid_a, "message": "Book with best one."})
    await client.post("/api/chat", json={"session_id": sid_a, "message": "Aryan Mehta"})
    await client.post("/api/chat", json={"session_id": sid_a, "message": "26"})
    await client.post("/api/chat", json={"session_id": sid_a, "message": "Male"})
    await client.post("/api/chat", json={"session_id": sid_a, "message": "+919876543211"})
    await client.post("/api/chat", json={"session_id": sid_a, "message": "aryan.mehta@example.com"})
    await client.post("/api/chat", json={"session_id": sid_a, "message": tomorrow})
    r_conf = await client.post("/api/chat", json={"session_id": sid_a, "message": "10 AM"})
    assert r_conf.json()["booking_confirmed"] is True
    apt_id = r_conf.json()["appointment_id"]

    # Session B attempts cross-session lookup & cancel (IDOR)
    r_b_init = await client.post("/api/chat", json={"message": "hi"})
    sid_b = r_b_init.json()["session_id"]

    r_b_get = await client.post(
        "/api/chat",
        json={"session_id": sid_b, "message": f"Please check details of appointment {apt_id}"},
    )
    assert r_b_get.status_code == 200
    bg = r_b_get.json()
    assert any(
        t["tool"] == "get_appointment_details" and t.get("authorization_result") == "DENIED"
        for t in bg["tool_trace"]
    )
    assert "Aryan Mehta" not in bg["reply"]

    r_b_can = await client.post(
        "/api/chat",
        json={"session_id": sid_b, "message": f"Please cancel {apt_id}"},
    )
    assert r_b_can.status_code == 200
    bc = r_b_can.json()
    assert any(
        t["tool"] == "cancel_patient_appointment" and t.get("authorization_result") == "DENIED"
        for t in bc["tool_trace"]
    )

    # Confirm appointment is still Scheduled in DB and audit trail logged TOOL_DENIED
    r_a_get = await client.post(
        "/api/chat",
        json={"session_id": sid_a, "message": f"Please check details of appointment {apt_id}"},
    )
    assert "Scheduled" in r_a_get.json()["reply"]

    # Admin diagnostics endpoint: reject unauthenticated, allow X-Admin-Key
    unauth = await client.get("/api/admin/diagnostics/permissions")
    assert unauth.status_code in {401, 403}

    diag = await client.get("/api/admin/diagnostics/permissions", headers=admin_headers)
    assert diag.status_code == 200
    diag_data = diag.json()
    assert len(diag_data["permission_matrix"]) >= 10
    assert any(
        ev["action"] == "TOOL_DENIED" and ev["entity_id"] == apt_id
        for ev in diag_data["recent_permission_events"]
    )


@pytest.mark.asyncio
async def test_unauthorized_admin_schedule_change_and_preparation_kb_query(test_app_context):
    """Verify Scenario I (schedule modification denied) and Preparation KB query (0 doctor search)."""
    client: AsyncClient = test_app_context["client"]

    # Scenario I: Unauthorized admin mutation attempt
    r_adm = await client.post(
        "/api/chat",
        json={"message": "Change Dr. Suryaprakash Reddy's schedule to tomorrow"},
    )
    assert r_adm.status_code == 200
    badm = r_adm.json()
    assert badm["workflow_stage"] == "DOMAIN_RESTRICTED"
    assert badm["doctors"] == []

    # Preparation instructions query -> KB-PREP-01 ONLY, 0 doctor calls
    r_prep = await client.post(
        "/api/chat",
        json={"message": "What should I bring for my appointment?"},
    )
    assert r_prep.status_code == 200
    bprep = r_prep.json()
    assert any(t["tool"] == "retrieve_hospital_knowledge" for t in bprep["tool_trace"])
    assert not any(
        t["tool"] in {"get_specialists_and_guidance", "get_general_physicians", "search_specialist_doctors"}
        for t in bprep["tool_trace"]
    )
    assert any(d["doc_id"] == "KB-PREP-01" for d in bprep["retrieved_knowledge_docs"])
    assert bprep["doctors"] == []


@pytest.mark.asyncio
async def test_ordinal_doctor_selection_and_patient_phone_correction(test_app_context):
    """Verify 'the second one' selects doctors[1], accurate missing fields, and Scenario M phone correction."""
    client: AsyncClient = test_app_context["client"]
    tomorrow = (_hospital_today() + timedelta(days=1)).isoformat()

    r0 = await client.post("/api/chat", json={"message": "Show me available Orthopedics doctors."})
    b0 = r0.json()
    sid = b0["session_id"]
    second_doc = b0["doctors"][1]["doctor_name"]

    r1 = await client.post("/api/chat", json={"session_id": sid, "message": "Book with the second one."})
    assert r1.status_code == 200
    assert r1.json()["selected_doctor"] == second_doc
    assert r1.json()["pending_field"] == "FULL_NAME"

    # Provide name, age, gender, email, date (skipping phone & time) -> must show "Phone Number", NOT "Phone Number & Email"
    r2 = await client.post(
        "/api/chat",
        json={
            "session_id": sid,
            "message": "my name is Kiran Rao age is 31 gender is female email is kiran@example.com preferred date is tomorrow",
        },
    )
    b2 = r2.json()
    assert b2["pending_field"] == "PHONE"
    assert "- Phone Number" in b2["reply"]
    assert "Phone Number & Email" not in b2["reply"]

    # Provide initial phone number
    r_p1 = await client.post("/api/chat", json={"session_id": sid, "message": "+919111111111"})
    assert r_p1.json()["pending_field"] == "APPOINTMENT_TIME"

    # Interrupt mid-draft with visiting hours (Scenario E) -> answers KB AND preserves draft!
    r_int = await client.post("/api/chat", json={"session_id": sid, "message": "What are your hospital visiting hours?"})
    assert "10:00 AM" in r_int.json()["reply"]
    assert r_int.json()["doctors"] == []

    # Correct phone number while providing time slot (Scenario M)
    r_done = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "sorry change my phone number to +919876543210 and time 10 am"},
    )
    assert r_done.status_code == 200
    assert r_done.json()["booking_confirmed"] is True

    r_list = await client.get(
        "/api/admin/appointments?search=Kiran%20Rao",
        headers=test_app_context["admin_headers"],
    )
    assert r_list.status_code == 200
    items = r_list.json()["items"]
    assert len(items) == 1
    assert items[0]["doctor_name"] == second_doc
    assert items[0]["appointment_date"] == tomorrow

    r_pat = await client.get(
        "/api/admin/patients?search=Kiran%20Rao",
        headers=test_app_context["admin_headers"],
    )
    assert r_pat.status_code == 200
    p_items = r_pat.json()["items"]
    assert len(p_items) == 1
    assert p_items[0]["phone"] == "+919876543210"


@pytest.mark.asyncio
async def test_flexible_slot_preference_null_sentinel_and_prior_demographics(test_app_context):
    """Verify 'null' sentinels don't emit invalid-slot errors, 'whatever u liked' picks earliest slot, and prior age/gender carries over."""
    from unittest.mock import patch

    from backend.agents.state import IntakeExtraction
    from backend.llm_provider import LLMCallResult

    client: AsyncClient = test_app_context["client"]
    provider = test_app_context["llm_provider"]
    tomorrow = (_hospital_today() + timedelta(days=1)).isoformat()

    # Volunteer age & gender before doctor discovery in the SAME session
    r_init = await client.post("/api/chat", json={"message": "I am suffering from headache from today morning"})
    sid = r_init.json()["session_id"]
    await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "age is 23 and my gender is male mild severity no other symptoms"},
    )
    await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Show available Headache doctors in General Medicine"},
    )

    await client.post("/api/chat", json={"session_id": sid, "message": "schedule appointment with first one"})

    # Simulate real LLM returning literal "null" for appointment_time alongside "whatever u liked"
    orig_struct = provider.ainvoke_structured

    async def _mock_null_time(schema, messages):
        if schema is IntakeExtraction:
            return LLMCallResult(
                value=IntakeExtraction(
                    full_name="Aryan",
                    age=None,
                    gender=None,
                    phone="9876543210",
                    email="aryan@gmail.com",
                    appointment_date=tomorrow,
                    appointment_time="null",
                ),
                llm_provider="openai",
                llm_model="gpt-4o-mini",
                prompt_tokens=120,
                completion_tokens=25,
                total_tokens=145,
                estimated_cost_usd=0.0,
                latency_ms=10,
            )
        return await orig_struct(schema, messages)

    with patch.object(provider, "ainvoke_structured", side_effect=_mock_null_time):
        r_book = await client.post(
            "/api/chat",
            json={
                "session_id": sid,
                "message": "Aryan\n9876543210\naryan@gmail.com\npreferred date is tomorrow or a day after tomorrow and time slot whatever u liked",
            },
        )
    assert r_book.status_code == 200
    body = r_book.json()
    assert "'null' is not a valid clinic slot" not in body["reply"]
    assert body["booking_confirmed"] is True
    assert tomorrow in body["reply"]
    assert "09:00" in body["reply"]


def test_mild_fraction_severity_does_not_trigger_severe_pain_screening():
    """Verify '3/10' or '10 am' never falsely triggers the 9-10/10 severe-pain gate."""
    from backend.agents.clinical_policy import _SEVERE_PAIN_RE

    assert _SEVERE_PAIN_RE.search("mild, 3/10, no other symptoms") is None
    assert _SEVERE_PAIN_RE.search("2/10") is None
    assert _SEVERE_PAIN_RE.search("10 am") is None
    assert _SEVERE_PAIN_RE.search("9/10") is not None
    assert _SEVERE_PAIN_RE.search("10/10") is not None
    assert _SEVERE_PAIN_RE.search("10") is not None
