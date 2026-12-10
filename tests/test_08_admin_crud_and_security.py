"""Test Flow 8: Protected Super-Admin CRUD, MCP Sync, CSV Export & Audit Trail."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import load_workbook


@pytest.mark.asyncio
async def test_admin_auth_guard_and_full_crud_with_mcp_sync(test_app_context):
    client = test_app_context["client"]
    headers = test_app_context["admin_headers"]
    data_dir: Path = test_app_context["data_dir"]

    # 1. Auth enforcement
    assert (await client.get("/api/admin/overview")).status_code == 401
    assert (
        await client.get("/api/admin/overview", headers={"X-Admin-Key": "wrong-key"})
    ).status_code == 401

    ov = await client.get("/api/admin/overview", headers=headers)
    assert ov.status_code == 200
    assert ov.json()["mcp_specialist"]["total_specialists"] == 100
    assert ov.json()["mcp_general"]["total_general_physicians"] == 100

    # 2. Patient CRUD
    p_create = await client.post(
        "/api/admin/patients",
        headers=headers,
        json={
            "full_name": "Suresh Iyer",
            "age": 52,
            "gender": "Male",
            "phone": "+919822233344",
            "email": "suresh.iyer@example.com",
            "blood_group": "B+",
        },
    )
    assert p_create.status_code == 201
    pid = p_create.json()["patient"]["patient_id"]

    p_upd = await client.put(
        f"/api/admin/patients/{pid}",
        headers=headers,
        json={"age": 53, "blood_group": "B-"},
    )
    assert p_upd.status_code == 200
    assert p_upd.json()["patient"]["age"] == 53

    # 3. Appointment CRUD (Create -> Reschedule -> Hard Delete)
    a_create = await client.post(
        "/api/admin/appointments",
        headers=headers,
        json={
            "patient_id": pid,
            "full_name": "Suresh Iyer",
            "age": 53,
            "gender": "Male",
            "phone": "+919822233344",
            "email": "suresh.iyer@example.com",
            "doctor_name": "Dr. Aarav Deshmukh, MD, DM (Cardiology)",
            "speciality_or_issue": "Cardiology",
            "care_type": "Specialised",
            "appointment_date": "2026-12-28",
            "appointment_time": "09:30",
            "symptoms_summary": "Routine follow-up",
        },
    )
    assert a_create.status_code == 201
    aid = a_create.json()["appointment"]["appointment_id"]

    a_upd = await client.put(
        f"/api/admin/appointments/{aid}",
        headers=headers,
        json={"appointment_time": "10:30", "status": "Rescheduled"},
    )
    assert a_upd.status_code == 200
    assert a_upd.json()["appointment"]["status"] == "Rescheduled"

    a_del = await client.delete(f"/api/admin/appointments/{aid}", headers=headers)
    assert a_del.status_code == 200

    p_del = await client.delete(f"/api/admin/patients/{pid}", headers=headers)
    assert p_del.status_code == 200

    # 4. Specialist SQL CRUD via MCP Server 1
    s_add = await client.post(
        "/api/admin/doctors/specialists",
        headers=headers,
        json={
            "speciality_name": "Cardiology",
            "doctor_name": "Dr. Admin Added Cardio, MD, DM",
        },
    )
    assert s_add.status_code == 201
    spec_id = s_add.json()["doctor"]["id"]

    s_upd = await client.put(
        f"/api/admin/doctors/specialists/{spec_id}",
        headers=headers,
        json={
            "speciality_name": "Cardiology",
            "doctor_name": "Dr. Admin Updated Cardio, MD, DM",
        },
    )
    assert s_upd.status_code == 200
    assert (await client.delete(f"/api/admin/doctors/specialists/{spec_id}", headers=headers)).status_code == 200

    # 5. Specialist Guidance update (3-4 steps) via MCP Server 1
    g_upd = await client.put(
        "/api/admin/doctors/guidance/Cardiology",
        headers=headers,
        json={
            "description": "1. Bring ECG report.\n2. List heart medications.\n3. Avoid caffeine 2 hours prior."
        },
    )
    assert g_upd.status_code == 200
    assert len(g_upd.json()["guidance"]["steps"]) == 3

    # 6. General Physician CRUD via MCP Server 2 + verify general_physicians.xlsx updated on disk
    g_add = await client.post(
        "/api/admin/doctors/general",
        headers=headers,
        json={"issue_name": "Fever", "doctor_name": "Dr. Excel Sync Test, MBBS"},
    )
    assert g_add.status_code == 201
    row_id = g_add.json()["doctor"]["id"]

    wb = load_workbook(data_dir / "general_physicians.xlsx", read_only=True)
    ws = wb["General_Issue_Doctor_Mapping"]
    all_names = [r[1] for r in ws.iter_rows(min_row=2, values_only=True) if r and len(r) > 1]
    wb.close()
    assert "Dr. Excel Sync Test, MBBS" in all_names

    assert (await client.delete(f"/api/admin/doctors/general/{row_id}", headers=headers)).status_code == 200

    # 7. AI logs CSV export & admin audit trail
    await client.post("/api/chat", json={"message": "Hello hospital"})
    csv_res = await client.get("/api/admin/logs/export.csv", headers=headers)
    assert csv_res.status_code == 200
    assert "log_id,session_id" in csv_res.text

    aud_res = await client.get("/api/admin/audit-trail", headers=headers)
    assert aud_res.status_code == 200
    assert aud_res.json()["total"] >= 5
