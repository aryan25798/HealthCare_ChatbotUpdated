"""Regression Suite 19: Conversational Intelligence, Loop Fix, Preference Overrides & Scenarios A-L."""

from __future__ import annotations

import logging

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_exact_bug_reproduction_headache_10_and_gp_override(
    test_app_context, caplog
):
    """Exact transcript from Section 1: headache -> 3 months -> 10 -> GP preference -> direct question."""
    client: AsyncClient = test_app_context["client"]
    caplog.set_level(logging.INFO, logger="aegis.conversation")

    # 1. Greeting
    t1 = await client.post("/api/chat", json={"message": "hi"})
    assert t1.status_code == 200
    b1 = t1.json()
    sid = b1["session_id"]
    assert b1["doctors"] == []
    assert b1["conversational_intent"] == "GREETING"

    # 2. Headache complaint
    t2 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "I am suffering from headache"},
    )
    assert t2.status_code == 200
    b2 = t2.json()
    assert b2["doctors"] == []
    assert b2["workflow_stage"] == "FOLLOW_UP_REQUIRED"

    # 3. Duration: Last 3 months -> asks severity (1 to 10)
    t3 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Last 3 months"},
    )
    assert t3.status_code == 200
    b3 = t3.json()
    assert b3["doctors"] == []
    assert b3["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert "severity" in b3["reply"].lower()

    # 4. Severity: 10 -> must run SAFETY_ASSESSMENT (not jump blindly to routine booking!)
    t4 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "10"},
    )
    assert t4.status_code == 200
    b4 = t4.json()
    assert b4["workflow_stage"] == "SAFETY_ASSESSMENT"
    assert b4["response_type"] == "safety_check"
    assert b4["doctors"] == []
    assert "warning signs" in b4["reply"].lower()

    # 5. "I need general physician" -> acknowledges preference while checking safety clearance
    t5 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "I need general physician"},
    )
    assert t5.status_code == 200
    b5 = t5.json()
    assert b5["doctors"] == []
    assert "general physician" in b5["reply"].lower()
    assert "neurology" not in b5["reply"].lower()

    # 6. "Just assign me to general physician" -> safety check reiterated without red flags -> retrieves GP roster!
    t6 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Just assign me to general physician"},
    )
    assert t6.status_code == 200
    b6 = t6.json()
    assert b6["care_type"] == "General"
    assert b6["mcp_server_used"] == "mcp_general_excel"
    assert len(b6["doctors"]) >= 1
    assert all("issue_name" in d for d in b6["doctors"])

    # 7. "What is the problem with general physician team?" -> direct explanation, NO doctor card replay!
    t7 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "What is the problem with general physician team?"},
    )
    assert t7.status_code == 200
    b7 = t7.json()
    assert b7["response_type"] == "explanation"
    assert b7["doctors"] == []
    assert b7["guidance_steps"] == []
    assert "no problem" in b7["reply"].lower()

    # Verify structured PII-free transition logs emitted
    conv_records = [r for r in caplog.records if r.name == "aegis.conversation"]
    assert len(conv_records) >= 7


@pytest.mark.asyncio
async def test_scenario_a_to_d_gp_preference_reject_specialist_and_direct_question(
    test_app_context,
):
    """Covers Scenarios A, B, C, and D cleanly."""
    client: AsyncClient = test_app_context["client"]

    # Scenario A: Headache -> asks safety/follow-up -> "I want a General Physician"
    r1 = await client.post("/api/chat", json={"message": "I have a headache."})
    sid_a = r1.json()["session_id"]
    assert r1.json()["doctors"] == []
    r2 = await client.post(
        "/api/chat",
        json={"session_id": sid_a, "message": "I want a General Physician."},
    )
    b2 = r2.json()
    assert b2["care_type"] == "General"
    assert len(b2["doctors"]) >= 1

    # Scenario B: Displays Neurology options -> "I don't want a neurologist."
    r_neuro = await client.post(
        "/api/chat",
        json={"message": "Show me available neurologist doctors for recurring migraines."},
    )
    sid_b = r_neuro.json()["session_id"]
    assert len(r_neuro.json()["doctors"]) == 25
    r_rej = await client.post(
        "/api/chat",
        json={"session_id": sid_b, "message": "I don't want a neurologist."},
    )
    b_rej = r_rej.json()
    assert b_rej["workflow_stage"] == "WAITING_FOR_PATIENT_PREFERENCE"
    assert b_rej["doctors"] == []
    assert b_rej["guidance_steps"] == []
    assert "general physician" in b_rej["reply"].lower()

    # Scenario C: Explicit GP assignment after specialist rejection
    r_assign = await client.post(
        "/api/chat",
        json={"session_id": sid_b, "message": "Just assign me to a general physician."},
    )
    b_assign = r_assign.json()
    assert b_assign["care_type"] == "General"
    assert b_assign["mcp_server_used"] == "mcp_general_excel"
    assert len(b_assign["doctors"]) >= 1

    # Scenario D: Direct question after doctor discovery -> NO doctor cards
    r_q = await client.post(
        "/api/chat",
        json={"session_id": sid_b, "message": "What is wrong with the General Physician team?"},
    )
    assert r_q.json()["doctors"] == []
    assert r_q.json()["response_type"] == "explanation"
    assert "no problem" in r_q.json()["reply"].lower()


@pytest.mark.asyncio
async def test_scenario_e_f_g_pathway_switch_other_doctor_and_location(test_app_context):
    """Covers Scenarios E (Neuro -> General Medicine), F (other doctor), G (hospital location)."""
    client: AsyncClient = test_app_context["client"]

    # Scenario E
    r1 = await client.post("/api/chat", json={"message": "Show me Neurology doctors."})
    sid = r1.json()["session_id"]
    assert r1.json()["speciality_or_issue"] == "Neurology"
    assert len(r1.json()["doctors"]) == 25

    r2 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Actually, I want General Medicine."},
    )
    b2 = r2.json()
    assert b2["care_type"] == "General"
    assert b2["mcp_server_used"] == "mcp_general_excel"
    assert len(b2["doctors"]) >= 1
    assert all(d.get("speciality_name") != "Neurology" for d in b2["doctors"])

    # Scenario F: Request alternative doctors
    first_gp = b2["doctors"][0]["doctor_name"]
    r3 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "I don't want this doctor. Show me others."},
    )
    b3 = r3.json()
    assert first_gp in b3["rejected_doctors"]
    assert all(d["doctor_name"] != first_gp for d in b3["doctors"])

    # Scenario G: General hospital location question -> approved hospital location, ZERO doctor cards!
    r4 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Where is your hospital located?"},
    )
    b4 = r4.json()
    assert b4["doctors"] == []
    assert b4["guidance_steps"] == []
    assert "sector 44" in b4["reply"].lower() or "gurugram" in b4["reply"].lower()


@pytest.mark.asyncio
async def test_scenario_h_i_new_warning_symptom_and_topic_change(test_app_context):
    """Covers Scenario H (new blurred vision -> safety reassessment) & Scenario I (different concern)."""
    client: AsyncClient = test_app_context["client"]

    # Establish doctor discovery state first
    r1 = await client.post(
        "/api/chat",
        json={"message": "Show me available headache doctors in General Medicine."},
    )
    sid = r1.json()["session_id"]
    assert len(r1.json()["doctors"]) >= 1

    # Scenario H: New warning symptom interrupts doctor selection for immediate safety screening
    r2 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "My headache is now accompanied by blurred vision."},
    )
    b2 = r2.json()
    assert b2["workflow_stage"] == "SAFETY_ASSESSMENT"
    assert b2["response_type"] == "safety_check"
    assert b2["doctors"] == []
    assert "warning signs" in b2["reply"].lower()

    # Patient confirms no emergency red flags -> clears safety gate
    r3 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "No confusion or fainting or fever."},
    )
    assert r3.status_code == 200
    assert r3.json()["workflow_stage"] != "SAFETY_ASSESSMENT"

    # Scenario I: Topic change to another health concern resets intake cleanly
    r4 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Actually, I also have a different health concern."},
    )
    b4 = r4.json()
    assert b4["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert b4["doctors"] == []


@pytest.mark.asyncio
async def test_scenario_j_k_l_isolation_repeated_messages_and_long_conversation(
    test_app_context,
):
    """Covers Scenarios J (session isolation), K (duplicate msg guard), and L (long preference shifts)."""
    client: AsyncClient = test_app_context["client"]

    # Scenario J: Two concurrent sessions must remain 100% isolated
    r_p1 = await client.post(
        "/api/chat",
        json={"session_id": "sess-patient-alpha-1", "message": "Show me available cardiologists."},
    )
    r_p2 = await client.post(
        "/api/chat",
        json={"session_id": "sess-patient-beta-2", "message": "Show me available fever general physician doctors."},
    )
    assert r_p1.json()["speciality_or_issue"] == "Cardiology"
    assert r_p2.json()["care_type"] == "General"

    # Follow-up in session Alpha stays isolated from session Beta
    r_p1_q = await client.post(
        "/api/chat",
        json={"session_id": "sess-patient-alpha-1", "message": "Where is your hospital located?"},
    )
    assert r_p1_q.json()["doctors"] == []
    assert r_p2.json()["doctors"] != []

    # Scenario K: Repeating the exact same discovery request does NOT re-trigger duplicate MCP discovery or spam cards
    r_dup = await client.post(
        "/api/chat",
        json={"session_id": "sess-patient-alpha-1", "message": "Show me available cardiologists."},
    )
    assert r_dup.status_code == 200
    # After hospital question changed last_user_message, repeating twice consecutively triggers duplicate guard:
    r_dup2 = await client.post(
        "/api/chat",
        json={"session_id": "sess-patient-alpha-1", "message": "Show me available cardiologists."},
    )
    assert r_dup2.status_code == 200
    assert r_dup2.json()["transition_reason"] == "duplicate_message_no_retrigger"
    assert r_dup2.json()["doctors"] == []

    # Scenario L: Long multi-turn preference shifts preserve context and never replay obsolete recommendations
    sid_long = "sess-long-preference-journey"
    turns = [
        "hi",
        "I have a headache.",
        "I want Neurology doctors.",
        "Actually, I want a General Physician.",
        "What is the problem with general physician team?",
        "Where is your hospital located?",
        "Show me General Medicine doctors again.",
    ]
    responses = []
    for msg in turns:
        res = await client.post("/api/chat", json={"session_id": sid_long, "message": msg})
        assert res.status_code == 200
        responses.append(res.json())

    # Explanations & hospital location turns NEVER display doctor cards
    assert responses[4]["doctors"] == []
    assert responses[5]["doctors"] == []
    # Latest preference turn (Show General Medicine) returns GP doctors, NOT obsolete Neurology!
    assert responses[6]["care_type"] == "General"
    assert len(responses[6]["doctors"]) >= 1
    assert all(d.get("speciality_name") != "Neurology" for d in responses[6]["doctors"])
