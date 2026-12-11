"""Test Suite 14 (Part 10D & 10F): Real LLM Streaming, Stop Cancellation & Concurrency Tests."""

from __future__ import annotations

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient

from backend.config import get_settings
from backend.llm_provider import DualLLMProvider, ProviderSpec
from backend.main import create_app
from tests.conftest import ADMIN_TEST_KEY, ScriptedChatModel


@pytest.mark.asyncio
async def test_progressive_real_token_streaming_emits_multiple_tokens(test_app_context):
    client = test_app_context["client"]

    async with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "I have been experiencing headaches."},
    ) as resp:
        assert resp.status_code == 200
        raw_body = (await resp.aread()).decode("utf-8")

    token_events = [
        line for line in raw_body.splitlines() if line.startswith("event: token")
    ]
    # Real token streaming from ScriptedChatModel yields per-word chunks (well over 1 chunk)
    assert len(token_events) > 5
    assert "event: metadata" in raw_body
    assert "event: done" in raw_body


@pytest.mark.asyncio
async def test_stop_generation_cancels_stream_and_allows_next_turn(
    mcp_servers, monkeypatch
):
    data_dir = mcp_servers["data_dir"]
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MCP_SPECIALIST_URL", mcp_servers["specialist_url"])
    monkeypatch.setenv("MCP_GENERAL_URL", mcp_servers["general_url"])
    monkeypatch.setenv("ADMIN_SECRET_KEY", ADMIN_TEST_KEY)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "10000")

    slow_model = ScriptedChatModel(provider_tag="gemini", chunk_delay=0.06)
    llm_provider = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "k1"),
        fallback_spec=None,
        primary_model=slow_model,
        fallback_model=None,
    )
    app = create_app(settings=get_settings(), llm_provider_override=llm_provider)

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            session_id = "sess-stop-test-1"
            received_chunks: list[str] = []
            stopped_payload: dict | None = None

            async def _trigger_stop_after_tokens():
                # Wait until server-side StreamSessionManager has emitted >= 2 live tokens
                while True:
                    active = app.state.stream_manager._active.get(session_id)
                    if active and len(active.partial_parts) >= 2:
                        break
                    await asyncio.sleep(0.02)

                stop_res = await client.post(
                    "/api/chat/stop",
                    json={"session_id": session_id},
                )
                assert stop_res.status_code == 200
                # Repeated stop call must be safe and idempotent
                stop_res_2 = await client.post(
                    "/api/chat/stop",
                    json={"session_id": session_id},
                )
                assert stop_res_2.status_code == 200

            stopper = asyncio.create_task(_trigger_stop_after_tokens())
            try:
                async with client.stream(
                    "POST",
                    "/api/chat/stream",
                    json={"session_id": session_id, "message": "I have a headache."},
                ) as resp:
                    assert resp.status_code == 200
                    current_event = "message"
                    async for line in resp.aiter_lines():
                        if line.startswith("event:"):
                            current_event = line[6:].strip()
                        elif line.startswith("data:"):
                            payload = json.loads(line[5:].strip())
                            if current_event == "token" and payload.get("text"):
                                received_chunks.append(payload["text"])
                            elif current_event == "stopped":
                                stopped_payload = payload
            finally:
                await stopper

            assert stopped_payload is not None
            assert stopped_payload["status"] == "STOPPED"
            assert len(received_chunks) >= 2

            # Verify execution status is STOPPED and patient can immediately send another message
            status_res = await client.get(f"/api/chat/status/{session_id}")
            assert status_res.status_code == 200
            assert status_res.json()["status"] == "STOPPED"

            next_res = await client.post(
                "/api/chat",
                json={"session_id": session_id, "message": "I want to see available general physicians for headache."},
            )
            assert next_res.status_code == 200
            assert len(next_res.json()["doctors"]) > 1


@pytest.mark.asyncio
async def test_concurrent_same_session_generation_rejected_with_409(test_app_context):
    app = test_app_context["app"]
    client = test_app_context["client"]
    session_id = "sess-concurrent-guard"

    # Simulate an active generation lock for session_id
    gen = await app.state.stream_manager.start(session_id)
    try:
        res = await client.post(
            "/api/chat/stream",
            json={"session_id": session_id, "message": "I have a fever."},
        )
        assert res.status_code == 409
    finally:
        await app.state.stream_manager.finish(session_id, gen.generation_id, "COMPLETED")


@pytest.mark.asyncio
async def test_streaming_llm_failure_emits_fallback_or_releases_lock(
    mcp_servers, monkeypatch
):
    data_dir = mcp_servers["data_dir"]
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MCP_SPECIALIST_URL", mcp_servers["specialist_url"])
    monkeypatch.setenv("MCP_GENERAL_URL", mcp_servers["general_url"])
    monkeypatch.setenv("ADMIN_SECRET_KEY", ADMIN_TEST_KEY)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "10000")

    failing_model = ScriptedChatModel(
        fail_with=RuntimeError("Simulated LLM stream outage"), provider_tag="gemini"
    )
    llm_provider = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "k1"),
        fallback_spec=None,
        primary_model=failing_model,
        fallback_model=None,
    )
    app = create_app(settings=get_settings(), llm_provider_override=llm_provider)

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            session_id = "sess-stream-err"
            async with client.stream(
                "POST",
                "/api/chat/stream",
                json={"session_id": session_id, "message": "I have a headache."},
            ) as resp:
                assert resp.status_code == 200
                body = (await resp.aread()).decode("utf-8")

            # Safe deterministic intake fallback responds cleanly AND releases stream lock
            assert "event: done" in body or "event: error" in body
            status_res = await client.get(f"/api/chat/status/{session_id}")
            assert status_res.status_code == 200
            assert status_res.json()["status"] in {"COMPLETED", "FAILED", "IDLE"}
