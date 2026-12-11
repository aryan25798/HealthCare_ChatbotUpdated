"""Test Flow 3: General Physician Excel Retrieval & Live File Hot-Reload via MCP Server 2."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from openpyxl import load_workbook


@pytest.mark.asyncio
async def test_general_excel_returns_all_doctors_and_hot_reloads(test_app_context):
    client = test_app_context["client"]
    data_dir: Path = test_app_context["data_dir"]

    # 1. Turn 1 reports Fever -> asks follow-up; Turn 2 answers details -> returns all 10 General Physicians
    t1 = await client.post("/api/chat", json={"message": "I have had a mild fever since morning"})
    assert t1.status_code == 200
    session_id = t1.json()["session_id"]

    res = await client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "I also feel fatigue and chills, constant since morning."},
    )
    assert res.status_code == 200
    body = res.json()

    assert body["intent"] == "General"
    assert body["care_type"] == "General"
    assert body["speciality_or_issue"] == "Fever"
    assert body["mcp_server_used"] == "mcp_general_excel"
    assert len(body["doctors"]) == 10

    # 2. Externally modify general_physicians.xlsx on disk (simulate admin editing Excel directly)
    xlsx_path = data_dir / "general_physicians.xlsx"
    wb = load_workbook(xlsx_path)
    ws = wb["General_Issue_Doctor_Mapping"]
    new_doc = "Dr. Live Watcher MD, MBBS"
    ws.append(["Fever", new_doc])
    wb.save(xlsx_path)
    wb.close()

    await asyncio.sleep(0.35)

    # 3. Query again without restarting MCP Server 2 -> must return 11 doctors including new_doc
    res2 = await client.post(
        "/api/chat",
        json={"session_id": session_id, "message": "Please show available doctors for fever now"},
    )
    assert res2.status_code == 200
    body2 = res2.json()
    names = [d["doctor_name"] for d in body2["doctors"]]
    assert len(names) == 11
    assert new_doc in names
