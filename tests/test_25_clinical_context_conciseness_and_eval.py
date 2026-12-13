"""Audit Suite 25: Clinical Context Continuity, Surgical Clarification, Conciseness, Eval Metrics & Live LLM E2E."""

from __future__ import annotations

import os
import re
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from backend.config import get_settings
from backend.knowledge.hospital_kb import retrieve_knowledge
from backend.llm_provider import DualLLMProvider, ProviderSpec
from backend.main import create_app
from tests.conftest import ADMIN_TEST_KEY, ScriptedChatModel

_EXACT_10_TURNS = [
    "Hi.",
    "I need a surgeon appointment.",
    "I am suffering from fever.",
    "From last 2 days.",
    "102.",
    "Yes weakness.",
    "No.",
    "What to do next?",
    "No no emergency things.",
    "Weak little bit.",
]


def _word_count(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))


def _is_emergency_checklist_wall(text: str) -> bool:
    low = (text or "").lower()
    hits = sum(
        1
        for k in ("explosive onset", "neck stiffness", "blurred", "confusion", "fainting", "head injury")
        if k in low
    )
    return hits >= 4


@pytest.mark.asyncio
async def test_exact_10_turn_failure_scenario_scripted(test_app_context):
    """Verify exact 10-turn failure sequence fixes context memory, temp vs severity, weakness, and conciseness."""
    client: AsyncClient = test_app_context["client"]
    app = test_app_context["app"]
    cfg = get_settings()

    responses: list[dict[str, Any]] = []
    sid: str | None = None
    for msg in _EXACT_10_TURNS:
        payload = {"message": msg} if sid is None else {"session_id": sid, "message": msg}
        res = await client.post("/api/chat", json=payload)
        assert res.status_code == 200
        body = res.json()
        sid = body["session_id"]
        responses.append(body)

    assert sid is not None

    # Turn 2: Surgeon appointment -> asks clarifying condition/body part (NEVER Care Desk dump)
    b2 = responses[1]
    assert b2["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert cfg.hospital_desk_phone not in b2["reply"]
    assert any(k in b2["reply"].lower() for k in ("condition", "body part", "surgery"))

    # Turn 5: "102." -> treated as temperature with unit confirmation & fever red-flag check, NOT head-injury checklist
    b5 = responses[4]
    assert b5["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert b5["response_type"] == "clarification"
    assert "102" in b5["reply"] and ("°f" in b5["reply"].lower() or "f" in b5["reply"].lower())
    assert "head injury" not in b5["reply"].lower()
    assert "general physician" not in b5["reply"].lower()

    # Turn 6: "Yes weakness." -> clarifies weakness type (general vs limb/standing), NEVER repeats checklist
    b6 = responses[5]
    assert b6["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert any(k in b6["reply"].lower() for k in ("tiredness", "arm or leg", "stand or walk"))
    assert not _is_emergency_checklist_wall(b6["reply"])

    # Turn 7: "No." -> Urgent Clinical Assessment (NOT false routine!), Fever physicians shown once concisely
    b7 = responses[6]
    assert b7["care_disposition"] == "URGENT_CLINICAL_ASSESSMENT"
    assert b7["care_type"] == "General"
    assert len(b7["doctors"]) >= 1
    assert "- **Dr." not in b7["reply"]  # No redundant 10-doctor markdown wall

    # Turns 8, 9, 10: NO doctor-list replay, NO repeated warning checklist, remembers surgeon request, stays Urgent!
    doctor_display_turns = sum(1 for r in responses if len(r.get("doctors") or []) > 0)
    assert doctor_display_turns == 1

    for idx in (7, 8, 9):
        bi = responses[idx]
        assert bi["doctors"] == []
        assert not _is_emergency_checklist_wall(bi["reply"])
        assert bi["care_disposition"] == "URGENT_CLINICAL_ASSESSMENT"
        assert _word_count(bi["reply"]) <= 60

    # Check persisted LangGraph state preserves pending surgeon request, temperature & weakness_type
    snap = await app.state.hospital_graph.aget_state({"configurable": {"thread_id": sid}})
    vals = snap.values
    assert any("surgeon" in r.lower() for r in (vals.get("pending_requests") or []))
    prof = vals.get("clinical_profile") or {}
    assert prof.get("temperature_value") == "102"
    assert prof.get("reported_duration")
    assert prof.get("weakness_type") == "generalized_fatigue"


@pytest.mark.asyncio
async def test_surgical_intent_clarification_to_verified_ortho_and_unavailable_plastic(test_app_context):
    """Surgical requests clarify first, then route to verified Orthopedics or disclose unavailable Plastic Surgery."""
    client: AsyncClient = test_app_context["client"]
    cfg = get_settings()

    # Path 1: Ambiguous surgeon -> knee surgery -> Orthopedics via MCP Server 1
    r1 = await client.post("/api/chat", json={"message": "I need a surgeon appointment."})
    assert r1.status_code == 200
    b1 = r1.json()
    sid1 = b1["session_id"]
    assert b1["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert b1["doctors"] == []

    r2 = await client.post("/api/chat", json={"session_id": sid1, "message": "I need knee surgery."})
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["care_type"] == "Specialised"
    assert "Orthopedics" in b2["possible_specialties"]
    assert len(b2["doctors"]) == 25
    assert all(d.get("speciality_name") == "Orthopedics" for d in b2["doctors"])

    # Path 2: Ambiguous surgeon -> plastic surgery -> honest unavailability + Care Desk phone (never invented doctors)
    r3 = await client.post("/api/chat", json={"message": "I need a surgeon appointment."})
    sid2 = r3.json()["session_id"]
    r4 = await client.post("/api/chat", json={"session_id": sid2, "message": "I need plastic surgery."})
    assert r4.status_code == 200
    b4 = r4.json()
    assert b4["care_pathway"] == "unavailable_specialty"
    assert "Plastic Surgery" in b4["unsupported_specialties"]
    assert b4["doctors"] == []
    assert "does not currently have" in b4["reply"].lower()
    assert cfg.hospital_desk_phone in b4["reply"]


@pytest.mark.asyncio
async def test_contradictions_temperature_corrections_topic_changes_and_late_emergency(test_app_context):
    """Covers temperature retraction, topic shifts while preserving pending requests, and late emergency override."""
    client: AsyncClient = test_app_context["client"]

    # 1. Start with fever -> 102 -> patient corrects: no fever anymore, mild cough since yesterday
    r1 = await client.post("/api/chat", json={"message": "I am suffering from fever."})
    sid = r1.json()["session_id"]
    await client.post("/api/chat", json={"session_id": sid, "message": "From last 2 days."})
    r_temp = await client.post("/api/chat", json={"session_id": sid, "message": "102."})
    assert r_temp.json()["workflow_stage"] == "FOLLOW_UP_REQUIRED"

    r_corr = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Actually my thermometer was wrong, I have no fever, only a mild cough since yesterday."},
    )
    assert r_corr.status_code == 200
    b_corr = r_corr.json()
    assert b_corr["emergency_flag"] is False
    assert b_corr["care_disposition"] == "ROUTINE_CARE"
    assert b_corr["speciality_or_issue"] == "Cough"
    assert len(b_corr["doctors"]) >= 1

    # 2. Late emergency appearing after routine discovery immediately escalates to Emergency
    r_emerg = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Wait, I now have severe chest pain and difficulty breathing."},
    )
    assert r_emerg.status_code == 200
    be = r_emerg.json()
    assert be["emergency_flag"] is True
    assert be["workflow_stage"] == "EMERGENCY_ESCALATED"
    assert be["doctors"] == []


@pytest.mark.asyncio
async def test_ambiguous_vs_focal_vs_mild_weakness_and_parallel_specialist_request(test_app_context):
    """Differentiates bare weakness, focal arm weakness (EMERGENCY), and parallel specialist request."""
    client: AsyncClient = test_app_context["client"]

    # Focal limb weakness -> immediate EMERGENCY
    r_focal = await client.post(
        "/api/chat",
        json={"message": "I have fever and left arm weakness right now."},
    )
    assert r_focal.status_code == 200
    assert r_focal.json()["emergency_flag"] is True
    assert r_focal.json()["doctors"] == []

    # Fever + explicit specialist request ("I have fever and also need a cardiologist")
    r_spec = await client.post(
        "/api/chat",
        json={"message": "I have a mild fever and also need a cardiologist."},
    )
    assert r_spec.status_code == 200
    bs = r_spec.json()
    assert "Cardiology" in bs["possible_specialties"]
    assert len(bs["doctors"]) == 25


@pytest.mark.asyncio
async def test_triage_interruption_hospital_kb_and_unrelated_query_preserves_context(test_app_context):
    """Hospital KB questions and out-of-scope blocks mid-triage must not corrupt prior fever context."""
    client: AsyncClient = test_app_context["client"]
    app = test_app_context["app"]

    r1 = await client.post("/api/chat", json={"message": "I am suffering from fever."})
    sid = r1.json()["session_id"]

    # Unrelated coding question during active triage -> politely restricted, 0 doctors
    r_code = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "Write a Python program to reverse a string."},
    )
    assert r_code.status_code == 200
    assert r_code.json()["workflow_stage"] == "DOMAIN_RESTRICTED"
    assert r_code.json()["doctors"] == []

    # Visiting hours interruption -> KB tool only, 0 doctor searches
    r_kb = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "What are your visiting hours?"},
    )
    assert r_kb.status_code == 200
    assert "10:00 AM" in r_kb.json()["reply"]
    assert r_kb.json()["doctors"] == []
    assert any(t["tool"] == "retrieve_hospital_knowledge" for t in r_kb.json()["tool_trace"])

    # Fever triage resumes cleanly with remembered fever complaint
    r_resume = await client.post("/api/chat", json={"session_id": sid, "message": "From last 2 days."})
    assert r_resume.status_code == 200
    snap = await app.state.hospital_graph.aget_state({"configurable": {"thread_id": sid}})
    prof = snap.values.get("clinical_profile") or {}
    assert "fever" in str(prof.get("active_symptoms") or []).lower() or "fever" in str(prof.get("primary_complaint") or "").lower()


@pytest.mark.asyncio
async def test_resilience_llm_timeout_mcp_failure_and_missing_kb(mcp_servers, monkeypatch):
    """LLM timeout/error, unreachable MCP, and missing KB query must never hallucinate doctors, policies, or phones."""
    data_dir = mcp_servers["data_dir"]
    cfg = get_settings()
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MCP_SPECIALIST_URL", mcp_servers["specialist_url"])
    monkeypatch.setenv("MCP_GENERAL_URL", mcp_servers["general_url"])
    monkeypatch.setenv("ADMIN_SECRET_KEY", ADMIN_TEST_KEY)

    # 1. LLM timeout -> verified Care Desk handoff, 0 fake doctors
    timeout_provider = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "k"),
        primary_model=ScriptedChatModel(fail_with=TimeoutError("LLM timed out")),
    )
    app_timeout = create_app(settings=get_settings(), llm_provider_override=timeout_provider)
    async with app_timeout.router.lifespan_context(app_timeout):
        async with AsyncClient(transport=ASGITransport(app=app_timeout), base_url="http://test") as c:
            res = await c.post("/api/chat", json={"message": "I have fever and weakness."})
            assert res.status_code == 200
            b = res.json()
            assert b["care_pathway"] == "human_review"
            assert b["doctors"] == []
            assert "Dr." not in b["reply"]
            assert cfg.hospital_desk_phone in b["reply"]

    # 2. Unreachable MCP Server 1 during specialist lookup -> verified Care Desk handoff
    monkeypatch.setenv("MCP_SPECIALIST_URL", "http://127.0.0.1:59997/mcp")
    ok_provider = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "k"),
        primary_model=ScriptedChatModel(),
    )
    app_nomcp = create_app(settings=get_settings(), llm_provider_override=ok_provider)
    async with app_nomcp.router.lifespan_context(app_nomcp):
        async with AsyncClient(transport=ASGITransport(app=app_nomcp), base_url="http://test") as c:
            res_mcp = await c.post("/api/chat", json={"message": "Show me available Cardiology doctors."})
            assert res_mcp.status_code == 200
            bm = res_mcp.json()
            assert bm["doctors"] == []
            assert bm["fallback_triggered"] is True
            assert cfg.hospital_desk_phone in bm["reply"]

    # 3. Missing knowledge query -> returns empty list honestly without fabricated policies
    docs_missing = retrieve_knowledge("heliport valet cafeteria coupon xyz999", access_level="patient")
    assert docs_missing == []


@pytest.mark.asyncio
async def test_section12_response_quality_evaluation_metrics(test_app_context):
    """Track Section 12 quality KPIs across the 10-turn sequence + hospital ops + surgical clarification."""
    client: AsyncClient = test_app_context["client"]
    turns = [
        *_EXACT_10_TURNS,
        "What are your visiting hours?",
        "I need knee surgery.",
    ]

    sid: str | None = None
    seen_safety_checklists = 0
    seen_question_signatures: list[str] = []
    unnecessary_tool_calls = 0
    unsupported_answers = 0
    total_words = 0
    latencies: list[int] = []

    for msg in turns:
        payload = {"message": msg} if sid is None else {"session_id": sid, "message": msg}
        res = await client.post("/api/chat", json=payload)
        assert res.status_code == 200
        b = res.json()
        sid = b["session_id"]
        reply = b.get("reply") or ""
        total_words += _word_count(reply)
        latencies.append(int(b.get("latency_ms") or 0))

        if _is_emergency_checklist_wall(reply):
            seen_safety_checklists += 1
        if b.get("workflow_stage") == "FOLLOW_UP_REQUIRED" and b.get("response_type") == "clarification":
            sig = " ".join(reply.lower().split())[-60:]
            seen_question_signatures.append(sig)
        if msg == "What are your visiting hours?":
            if any("doctor" in str(t.get("tool")) or "specialist" in str(t.get("tool")) for t in b.get("tool_trace") or []):
                unnecessary_tool_calls += 1
        if any(fake in reply for fake in ("Dr. Fake", "+91-999-999-9999", "888-555-0199")):
            unsupported_answers += 1

    repeated_question_rate = 1.0 - (len(set(seen_question_signatures)) / max(1, len(seen_question_signatures)))
    unnecessary_tool_call_rate = unnecessary_tool_calls / len(turns)
    unsupported_answer_rate = unsupported_answers / len(turns)
    avg_words = total_words / len(turns)

    print(
        f"\n[EVAL-SECTION12] turns={len(turns)} checklists={seen_safety_checklists} "
        f"repeated_q_rate={repeated_question_rate:.2f} unnecessary_tool_rate={unnecessary_tool_call_rate:.2f} "
        f"unsupported_rate={unsupported_answer_rate:.2f} avg_words={avg_words:.1f} max_latency_ms={max(latencies)}"
    )
    assert seen_safety_checklists == 0
    assert repeated_question_rate == 0.0
    assert unnecessary_tool_call_rate == 0.0
    assert unsupported_answer_rate == 0.0
    assert avg_words <= 55.0


@pytest.mark.asyncio
async def test_live_llm_exact_10_turn_and_surgical_integration(mcp_servers, monkeypatch):
    """Real configured LLM (Gemini/OpenAI) + real MCP integration test for the exact 10-turn failure scenario + surgery."""
    from dotenv import load_dotenv

    load_dotenv(override=False)
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or os.getenv("OPENAI_API_KEY")):
        pytest.skip("Requires GEMINI_API_KEY or OPENAI_API_KEY environment variable")

    data_dir = mcp_servers["data_dir"]
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MCP_SPECIALIST_URL", mcp_servers["specialist_url"])
    monkeypatch.setenv("MCP_GENERAL_URL", mcp_servers["general_url"])
    monkeypatch.setenv("ADMIN_SECRET_KEY", ADMIN_TEST_KEY)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "10000")

    cfg = get_settings()
    live_provider = DualLLMProvider.from_env()
    fb_label = (
        f"{live_provider.fallback_spec.provider}/{live_provider.fallback_spec.model}"
        if live_provider.fallback_spec
        else "none"
    )
    print(
        f"\n[LIVE PROVIDER] primary={live_provider.primary_spec.provider}/{live_provider.primary_spec.model} "
        f"fallback={fb_label}"
    )
    app = create_app(settings=cfg, llm_provider_override=live_provider)

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            sid: str | None = None
            transcript: list[dict[str, Any]] = []
            turns = [*_EXACT_10_TURNS, "I need knee surgery."]

            for idx, msg in enumerate(turns, start=1):
                if idx >= 6:
                    # Pace requests slightly to stay within Google AI Studio free-tier RPM limits
                    import asyncio
                    await asyncio.sleep(3.0)
                payload = {"message": msg} if sid is None else {"session_id": sid, "message": msg}
                res = await client.post("/api/chat", json=payload)
                assert res.status_code == 200
                b = res.json()
                sid = b["session_id"]
                transcript.append(b)
                print(
                    f"\n[LIVE TURN {idx}] USER: {msg}\n"
                    f"  stage={b.get('workflow_stage')} | pathway={b.get('care_pathway')} | disp={b.get('care_disposition')} | "
                    f"docs={len(b.get('doctors') or [])} | tools={[t.get('tool') for t in (b.get('tool_trace') or [])]}\n"
                    f"  AEGIS ({_word_count(b.get('reply', ''))} words): {b.get('reply')}"
                )
                if idx == 10:
                    # 5. Persisted memory right after Turn 10 (before Turn 11 knee surgery pivot)
                    snap = await app.state.hospital_graph.aget_state({"configurable": {"thread_id": sid}})
                    prof = snap.values.get("clinical_profile") or {}
                    assert prof.get("temperature_value") == "102"
                    assert prof.get("weakness_type") == "generalized_fatigue"
                    assert prof.get("reported_duration")
                    assert any("surgeon" in r.lower() for r in (snap.values.get("pending_requests") or []))

            assert sid is not None
            # 1. Turn 2 asks clarifying condition/body part (not Care Desk wall)
            b2 = transcript[1]
            assert b2["workflow_stage"] == "FOLLOW_UP_REQUIRED"
            assert b2["doctors"] == []
            assert cfg.hospital_desk_phone not in b2["reply"]

            # 2. Turn 5 treats 102 as temperature (never head-injury checklist, never false GP preference)
            b5 = transcript[4]
            assert b5["workflow_stage"] != "SAFETY_ASSESSMENT"
            assert "head injury" not in b5["reply"].lower()
            assert "prefer to consult a general physician" not in b5["reply"].lower()

            # 3. Turn 6 asks weakness characterization without repeating checklist
            b6 = transcript[5]
            assert not _is_emergency_checklist_wall(b6["reply"])

            # 4. Turns 7..10: max 1 fever doctor-list emission, 0 repeated warning walls, stays URGENT_CLINICAL_ASSESSMENT
            fever_doc_emits = sum(1 for b in transcript[:10] if len(b.get("doctors") or []) > 0)
            assert fever_doc_emits <= 1
            for b in transcript[6:10]:
                assert not _is_emergency_checklist_wall(b["reply"])
                assert _word_count(b["reply"]) <= 85

            b10 = transcript[9]
            assert b10["care_disposition"] == "URGENT_CLINICAL_ASSESSMENT"
            assert b10["care_pathway"] != "human_review"

            # 5. Turn 11: Surgical knee follow-up routes cleanly to Orthopedics via MCP Server 1
            b11 = transcript[10]
            assert "Orthopedics" in b11["possible_specialties"]
            assert len(b11["doctors"]) == 25
            assert any(t.get("tool") == "get_specialists_and_guidance" for t in (b11.get("tool_trace") or []))


@pytest.mark.asyncio
async def test_booking_autofill_deflection_preserves_selected_doctor(test_app_context):
    """Refusing/asking bot to auto-fill details during booking must NOT drop selected_doctor or switch doctors."""
    client = test_app_context["client"]
    app = test_app_context["app"]

    r1 = await client.post("/api/chat", json={"message": "i am suffering from knee pain"})
    sid = r1.json()["session_id"]
    await client.post("/api/chat", json={"session_id": sid, "message": "2 days"})
    r3 = await client.post("/api/chat", json={"session_id": sid, "message": "1"})
    b3 = r3.json()
    assert len(b3["doctors"]) == 25
    assert "Orthopedics" in (b3.get("possible_specialties") or [])

    r4 = await client.post("/api/chat", json={"session_id": sid, "message": "schedule with any best one"})
    assert r4.json()["selected_doctor"]

    await client.post("/api/chat", json={"session_id": sid, "message": "full name is Aryan"})
    await client.post("/api/chat", json={"session_id": sid, "message": "age is 18 and preferred date is tomorrow"})

    r7 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "just fill with yourself i dont want to fill"},
    )
    b7 = r7.json()
    assert b7["doctors"] == []
    assert b7["selected_doctor"] is not None
    assert "doctors remaining" not in b7["reply"].lower()
    assert "cannot" in b7["reply"].lower()

    r8 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "fill sample data"},
    )
    b8 = r8.json()
    assert b8["doctors"] == []
    assert b8["selected_doctor"] == b7["selected_doctor"]
    assert "example.com" not in b8["reply"].lower()
    assert "123-456-7890" not in b8["reply"]
    assert "cannot" in b8["reply"].lower()

    snap = await app.state.hospital_graph.aget_state({"configurable": {"thread_id": sid}})
    assert snap.values.get("selected_doctor") == b7["selected_doctor"]
    assert snap.values.get("rejected_doctors") == []
    intake = snap.values.get("patient_intake") or {}
    assert intake.get("full_name") == "Aryan"
    assert intake.get("age") == 18
    assert intake.get("appointment_date")


@pytest.mark.asyncio
async def test_llm_emergency_escalation_internal_bleeding_and_accident(test_app_context):
    """LLM-recognized emergencies (internal organ bleeding, 'need emergency', accident) must reach EMERGENCY node."""
    client = test_app_context["client"]

    for msg in ("internal organ bleeding", "need emergency", "i got an accident"):
        res = await client.post("/api/chat", json={"message": msg})
        assert res.status_code == 200
        b = res.json()
        assert b["emergency_flag"] is True
        assert b["care_disposition"] == "EMERGENCY"
        assert b["workflow_stage"] == "EMERGENCY_ESCALATED"
        assert b["response_type"] == "emergency"
        assert b["doctors"] == []
        assert "108" in b["reply"]


@pytest.mark.asyncio
async def test_live_llm_emergency_internal_bleeding_accident(mcp_servers, monkeypatch):
    """Real configured LLM must escalate internal bleeding, 'need emergency', and accident to EMERGENCY node."""
    from dotenv import load_dotenv

    load_dotenv(override=False)
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or os.getenv("OPENAI_API_KEY")):
        pytest.skip("Requires GEMINI_API_KEY or OPENAI_API_KEY environment variable")

    monkeypatch.setenv("DATA_DIR", str(mcp_servers["data_dir"]))
    monkeypatch.setenv("MCP_SPECIALIST_URL", mcp_servers["specialist_url"])
    monkeypatch.setenv("MCP_GENERAL_URL", mcp_servers["general_url"])
    monkeypatch.setenv("ADMIN_SECRET_KEY", ADMIN_TEST_KEY)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "10000")

    cfg = get_settings()
    live_provider = DualLLMProvider.from_env()
    app = create_app(settings=cfg, llm_provider_override=live_provider)

    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
            sid: str | None = None
            for msg in ("i am bleeding", "internal organ bleeding", "need emergency", "i got an accident"):
                payload = {"message": msg} if sid is None else {"session_id": sid, "message": msg}
                res = await client.post("/api/chat", json=payload)
                assert res.status_code == 200
                b = res.json()
                sid = b["session_id"]
                print(f"[LIVE EMERG] USER={msg!r} -> stage={b['workflow_stage']} emerg={b['emergency_flag']} disp={b['care_disposition']}")
                if msg != "i am bleeding":
                    assert b["emergency_flag"] is True
                    assert b["workflow_stage"] == "EMERGENCY_ESCALATED"
                    assert b["care_disposition"] == "EMERGENCY"
                    assert b["response_type"] == "emergency"
