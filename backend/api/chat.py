"""Patient Chat REST & SSE Streaming API endpoints."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage

from backend.api.schemas import ChatRequest, ChatResponse
from backend.database import crud

router = APIRouter(prefix="/api/chat", tags=["Patient Chat"])


def _build_chat_response(session_id: str, result: dict[str, Any]) -> ChatResponse:
    retrieved = list(result.get("retrieved_doctors") or [])
    rejected = list(result.get("rejected_doctors") or [])
    rejected_set = set(rejected)
    remaining_doctors = [
        d for d in retrieved if d.get("doctor_name") not in rejected_set
    ]

    return ChatResponse(
        session_id=session_id,
        reply=result.get("final_response") or "",
        emergency_flag=bool(result.get("emergency_flag")),
        emergency_category=result.get("emergency_category"),
        intent=result.get("intent") or "Non-medical",
        care_type=result.get("care_type"),
        speciality_or_issue=result.get("speciality_or_issue"),
        mcp_server_used=result.get("mcp_server_used"),
        doctors=remaining_doctors,
        rejected_doctors=rejected,
        guidance_steps=list(result.get("guidance_steps") or []),
        selected_doctor=result.get("selected_doctor"),
        booking_confirmed=bool(result.get("booking_confirmed")),
        appointment_id=result.get("appointment_id"),
        fallback_triggered=bool(result.get("fallback_triggered")),
        agent_route=result.get("agent_route") or "",
        llm_provider=result.get("llm_provider") or "",
        llm_model=result.get("llm_model") or "",
        prompt_tokens=int(result.get("prompt_tokens") or 0),
        completion_tokens=int(result.get("completion_tokens") or 0),
        total_tokens=int(result.get("total_tokens") or 0),
        estimated_cost_usd=float(result.get("estimated_cost_usd") or 0.0),
        latency_ms=int(result.get("latency_ms") or 0),
    )


async def _run_turn(request: Request, payload: ChatRequest) -> ChatResponse:
    graph = request.app.state.hospital_graph
    db_manager = request.app.state.db_manager
    session_id = (payload.session_id or "").strip() or f"sess-{uuid.uuid4().hex[:12]}"

    t0 = time.perf_counter()
    graph_input = {
        "messages": [HumanMessage(content=payload.message)],
        "session_id": session_id,
        "user_input": payload.message,
        "hop_count": 0,
        "reroute_reason": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,
        "latency_ms": 0,
    }
    config = {"configurable": {"thread_id": session_id}}

    result = await graph.ainvoke(graph_input, config=config)
    total_ms = int((time.perf_counter() - t0) * 1000)
    if not result.get("latency_ms"):
        result["latency_ms"] = total_ms

    response = _build_chat_response(session_id, result)
    intake = result.get("patient_intake") or {}

    async with db_manager.session_factory() as db:
        await crud.record_ai_usage_log(
            db,
            session_id=session_id,
            patient_name=intake.get("full_name"),
            llm_provider=response.llm_provider or "deterministic",
            llm_model=response.llm_model or "none",
            agent_route=response.agent_route or "unknown",
            intent_classified=response.intent,
            speciality_or_issue=response.speciality_or_issue,
            mcp_server_used=response.mcp_server_used,
            prompt_tokens=response.prompt_tokens,
            completion_tokens=response.completion_tokens,
            total_tokens=response.total_tokens,
            estimated_cost_usd=response.estimated_cost_usd,
            latency_ms=response.latency_ms,
            emergency_flag=response.emergency_flag,
        )

    return response


@router.post("", response_model=ChatResponse)
async def post_chat(request: Request, payload: ChatRequest) -> ChatResponse:
    """Process a single patient chat turn through the LangGraph multi-agent system."""
    return await _run_turn(request, payload)


@router.post("/stream")
async def post_chat_stream(request: Request, payload: ChatRequest) -> StreamingResponse:
    """SSE endpoint streaming clinical triage status, response text, and doctor cards."""

    async def event_generator():
        yield f"event: status\ndata: {json.dumps({'stage': 'evaluating_clinical_safety'})}\n\n"
        try:
            chat_res = await _run_turn(request, payload)
        except Exception:
            err = {"detail": "Unable to process your request right now. Please try again."}
            yield f"event: error\ndata: {json.dumps(err)}\n\n"
            return

        # Stream text in clean chunks so UI feels responsive
        text = chat_res.reply
        chunk_size = 48
        for i in range(0, len(text), chunk_size):
            chunk = text[i : i + chunk_size]
            yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
            await asyncio.sleep(0.005)

        yield f"event: metadata\ndata: {chat_res.model_dump_json()}\n\n"
        yield f"event: done\ndata: {json.dumps({'session_id': chat_res.session_id})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/history/{session_id}")
async def get_chat_history(request: Request, session_id: str) -> dict[str, Any]:
    """Retrieve persisted conversation turns & active doctor context for a session."""
    graph = request.app.state.hospital_graph
    config = {"configurable": {"thread_id": session_id}}
    try:
        snapshot = await graph.aget_state(config)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve conversation history.",
        ) from exc

    values = getattr(snapshot, "values", None) or {}
    raw_messages = values.get("messages") or []
    history = []
    for msg in raw_messages:
        role = "assistant" if isinstance(msg, AIMessage) else "user"
        history.append({"role": role, "content": getattr(msg, "content", str(msg))})

    retrieved = list(values.get("retrieved_doctors") or [])
    rejected = set(values.get("rejected_doctors") or [])
    remaining = [d for d in retrieved if d.get("doctor_name") not in rejected]

    return {
        "session_id": session_id,
        "messages": history,
        "doctors": remaining,
        "guidance_steps": list(values.get("guidance_steps") or []),
        "speciality_or_issue": values.get("speciality_or_issue"),
        "care_type": values.get("care_type"),
        "emergency_flag": bool(values.get("emergency_flag")),
        "selected_doctor": values.get("selected_doctor"),
        "appointment_id": values.get("appointment_id"),
    }
