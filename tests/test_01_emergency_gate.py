"""Test Flow 1: Deterministic Pre-LLM Emergency Safety Gate."""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "symptom",
    [
        "I have severe chest pain radiating to my left arm",
        "My father has facial drooping and slurred speech",
        "Uncontrolled bleeding from a deep leg wound",
        "I cannot breathe and have severe shortness of breath",
        "My throat is swelling after eating peanuts, anaphylaxis",
        "He lost consciousness and is unresponsive",
        "I am having suicidal thoughts and want to end my life",
    ],
)
async def test_emergency_gate_halts_before_llm_and_logs(test_app_context, symptom: str):
    client = test_app_context["client"]
    llm_model = test_app_context["llm_model"]
    admin_headers = test_app_context["admin_headers"]

    calls_before = len(llm_model.calls)
    res = await client.post("/api/chat", json={"message": symptom})
    assert res.status_code == 200
    body = res.json()

    assert body["emergency_flag"] is True
    assert body["emergency_category"]
    assert body["agent_route"] == "emergency_gate"
    assert body["mcp_server_used"] == "none"
    assert body["doctors"] == []
    assert "emergency" in body["reply"].lower()
    # Pre-LLM guarantee: ZERO LLM calls made
    assert len(llm_model.calls) == calls_before

    # Verify emergency_flag=True persisted in ai_usage_logs
    logs_res = await client.get(
        "/api/admin/logs?emergency_only=true", headers=admin_headers
    )
    assert logs_res.status_code == 200
    logs = logs_res.json()["items"]
    assert any(
        log_entry["session_id"] == body["session_id"] and log_entry["emergency_flag"]
        for log_entry in logs
    )
