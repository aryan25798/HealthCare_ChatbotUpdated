"""Node 2A: Agent 2A — Specialist Medical Agent (MCP Server 1 only)."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from backend.agents.state import HospitalAgentState, SpecialistDecision
from backend.llm_provider import DualLLMProvider
from backend.mcp_client import MCPClientManager, MCPServiceError
from backend.security import redact_pii

_SYSTEM_PROMPT = (
    "You are Agent 2A, the Specialist Department Router.\n"
    "Map the patient's symptoms strictly to ONE of these 4 hospital departments:\n"
    "- Cardiology (heart, palpitations, hypertension, cholesterol, cardiac follow-up)\n"
    "- Neurology (migraine, chronic/severe headache, numbness, tingling, nerve pain, vertigo, seizure follow-up, memory)\n"
    "- Orthopedics (bone, joint, knee, shoulder, back/spine pain, sprain, fracture, arthritis)\n"
    "- Gastroenterology (stomach, abdominal pain, persistent reflux, ulcer, bowel/digestive, liver, gallbladder)\n"
    "Never diagnose or prescribe."
)

_KEYWORD_FALLBACK: dict[str, tuple[str, ...]] = {
    "Cardiology": ("heart", "palpitation", "cardiac", "blood pressure", "hypertension", "pulse", "ecg"),
    "Neurology": ("nerve", "numb", "tingling", "migraine", "vertigo", "dizzy", "tremor", "seizure", "memory", "neuro"),
    "Orthopedics": ("bone", "joint", "knee", "back pain", "spine", "shoulder", "ankle", "wrist", "fracture", "sprain", "ortho", "arthritis"),
    "Gastroenterology": ("stomach", "abdom", "gastro", "ulcer", "reflux", "liver", "bowel", "diarrhea", "constipation", "nausea", "gallbladder"),
}


def _keyword_speciality(text: str) -> str:
    lowered = (text or "").lower()
    for spec, keywords in _KEYWORD_FALLBACK.items():
        if any(kw in lowered for kw in keywords):
            return spec
    return "Cardiology"


async def agent2a_specialist_node(
    state: HospitalAgentState,
    *,
    llm_provider: DualLLMProvider,
    mcp_client: MCPClientManager,
) -> dict[str, Any]:
    """Node 2A: Resolve specialist department and fetch ALL doctors + guidance via MCP Server 1."""
    user_input = redact_pii((state.get("user_input") or "").strip())
    messages = [
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(content=user_input),
    ]

    telemetry_updates: dict[str, Any] = {}
    try:
        res = await llm_provider.ainvoke_structured(SpecialistDecision, messages)
        speciality = res.value.speciality
        telemetry_updates = {
            "llm_provider": res.llm_provider,
            "llm_model": res.llm_model,
            "prompt_tokens": int(state.get("prompt_tokens") or 0) + res.prompt_tokens,
            "completion_tokens": int(state.get("completion_tokens") or 0)
            + res.completion_tokens,
            "total_tokens": int(state.get("total_tokens") or 0) + res.total_tokens,
            "estimated_cost_usd": round(
                float(state.get("estimated_cost_usd") or 0.0) + res.estimated_cost_usd,
                6,
            ),
            "latency_ms": int(state.get("latency_ms") or 0) + res.latency_ms,
        }
    except Exception:
        speciality = _keyword_speciality(user_input)

    try:
        mcp_result = await mcp_client.get_specialists_and_guidance(speciality)
    except MCPServiceError:
        return {
            "speciality_or_issue": speciality,
            "care_type": "Specialised",
            "mcp_server_used": "mcp_specialist_sql_unavailable",
            "retrieved_doctors": [],
            "rejected_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "fallback_triggered": True,
            "agent_route": "agent2a_specialist->fallback",
            **telemetry_updates,
        }

    doctors = mcp_result.get("doctors") or []
    guidance_steps = mcp_result.get("guidance_steps") or []
    if not mcp_result.get("found") or len(doctors) == 0:
        return {
            "speciality_or_issue": speciality,
            "care_type": "Specialised",
            "mcp_server_used": "mcp_specialist_sql",
            "retrieved_doctors": [],
            "rejected_doctors": [],
            "guidance_steps": [],
            "selected_doctor": None,
            "fallback_triggered": True,
            "agent_route": "agent2a_specialist->empty_fallback",
            **telemetry_updates,
        }

    return {
        "speciality_or_issue": mcp_result.get("speciality_name") or speciality,
        "care_type": "Specialised",
        "mcp_server_used": "mcp_specialist_sql",
        "retrieved_doctors": doctors,
        "rejected_doctors": [],
        "guidance_steps": guidance_steps,
        "selected_doctor": None,
        "fallback_triggered": False,
        "agent_route": "agent2a_specialist->agent3",
        **telemetry_updates,
    }
