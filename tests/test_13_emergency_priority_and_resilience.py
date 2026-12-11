"""Test Suite 13 (Part 10C): Emergency Priority Over Active Workflows, Streaming, & Outages."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from backend.config import get_settings
from backend.llm_provider import DualLLMProvider, ProviderSpec
from backend.main import create_app
from backend.mcp_client import MCPClientManager
from tests.conftest import ScriptedChatModel


@pytest.mark.asyncio
async def test_emergency_overrides_active_intake_and_doctor_selection(test_app_context):
    client = test_app_context["client"]

    # Start normal Orthopedics doctor selection conversation
    t1 = await client.post(
        "/api/chat",
        json={"message": "Show available orthopedic doctors for knee pain."},
    )
    assert t1.status_code == 200
    b1 = t1.json()
    session_id = b1["session_id"]
    assert len(b1["doctors"]) == 25

    # Patient suddenly experiences emergency symptoms mid-conversation
    t2 = await client.post(
        "/api/chat",
        json={
            "session_id": session_id,
            "message": "Actually I now have severe chest pain and difficulty breathing.",
        },
    )
    assert t2.status_code == 200
    b2 = t2.json()
    assert b2["emergency_flag"] is True
    assert b2["workflow_stage"] == "EMERGENCY_ESCALATED"
    assert b2["response_type"] == "emergency"
    assert b2["doctors"] == []
    assert b2["guidance_steps"] == []
    assert "emergency" in b2["reply"].lower()
    assert "not an emergency response service" in b2["reply"].lower()


@pytest.mark.asyncio
async def test_emergency_stream_halts_before_llm_during_sse(test_app_context):
    client = test_app_context["client"]
    llm_model = test_app_context["llm_model"]
    calls_before = len(llm_model.calls)

    async with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "He collapsed and is unconscious and having a seizure"},
    ) as resp:
        assert resp.status_code == 200
        raw_body = (await resp.aread()).decode("utf-8")

    assert "event: token" in raw_body
    assert "event: metadata" in raw_body
    assert '"emergency_flag":true' in raw_body.replace(" ", "")
    assert len(llm_model.calls) == calls_before


@pytest.mark.asyncio
async def test_emergency_succeeds_even_when_llm_mcp_and_db_fail(
    isolated_data_dir, monkeypatch
):
    monkeypatch.setenv("DATA_DIR", str(isolated_data_dir))
    monkeypatch.setenv("ADMIN_SECRET_KEY", "test-key")
    cfg = get_settings()

    broken_llm = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "k1"),
        fallback_spec=None,
        primary_model=ScriptedChatModel(fail_with=RuntimeError("LLM Down 503")),
        fallback_model=None,
    )
    dead_mcp = MCPClientManager(
        specialist_url="http://127.0.0.1:19991/mcp",
        general_url="http://127.0.0.1:19992/mcp",
        call_timeout=0.5,
    )
    app = create_app(
        settings=cfg,
        llm_provider_override=broken_llm,
        mcp_client_override=dead_mcp,
    )

    async with app.router.lifespan_context(app):
        # Break operational DB manager intentionally to prove emergency does not crash
        await app.state.db_manager.dispose()
        app.state.db_manager = None

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            res = await client.post(
                "/api/chat",
                json={"message": "Heavy chest pain and bleeding heavily right now"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["emergency_flag"] is True
            assert body["response_type"] == "emergency"
            assert cfg.hospital_emergency_phone in body["reply"]
