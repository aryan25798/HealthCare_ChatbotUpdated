"""Regression Suite 22: Tool-Augmented Reasoning, Scoped Knowledge Retrieval, Relative Dates & Observability."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from httpx import AsyncClient

from backend.agents.tools import parse_relative_or_natural_date
from backend.config import get_settings
from backend.knowledge.hospital_kb import retrieve_knowledge
from backend.security import redact_pii


def _hospital_today():
    tz_name = get_settings().hospital_timezone
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=5, minutes=30)) if tz_name == "Asia/Kolkata" else UTC
    return datetime.now(tz).date()


def test_knowledge_store_scoped_retrieval_and_access_control():
    """Verify relevant doc ranking, source/version metadata, and patient vs staff access isolation."""
    docs = retrieve_knowledge("What are visiting hours and address?", access_level="patient")
    assert len(docs) >= 1
    assert docs[0].doc_id == "KB-VISIT-01"
    assert docs[0].category == "visiting_hours_contact"
    assert docs[0].version

    # Staff-only internal SOP must NEVER leak to patient-tier knowledge queries
    patient_admin = retrieve_knowledge("internal admin x-admin-key override sop", access_level="patient")
    assert all(d.doc_id != "KB-STAFF-01" for d in patient_admin)

    staff_admin = retrieve_knowledge("internal admin x-admin-key override sop", access_level="staff")
    assert any(d.doc_id == "KB-STAFF-01" for d in staff_admin)


def test_relative_and_natural_date_resolution():
    """Verify '3 days later', 'in 5 days', 'next week', and 'tomorrow' resolve accurately."""
    today = _hospital_today()
    assert parse_relative_or_natural_date("3 days later") == (today + timedelta(days=3)).isoformat()
    assert parse_relative_or_natural_date("in 5 days") == (today + timedelta(days=5)).isoformat()
    assert parse_relative_or_natural_date("next week") == (today + timedelta(days=7)).isoformat()
    assert parse_relative_or_natural_date("tomorrow") == (today + timedelta(days=1)).isoformat()

    redacted = redact_pii("Reschedule APT-20261213-3B01F5 to 2026-12-17 for +919876543210")
    assert "APT-20261213-3B01F5" in redacted
    assert "2026-12-17" in redacted
    assert "+919876543210" not in redacted


@pytest.mark.asyncio
async def test_visiting_hours_invokes_only_knowledge_tool_no_doctor_search(test_app_context):
    """Patient: 'What are your visiting hours?' -> calls ONLY retrieve_hospital_knowledge; 0 doctor/slot calls."""
    client: AsyncClient = test_app_context["client"]

    res = await client.post("/api/chat", json={"message": "What are your hospital visiting hours?"})
    assert res.status_code == 200
    body = res.json()

    assert body["doctors"] == []
    tool_names = [t["tool"] for t in body["tool_trace"]]
    assert "retrieve_hospital_knowledge" in tool_names
    assert "search_specialist_doctors" not in tool_names
    assert "search_general_physicians" not in tool_names
    assert "check_doctor_availability" not in tool_names

    doc_ids = [d["doc_id"] for d in body["retrieved_knowledge_docs"]]
    assert "KB-VISIT-01" in doc_ids
    assert "10:00 AM" in body["reply"] or "8:00 PM" in body["reply"]
    assert body["total_tokens"] > 0


@pytest.mark.asyncio
async def test_relative_date_booking_and_model_directed_appointment_tools(test_app_context):
    """Verify relative '3 days later' booking plus model-directed get/reschedule/cancel appointment tools."""
    client: AsyncClient = test_app_context["client"]
    today = _hospital_today()
    expected_3d = (today + timedelta(days=3)).isoformat()
    expected_4d = (today + timedelta(days=4)).isoformat()

    # 1. Search Orthopedics & book incrementally using "3 days later"
    r0 = await client.post("/api/chat", json={"message": "Show me available Orthopedics doctors."})
    assert r0.status_code == 200
    b0 = r0.json()
    sid = b0["session_id"]
    assert any(t["tool"] == "get_specialists_and_guidance" for t in b0["tool_trace"])

    await client.post("/api/chat", json={"session_id": sid, "message": "Book with best one."})
    await client.post("/api/chat", json={"session_id": sid, "message": "Rohan Kapoor"})
    await client.post("/api/chat", json={"session_id": sid, "message": "29"})
    await client.post("/api/chat", json={"session_id": sid, "message": "Male"})
    await client.post("/api/chat", json={"session_id": sid, "message": "+919876501234"})
    await client.post("/api/chat", json={"session_id": sid, "message": "rohan.kapoor@example.com"})

    r_date = await client.post("/api/chat", json={"session_id": sid, "message": "3 days later"})
    assert r_date.status_code == 200
    assert r_date.json()["pending_field"] == "APPOINTMENT_TIME"
    assert expected_3d in r_date.json()["reply"]

    r_done = await client.post("/api/chat", json={"session_id": sid, "message": "10 AM"})
    assert r_done.status_code == 200
    b_done = r_done.json()
    assert b_done["booking_confirmed"] is True
    apt_id = b_done["appointment_id"]
    assert expected_3d in b_done["reply"]

    # 2. Model-directed appointment lookup tool
    r_get = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": f"Please check details of appointment {apt_id}"},
    )
    assert r_get.status_code == 200
    bg = r_get.json()
    assert any(t["tool"] == "get_appointment_details" for t in bg["tool_trace"])
    assert apt_id in bg["reply"]
    assert expected_3d in bg["reply"]

    # 3. Model-directed reschedule tool
    r_res = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": f"Please reschedule {apt_id} to {expected_4d} at 14:00"},
    )
    assert r_res.status_code == 200
    br = r_res.json()
    assert any(t["tool"] == "reschedule_patient_appointment" for t in br["tool_trace"])
    assert expected_4d in br["reply"]
    assert "14:00" in br["reply"]

    # 4. Model-directed cancel tool
    r_can = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": f"Please cancel {apt_id}"},
    )
    assert r_can.status_code == 200
    bc = r_can.json()
    assert any(t["tool"] == "cancel_patient_appointment" for t in bc["tool_trace"])
    assert "Cancelled" in bc["reply"]


@pytest.mark.asyncio
async def test_department_list_tool_queries_live_mcp_servers(test_app_context):
    """Patient asking available departments triggers list_hospital_departments against live MCP servers."""
    client: AsyncClient = test_app_context["client"]

    res = await client.post("/api/chat", json={"message": "What hospital departments and services are available?"})
    assert res.status_code == 200
    body = res.json()

    assert any(t["tool"] == "list_hospital_departments" for t in body["tool_trace"])
    assert "Cardiology" in body["reply"]
    assert "Orthopedics" in body["reply"]
    assert body["doctors"] == []


@pytest.mark.asyncio
async def test_multi_field_natural_intake_uses_llm_and_flags_invalid_phone(test_app_context):
    """Exact regression: multi-field natural message must NOT grab 'aryan and my' or skip LLM extraction."""
    client: AsyncClient = test_app_context["client"]
    tomorrow = (_hospital_today() + timedelta(days=1)).isoformat()

    r0 = await client.post("/api/chat", json={"message": "I have mild fatigue for 2 days"})
    assert r0.status_code == 200
    sid = r0.json()["session_id"]

    await client.post("/api/chat", json={"session_id": sid, "message": "book with the best one"})

    r_multi = await client.post(
        "/api/chat",
        json={
            "session_id": sid,
            "message": "my name is aryan and my age is 23 gender is male phone no is 123 and email is a@gmail.com preferred date is tomorrow and tim 10 am",
        },
    )
    assert r_multi.status_code == 200
    bm = r_multi.json()
    assert "aryan and my" not in bm["reply"].lower()
    assert bm["pending_field"] == "PHONE"
    assert "8 to 15 digits" in bm["reply"]
    assert bm["total_tokens"] > 0

    r_phone = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "+919876543210"},
    )
    assert r_phone.status_code == 200
    bf = r_phone.json()
    assert bf["booking_confirmed"] is True
    assert tomorrow in bf["reply"]
    assert "10:00" in bf["reply"]
    assert "- **Patient:** aryan" in bf["reply"].lower() or "- **patient:** aryan" in bf["reply"].lower()
