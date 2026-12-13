"""Dual-Provider LLM Factory supporting Google Gemini & OpenAI with automatic failover."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, TypeVar

from dotenv import load_dotenv
from langchain_core.messages import BaseMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel, SecretStr

T = TypeVar("T", bound=BaseModel)

# Pricing per 1M tokens (USD). Gemini 2.5 Flash on Google AI Studio Free Tier = $0.00.
_MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-2.5-flash": (0.0, 0.0),
    "gemini-2.0-flash": (0.0, 0.0),
    "gemini-1.5-flash": (0.0, 0.0),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
}


class LLMConfigurationError(RuntimeError):
    """Raised at startup when required LLM API keys or provider config are missing/invalid."""


@dataclass(frozen=True)
class ProviderSpec:
    """Resolved provider identity and model."""

    provider: str  # "gemini" | "openai"
    model: str
    api_key: str


@dataclass
class LLMCallResult:
    """Normalized LLM output + accurate token, cost, and latency telemetry."""

    value: Any
    llm_provider: str
    llm_model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    latency_ms: int
    failover_used: bool = False


def estimate_cost_usd(
    provider: str, model: str, prompt_tokens: int, completion_tokens: int
) -> float:
    """Estimate USD cost for a single LLM invocation."""
    if provider == "gemini":
        return 0.0
    in_rate, out_rate = _MODEL_PRICING_PER_1M.get(model, (0.15, 0.60))
    cost = (prompt_tokens / 1_000_000.0) * in_rate + (
        completion_tokens / 1_000_000.0
    ) * out_rate
    return round(cost, 6)


def _extract_tokens(msg: Any) -> tuple[int, int, int]:
    """Extract (prompt_tokens, completion_tokens, total_tokens) from LangChain responses."""
    if msg is None:
        return (0, 0, 0)
    usage = getattr(msg, "usage_metadata", None)
    if isinstance(usage, dict):
        inp = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
        out = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
        tot = int(usage.get("total_tokens") or (inp + out))
        return (inp, out, tot)

    resp_meta = getattr(msg, "response_metadata", None) or {}
    if isinstance(resp_meta, dict):
        tok = resp_meta.get("token_usage") or resp_meta.get("usage") or {}
        if isinstance(tok, dict):
            inp = int(tok.get("prompt_tokens") or tok.get("input_tokens") or 0)
            out = int(tok.get("completion_tokens") or tok.get("output_tokens") or 0)
            tot = int(tok.get("total_tokens") or (inp + out))
            return (inp, out, tot)
    return (0, 0, 0)


def _extract_chunk_text(chunk: Any) -> str:
    """Normalize text delta from LangChain AIMessageChunk across Gemini and OpenAI."""
    if chunk is None:
        return ""
    content = getattr(chunk, "content", chunk)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                txt = part.get("text")
                if txt:
                    parts.append(str(txt))
            elif part:
                parts.append(str(part))
        return "".join(parts)
    return str(content) if content else ""


def resolve_provider_specs() -> tuple[ProviderSpec, ProviderSpec | None]:
    """Resolve primary and optional fallback ProviderSpec from .env / environment."""
    load_dotenv(override=False)

    gemini_key = (
        os.getenv("GEMINI_API_KEY", "").strip()
        or os.getenv("GOOGLE_API_KEY", "").strip()
        or ""
    )
    openai_key = os.getenv("OPENAI_API_KEY", "").strip() or ""

    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    openai_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    mode = os.getenv("LLM_PROVIDER", "auto").strip().lower() or "auto"

    if mode not in {"auto", "gemini", "openai"}:
        raise LLMConfigurationError(
            f"Invalid LLM_PROVIDER='{mode}'. Expected one of: auto, gemini, openai."
        )

    if not gemini_key and not openai_key:
        raise LLMConfigurationError(
            "No LLM API key configured. Set GEMINI_API_KEY (free tier via Google AI Studio) "
            "or OPENAI_API_KEY in your environment or .env file before starting the server."
        )

    gemini_spec = (
        ProviderSpec(provider="gemini", model=gemini_model, api_key=gemini_key)
        if gemini_key
        else None
    )
    openai_spec = (
        ProviderSpec(provider="openai", model=openai_model, api_key=openai_key)
        if openai_key
        else None
    )

    if mode == "gemini":
        if not gemini_spec:
            raise LLMConfigurationError(
                "LLM_PROVIDER=gemini was requested, but neither GEMINI_API_KEY nor GOOGLE_API_KEY is set."
            )
        return (gemini_spec, openai_spec)

    if mode == "openai":
        if not openai_spec:
            raise LLMConfigurationError(
                "LLM_PROVIDER=openai was requested, but OPENAI_API_KEY is not set."
            )
        return (openai_spec, gemini_spec)

    # auto mode: prefer Gemini (free tier) if present, else OpenAI; pair with secondary if both exist
    if gemini_spec:
        return (gemini_spec, openai_spec)
    assert openai_spec is not None
    return (openai_spec, None)


def _instantiate_chat_model(spec: ProviderSpec, *, temperature: float = 0.2) -> Runnable:
    """Create the concrete LangChain chat model for the given ProviderSpec."""
    if spec.provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=spec.model,
            google_api_key=spec.api_key,
            temperature=temperature,
            max_retries=2,
        )
    if spec.provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=spec.model,
            api_key=SecretStr(spec.api_key),
            temperature=temperature,
            max_retries=2,
        )
    raise LLMConfigurationError(f"Unsupported provider: {spec.provider}")


class DualLLMProvider:
    """Dual-provider LLM facade with LangChain `with_fallbacks` and accurate telemetry."""

    def __init__(
        self,
        primary_spec: ProviderSpec,
        fallback_spec: ProviderSpec | None = None,
        primary_model: Runnable | None = None,
        fallback_model: Runnable | None = None,
    ) -> None:
        self.primary_spec = primary_spec
        self.fallback_spec = fallback_spec
        try:
            struct_temp = float(os.getenv("LLM_STRUCTURED_TEMPERATURE", "0.0"))
        except ValueError:
            struct_temp = 0.0
        self.structured_temperature = max(0.0, min(1.0, struct_temp))
        self.primary: Any = primary_model or _instantiate_chat_model(primary_spec, temperature=0.2)
        self.fallback: Any = (
            fallback_model
            if fallback_model is not None
            else (_instantiate_chat_model(fallback_spec, temperature=0.2) if fallback_spec else None)
        )
        self.structured_primary: Any = (
            primary_model
            if primary_model is not None
            else _instantiate_chat_model(primary_spec, temperature=self.structured_temperature)
        )
        self.structured_fallback: Any = (
            fallback_model
            if fallback_model is not None
            else (
                _instantiate_chat_model(fallback_spec, temperature=self.structured_temperature)
                if fallback_spec
                else None
            )
        )

    @classmethod
    def from_env(cls) -> DualLLMProvider:
        """Build DualLLMProvider from environment variables, failing fast if unconfigured."""
        primary_spec, fallback_spec = resolve_provider_specs()
        return cls(primary_spec=primary_spec, fallback_spec=fallback_spec)

    def get_status(self) -> dict[str, Any]:
        """Return safe status metadata (never exposes secrets)."""
        mode = "dual_failover" if self.fallback_spec else "single"
        return {
            "configured": True,
            "mode": mode,
            "primary_provider": self.primary_spec.provider,
            "primary_model": self.primary_spec.model,
            "fallback_provider": self.fallback_spec.provider if self.fallback_spec else None,
            "fallback_model": self.fallback_spec.model if self.fallback_spec else None,
        }

    def _tag_chain(self, runnable: Runnable, spec: ProviderSpec, is_fallback: bool) -> Runnable:
        return runnable | RunnableLambda(
            lambda out: {
                "_result": out,
                "_provider": spec.provider,
                "_model": spec.model,
                "_failover_used": is_fallback,
            }
        )

    def build_text_chain(self) -> Runnable:
        """Build a LangChain Runnable with automatic `with_fallbacks` when dual keys exist."""
        primary_tagged = self._tag_chain(self.primary, self.primary_spec, False)
        if self.fallback is not None and self.fallback_spec is not None:
            fallback_tagged = self._tag_chain(self.fallback, self.fallback_spec, True)
            return primary_tagged.with_fallbacks([fallback_tagged])
        return primary_tagged

    def build_tool_chain(self, tools: list[Any]) -> Runnable:
        """Build a tool-bound Runnable with automatic `with_fallbacks` when dual keys exist."""
        primary_bound = self.structured_primary.bind_tools(tools)
        primary_tagged = self._tag_chain(primary_bound, self.primary_spec, False)
        if self.structured_fallback is not None and self.fallback_spec is not None:
            fallback_bound = self.structured_fallback.bind_tools(tools)
            fallback_tagged = self._tag_chain(fallback_bound, self.fallback_spec, True)
            return primary_tagged.with_fallbacks([fallback_tagged])
        return primary_tagged

    async def ainvoke_with_tools(
        self, tools: list[Any], messages: list[BaseMessage]
    ) -> LLMCallResult:
        """Invoke a tool-capable LLM turn returning the raw AIMessage (incl. tool_calls) + telemetry."""
        t0 = time.perf_counter()
        chain = self.build_tool_chain(tools)
        envelope = await chain.ainvoke(messages)
        latency_ms = int((time.perf_counter() - t0) * 1000)

        msg = envelope["_result"]
        provider = envelope["_provider"]
        model = envelope["_model"]
        failover_used = bool(envelope["_failover_used"])
        prompt_tok, comp_tok, total_tok = _extract_tokens(msg)

        return LLMCallResult(
            value=msg,
            llm_provider=provider,
            llm_model=model,
            prompt_tokens=prompt_tok,
            completion_tokens=comp_tok,
            total_tokens=total_tok,
            estimated_cost_usd=estimate_cost_usd(
                provider, model, prompt_tok, comp_tok
            ),
            latency_ms=latency_ms,
            failover_used=failover_used,
        )

    def build_structured_chain(self, schema: type[T]) -> Runnable:
        """Build a deterministic-temperature structured-output Runnable with `with_fallbacks`."""
        primary_struct = self.structured_primary.with_structured_output(schema, include_raw=True)
        primary_tagged = self._tag_chain(primary_struct, self.primary_spec, False)
        if self.structured_fallback is not None and self.fallback_spec is not None:
            fallback_struct = self.structured_fallback.with_structured_output(
                schema, include_raw=True
            )
            fallback_tagged = self._tag_chain(fallback_struct, self.fallback_spec, True)
            return primary_tagged.with_fallbacks([fallback_tagged])
        return primary_tagged

    async def ainvoke_text(self, messages: list[BaseMessage]) -> LLMCallResult:
        """Invoke text generation with automatic failover and token/cost accounting."""
        t0 = time.perf_counter()
        chain = self.build_text_chain()
        envelope = await chain.ainvoke(messages)
        latency_ms = int((time.perf_counter() - t0) * 1000)

        msg = envelope["_result"]
        provider = envelope["_provider"]
        model = envelope["_model"]
        failover_used = bool(envelope["_failover_used"])

        prompt_tok, comp_tok, total_tok = _extract_tokens(msg)
        content = getattr(msg, "content", str(msg))
        if isinstance(content, list):
            content = "\n".join(
                str(part.get("text", part) if isinstance(part, dict) else part)
                for part in content
            )

        return LLMCallResult(
            value=str(content),
            llm_provider=provider,
            llm_model=model,
            prompt_tokens=prompt_tok,
            completion_tokens=comp_tok,
            total_tokens=total_tok,
            estimated_cost_usd=estimate_cost_usd(
                provider, model, prompt_tok, comp_tok
            ),
            latency_ms=latency_ms,
            failover_used=failover_used,
        )

    async def ainvoke_structured(
        self, schema: type[T], messages: list[BaseMessage]
    ) -> LLMCallResult:
        """Invoke structured output with automatic failover and token/cost accounting."""
        t0 = time.perf_counter()
        chain = self.build_structured_chain(schema)
        envelope = await chain.ainvoke(messages)
        latency_ms = int((time.perf_counter() - t0) * 1000)

        result = envelope["_result"]
        provider = envelope["_provider"]
        model = envelope["_model"]
        failover_used = bool(envelope["_failover_used"])

        if isinstance(result, dict) and "parsed" in result:
            parsed = result["parsed"]
            raw_msg = result.get("raw")
            if parsed is None:
                if result.get("parsing_error") is not None:
                    raise result["parsing_error"]
                raise ValueError(f"Structured output {schema.__name__} returned parsed=None")
            prompt_tok, comp_tok, total_tok = _extract_tokens(raw_msg)
        else:
            parsed = result
            if parsed is None:
                raise ValueError(f"Structured output {schema.__name__} returned None")
            prompt_tok, comp_tok, total_tok = _extract_tokens(result)

        return LLMCallResult(
            value=parsed,
            llm_provider=provider,
            llm_model=model,
            prompt_tokens=prompt_tok,
            completion_tokens=comp_tok,
            total_tokens=total_tok,
            estimated_cost_usd=estimate_cost_usd(
                provider, model, prompt_tok, comp_tok
            ),
            latency_ms=latency_ms,
            failover_used=failover_used,
        )

    async def astream_text(
        self,
        messages: list[BaseMessage],
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream real incremental tokens from primary/fallback LLM with cancellation support."""
        t0 = time.perf_counter()
        candidates: list[tuple[Runnable, ProviderSpec, bool]] = [
            (self.primary, self.primary_spec, False)
        ]
        if self.fallback is not None and self.fallback_spec is not None:
            candidates.append((self.fallback, self.fallback_spec, True))

        last_exc: Exception | None = None
        for model_runnable, spec, is_fallback in candidates:
            full_text_parts: list[str] = []
            prompt_tok = 0
            comp_tok = 0
            total_tok = 0
            stream_iter = None
            emitted_any = False
            try:
                stream_iter = model_runnable.astream(messages)
                async for chunk in stream_iter:
                    if cancel_event is not None and cancel_event.is_set():
                        if hasattr(stream_iter, "aclose"):
                            try:
                                await stream_iter.aclose()
                            except Exception:
                                pass
                        yield {
                            "type": "stopped",
                            "partial_text": "".join(full_text_parts),
                            "llm_provider": spec.provider,
                            "llm_model": spec.model,
                        }
                        return

                    delta = _extract_chunk_text(chunk)
                    if delta:
                        emitted_any = True
                        full_text_parts.append(delta)
                        yield {"type": "token", "text": delta}

                    p_t, c_t, t_t = _extract_tokens(chunk)
                    if t_t > 0 or p_t > 0 or c_t > 0:
                        prompt_tok = max(prompt_tok, p_t)
                        comp_tok = max(comp_tok, c_t)
                        total_tok = max(total_tok, t_t)

                full_text = "".join(full_text_parts)
                if total_tok == 0 and full_text:
                    comp_tok = max(1, len(full_text) // 4)
                    prompt_tok = max(1, sum(len(str(m.content)) for m in messages) // 4)
                    total_tok = prompt_tok + comp_tok
                latency_ms = int((time.perf_counter() - t0) * 1000)

                yield {
                    "type": "done",
                    "result": LLMCallResult(
                        value=full_text,
                        llm_provider=spec.provider,
                        llm_model=spec.model,
                        prompt_tokens=prompt_tok,
                        completion_tokens=comp_tok,
                        total_tokens=total_tok,
                        estimated_cost_usd=estimate_cost_usd(
                            spec.provider, spec.model, prompt_tok, comp_tok
                        ),
                        latency_ms=latency_ms,
                        failover_used=is_fallback,
                    ),
                }
                return
            except asyncio.CancelledError:
                if stream_iter is not None and hasattr(stream_iter, "aclose"):
                    try:
                        await stream_iter.aclose()
                    except Exception:
                        pass
                raise
            except Exception as exc:
                last_exc = exc
                if stream_iter is not None and (emitted_any or hasattr(stream_iter, "aclose")):
                    try:
                        if hasattr(stream_iter, "aclose"):
                            await stream_iter.aclose()
                    except Exception:
                        pass
                # Only fail over if primary failed before emitting tokens
                if not emitted_any and not is_fallback and self.fallback is not None:
                    continue
                raise

        if last_exc is not None:
            raise last_exc
