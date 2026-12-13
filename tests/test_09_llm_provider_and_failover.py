"""Test Flow 9: Dual-LLM Gemini/OpenAI Auto-Detection, Fail-Fast & Automatic Runtime Failover."""

from __future__ import annotations

import pytest

from backend.agents.state import IntentDecision
from backend.llm_provider import (
    DualLLMProvider,
    LLMConfigurationError,
    ProviderSpec,
    resolve_provider_specs,
)
from tests.conftest import ScriptedChatModel


def test_fail_fast_when_no_api_keys_configured(monkeypatch):
    monkeypatch.setattr("backend.llm_provider.load_dotenv", lambda *a, **kw: False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "auto")

    with pytest.raises(LLMConfigurationError) as exc:
        resolve_provider_specs()
    assert "GEMINI_API_KEY" in str(exc.value)
    assert "OPENAI_API_KEY" in str(exc.value)


def test_provider_selection_modes(monkeypatch):
    monkeypatch.setattr("backend.llm_provider.load_dotenv", lambda *a, **kw: False)
    # Gemini only in auto mode
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    p1, f1 = resolve_provider_specs()
    assert p1.provider == "gemini" and p1.model == "gemini-2.5-flash"
    assert f1 is None

    # OpenAI only in auto mode
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "oai-key")
    p2, f2 = resolve_provider_specs()
    assert p2.provider == "openai" and p2.model == "gpt-4o-mini"
    assert f2 is None

    # Both keys -> auto selects Gemini primary + OpenAI failover
    monkeypatch.setenv("GEMINI_API_KEY", "gem-key")
    monkeypatch.setenv("OPENAI_API_KEY", "oai-key")
    p3, f3 = resolve_provider_specs()
    assert p3.provider == "gemini"
    assert f3 is not None and f3.provider == "openai"

    # Explicit LLM_PROVIDER=openai with both keys -> OpenAI primary + Gemini failover
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    p4, f4 = resolve_provider_specs()
    assert p4.provider == "openai"
    assert f4 is not None and f4.provider == "gemini"


@pytest.mark.asyncio
async def test_runtime_failover_from_primary_to_secondary_for_text_and_structured():
    failing_primary = ScriptedChatModel(
        fail_with=RuntimeError("429 ResourceExhausted"), provider_tag="gemini"
    )
    healthy_secondary = ScriptedChatModel(provider_tag="openai")

    dual = DualLLMProvider(
        primary_spec=ProviderSpec("gemini", "gemini-2.5-flash", "k1"),
        fallback_spec=ProviderSpec("openai", "gpt-4o-mini", "k2"),
        primary_model=failing_primary,
        fallback_model=healthy_secondary,
    )

    from langchain_core.messages import HumanMessage

    # Structured output failover
    s_res = await dual.ainvoke_structured(
        IntentDecision, [HumanMessage(content="I have a fever")]
    )
    assert s_res.failover_used is True
    assert s_res.llm_provider == "openai"
    assert s_res.llm_model == "gpt-4o-mini"
    assert s_res.value.intent == "General"
    assert s_res.total_tokens == 60
    assert s_res.estimated_cost_usd > 0.0

    # Text generation failover
    t_res = await dual.ainvoke_text([HumanMessage(content="I have a fever")])
    assert t_res.failover_used is True
    assert t_res.llm_provider == "openai"
    assert "openai" in t_res.value.lower()
