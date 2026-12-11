"""Test Flow 10: SSE Chat Streaming & Built React SPA Serving (/ and /admin)."""

from __future__ import annotations

import json

import pytest


@pytest.mark.asyncio
async def test_sse_stream_and_spa_routes(test_app_context):
    client = test_app_context["client"]

    # 1. SSE chat stream emits status, token, metadata, and done events
    async with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "I have heart palpitations and want to see available cardiology doctors"},
    ) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        raw_body = (await resp.aread()).decode("utf-8")

    assert "event: status" in raw_body
    assert "event: token" in raw_body
    assert "event: metadata" in raw_body
    assert "event: done" in raw_body

    # Extract metadata JSON payload cleanly
    meta_line = next(
        line[5:].strip()
        for line in raw_body.splitlines()
        if line.startswith("data:") and '"speciality_or_issue"' in line
    )
    meta = json.loads(meta_line)
    assert meta["speciality_or_issue"] == "Cardiology"
    assert len(meta["doctors"]) == 25

    # 2. Built React SPA routes (/ and /admin) return 200 HTML
    root_res = await client.get("/")
    assert root_res.status_code == 200
    assert '<div id="root"></div>' in root_res.text

    admin_res = await client.get("/admin")
    assert admin_res.status_code == 200
    assert '<div id="root"></div>' in admin_res.text
