"""Node 2B: Agent 2B — General Medical Agent (MCP Server 2 Excel only)."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from backend.agents.state import GeneralIssueDecision, HospitalAgentState
from backend.llm_provider import DualLLMProvider
from backend.mcp_client import MCPClientManager, MCPServiceError
from backend.security import redact_pii

_SYSTEM_PROMPT = (
    "You are Agent 2B, the General Primary-Care Router.\n"
    "Extract the single concise medical symptom/issue phrase from the patient's message "
    "to look up General Physicians (e.g., 'Fever', 'Headache', 'Common Cold', 'Cough', "
    "'Sore Throat', 'Body Ache', 'Seasonal Flu', 'Mild Gastritis / Acidity', 'Fatigue', "
    "'Allergic Rhinitis', or the exact symptom mentioned by the patient).\n"
    "Do NOT map specialized conditions (like knee injury, nerve numbness, heart palpitations) "
    "to unrelated general issues; preserve the patient's actual symptom phrase."
)


async def agent2b_general_node(
    state: HospitalAgentState,
    *,
    llm_provider: DualLLMProvider,
    mcp_client: MCPClientManager,
) -> dict[str, Any]:
    """Node 2B: Query MCP Server 2 for General Physicians; reroute on miss with hop_count + 1."""
    user_input = redact_pii((state.get("user_input") or "").strip())
    hop_count = int(state.get("hop_count") or 0)

    telemetry_updates: dict[str, Any] = {}
    try:
        res = await llm_provider.ainvoke_structured(
            GeneralIssueDecision,
            [SystemMessage(content=_SYSTEM_PROMPT), HumanMessage(content=user_input)],
        )
        issue_query = (res.value.issue_query or user_input).strip()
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
        issue_query = user_input

    try:
        mcp_result = await mcp_client.get_general_physicians(issue_query)
    except MCPServiceError:
        return {
            "hop_count": hop_count + 1,
            "reroute_reason": "General physician MCP service unavailable",
            "mcp_server_used": "mcp_general_excel_unavailable",
            "retrieved_doctors": [],
            "next_route": "agent1_orchestrator",
            "agent_route": "agent2b_general->reroute_agent1",
            **telemetry_updates,
        }

    doctors = mcp_result.get("doctors") or []
    if not mcp_result.get("matched") or len(doctors) == 0:
        return {
            "hop_count": hop_count + 1,
            "reroute_reason": f"No general physician match in Excel for '{issue_query}'",
            "mcp_server_used": "mcp_general_excel",
            "retrieved_doctors": [],
            "next_route": "agent1_orchestrator",
            "agent_route": "agent2b_general->reroute_agent1",
            **telemetry_updates,
        }

    return {
        "speciality_or_issue": mcp_result.get("issue_name") or issue_query,
        "care_type": "General",
        "mcp_server_used": "mcp_general_excel",
        "retrieved_doctors": doctors,
        "rejected_doctors": [],
        "guidance_steps": [
            "Record your symptom duration, temperature (if applicable), and any over-the-counter medicines already taken.",
            "Bring a list of current daily medications and known drug or food allergies.",
            "Stay well hydrated and rest prior to your consultation; seek urgent care if symptoms rapidly worsen.",
        ],
        "selected_doctor": None,
        "fallback_triggered": False,
        "reroute_reason": None,
        "next_route": "agent3_coordinator",
        "agent_route": "agent2b_general->agent3",
        **telemetry_updates,
    }
