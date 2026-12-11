"""Audit Suite 17: Scale (1,000+ Doctors), Concurrency, Excel Fault Tolerance & MCP Failover."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import openpyxl
import pytest
from httpx import ASGITransport, AsyncClient

from backend.config import get_settings
from backend.main import create_app
from backend.mcp_client import MCPClientManager
from mcp_servers.general_excel_server import SHEET_NAME, ExcelRosterStore


def _valid_date(offset: int = 4) -> str:
    tz_name = get_settings().hospital_timezone
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=5, minutes=30)) if tz_name == "Asia/Kolkata" else UTC
    return (datetime.now(tz).date() + timedelta(days=offset)).isoformat()


@pytest.mark.asyncio
async def test_concurrent_double_booking_protection(test_app_context):
    client: AsyncClient = test_app_context["client"]
    admin_headers = test_app_context["admin_headers"]

    docs_res = await client.get(
        "/api/admin/doctors/specialists",
        params={"speciality_name": "Neurology"},
        headers=admin_headers,
    )
    assert docs_res.status_code == 200
    doctor_name = docs_res.json()["items"][0]["doctor_name"]
    target_date = _valid_date(6)

    async def attempt(i: int):
        return await client.post(
            "/api/appointments/book",
            json={
                "full_name": f"Race Patient {i}",
                "age": 30 + (i % 15),
                "gender": "Male",
                "phone": f"+91980000{i:04d}",
                "email": f"race{i}@example.com",
                "doctor_name": doctor_name,
                "speciality_or_issue": "Neurology",
                "care_type": "Specialised",
                "appointment_date": target_date,
                "appointment_time": "14:00",
                "symptoms_summary": "Recurring migraine",
            },
        )

    responses = await asyncio.gather(*(attempt(i) for i in range(20)))
    codes = [r.status_code for r in responses]
    assert codes.count(201) == 1
    assert codes.count(409) == 19

    # Slot availability must now show 14:00 as unavailable
    slots_res = await client.get(
        "/api/appointments/slots",
        params={"doctor_name": doctor_name, "appointment_date": target_date},
    )
    assert slots_res.status_code == 200
    slot_map = {s["time"]: s["available"] for s in slots_res.json()["slots"]}
    assert slot_map["14:00"] is False


def test_corrupted_excel_preserves_last_known_good_roster(tmp_path: Path):
    excel_path = tmp_path / "general_physicians.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    ws.append(["issue_name", "doctor_name"])
    ws.append(["Fever", "Dr. Last Good Physician, MD"])
    ws.append(["Headache", "Dr. Second Good Physician, MBBS"])
    wb.save(excel_path)

    store = ExcelRosterStore(excel_path)
    initial_docs = store.get_by_issue("Fever")
    assert any(d["doctor_name"] == "Dr. Last Good Physician, MD" for d in initial_docs["doctors"])
    assert store.health()["degraded"] is False

    # Corrupt the Excel file on disk
    excel_path.write_bytes(b"NOT_A_VALID_XLSX_ZIP_STREAM_CORRUPTED")
    changed = store.reload(force=False)
    assert changed is False

    health = store.health()
    assert health["status"] == "degraded"
    assert health["degraded"] is True
    assert health["total_general_physicians"] == 2

    # Live queries continue returning the preserved last-known-good physicians
    res = store.get_by_issue("Fever")
    assert len(res["doctors"]) == 1
    assert res["doctors"][0]["doctor_name"] == "Dr. Last Good Physician, MD"

    # Repair the file and verify clean recovery
    wb2 = openpyxl.Workbook()
    ws2 = wb2.active
    ws2.title = SHEET_NAME
    ws2.append(["issue_name", "doctor_name"])
    ws2.append(["Fever", "Dr. Recovered Physician, MD"])
    wb2.save(excel_path)

    reloaded = store.reload(force=True)
    assert reloaded is True
    assert store.health()["degraded"] is False
    recovered = store.get_by_issue("Fever")
    assert recovered["doctors"][0]["doctor_name"] == "Dr. Recovered Physician, MD"


@pytest.mark.asyncio
async def test_1000_plus_doctors_scale_and_pagination_latency(test_app_context):
    client: AsyncClient = test_app_context["client"]
    admin_headers = test_app_context["admin_headers"]
    data_dir: Path = test_app_context["data_dir"]

    # Insert 1,000 specialists into specialists.db and 250 into general_physicians.xlsx
    spec_db = data_dir / "specialists.db"
    conn = sqlite3.connect(spec_db)
    try:
        specialties = ["Cardiology", "Neurology", "Orthopedics", "Gastroenterology"]
        rows = [
            (specialties[i % 4], f"Dr. Scale Specialist {i:04d}, MD")
            for i in range(1000)
        ]
        conn.executemany(
            "INSERT INTO Specialist_Doctor_Mapping (speciality_name, doctor_name) VALUES (?, ?)",
            rows,
        )
        conn.commit()
    finally:
        conn.close()

    excel_path = data_dir / "general_physicians.xlsx"
    wb = openpyxl.load_workbook(excel_path)
    ws = wb[SHEET_NAME]
    for i in range(250):
        ws.append(["Fever", f"Dr. Scale GP {i:04d}, MBBS"])
    wb.save(excel_path)

    # Measure MCP query latency and Admin pagination latency under 1,250+ records
    mcp = test_app_context["mcp_client"]
    t0 = time.perf_counter()
    cardio = await mcp.get_specialists_and_guidance("Cardiology")
    spec_ms = (time.perf_counter() - t0) * 1000

    t1 = time.perf_counter()
    gp_res = await mcp.get_general_physicians("Fever")
    excel_ms = (time.perf_counter() - t1) * 1000

    t2 = time.perf_counter()
    adm_page = await client.get(
        "/api/admin/doctors/specialists",
        params={"page": 3, "page_size": 50},
        headers=admin_headers,
    )
    admin_ms = (time.perf_counter() - t2) * 1000

    print(
        f"\n[SCALE-BENCH] specialists=1100+ spec_mcp_ms={spec_ms:.1f}ms "
        f"excel_mcp_ms={excel_ms:.1f}ms admin_paginated_ms={admin_ms:.1f}ms"
    )
    assert len(cardio["doctors"]) >= 275
    assert len(gp_res["doctors"]) >= 250
    assert adm_page.status_code == 200
    assert adm_page.json()["total"] >= 1100
    assert len(adm_page.json()["items"]) == 50
    assert spec_ms < 1500
    assert excel_ms < 2000
    assert admin_ms < 1500


@pytest.mark.asyncio
async def test_mcp_outage_graceful_fallback_no_hallucinations(
    isolated_data_dir, scripted_llm, monkeypatch
):
    # Point both MCP URLs to unreachable local ports
    monkeypatch.setenv("DATA_DIR", str(isolated_data_dir))
    monkeypatch.setenv("MCP_SPECIALIST_URL", "http://127.0.0.1:59991/mcp")
    monkeypatch.setenv("MCP_GENERAL_URL", "http://127.0.0.1:59992/mcp")
    monkeypatch.setenv("ADMIN_SECRET_KEY", "test-key-outage")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1000")

    cfg = get_settings()
    llm_provider, _ = scripted_llm
    dead_mcp = MCPClientManager(
        specialist_url="http://127.0.0.1:59991/mcp",
        general_url="http://127.0.0.1:59992/mcp",
        call_timeout=1.0,
    )
    app = create_app(
        settings=cfg,
        llm_provider_override=llm_provider,
        mcp_client_override=dead_mcp,
    )

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            # Readiness returns 503 not_ready
            ready = await client.get("/api/ready")
            assert ready.status_code == 503
            assert ready.json()["status"] == "not_ready"

            # Chat returns graceful verified fallback with hospital care desk phone (NO HTTP 500)
            res = await client.post(
                "/api/chat",
                json={
                    "session_id": "sess-mcp-outage-1",
                    "message": "Show me available cardiology doctors for heart palpitations and high blood pressure",
                },
            )
            assert res.status_code == 200
            data = res.json()
            assert data["fallback_triggered"] is True
            assert data["doctors"] == []
            assert "4000-0100" in data["reply"]
