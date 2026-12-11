"""Test Suite 12 (Part 10B): Realistic Two-Stage Clinical Intake & Care Coordination Workflow."""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "symptom_prompt",
    [
        "I have been experiencing headaches.",
        "I have a fever.",
        "I have mild abdominal discomfort.",
        "I have intermittent palpitations.",
        "I have been feeling unwell since this morning.",
        "I have fever, body ache, and a sore throat.",
    ],
)
async def test_turn1_symptom_intake_does_not_prematurely_recommend_doctors(
    test_app_context, symptom_prompt: str
):
    client = test_app_context["client"]
    res = await client.post("/api/chat", json={"message": symptom_prompt})
    assert res.status_code == 200
    body = res.json()

    assert body["emergency_flag"] is False
    assert body["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert body["response_type"] == "clarification"
    assert body["mcp_server_used"] == "none"
    assert body["doctors"] == []
    assert body["guidance_steps"] == []


@pytest.mark.asyncio
async def test_two_stage_clinical_intake_then_doctor_discovery(test_app_context):
    client = test_app_context["client"]

    # Turn 1: patient reports headache -> coordinator asks follow-up question, ZERO doctors yet
    t1 = await client.post(
        "/api/chat",
        json={"message": "I have been experiencing headaches since yesterday."},
    )
    assert t1.status_code == 200
    b1 = t1.json()
    session_id = b1["session_id"]
    assert b1["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert b1["doctors"] == []

    # Turn 2: patient answers duration/severity -> proceeds to Headache General Physician discovery
    t2 = await client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "It feels moderate and throbbing, no nausea."},
    )
    assert t2.status_code == 200
    b2 = t2.json()
    assert b2["workflow_stage"] == "DOCTOR_DISCOVERY"
    assert b2["response_type"] == "doctor_results"
    assert b2["speciality_or_issue"] == "Headache"
    assert len(b2["doctors"]) > 1


@pytest.mark.asyncio
async def test_complaint_change_midway_restarts_intake_cleanly(test_app_context):
    client = test_app_context["client"]

    t1 = await client.post("/api/chat", json={"message": "I have a headache."})
    session_id = t1.json()["session_id"]

    # Change complaint midway to an unrelated body system (knee pain)
    t2 = await client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "Actually, my knee hurts badly when climbing stairs."},
    )
    assert t2.status_code == 200
    b2 = t2.json()
    assert b2["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert b2["doctors"] == []

    # Answer follow-up -> routes to Orthopedics (not Headache)
    t3 = await client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "It started 3 days ago and feels moderate."},
    )
    assert t3.status_code == 200
    b3 = t3.json()
    assert b3["speciality_or_issue"] == "Orthopedics"
    assert len(b3["doctors"]) == 25


@pytest.mark.asyncio
async def test_patient_refuses_followup_or_requests_doctors_immediately(test_app_context):
    client = test_app_context["client"]

    # Case A: refuses follow-up on Turn 2
    t1 = await client.post("/api/chat", json={"message": "I have a fever."})
    session_id = t1.json()["session_id"]
    t2 = await client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "I prefer not to answer questions, just show me doctors."},
    )
    assert t2.status_code == 200
    b2 = t2.json()
    assert b2["workflow_stage"] == "DOCTOR_DISCOVERY"
    assert len(b2["doctors"]) == 10

    # Case B: asks for doctors immediately on Turn 1
    direct = await client.post(
        "/api/chat",
        json={"message": "I want to see available cardiologist doctors for palpitations."},
    )
    assert direct.status_code == 200
    bd = direct.json()
    assert bd["workflow_stage"] == "DOCTOR_DISCOVERY"
    assert bd["speciality_or_issue"] == "Cardiology"
    assert len(bd["doctors"]) == 25
