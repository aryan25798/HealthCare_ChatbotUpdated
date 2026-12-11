"""Test Flow 5: Unavailable MCP Server / Missing Doctor -> Verified Hospital Desk Fallback."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from backend.config import get_settings
from backend.main import create_app
from backend.mcp_client import MCPClientManager


@pytest.mark.asyncio
async def test_unreachable_mcp_specialist_returns_verified_fallback(
    isolated_data_dir, scripted_llm, monkeypatch
):
    monkeypatch.setenv("DATA_DIR", str(isolated_data_dir))
    monkeypatch.setenv("ADMIN_SECRET_KEY", "test-key")
    cfg = get_settings()
    llm_provider, _ = scripted_llm

    # Point MCPClientManager to dead local ports
    dead_mcp = MCPClientManager(
        specialist_url="http://127.0.0.1:19991/mcp",
        general_url="http://127.0.0.1:19992/mcp",
        call_timeout=1.0,
    )
    app = create_app(
        settings=cfg,
        llm_provider_override=llm_provider,
        mcp_client_override=dead_mcp,
    )

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            res = await client.post(
                "/api/chat",
                json={"message": "Show me available cardiology doctors for heart palpitations and high blood pressure"},
            )
            assert res.status_code == 200
            body = res.json()

            assert body["fallback_triggered"] is True
            assert body["doctors"] == []
            assert "Dr." not in body["reply"]  # Zero hallucinated doctor names
            assert cfg.hospital_desk_phone in body["reply"]
