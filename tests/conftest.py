"""Shared pytest fixtures: isolated temp DATA_DIR, real MCP Server 1 & 2, and scripted LLM."""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel

from backend.agents.state import (
    GeneralIssueDecision,
    IntakeExtraction,
    IntentDecision,
    SpecialistDecision,
)
from backend.config import Settings, get_settings
from backend.llm_provider import DualLLMProvider, ProviderSpec
from backend.main import create_app
from backend.mcp_client import MCPClientManager
from scripts.seed_hospital_data import seed_all

ADMIN_TEST_KEY = "super-secret-hospital-admin-key-2026"


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class ScriptedChatModel:
    """Deterministic LangChain-compatible chat model supporting `with_structured_output` & `ainvoke`."""

    def __init__(self, *, fail_with: Exception | None = None, provider_tag: str = "gemini") -> None:
        self.fail_with = fail_with
        self.provider_tag = provider_tag
        self.calls: list[dict[str, Any]] = []

    def with_structured_output(self, schema: type[BaseModel], include_raw: bool = True) -> Runnable:
        model = self

        async def _run(messages: Any) -> dict[str, Any]:
            if model.fail_with is not None:
                raise model.fail_with
            last_text = str(messages[-1].content) if messages else ""
            sys_text = str(messages[0].content) if messages else ""
            model.calls.append({"kind": "structured", "schema": schema.__name__, "input": last_text})
            parsed = model._decide(schema, last_text, sys_text)
            raw = AIMessage(
                content=parsed.model_dump_json(),
                usage_metadata={"input_tokens": 42, "output_tokens": 18, "total_tokens": 60},
            )
            return {"raw": raw, "parsed": parsed, "parsing_error": None} if include_raw else parsed

        return RunnableLambda(_run)

    async def ainvoke(self, messages: Any, config: Any = None) -> AIMessage:
        if self.fail_with is not None:
            raise self.fail_with
        last_text = str(messages[-1].content) if messages else ""
        model_tag = self.provider_tag
        self.calls.append({"kind": "text", "input": last_text})
        if "Non-medical" in last_text or "visiting hours" in last_text.lower() or "hello" in last_text.lower():
            content = (
                "Hello! Welcome to Aegis Multi-Specialty Hospital. Visiting hours are 10:00 AM to 8:00 PM daily, "
                "and I can help connect you with our General Physicians or Specialists whenever needed."
            )
        else:
            content = (
                f"Thank you for sharing your symptoms ({model_tag} triage assistant). "
                "While I cannot diagnose conditions or prescribe medication, I can help prepare you for a consultation. "
                "How long have you noticed these symptoms, and are they constant or intermittent?"
            )
        return AIMessage(
            content=content,
            usage_metadata={"input_tokens": 35, "output_tokens": 25, "total_tokens": 60},
        )

    def __or__(self, other: Any) -> Runnable:
        return RunnableLambda(self.ainvoke) | other

    def _decide(self, schema: type[BaseModel], text: str, sys_text: str) -> BaseModel:
        low = text.lower()
        if schema is IntentDecision:
            if any(k in low for k in ("visiting hours", "hello", "hi there", "parking", "billing")):
                return IntentDecision(intent="Non-medical", symptom_summary="", reason="Administrative/greeting")
            if "reroute" in sys_text.lower() or "reclassify" in sys_text.lower():
                return IntentDecision(intent="Specialised", symptom_summary=text, reason="Rerouted to specialist")
            if any(
                k in low
                for k in (
                    "palpitation",
                    "cardi",
                    "migraine",
                    "numbness",
                    "tingling",
                    "seizure",
                    "knee",
                    "back pain",
                    "fracture",
                    "ortho",
                    "abdominal",
                    "gastro",
                    "ulcer",
                    "blurred vision",
                )
            ):
                return IntentDecision(intent="Specialised", symptom_summary=text, reason="Specialist symptom")
            return IntentDecision(intent="General", symptom_summary=text, reason="Primary care symptom")

        if schema is SpecialistDecision:
            if any(k in low for k in ("heart", "palpitation", "cardiac", "blood pressure")):
                return SpecialistDecision(speciality="Cardiology")
            if any(k in low for k in ("migraine", "numb", "tingling", "nerve", "vision", "neuro", "vertigo")):
                return SpecialistDecision(speciality="Neurology")
            if any(k in low for k in ("knee", "bone", "joint", "back", "spine", "fracture", "ortho")):
                return SpecialistDecision(speciality="Orthopedics")
            return SpecialistDecision(speciality="Gastroenterology")

        if schema is GeneralIssueDecision:
            if "fever" in low:
                return GeneralIssueDecision(issue_query="Fever")
            if "headache" in low:
                return GeneralIssueDecision(issue_query="Headache")
            if "cold" in low:
                return GeneralIssueDecision(issue_query="Common Cold")
            if "cough" in low:
                return GeneralIssueDecision(issue_query="Cough")
            if "throat" in low:
                return GeneralIssueDecision(issue_query="Sore Throat")
            if "unknown" in low or "blurred vision" in low or "earache" in low or "mystery" in low:
                return GeneralIssueDecision(issue_query=text)
            return GeneralIssueDecision(issue_query=text)

        if schema is IntakeExtraction:
            return IntakeExtraction()

        raise ValueError(f"Unsupported schema: {schema}")


@pytest.fixture()
def isolated_data_dir(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    seed_all(data_dir)
    return data_dir


@pytest_asyncio.fixture()
async def mcp_servers(isolated_data_dir: Path):
    """Launch real MCP Server 1 & MCP Server 2 over Streamable HTTP on free local ports."""
    p1_port = _get_free_port()
    p2_port = _get_free_port()

    proc1 = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "mcp_servers.specialist_sql_server",
            "--host",
            "127.0.0.1",
            "--port",
            str(p1_port),
            "--data-dir",
            str(isolated_data_dir),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    proc2 = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "mcp_servers.general_excel_server",
            "--host",
            "127.0.0.1",
            "--port",
            str(p2_port),
            "--data-dir",
            str(isolated_data_dir),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    spec_url = f"http://127.0.0.1:{p1_port}/mcp"
    gen_url = f"http://127.0.0.1:{p2_port}/mcp"
    client = MCPClientManager(spec_url, gen_url, call_timeout=5.0)

    for _ in range(40):
        try:
            await client.specialist_health()
            await client.general_health()
            break
        except Exception:
            await asyncio.sleep(0.2)
    else:
        proc1.terminate()
        proc2.terminate()
        raise RuntimeError("Test MCP servers failed to start in time.")

    try:
        yield {
            "data_dir": isolated_data_dir,
            "specialist_url": spec_url,
            "general_url": gen_url,
            "client": client,
        }
    finally:
        proc1.terminate()
        proc2.terminate()
        proc1.wait(timeout=5)
        proc2.wait(timeout=5)


@pytest.fixture()
def scripted_llm() -> tuple[DualLLMProvider, ScriptedChatModel]:
    model = ScriptedChatModel(provider_tag="gemini")
    provider = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "test-key"),
        fallback_spec=None,
        primary_model=model,
        fallback_model=None,
    )
    return (provider, model)


@pytest_asyncio.fixture()
async def test_app_context(
    mcp_servers: dict[str, Any],
    scripted_llm: tuple[DualLLMProvider, ScriptedChatModel],
    monkeypatch: pytest.MonkeyPatch,
):
    data_dir: Path = mcp_servers["data_dir"]
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("MCP_SPECIALIST_URL", mcp_servers["specialist_url"])
    monkeypatch.setenv("MCP_GENERAL_URL", mcp_servers["general_url"])
    monkeypatch.setenv("ADMIN_SECRET_KEY", ADMIN_TEST_KEY)
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "10000")

    cfg: Settings = get_settings()
    llm_provider, llm_model = scripted_llm
    app = create_app(settings=cfg, llm_provider_override=llm_provider)

    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            yield {
                "app": app,
                "client": client,
                "data_dir": data_dir,
                "llm_model": llm_model,
                "llm_provider": llm_provider,
                "mcp_client": app.state.mcp_client,
                "admin_headers": {"X-Admin-Key": ADMIN_TEST_KEY},
            }
