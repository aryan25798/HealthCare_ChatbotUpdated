"""Test Flow 6: Doctor Rejection / Switching & Mandatory 5-Field Intake Enforcement."""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_doctor_switching_and_mandatory_intake_validation(test_app_context):
    client = test_app_context["client"]

    # Turn 1: Cardiology direct doctor request returns all 25 doctors
    t1 = await client.post(
        "/api/chat",
        json={"message": "I have irregular heart palpitations since last week, please show available cardiologists"},
    )
    assert t1.status_code == 200
    b1 = t1.json()
    session_id = b1["session_id"]
    assert len(b1["doctors"]) == 25
    first_doc = b1["doctors"][0]["doctor_name"]

    # Turn 2: Reject first doctor -> excludes it without losing context
    t2 = await client.post(
        "/api/chat",
        json={
            "session_id": session_id,
            "message": f"I don't want {first_doc}. Show me other doctors.",
        },
    )
    assert t2.status_code == 200
    b2 = t2.json()
    assert first_doc in b2["rejected_doctors"]
    assert len(b2["doctors"]) == 24
    assert all(d["doctor_name"] != first_doc for d in b2["doctors"])
    assert "Specialist_Doctor_Mapping" not in b2["reply"]

    # Turn 3: Partial intake (missing phone/email/date/time) -> MUST NOT confirm booking yet
    chosen_doc = b2["doctors"][0]["doctor_name"]
    t3 = await client.post(
        "/api/chat",
        json={
            "session_id": session_id,
            "message": f"I select {chosen_doc}. My name is Meera Verma, age 34, Female.",
        },
    )
    assert t3.status_code == 200
    b3 = t3.json()
    assert b3["booking_confirmed"] is False
    assert b3["appointment_id"] is None
    assert "Phone Number & Email" in b3["reply"]

    # Turn 4: Provide remaining mandatory details -> officially confirms booking!
    t4 = await client.post(
        "/api/chat",
        json={
            "session_id": session_id,
            "message": "Phone +919811122233, email meera.verma@example.com, confirm for 2026-12-22 at 11:00",
        },
    )
    assert t4.status_code == 200
    b4 = t4.json()
    assert b4["booking_confirmed"] is True
    assert b4["appointment_id"].startswith("APT-")
    assert chosen_doc in b4["reply"]
