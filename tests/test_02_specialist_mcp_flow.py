"""Test Flow 2: Specialised Multi-Doctor Retrieval via MCP Server 1 + AST Isolation Enforcement."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest


def test_strict_mcp_isolation_no_direct_db_or_excel_imports():
    """Enforce that backend/agents/* and backend/api/* NEVER import sqlite3, pandas, or openpyxl."""
    forbidden = {"sqlite3", "pandas", "openpyxl"}
    root = Path(__file__).resolve().parent.parent
    target_dirs = [root / "backend" / "agents", root / "backend" / "api"]

    violations: list[str] = []
    for directory in target_dirs:
        for py_file in directory.rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top in forbidden:
                            violations.append(f"{py_file.name}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    if top in forbidden:
                        violations.append(f"{py_file.name}: from {node.module}")
    assert not violations, f"Strict MCP isolation violated: {violations}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "prompt,expected_speciality",
    [
        ("I have heart palpitations and high blood pressure", "Cardiology"),
        ("Frequent migraines and tingling numbness in my hands", "Neurology"),
        ("Persistent knee joint pain and lower back stiffness", "Orthopedics"),
        ("Ongoing abdominal pain and severe acid reflux", "Gastroenterology"),
    ],
)
async def test_specialist_returns_all_25_doctors_and_guidance(
    test_app_context, prompt: str, expected_speciality: str
):
    client = test_app_context["client"]
    # Turn 1: initial symptom complaint asks follow-up or proceeds if rich details exist
    res1 = await client.post("/api/chat", json={"message": prompt})
    assert res1.status_code == 200
    b1 = res1.json()
    session_id = b1["session_id"]

    if b1["response_type"] == "clarification":
        assert b1["doctors"] == []
        res = await client.post(
            "/api/chat",
            json={
                "session_id": session_id,
                "message": "It started 3 days ago, feels moderate, and is intermittent.",
            },
        )
        assert res.status_code == 200
        body = res.json()
    else:
        body = b1

    assert body["emergency_flag"] is False
    assert body["intent"] == "Specialised"
    assert body["care_type"] == "Specialised"
    assert body["speciality_or_issue"] == expected_speciality
    assert body["mcp_server_used"] == "mcp_specialist_sql"
    # Must return ALL 25 doctors, never truncated to 1
    assert len(body["doctors"]) == 25
    assert 3 <= len(body["guidance_steps"]) <= 4
    # Must not diagnose or prescribe
    assert "Specialist_Doctor_Mapping" not in body["reply"]
    assert "speciality_name" not in body["reply"]
