"""Regression Suite 21: Persistent State Machine, Pending-Field Booking, Best-Doctor Selection & Workflow Safety."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from httpx import AsyncClient

from backend.config import get_settings


def _valid_date(offset_days: int = 2) -> str:
    tz_name = get_settings().hospital_timezone
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=5, minutes=30)) if tz_name == "Asia/Kolkata" else UTC
    return (datetime.now(tz).date() + timedelta(days=offset_days)).isoformat()


@pytest.mark.asyncio
async def test_section1_full_multi_turn_regression_conversation(test_app_context):
    """Exact Section 1 multi-turn regression:
    Hi -> skin rashes -> knee pain -> show doctors -> Book with best one ->
    Aryan -> 24 -> Male -> phone -> email -> natural date -> 10 AM -> official DB booking.
    """
    client: AsyncClient = test_app_context["client"]

    # Turn 1: Greeting
    r1 = await client.post("/api/chat", json={"message": "Hi"})
    assert r1.status_code == 200
    b1 = r1.json()
    sid = b1["session_id"]
    assert b1["workflow_stage"] == "GREETING"
    assert b1["doctors"] == []

    # Turn 2: Skin rashes -> Dermatology unavailable + transparent GP initial-assessment offer + 0 unrelated doctors
    r2 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "I am suffering from skin rashes."},
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["care_pathway"] == "unavailable_specialty"
    assert "Dermatology" in b2["unsupported_specialties"]
    assert "General Medicine" in b2["reply"]
    assert b2["doctors"] == []

    # Turn 3: Switch to knee pain -> discards skin rash classification, evaluates Orthopedics
    r3 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "I am suffering from knee pain."},
    )
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert b3["unsupported_specialties"] == []
    assert b3["doctors"] == []

    # Turn 4: Show Orthopedics doctors directly
    r4 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Show me available Orthopedics doctors."},
    )
    assert r4.status_code == 200
    b4 = r4.json()
    assert b4["workflow_stage"] == "DOCTOR_DISCOVERY"
    assert "Orthopedics" in b4["possible_specialties"]
    assert len(b4["doctors"]) == 25
    assert all(d.get("speciality_name") == "Orthopedics" for d in b4["doctors"])

    # Turn 5: "Book with best one." -> picks best verified Orthopedics physician & starts incremental collection
    r5 = await client.post("/api/chat", json={"session_id": sid, "message": "Book with best one."})
    assert r5.status_code == 200
    b5 = r5.json()
    assert b5["workflow_stage"] == "PATIENT_DETAILS_COLLECTION"
    assert b5["pending_field"] == "FULL_NAME"
    assert b5["selected_doctor"] is not None
    assert b5["selected_doctor_id"] is not None
    assert b5["doctors"] == []  # Never replay doctor cards during intake
    selected_doc = b5["selected_doctor"]

    # Turn 6: Provide ONLY first name "Aryan" -> saves Full Name, asks Age (never restarts triage!)
    r6 = await client.post("/api/chat", json={"session_id": sid, "message": "Aryan"})
    assert r6.status_code == 200
    b6 = r6.json()
    assert b6["workflow_stage"] == "PATIENT_DETAILS_COLLECTION"
    assert b6["pending_field"] == "AGE"
    assert b6["selected_doctor"] == selected_doc
    assert "Aryan" in b6["reply"]
    assert b6["doctors"] == []

    # Turn 7: "24" -> saves Age, asks Gender
    r7 = await client.post("/api/chat", json={"session_id": sid, "message": "24"})
    assert r7.status_code == 200
    b7 = r7.json()
    assert b7["pending_field"] == "GENDER"
    assert b7["selected_doctor"] == selected_doc

    # Turn 8: "Male" -> saves Gender, asks Phone
    r8 = await client.post("/api/chat", json={"session_id": sid, "message": "Male"})
    assert r8.status_code == 200
    b8 = r8.json()
    assert b8["pending_field"] == "PHONE"

    # Turn 9: Phone -> saves Phone, asks Email
    r9 = await client.post("/api/chat", json={"session_id": sid, "message": "+919876543210"})
    assert r9.status_code == 200
    b9 = r9.json()
    assert b9["pending_field"] == "EMAIL"

    # Turn 10: Email -> saves Email, asks Date
    r10 = await client.post("/api/chat", json={"session_id": sid, "message": "aryan@example.com"})
    assert r10.status_code == 200
    b10 = r10.json()
    assert b10["pending_field"] == "APPOINTMENT_DATE"

    # Turn 11: Natural date "tomorrow" -> validates 30-day window & asks Time
    r11 = await client.post("/api/chat", json={"session_id": sid, "message": "tomorrow"})
    assert r11.status_code == 200
    b11 = r11.json()
    assert b11["pending_field"] == "APPOINTMENT_TIME"
    assert b11["selected_doctor"] == selected_doc

    # Turn 12: Natural 12h time "10 AM" -> confirms booking in SQLite DB
    r12 = await client.post("/api/chat", json={"session_id": sid, "message": "10 AM"})
    assert r12.status_code == 200
    b12 = r12.json()
    assert b12["booking_confirmed"] is True
    assert b12["appointment_id"].startswith("APT-")
    assert b12["appointment_draft_status"] == "CONFIRMED"
    assert selected_doc in b12["reply"]
    assert "Aryan" in b12["reply"]


@pytest.mark.asyncio
async def test_booking_validation_mid_draft_question_switch_cancel_and_refresh(test_app_context):
    """Verify invalid field recovery, mid-booking hospital question preservation,
    live slot conflict handling, doctor switching, page refresh recovery, and cancellation."""
    client: AsyncClient = test_app_context["client"]

    # Setup: open Orthopedics roster
    t1 = await client.post(
        "/api/chat",
        json={"message": "Show me available Orthopedics doctors."},
    )
    assert t1.status_code == 200
    b1 = t1.json()
    sid = b1["session_id"]
    doc1 = b1["doctors"][0]["doctor_name"]
    doc2 = b1["doctors"][1]["doctor_name"]

    # Pre-book tomorrow 10:00 with doc1 to test slot-conflict detection during intake
    conflict_date = _valid_date(2)
    pre = await client.post(
        "/api/appointments/book",
        json={
            "full_name": "Existing Patient",
            "age": 40,
            "gender": "Female",
            "phone": "+919800011111",
            "email": "existing@example.com",
            "doctor_name": doc1,
            "speciality_or_issue": "Orthopedics",
            "care_type": "Specialised",
            "appointment_date": conflict_date,
            "appointment_time": "10:00",
            "symptoms_summary": "Knee pain",
        },
    )
    assert pre.status_code == 201

    # Select doc1 and provide partial details
    await client.post("/api/chat", json={"session_id": sid, "message": f"I select {doc1}. My name is Kabir Rao."})
    # Ask unrelated hospital question mid-booking -> must answer directly WITHOUT wiping draft!
    q_res = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "What are your hospital visiting hours?"},
    )
    assert q_res.status_code == 200
    qb = q_res.json()
    assert qb["workflow_stage"] == "PATIENT_DETAILS_COLLECTION"
    assert qb["selected_doctor"] == doc1
    assert qb["pending_field"] == "AGE"
    assert qb["doctors"] == []
    assert "10:00 AM" in qb["reply"] or "visiting hours" in qb["reply"].lower()

    # Check page refresh recovery via GET /api/chat/history/{session_id}
    hist_res = await client.get(f"/api/chat/history/{sid}")
    assert hist_res.status_code == 200
    hb = hist_res.json()
    assert hb["selected_doctor"] == doc1
    assert hb["pending_field"] == "AGE"
    assert hb["appointment_draft_status"] == "COLLECTING"

    # Provide age & gender, then test invalid phone and invalid email rejection without losing prior fields
    await client.post("/api/chat", json={"session_id": sid, "message": "31"})
    await client.post("/api/chat", json={"session_id": sid, "message": "Male"})

    bad_phone = await client.post("/api/chat", json={"session_id": sid, "message": "123"})
    assert bad_phone.status_code == 200
    assert bad_phone.json()["pending_field"] == "PHONE"
    assert "8 to 15 digits" in bad_phone.json()["reply"]

    await client.post("/api/chat", json={"session_id": sid, "message": "+919822334455"})

    bad_email = await client.post("/api/chat", json={"session_id": sid, "message": "not-an-email"})
    assert bad_email.status_code == 200
    assert bad_email.json()["pending_field"] == "EMAIL"

    await client.post("/api/chat", json={"session_id": sid, "message": "kabir.rao@example.com"})

    # Test out-of-window date (> 30 days)
    too_far = _valid_date(45)
    far_res = await client.post("/api/chat", json={"session_id": sid, "message": too_far})
    assert far_res.status_code == 200
    assert far_res.json()["pending_field"] == "APPOINTMENT_DATE"
    assert "30-day" in far_res.json()["reply"]

    await client.post("/api/chat", json={"session_id": sid, "message": conflict_date})

    # Already-booked 10:00 slot must be blocked before confirmation without discarding draft
    booked_res = await client.post("/api/chat", json={"session_id": sid, "message": "10:00"})
    assert booked_res.status_code == 200
    assert booked_res.json()["booking_confirmed"] is False
    assert booked_res.json()["pending_field"] == "APPOINTMENT_TIME"
    assert "already booked" in booked_res.json()["reply"].lower()

    # Change doctor mid-booking preserves draft & lets patient cancel cleanly
    switch_res = await client.post("/api/chat", json={"session_id": sid, "message": f"I prefer {doc2} at 11:00"})
    assert switch_res.status_code == 200
    sb = switch_res.json()
    assert sb["booking_confirmed"] is True
    assert doc2 in sb["reply"]

    # Explicit booking cancellation clears draft on another session
    c1 = await client.post("/api/chat", json={"message": "Show me available Cardiology doctors."})
    csid = c1.json()["session_id"]
    await client.post("/api/chat", json={"session_id": csid, "message": "Book with best one."})
    c_cancel = await client.post("/api/chat", json={"session_id": csid, "message": "cancel booking"})
    assert c_cancel.status_code == 200
    assert c_cancel.json()["appointment_draft_status"] == "CANCELLED"
    assert c_cancel.json()["selected_doctor"] is None


@pytest.mark.asyncio
async def test_concurrent_multi_patient_booking_state_isolation(test_app_context):
    """Ensure two simultaneous patients collecting different fields never bleed state across sessions."""
    client: AsyncClient = test_app_context["client"]

    async def flow_a():
        r0 = await client.post("/api/chat", json={"message": "Show me available Cardiology doctors."})
        sid = r0.json()["session_id"]
        await client.post("/api/chat", json={"session_id": sid, "message": "Book with best one."})
        rn = await client.post("/api/chat", json={"session_id": sid, "message": "Patient Alpha"})
        return rn.json()

    async def flow_b():
        r0 = await client.post("/api/chat", json={"message": "Show me available Orthopedics doctors."})
        sid = r0.json()["session_id"]
        await client.post("/api/chat", json={"session_id": sid, "message": "Book with best one."})
        rn = await client.post("/api/chat", json={"session_id": sid, "message": "Patient Beta"})
        return rn.json()

    res_a, res_b = await asyncio.gather(flow_a(), flow_b())
    assert "Patient Alpha" in res_a["reply"]
    assert "Patient Beta" not in res_a["reply"]
    assert res_a["speciality_or_issue"] == "Cardiology"
    assert res_b["speciality_or_issue"] == "Orthopedics"
    assert "Patient Beta" in res_b["reply"]
