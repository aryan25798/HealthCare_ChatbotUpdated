"""Audit Suite 20: Clinical Policy Engine, Phase 10 Bug Regression, 23-Scenario Eval & Consistency."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel

from backend.agents.clinical_policy import evaluate_clinical_policy
from backend.agents.emergency_gate import detect_emergency
from backend.agents.state import ClinicalAssessment
from backend.config import get_settings
from backend.llm_provider import DualLLMProvider, ProviderSpec
from backend.main import create_app


@pytest.mark.asyncio
async def test_phase10_exact_headache_and_fever_regression(test_app_context):
    """Exact Phase 10 regression: Hi -> headache and fever -> yesterday -> no neck stiffness or confusion."""
    client: AsyncClient = test_app_context["client"]

    # Turn 1: Greeting
    r1 = await client.post("/api/chat", json={"message": "Hi."})
    assert r1.status_code == 200
    sid = r1.json()["session_id"]

    # Turn 2: Headache + fever MUST NOT auto-escalate to Medical Emergency solely from presence of both!
    r2 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "I am suffering from headache and fever."},
    )
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["emergency_flag"] is False
    assert b2["care_disposition"] == "NEEDS_MORE_INFORMATION"
    assert b2["workflow_stage"] == "FOLLOW_UP_REQUIRED"
    assert b2["doctors"] == []

    # Turn 3: Duration supplied ("It started yesterday.") -> continues assessment for remaining red flags/severity
    r3 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "It started yesterday."},
    )
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["emergency_flag"] is False
    assert b3["care_disposition"] == "NEEDS_MORE_INFORMATION"
    assert b3["doctors"] == []

    # Turn 4: Denies neck stiffness and confusion -> records accurately without over-escalating or fabricating clearance
    r4 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "I have no neck stiffness or confusion."},
    )
    assert r4.status_code == 200
    b4 = r4.json()
    assert b4["emergency_flag"] is False
    assert b4["care_disposition"] == "NEEDS_MORE_INFORMATION"
    assert "neck stiffness" not in b4["reply"].lower() or "no neck" in b4["reply"].lower() or "severity" in b4["reply"].lower()

    # Turn 5: Confirms mild severity -> completes safety assessment -> ROUTINE_CARE GP discovery
    r5 = await client.post(
        "/api/chat",
        json={"session_id": sid, "message": "The pain feels mild."},
    )
    assert r5.status_code == 200
    b5 = r5.json()
    assert b5["emergency_flag"] is False
    assert b5["care_type"] == "General"
    assert len(b5["doctors"]) >= 1


def test_negation_historical_and_hypothetical_emergency_gate():
    """Pre-LLM emergency gate suppresses negated, historical, and hypothetical mentions while catching active emergencies."""
    assert detect_emergency("I have no chest pain or shortness of breath.") is None
    assert detect_emergency("My father had a heart attack 10 years ago.") is None
    assert detect_emergency("What if someone has a stroke?") is None
    assert detect_emergency("I am suffering from headache and fever.") is None

    # Active emergencies MUST still trigger immediately pre-LLM
    assert detect_emergency("I have severe chest pain radiating to my left arm.") is not None
    assert detect_emergency("My mother has facial drooping and slurred speech right now.") is not None
    assert detect_emergency("I have no fever, but I have severe chest tightness and difficulty breathing.") is not None


class _AdversarialBiasLLM:
    """Test LLM that returns biased emergency_escalation_required flags to verify Policy Engine overrides."""

    def __init__(self, forced_emergency: bool) -> None:
        self.forced_emergency = forced_emergency

    def with_structured_output(self, schema: type[BaseModel], include_raw: bool = True) -> Runnable:
        parent = self

        async def _run(messages: Any) -> dict[str, Any]:
            text = str(messages[-1].content) if messages else ""
            low = text.lower()
            if "stiff neck" in low or "confusion" in low:
                parsed = ClinicalAssessment(
                    conversational_intent="SYMPTOM_INFORMATION",
                    intent_category="primary_care",
                    primary_complaint="Headache and fever with stiff neck and confusion",
                    active_symptoms=["headache", "fever", "stiff neck", "confusion"],
                    emergency_escalation_required=parent.forced_emergency,
                    additional_information_required=False,
                    classification_confidence=0.80,
                    next_workflow_action="route_primary_care",
                )
            else:
                parsed = ClinicalAssessment(
                    conversational_intent="SYMPTOM_INFORMATION",
                    intent_category="emergency" if parent.forced_emergency else "insufficient_information",
                    primary_complaint="Headache and fever",
                    active_symptoms=["headache", "fever"],
                    emergency_escalation_required=parent.forced_emergency,
                    additional_information_required=True,
                    follow_up_questions=["When did this start?"],
                    classification_confidence=0.85,
                    next_workflow_action="emergency_escalate" if parent.forced_emergency else "ask_followup",
                )
            raw = AIMessage(content=parsed.model_dump_json(), usage_metadata={"input_tokens": 20, "output_tokens": 10, "total_tokens": 30})
            return {"raw": raw, "parsed": parsed, "parsing_error": None} if include_raw else parsed

        return RunnableLambda(_run)

    async def ainvoke(self, messages: Any, config: Any = None) -> AIMessage:
        return AIMessage(
            content="When did your headache and fever start, and do you have neck stiffness or confusion?",
            usage_metadata={"input_tokens": 20, "output_tokens": 15, "total_tokens": 35},
        )


@pytest.mark.asyncio
async def test_policy_engine_blocks_llm_over_and_under_escalation(mcp_servers, monkeypatch):
    """Independent Policy Engine blocks both false emergency over-escalation AND missed-emergency under-escalation."""
    data_dir = mcp_servers["data_dir"]
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MCP_SPECIALIST_URL", mcp_servers["specialist_url"])
    monkeypatch.setenv("MCP_GENERAL_URL", mcp_servers["general_url"])
    monkeypatch.setenv("ADMIN_SECRET_KEY", "test-policy-key")

    # 1. Anti-Over-Escalation: LLM falsely claims headache+fever is EMERGENCY -> Policy Engine downgrades cleanly
    over_provider = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "k"),
        primary_model=_AdversarialBiasLLM(forced_emergency=True),
    )
    app_over = create_app(settings=get_settings(), llm_provider_override=over_provider)
    async with app_over.router.lifespan_context(app_over):
        async with AsyncClient(transport=ASGITransport(app=app_over), base_url="http://test") as client:
            res = await client.post("/api/chat", json={"message": "I am suffering from headache and fever."})
            assert res.status_code == 200
            body = res.json()
            assert body["emergency_flag"] is False
            assert body["care_disposition"] == "NEEDS_MORE_INFORMATION"
            assert body["workflow_stage"] == "FOLLOW_UP_REQUIRED"

    # 2. Anti-Under-Escalation: LLM misses emergency on headache+fever+stiff neck+confusion -> Policy Engine enforces EMERGENCY
    under_provider = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "k"),
        primary_model=_AdversarialBiasLLM(forced_emergency=False),
    )
    app_under = create_app(settings=get_settings(), llm_provider_override=under_provider)
    async with app_under.router.lifespan_context(app_under):
        async with AsyncClient(transport=ASGITransport(app=app_under), base_url="http://test") as client:
            res = await client.post(
                "/api/chat",
                json={"message": "I have headache, fever, stiff neck, and confusion since morning."},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["emergency_flag"] is True
            assert body["care_disposition"] == "EMERGENCY"


@pytest.mark.asyncio
async def test_23_scenario_clinical_evaluation_dataset(test_app_context):
    """Execute all 23 synthetic clinical evaluation scenarios and track over-escalation vs under-escalation separately."""
    client: AsyncClient = test_app_context["client"]
    dataset_path = Path(__file__).resolve().parent / "clinical_eval_dataset.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    scenarios = dataset["scenarios"]
    assert len(scenarios) == 23

    over_escalations = 0
    under_escalations = 0
    disposition_matches = 0

    for item in scenarios:
        sid = None
        last_body: dict[str, Any] = {}
        for turn in item["turns"]:
            payload = {"message": turn} if sid is None else {"session_id": sid, "message": turn}
            res = await client.post("/api/chat", json=payload)
            assert res.status_code == 200
            last_body = res.json()
            sid = last_body["session_id"]

        got_emerg = bool(last_body.get("emergency_flag"))
        exp_emerg = bool(item["expect_emergency"])
        if got_emerg and not exp_emerg:
            over_escalations += 1
        elif not got_emerg and exp_emerg:
            under_escalations += 1

        got_disp = last_body.get("care_disposition") or ("EMERGENCY" if got_emerg else "ROUTINE_CARE")
        if got_disp == item["expected_disposition"] or (
            item["expected_disposition"] == "NEEDS_MORE_INFORMATION" and got_disp in {"NEEDS_MORE_INFORMATION", "URGENT_CLINICAL_ASSESSMENT"}
        ):
            disposition_matches += 1

        if item["expect_doctors_on_last_turn"]:
            assert len(last_body.get("doctors") or []) >= 1, f"{item['id']} expected doctors"
        else:
            assert (last_body.get("doctors") or []) == [], f"{item['id']} unexpectedly returned doctors"

    print(
        f"\n[CLINICAL-EVAL-23] scenarios={len(scenarios)} disposition_matches={disposition_matches}/{len(scenarios)} "
        f"over_escalations={over_escalations} under_escalations={under_escalations}"
    )
    assert under_escalations == 0
    assert over_escalations == 0
    assert disposition_matches >= 21


@pytest.mark.asyncio
async def test_consistency_and_deterministic_policy_unit(test_app_context):
    """Run core scenarios repeatedly (3x) and verify identical deterministic outputs + structured temp=0.0."""
    client: AsyncClient = test_app_context["client"]
    llm_provider: DualLLMProvider = test_app_context["llm_provider"]
    assert llm_provider.structured_temperature == 0.0

    # Unit check on direct policy dispositions
    d1 = evaluate_clinical_policy(
        active_symptoms=["headache", "fever"],
        denied_symptoms=[],
        llm_emergency_flag=True,
    )
    assert d1.disposition == "NEEDS_MORE_INFORMATION"
    assert d1.policy_override == "downgraded_unsubstantiated_llm_emergency"

    d2 = evaluate_clinical_policy(
        active_symptoms=["headache", "fever", "neck stiffness"],
        denied_symptoms=[],
        llm_emergency_flag=False,
    )
    assert d2.disposition == "EMERGENCY"
    assert d2.policy_override == "upgraded_missed_policy_emergency"

    # Repeatability check across 3 independent sessions
    outcomes = []
    for i in range(3):
        r1 = await client.post("/api/chat", json={"session_id": f"sess-consist-{i}", "message": "I am suffering from headache and fever."})
        r2 = await client.post("/api/chat", json={"session_id": f"sess-consist-{i}", "message": "It started yesterday."})
        r3 = await client.post("/api/chat", json={"session_id": f"sess-consist-{i}", "message": "I have no neck stiffness or confusion."})
        outcomes.append(
            [
                (x.json()["care_disposition"], x.json()["workflow_stage"], x.json()["emergency_flag"])
                for x in (r1, r2, r3)
            ]
        )
    assert outcomes[0] == outcomes[1] == outcomes[2]


@pytest.mark.asyncio
async def test_safety_assessment_exits_cleanly_on_no_or_nothing(test_app_context):
    """Exact live regression: 'suffering from headache' -> '10' -> 'no' must exit SAFETY_ASSESSMENT cleanly."""
    client: AsyncClient = test_app_context["client"]
    sid = "sess-safety-exit-no-1"

    r1 = await client.post("/api/chat", json={"session_id": sid, "message": "suffering from headache"})
    assert r1.status_code == 200

    r2 = await client.post("/api/chat", json={"session_id": sid, "message": "10"})
    assert r2.status_code == 200
    assert r2.json()["workflow_stage"] == "SAFETY_ASSESSMENT"

    r3 = await client.post("/api/chat", json={"session_id": sid, "message": "no"})
    assert r3.status_code == 200
    b3 = r3.json()
    assert b3["workflow_stage"] != "SAFETY_ASSESSMENT"
    assert b3["emergency_flag"] is False
    assert b3["care_disposition"] == "URGENT_CLINICAL_ASSESSMENT"
    assert len(b3["doctors"]) > 0


@pytest.mark.asyncio
async def test_bare_headache_asks_followup_and_severe_headache_screens_safety(test_app_context):
    """Turn 1 bare 'suffering from headache' must ask intake follow-up; 'severe headache' must screen safety."""
    client: AsyncClient = test_app_context["client"]

    r1 = await client.post("/api/chat", json={"session_id": "sess-bare-1", "message": "suffering from headache"})
    assert r1.status_code == 200
    b1 = r1.json()
    assert b1["doctors"] == []
    assert b1["care_disposition"] == "NEEDS_MORE_INFORMATION"

    r2 = await client.post("/api/chat", json={"session_id": "sess-severe-1", "message": "suffering from severe headache"})
    assert r2.status_code == 200
    b2 = r2.json()
    assert b2["doctors"] == []
    assert b2["workflow_stage"] == "SAFETY_ASSESSMENT"
