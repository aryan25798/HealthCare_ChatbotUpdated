"""Node 2B: Agent 2B — General Medical Agent (MCP Server 2 Excel only)."""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from backend.agents.state import GeneralIssueDecision, HospitalAgentState
from backend.llm_provider import DualLLMProvider
from backend.mcp_client import MCPClientManager, MCPServiceError
from backend.security import redact_pii

_SYSTEM_PROMPT = (
    "You are Agent 2B, the General Primary-Care Router.\n"
    "Extract the single concise primary medical symptom/issue phrase from the patient's combined complaint "
    "to look up General Physicians (e.g., 'Fever', 'Headache', 'Common Cold', 'Cough', "
    "'Sore Throat', 'Body Ache', 'Seasonal Flu', 'Mild Gastritis / Acidity', 'Fatigue', "
    "'Allergic Rhinitis', or the exact symptom mentioned by the patient).\n"
    "Do NOT map specialized conditions (like knee injury, nerve numbness, heart palpitations) "
    "to unrelated general issues; preserve the patient's actual symptom phrase."
)


def _build_clinical_query(state: HospitalAgentState) -> str:
    chief = (state.get("chief_complaint") or "").strip()
    user_input = (state.get("user_input") or "").strip()
    profile = state.get("clinical_profile") or state.get("clinical_context") or {}
    parts = [p for p in (chief, user_input) if p]
    if profile:
        ctx_str = ", ".join(f"{k}: {v}" for k, v in profile.items() if v)
        if ctx_str:
            parts.append(f"Context: {ctx_str}")
    return redact_pii(" | ".join(dict.fromkeys(parts)))


async def agent2b_general_node(
    state: HospitalAgentState,
    config: RunnableConfig | None = None,
    *,
    llm_provider: DualLLMProvider,
    mcp_client: MCPClientManager,
) -> dict[str, Any]:
    """Node 2B: Query MCP Server 2 for General Physicians; reroute on miss with hop_count + 1."""
    configurable = (config or {}).get("configurable") or {}
    status_callback = configurable.get("status_callback")
    cancel_event: asyncio.Event | None = configurable.get("cancel_event")

    if cancel_event and cancel_event.is_set():
        raise asyncio.CancelledError("Generation stopped prior to physician lookup.")

    clinical_query = _build_clinical_query(state)
    hop_count = int(state.get("hop_count") or 0)
    assessment = state.get("clinical_assessment") or {}
    preset_issue = (assessment.get("primary_care_issue") or "").strip()

    telemetry_updates: dict[str, Any] = {}
    if preset_issue:
        issue_query = preset_issue
    else:
        try:
            res = await llm_provider.ainvoke_structured(
                GeneralIssueDecision,
                [SystemMessage(content=_SYSTEM_PROMPT), HumanMessage(content=clinical_query)],
            )
            issue_query = (res.value.issue_query or clinical_query).strip()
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
            issue_query = (state.get("chief_complaint") or state.get("user_input") or "").strip()

    if cancel_event and cancel_event.is_set():
        raise asyncio.CancelledError("Generation stopped prior to general physician lookup.")

    if status_callback:
        await status_callback("checking_physicians", "Checking available General Physicians...")

    try:
        mcp_result = await mcp_client.get_general_physicians(issue_query)
    except MCPServiceError:
        return {
            "hop_count": hop_count + 1,
            "reroute_reason": "General physician service unavailable",
            "mcp_server_used": "mcp_general_excel_unavailable",
            "retrieved_doctors": [],
            "next_route": "agent1_orchestrator",
            "agent_route": "agent2b_general->reroute_agent1",
            **telemetry_updates,
        }

    doctors = mcp_result.get("doctors") or []
    matched_issue = mcp_result.get("issue_name") or issue_query

    # When patient explicitly requested General Physician and issue wasn't an exact Excel row,
    # retrieve verified General Physicians from the Excel roster instead of bouncing back to specialists.
    if (
        (not mcp_result.get("matched") or len(doctors) == 0)
        and state.get("patient_preference") == "general_physician"
    ):
        try:
            all_gp = await mcp_client.list_all_general_physicians(page=1, page_size=25)
            raw_items = all_gp.get("items") or []
            if raw_items:
                matched_issue = "General Medicine"
                doctors = [
                    {**doc, "issue_name": "General Medicine"}
                    for doc in raw_items
                ]
        except MCPServiceError:
            doctors = []

    if len(doctors) == 0:
        return {
            "hop_count": hop_count + 1,
            "reroute_reason": f"No general physician match in Excel for '{issue_query}'",
            "mcp_server_used": "mcp_general_excel",
            "doctor_discovery_executed": False,
            "show_doctors_in_response": False,
            "show_guidance_in_response": False,
            "retrieved_doctors": [],
            "next_route": "agent1_orchestrator",
            "agent_route": "agent2b_general->reroute_agent1",
            **telemetry_updates,
        }

    is_febrile = any(
        kw in f"{matched_issue} {clinical_query}".lower()
        for kw in ("fever", "flu", "chill", "temperature")
    )
    first_step = (
        "Record your symptom duration, temperature (if applicable), and any over-the-counter medicines already taken."
        if is_febrile
        else "Record your symptom duration, location, severity, and any over-the-counter medicines already taken."
    )

    return {
        "speciality_or_issue": matched_issue,
        "care_type": "General",
        "care_pathway": "primary_care",
        "workflow_stage": "DOCTOR_DISCOVERY",
        "response_type": "doctor_results",
        "mcp_server_used": "mcp_general_excel",
        "doctor_discovery_executed": True,
        "show_doctors_in_response": True,
        "show_guidance_in_response": True,
        "last_doctor_pathway": "primary_care",
        "retrieved_doctors": doctors,
        "rejected_doctors": [],
        "guidance_steps": [
            first_step,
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
