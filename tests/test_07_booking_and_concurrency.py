"""Test Flow 7: End-to-End Booking Validation, Fabricated Doctor Rejection & Concurrency Race."""

from __future__ import annotations

import asyncio

import pytest


@pytest.mark.asyncio
async def test_booking_rejects_fabricated_doctor_and_handles_concurrency(
    test_app_context,
):
    client = test_app_context["client"]
    admin_headers = test_app_context["admin_headers"]

    # 1. Reject fabricated doctor name (not in MCP SQL or Excel)
    bad_payload = {
        "full_name": "Karan Mehta",
        "age": 41,
        "gender": "Male",
        "phone": "+919800000001",
        "email": "karan@example.com",
        "doctor_name": "Dr. Completely Fake Hallucinated, MD",
        "care_type": "Specialised",
        "appointment_date": "2026-12-23",
        "appointment_time": "10:00",
        "symptoms_summary": "Knee pain",
    }
    bad_res = await client.post("/api/appointments/book", json=bad_payload)
    assert bad_res.status_code == 400

    # 2. Concurrent booking race on same doctor + date + time -> exactly 1 wins (201), rest 409
    valid_doc = "Dr. Priya Nair, MD, DM (Cardiology)"
    race_payload = {
        "full_name": "Ananya Roy",
        "age": 29,
        "gender": "Female",
        "phone": "+919800000002",
        "email": "ananya@example.com",
        "doctor_name": valid_doc,
        "care_type": "Specialised",
        "appointment_date": "2026-12-24",
        "appointment_time": "14:00",
        "symptoms_summary": "Heart palpitations",
    }
    results = await asyncio.gather(
        *[client.post("/api/appointments/book", json=race_payload) for _ in range(5)]
    )
    statuses = sorted(r.status_code for r in results)
    assert statuses == [201, 409, 409, 409, 409]

    # 3. Live slot availability reflects 14:00 as unavailable
    slots_res = await client.get(
        "/api/appointments/slots",
        params={"doctor_name": valid_doc, "appointment_date": "2026-12-24"},
    )
    assert slots_res.status_code == 200
    slot_map = {s["time"]: s["available"] for s in slots_res.json()["slots"]}
    assert slot_map["14:00"] is False
    assert slot_map["14:30"] is True

    # 4. Admin appointments list contains the created appointment
    appts_res = await client.get("/api/admin/appointments", headers=admin_headers)
    assert appts_res.status_code == 200
    assert any(
        a["doctor_name"] == valid_doc and a["appointment_time"] == "14:00"
        for a in appts_res.json()["items"]
    )
