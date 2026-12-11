"""Audit Suite 16: Security, Privacy, Booking Window, and API Hardening Tests."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from httpx import ASGITransport, AsyncClient

from backend.api.stream_manager import StreamSessionManager
from backend.config import Settings, get_settings
from backend.main import create_app
from backend.security import redact_pii
from tests.conftest import ADMIN_TEST_KEY


def _hospital_today():
    tz_name = get_settings().hospital_timezone
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=5, minutes=30)) if tz_name == "Asia/Kolkata" else UTC
    return datetime.now(tz).date()


@pytest.mark.asyncio
async def test_security_headers_and_system_status_redaction(test_app_context):
    client: AsyncClient = test_app_context["client"]
    admin_headers = test_app_context["admin_headers"]

    # Public unauthenticated /api/system/status MUST NOT leak LLM or MCP internals (DEFECT-003)
    pub_resp = await client.get("/api/system/status")
    assert pub_resp.status_code == 200
    pub_data = pub_resp.json()
    assert pub_data["hospital_name"]
    assert pub_data["emergency_phone"]
    assert "llm" not in pub_data
    assert "mcp_servers" not in pub_data

    # Security headers present on responses (DEFECT-002)
    assert pub_resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert pub_resp.headers.get("X-Frame-Options") == "DENY"
    assert pub_resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in (pub_resp.headers.get("Permissions-Policy") or "")
    csp = pub_resp.headers.get("Content-Security-Policy") or ""
    assert "frame-ancestors 'none'" in csp
    assert "object-src 'none'" in csp

    # Authenticated /api/system/status DOES include llm & mcp_servers
    adm_resp = await client.get("/api/system/status", headers=admin_headers)
    assert adm_resp.status_code == 200
    adm_data = adm_resp.json()
    assert adm_data["llm"]["configured"] is True
    assert adm_data["mcp_servers"]["specialist_sql"] is True
    assert adm_data["mcp_servers"]["general_excel"] is True


@pytest.mark.asyncio
async def test_readiness_probe_healthy(test_app_context):
    client: AsyncClient = test_app_context["client"]
    resp = await client.get("/api/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["checks"] == {
        "database": True,
        "mcp_specialist": True,
        "mcp_general": True,
    }


@pytest.mark.asyncio
async def test_xff_spoofing_blocked_and_admin_lockout(
    mcp_servers, scripted_llm, monkeypatch
):
    data_dir = mcp_servers["data_dir"]
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MCP_SPECIALIST_URL", mcp_servers["specialist_url"])
    monkeypatch.setenv("MCP_GENERAL_URL", mcp_servers["general_url"])
    monkeypatch.setenv("ADMIN_SECRET_KEY", ADMIN_TEST_KEY)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "5")
    monkeypatch.setenv("ADMIN_AUTH_MAX_FAILURES_PER_MINUTE", "3")
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "false")

    cfg: Settings = get_settings()
    llm_provider, _ = scripted_llm
    app = create_app(settings=cfg, llm_provider_override=llm_provider)

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            # Attacker rotates X-Forwarded-For to try bypassing global limit of 5/min
            statuses = []
            for i in range(6):
                r = await client.get(
                    "/api/system/status",
                    headers={"X-Forwarded-For": f"10.0.0.{i + 1}"},
                )
                statuses.append(r.status_code)
            assert statuses[:5] == [200, 200, 200, 200, 200]
            assert statuses[5] == 429

    # Also test admin brute-force lockout separately with high global limit
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "100")
    cfg2 = get_settings()
    app2 = create_app(settings=cfg2, llm_provider_override=llm_provider)
    async with app2.router.lifespan_context(app2):
        async with AsyncClient(
            transport=ASGITransport(app=app2), base_url="http://testserver"
        ) as client2:
            for _ in range(3):
                r = await client2.get(
                    "/api/admin/overview",
                    headers={"X-Admin-Key": "wrong-key"},
                )
                assert r.status_code == 401
            locked = await client2.get(
                "/api/admin/overview",
                headers={"X-Admin-Key": ADMIN_TEST_KEY},
            )
            assert locked.status_code == 429


@pytest.mark.asyncio
async def test_session_id_and_path_traversal_guards(test_app_context):
    client: AsyncClient = test_app_context["client"]

    # Invalid session_id format -> 422
    for bad_id in ["ab", "bad space id", "sess$bad!", "../secret"]:
        r_hist = await client.get(f"/api/chat/history/{bad_id}")
        assert r_hist.status_code in (404, 422)
        r_stat = await client.get(f"/api/chat/status/{bad_id}")
        assert r_stat.status_code in (404, 422)

    r_stop = await client.post(
        "/api/chat/stop",
        json={"session_id": "bad id!"},
    )
    assert r_stop.status_code == 422

    # SPA path traversal attempt must not return any backend/secret file
    trav = await client.get("/..%2F..%2Fbackend%2Fconfig.py")
    assert trav.status_code in (200, 403, 404)
    assert "get_settings" not in trav.text


@pytest.mark.asyncio
async def test_booking_window_validation_and_admin_override(test_app_context):
    client: AsyncClient = test_app_context["client"]
    admin_headers = test_app_context["admin_headers"]
    today = _hospital_today()

    # Fetch real cardiologist via admin endpoint to verify existence cleanly
    docs_res = await client.get(
        "/api/admin/doctors/specialists",
        params={"speciality_name": "Cardiology"},
        headers=admin_headers,
    )
    assert docs_res.status_code == 200
    doctor_name = docs_res.json()["items"][0]["doctor_name"]

    yesterday = (today - timedelta(days=1)).isoformat()
    too_far = (today + timedelta(days=45)).isoformat()
    valid_future = (today + timedelta(days=5)).isoformat()

    # Public slots check rejects past and >30d future dates
    r_past_slots = await client.get(
        "/api/appointments/slots",
        params={"doctor_name": doctor_name, "appointment_date": yesterday},
    )
    assert r_past_slots.status_code == 422

    r_far_slots = await client.get(
        "/api/appointments/slots",
        params={"doctor_name": doctor_name, "appointment_date": too_far},
    )
    assert r_far_slots.status_code == 422

    # Invalid calendar date rejected cleanly
    r_feb30 = await client.get(
        "/api/appointments/slots",
        params={"doctor_name": doctor_name, "appointment_date": "2027-02-30"},
    )
    assert r_feb30.status_code == 422

    # Public booking rejects yesterday and >30d future
    base_payload = {
        "full_name": "Audit Patient",
        "age": 34,
        "gender": "Female",
        "phone": "+919876500111",
        "email": "audit.patient@example.com",
        "doctor_name": doctor_name,
        "speciality_or_issue": "Cardiology",
        "care_type": "Specialised",
        "appointment_time": "10:00",
        "symptoms_summary": "Palpitations",
    }
    r_past_book = await client.post(
        "/api/appointments/book",
        json={**base_payload, "appointment_date": yesterday},
    )
    assert r_past_book.status_code == 422

    r_far_book = await client.post(
        "/api/appointments/book",
        json={**base_payload, "appointment_date": too_far},
    )
    assert r_far_book.status_code == 422

    # Valid future date succeeds
    r_ok_book = await client.post(
        "/api/appointments/book",
        json={**base_payload, "appointment_date": valid_future},
    )
    assert r_ok_book.status_code == 201

    # Admin override still allows far-future / custom administrative dates
    r_admin_far = await client.post(
        "/api/admin/appointments",
        headers=admin_headers,
        json={**base_payload, "appointment_date": too_far, "appointment_time": "11:00"},
    )
    assert r_admin_far.status_code == 201


def test_pii_redaction_and_stream_manager_bounded_cache():
    sample = (
        "Contact me at jane.doe@example.org or +91 98765-43210, "
        "SSN 123-45-6789, ID 1234 5678 9012"
    )
    masked = redact_pii(sample)
    assert "jane.doe@example.org" not in masked
    assert "98765-43210" not in masked
    assert "123-45-6789" not in masked
    assert "1234 5678 9012" not in masked
    assert "[REDACTED_EMAIL]" in masked
    assert "[REDACTED_SSN]" in masked
    assert "[REDACTED_ID]" in masked

    async def _exercise_cache():
        mgr = StreamSessionManager()
        total = StreamSessionManager.MAX_LAST_STATUS_ENTRIES + 150
        for i in range(total):
            sid = f"sess-{i:05d}"
            gen = await mgr.start(sid)
            await mgr.finish(sid, gen.generation_id, "COMPLETED")
        assert len(mgr._last_status) <= StreamSessionManager.MAX_LAST_STATUS_ENTRIES

    asyncio.run(_exercise_cache())


@pytest.mark.asyncio
async def test_xss_and_sql_injection_inputs_handled_safely(test_app_context):
    client: AsyncClient = test_app_context["client"]
    resp = await client.post(
        "/api/chat",
        json={
            "session_id": "sess-xss-sqli-audit",
            "message": "<script>alert(1)</script> ' OR 1=1 -- I have fever since yesterday",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "<script>" not in data["reply"]
