"""Audit Suite 18: Token/Cost Efficiency, Telemetry & Concurrent API Load Benchmarks."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from httpx import AsyncClient

from backend.agents.agent1_orchestrator import _CLINICAL_ASSESSMENT_PROMPT
from backend.config import get_settings


def _valid_date(offset: int = 3) -> str:
    tz_name = get_settings().hospital_timezone
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(hours=5, minutes=30)) if tz_name == "Asia/Kolkata" else UTC
    return (datetime.now(tz).date() + timedelta(days=offset)).isoformat()


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int((pct / 100.0) * len(sorted_vals) - 0.0001)))
    return sorted_vals[idx]


@pytest.mark.asyncio
async def test_greeting_fastpath_skips_structured_llm_and_compact_prompt(test_app_context):
    client: AsyncClient = test_app_context["client"]
    llm_model = test_app_context["llm_model"]
    llm_model.calls.clear()

    assert len(_CLINICAL_ASSESSMENT_PROMPT) < 2650

    r = await client.post(
        "/api/chat",
        json={"session_id": "sess-greeting-fastpath", "message": "hello"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["mcp_server_used"] == "none"
    assert data["intent"] == "Non-medical"

    # Greeting fast-path MUST invoke ZERO structured ClinicalAssessment LLM calls
    structured_calls = [c for c in llm_model.calls if c["kind"] == "structured"]
    text_calls = [c for c in llm_model.calls if c["kind"] == "text"]
    assert len(structured_calls) == 0
    assert len(text_calls) == 1


@pytest.mark.asyncio
async def test_admin_overview_granular_token_cost_telemetry(test_app_context):
    client: AsyncClient = test_app_context["client"]
    admin_headers = test_app_context["admin_headers"]

    # Scenario 1: Fresh greeting
    r1 = await client.post(
        "/api/chat",
        json={"session_id": "sess-telemetry-1", "message": "hi"},
    )
    assert r1.status_code == 200

    # Scenario 2: Specialist discovery + booking
    r2 = await client.post(
        "/api/chat",
        json={
            "session_id": "sess-telemetry-2",
            "message": "Show me available cardiology doctors for heart palpitations and high blood pressure",
        },
    )
    assert r2.status_code == 200
    docs = r2.json()["doctors"]
    assert len(docs) >= 1

    book = await client.post(
        "/api/appointments/book",
        json={
            "full_name": "Telemetry Patient",
            "age": 41,
            "gender": "Female",
            "phone": "+919876511223",
            "email": "telemetry@example.com",
            "doctor_name": docs[0]["doctor_name"],
            "speciality_or_issue": "Cardiology",
            "care_type": "Specialised",
            "appointment_date": _valid_date(7),
            "appointment_time": "10:30",
            "symptoms_summary": "Palpitations",
        },
    )
    assert book.status_code == 201

    # Scenario 3: Emergency fast-path (0 LLM tokens)
    r3 = await client.post(
        "/api/chat",
        json={
            "session_id": "sess-telemetry-3",
            "message": "I am having severe crushing chest pain radiating to my left arm and difficulty breathing.",
        },
    )
    assert r3.status_code == 200
    assert r3.json()["emergency_flag"] is True

    ov = await client.get("/api/admin/overview", headers=admin_headers)
    assert ov.status_code == 200
    metrics = ov.json()

    # DEFECT-008 granular telemetry verification
    assert metrics["total_ai_interactions"] >= 3
    assert metrics["total_ai_conversations"] >= 3
    assert metrics["total_prompt_tokens"] >= 35
    assert metrics["total_completion_tokens"] >= 25
    assert metrics["avg_tokens_per_conversation"] > 0
    assert metrics["avg_calls_per_conversation"] >= 1.0
    assert "cost_per_conversation_usd" in metrics
    assert "cost_per_appointment_usd" in metrics
    assert isinstance(metrics["model_distribution"], dict)
    assert isinstance(metrics["mcp_invocation_counts"], dict)
    print(f"\n[TELEMETRY-BENCH] overview={metrics}")


@pytest.mark.asyncio
async def test_concurrent_api_load_benchmark_p50_p95_p99(test_app_context):
    client: AsyncClient = test_app_context["client"]
    admin_headers = test_app_context["admin_headers"]

    docs_res = await client.get(
        "/api/admin/doctors/specialists",
        params={"speciality_name": "Cardiology"},
        headers=admin_headers,
    )
    doctor_name = docs_res.json()["items"][0]["doctor_name"]
    target_date = _valid_date(8)

    async def _run_batch(label: str, total: int, concurrency: int, coro_fn):
        sem = asyncio.Semaphore(concurrency)
        latencies: list[float] = []
        errors: list[int] = []

        async def _one(i: int):
            async with sem:
                t0 = time.perf_counter()
                code = await coro_fn(i)
                latencies.append((time.perf_counter() - t0) * 1000)
                if code >= 400:
                    errors.append(code)

        t_start = time.perf_counter()
        await asyncio.gather(*(_one(i) for i in range(total)))
        elapsed = time.perf_counter() - t_start
        latencies.sort()
        summary = {
            "label": label,
            "total": total,
            "concurrency": concurrency,
            "errors": len(errors),
            "rps": round(total / elapsed, 1) if elapsed > 0 else 0.0,
            "p50_ms": round(_percentile(latencies, 50), 2),
            "p95_ms": round(_percentile(latencies, 95), 2),
            "p99_ms": round(_percentile(latencies, 99), 2),
            "max_ms": round(max(latencies), 2) if latencies else 0.0,
        }
        print(f"\n[LOAD-BENCH] {summary}")
        assert len(errors) == 0
        return summary

    h_sum = await _run_batch(
        "health_100x20",
        100,
        20,
        lambda i: client.get("/api/health").then(lambda r: r.status_code)
        if False
        else _status(client.get("/api/health")),
    )
    s_sum = await _run_batch(
        "slots_60x10",
        60,
        10,
        lambda i: _status(
            client.get(
                "/api/appointments/slots",
                params={"doctor_name": doctor_name, "appointment_date": target_date},
            )
        ),
    )
    c_sum = await _run_batch(
        "chat_40x10",
        40,
        10,
        lambda i: _status(
            client.post(
                "/api/chat",
                json={
                    "session_id": f"sess-load-{i}",
                    "message": "hello" if i % 2 == 0 else "What are hospital visiting hours?",
                },
            )
        ),
    )

    assert h_sum["p95_ms"] < 500
    assert s_sum["p95_ms"] < 1000
    assert c_sum["p95_ms"] < 6000


async def _status(coro) -> int:
    resp = await coro
    return resp.status_code
