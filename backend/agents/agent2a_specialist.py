"""Node 2A: Agent 2A — Specialist & Multi-Specialty Medical Agent (MCP Server 1)."""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig

from backend.agents.state import HospitalAgentState, SpecialistDecision
from backend.config import get_settings
from backend.llm_provider import DualLLMProvider
from backend.mcp_client import MCPClientManager, MCPServiceError
from backend.security import redact_pii

_SYSTEM_PROMPT = (
    "You are Agent 2A, the Specialist Department Router.\n"
    "Map the patient's combined symptoms strictly to ONE of these 4 supported departments:\n"
    "- Cardiology (heart, palpitations, hypertension, cholesterol, cardiac follow-up)\n"
    "- Neurology (migraine, chronic/severe headache, numbness, tingling, nerve pain, vertigo, seizure follow-up, memory, blurred vision)\n"
    "- Orthopedics (bone, joint, knee, shoulder, back/spine pain, sprain, fracture, arthritis)\n"
    "- Gastroenterology (stomach, abdominal pain, persistent reflux, ulcer, bowel/digestive, liver, gallbladder)\n"
    "Never diagnose or prescribe."
)

_KEYWORD_FALLBACK: dict[str, tuple[str, ...]] = {
    "Cardiology": ("heart", "palpitation", "cardiac", "blood pressure", "hypertension", "pulse", "ecg", "cardiolog"),
    "Neurology": ("nerve", "numb", "tingling", "migraine", "vertigo", "dizzy", "tremor", "seizure", "memory", "neuro", "blurred vision", "visual disturb"),
    "Orthopedics": ("bone", "joint", "knee", "back pain", "spine", "shoulder", "ankle", "wrist", "fracture", "sprain", "ortho", "arthritis"),
    "Gastroenterology": ("stomach", "abdom", "gastro", "ulcer", "reflux", "liver", "bowel", "diarrhea", "constipation", "nausea", "gallbladder", "digestive"),
}


def _keyword_speciality(text: str) -> str | None:
    lowered = (text or "").lower()
    for spec, keywords in _KEYWORD_FALLBACK.items():
        if any(kw in lowered for kw in keywords):
            return spec
    return None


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


async def agent2a_specialist_node(
    state: HospitalAgentState,
    config: RunnableConfig | None = None,
    *,
    llm_provider: DualLLMProvider,
    mcp_client: MCPClientManager,
) -> dict[str, Any]:
    """Node 2A: Retrieve single or multi-specialty physicians + consultation guidance via MCP Server 1."""
    settings = get_settings()
    configurable = (config or {}).get("configurable") or {}
    status_callback = configurable.get("status_callback")
    cancel_event: asyncio.Event | None = configurable.get("cancel_event")

    if cancel_event and cancel_event.is_set():
        raise asyncio.CancelledError("Generation stopped prior to specialist lookup.")

    clinical_query = _build_clinical_query(state)
    target_specialties = list(state.get("target_specialties") or [])
    unsupported = list(state.get("unsupported_specialties") or [])
    telemetry_updates: dict[str, Any] = {}

    if not target_specialties:
        messages = [
            SystemMessage(content=_SYSTEM_PROMPT),
            HumanMessage(content=clinical_query),
        ]
        try:
            res = await llm_provider.ainvoke_structured(SpecialistDecision, messages)
            target_specialties = [res.value.speciality]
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
            kw_spec = _keyword_speciality(clinical_query)
            if not kw_spec:
                return {
                    "care_type": "Specialised",
                    "care_pathway": "human_review",
                    "human_review_reason": "Could not determine an appropriate specialist department safely.",
                    "workflow_stage": "HANDOFF_REQUIRED",
                    "response_type": "operational_error",
                    "mcp_server_used": "none",
                    "retrieved_doctors": [],
                    "guidance_steps": [],
                    "fallback_triggered": True,
                    "agent_route": "agent2a_specialist->human_review",
                }
            target_specialties = [kw_spec]

    if cancel_event and cancel_event.is_set():
        raise asyncio.CancelledError("Generation stopped prior to specialist directory lookup.")

    # Multi-specialty discovery path
    if len(target_specialties) >= 2:
        if status_callback:
            await status_callback(
                "checking_specialists",
                f"Checking available specialists across {', '.join(target_specialties)}...",
            )
        try:
            mcp_multi = await mcp_client.search_specialists_by_specialties(
                target_specialties,
                limit_per_specialty=settings.doctor_discovery_max_per_specialty,
            )
        except MCPServiceError:
            return {
                "speciality_or_issue": ", ".join(target_specialties),
                "care_type": "Multi-Specialty",
                "care_pathway": "human_review",
                "workflow_stage": "HANDOFF_REQUIRED",
                "response_type": "operational_error",
                "mcp_server_used": "mcp_specialist_sql_unavailable",
                "retrieved_doctors": [],
                "rejected_doctors": [],
                "guidance_steps": [],
                "selected_doctor": None,
                "fallback_triggered": True,
                "agent_route": "agent2a_multi->fallback",
                **telemetry_updates,
            }

        doctors = list(mcp_multi.get("doctors") or [])
        guidance_steps = list(mcp_multi.get("guidance_steps") or [])
        matched_specs = list(mcp_multi.get("supported_matched") or target_specialties)
        all_unsupported = list(
            dict.fromkeys([*unsupported, *(mcp_multi.get("unsupported_specialties") or []), *(mcp_multi.get("unavailable_specialties") or [])])
        )

        # Include General Physicians ONLY if primary_care_appropriate was also clinically judged True
        assessment = state.get("clinical_assessment") or {}
        if assessment.get("primary_care_appropriate") and assessment.get("primary_care_issue"):
            try:
                gp_res = await mcp_client.get_general_physicians(assessment["primary_care_issue"])
                if gp_res.get("matched") and gp_res.get("doctors"):
                    doctors.extend(gp_res["doctors"][:10])
            except MCPServiceError:
                pass

        if not doctors:
            return {
                "speciality_or_issue": ", ".join(target_specialties),
                "care_type": "Multi-Specialty",
                "care_pathway": "unavailable_specialty",
                "unsupported_specialties": all_unsupported or target_specialties,
                "workflow_stage": "HANDOFF_REQUIRED",
                "response_type": "operational_error",
                "mcp_server_used": "mcp_specialist_sql",
                "retrieved_doctors": [],
                "rejected_doctors": [],
                "guidance_steps": [],
                "selected_doctor": None,
                "fallback_triggered": True,
                "agent_route": "agent2a_multi->empty_fallback",
                **telemetry_updates,
            }

        return {
            "speciality_or_issue": " & ".join(matched_specs),
            "care_type": "Specialised",
            "care_pathway": "multi_specialty",
            "target_specialties": matched_specs,
            "unsupported_specialties": all_unsupported,
            "multi_specialty_results": list(mcp_multi.get("results_by_specialty") or []),
            "workflow_stage": "DOCTOR_DISCOVERY",
            "response_type": "doctor_results",
            "mcp_server_used": "mcp_specialist_sql",
            "doctor_discovery_executed": True,
            "show_doctors_in_response": True,
            "show_guidance_in_response": bool(guidance_steps),
            "last_doctor_pathway": f"multi:{','.join(sorted(matched_specs))}",
            "retrieved_doctors": doctors,
            "rejected_doctors": [],
            "guidance_steps": guidance_steps,
            "selected_doctor": None,
            "fallback_triggered": False,
            "agent_route": "agent2a_multi_specialist->agent3",
            **telemetry_updates,
        }

    # Single supported specialty discovery path (preserves full doctor roster & guidance via get_specialists_and_guidance)
    speciality = target_specialties[0]
    if status_callback:
        await status_callback("checking_specialists", f"Checking available {speciality} specialists...")

    try:
        mcp_result = await mcp_client.get_specialists_and_guidance(speciality)
    except MCPServiceError:
        return {
            "speciality_or_issue": speciality,
            "care_type": "Specialised",
            "care_pathway": "human_review",
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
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
            "care_pathway": "unavailable_specialty",
            "unsupported_specialties": [speciality, *unsupported],
            "workflow_stage": "HANDOFF_REQUIRED",
            "response_type": "operational_error",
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
        "care_pathway": "multi_specialty" if unsupported else "specialist",
        "target_specialties": [mcp_result.get("speciality_name") or speciality],
        "unsupported_specialties": unsupported,
        "workflow_stage": "DOCTOR_DISCOVERY",
        "response_type": "doctor_results",
        "mcp_server_used": "mcp_specialist_sql",
        "doctor_discovery_executed": True,
        "show_doctors_in_response": True,
        "show_guidance_in_response": bool(guidance_steps),
        "last_doctor_pathway": f"spec:{mcp_result.get('speciality_name') or speciality}",
        "retrieved_doctors": doctors,
        "rejected_doctors": [],
        "guidance_steps": guidance_steps,
        "selected_doctor": None,
        "fallback_triggered": False,
        "agent_route": "agent2a_specialist->agent3",
        **telemetry_updates,
    }
