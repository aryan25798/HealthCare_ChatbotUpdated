"""Test Flow 4: Unmatched General -> Agent 1 Reroute & hop_count <= 2 Loop Guard."""

from __future__ import annotations

import pytest

from backend.agents.agent1_orchestrator import agent1_orchestrator_node
from backend.agents.state import HospitalAgentState


@pytest.mark.asyncio
async def test_unmatched_general_symptom_reroutes_to_specialist(test_app_context):
    client = test_app_context["client"]

    # "blurred vision" initially classified as General or unknown -> MCP2 misses -> reroutes to Agent1 -> Neurology
    # Use a phrase our ScriptedChatModel initially sends to General unless rerouted:
    # Let's test "mystery blurred vision" -> wait: in ScriptedChatModel "blurred vision" matched Specialised;
    # "mystery earache" hits General first -> MCP2 returns matched=False -> hop_count=1 -> Agent1 reroutes to Specialised!
    t1 = await client.post(
        "/api/chat",
        json={"message": "I have a persistent mystery earache that won't go away"},
    )
    assert t1.status_code == 200
    session_id = t1.json()["session_id"]

    res = await client.post(
        "/api/chat",
        json={
            "session_id": session_id,
            "message": "It has been moderate for 3 days, constant pain.",
        },
    )
    assert res.status_code == 200
    body = res.json()

    # Rerouted safely to Specialised (never looped infinitely)
    assert body["intent"] == "Specialised"
    assert body["mcp_server_used"] == "mcp_specialist_sql"
    assert len(body["doctors"]) == 25
    assert body["fallback_triggered"] is False


@pytest.mark.asyncio
async def test_hop_count_cap_enforces_verified_fallback(scripted_llm):
    llm_provider, _ = scripted_llm
    state: HospitalAgentState = {
        "user_input": "Unmatched complex symptom",
        "hop_count": 2,
        "reroute_reason": "General lookup missed twice",
    }
    out = await agent1_orchestrator_node(state, llm_provider=llm_provider)
    assert out["fallback_triggered"] is True
    assert out["next_route"] == "agent3_coordinator"
    assert out["agent_route"] == "agent1_loop_guard"
