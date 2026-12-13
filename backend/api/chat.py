"""Patient Chat REST, Real-Time SSE Streaming & Cancellation API endpoints."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage

from backend.agents.emergency_gate import build_emergency_state_update, detect_emergency
from backend.api.schemas import ChatRequest, ChatResponse, StopGenerationRequest
from backend.api.stream_manager import (
    ConcurrentGenerationError,
    ExecutionStatus,
    StreamSessionManager,
)
from backend.database import crud

router = APIRouter(prefix="/api/chat", tags=["Patient Chat"])
_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,128}$")
_CONV_LOGGER = logging.getLogger("aegis.conversation")


def _emit_turn_transition_log(
    session_id: str,
    message_id: str,
    result: dict[str, Any],
    response: ChatResponse,
) -> None:
    """Emit structured PII-free transition telemetry for debugging conversation flows."""
    payload = {
        "conversation_id": session_id,
        "message_id": message_id,
        "detected_intent": response.conversational_intent or response.intent,
        "care_disposition": response.care_disposition,
        "policy_override": result.get("policy_override"),
        "prev_workflow_stage": result.get("prev_workflow_stage") or "INITIAL",
        "new_workflow_stage": response.workflow_stage,
        "pending_field": response.pending_field,
        "pending_question": response.pending_question,
        "extracted_field": response.extracted_field,
        "selected_care_pathway": response.care_pathway,
        "selected_doctor_id": response.selected_doctor_id,
        "appointment_draft_status": response.appointment_draft_status,
        "transition_reason": response.transition_reason,
        "agent_route": response.agent_route,
        "llm_provider": response.llm_provider,
        "llm_model": response.llm_model,
        "llm_called": bool(response.llm_provider and response.llm_provider != "deterministic"),
        "mcp_server_used": response.mcp_server_used,
        "doctor_discovery_executed": bool(result.get("doctor_discovery_executed")),
        "doctors_returned_count": len(response.doctors),
        "tool_trace": response.tool_trace,
        "retrieved_knowledge_docs": response.retrieved_knowledge_docs,
        "safety_questions_asked_count": len(result.get("safety_questions_asked") or []),
        "pending_requests_count": len(result.get("pending_requests") or []),
        "response_type": response.response_type,
        "latency_ms": response.latency_ms,
    }
    _CONV_LOGGER.info("conversation_turn %s", json.dumps(payload, default=str))


def _validate_session_id(raw_id: str | None, *, allow_generate: bool = False) -> str:
    clean = (raw_id or "").strip()
    if not clean:
        if allow_generate:
            return f"sess-{uuid.uuid4().hex[:12]}"
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid session_id.",
        )
    if not _SESSION_ID_RE.match(clean):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="session_id must be 4-128 alphanumeric, underscore, or hyphen characters.",
        )
    return clean


def _get_stream_manager(request: Request) -> StreamSessionManager:
    mgr = getattr(request.app.state, "stream_manager", None)
    if mgr is None:
        mgr = StreamSessionManager()
        request.app.state.stream_manager = mgr
    return mgr


def _build_chat_response(
    session_id: str,
    result: dict[str, Any],
    *,
    generation_status: str = "COMPLETED",
    generation_id: str | None = None,
) -> ChatResponse:
    retrieved = list(result.get("retrieved_doctors") or [])
    rejected = list(result.get("rejected_doctors") or [])
    rejected_set = set(rejected)
    remaining_doctors = [
        d for d in retrieved if d.get("doctor_name") not in rejected_set
    ]

    resp_type = result.get("response_type") or "conversational"
    explicit_show_docs = result.get("show_doctors_in_response")
    if explicit_show_docs is None:
        show_docs = resp_type == "doctor_results"
    else:
        show_docs = bool(explicit_show_docs)

    explicit_show_guidance = result.get("show_guidance_in_response")
    if explicit_show_guidance is None:
        show_guidance = resp_type == "doctor_results"
    else:
        show_guidance = bool(explicit_show_guidance)

    return ChatResponse(
        session_id=session_id,
        reply=result.get("final_response") or "",
        emergency_flag=bool(result.get("emergency_flag")),
        emergency_category=result.get("emergency_category"),
        intent=result.get("intent") or "Non-medical",
        care_type=result.get("care_type"),
        speciality_or_issue=result.get("speciality_or_issue"),
        mcp_server_used=result.get("mcp_server_used"),
        doctors=remaining_doctors if show_docs else [],
        rejected_doctors=rejected,
        guidance_steps=list(result.get("guidance_steps") or []) if show_guidance else [],
        selected_doctor=result.get("selected_doctor"),
        selected_doctor_id=result.get("selected_doctor_id"),
        pending_field=result.get("pending_field"),
        pending_question=result.get("pending_question"),
        extracted_field=result.get("extracted_field"),
        appointment_draft_status=result.get("appointment_draft_status"),
        booking_confirmed=bool(result.get("booking_confirmed")),
        appointment_id=result.get("appointment_id"),
        fallback_triggered=bool(result.get("fallback_triggered")),
        workflow_stage=result.get("workflow_stage") or "INITIAL",
        response_type=resp_type,
        care_pathway=result.get("care_pathway"),
        care_disposition=result.get("care_disposition"),
        policy_rationale=result.get("policy_rationale"),
        conversational_intent=result.get("conversational_intent"),
        transition_reason=result.get("transition_reason"),
        possible_specialties=list(result.get("target_specialties") or []),
        unsupported_specialties=list(result.get("unsupported_specialties") or []),
        classification_confidence=result.get("classification_confidence"),
        confidence_band=result.get("confidence_band"),
        generation_status=generation_status,
        generation_id=generation_id,
        agent_route=result.get("agent_route") or "",
        tool_trace=list(result.get("tool_trace") or []),
        retrieved_knowledge_docs=list(result.get("retrieved_knowledge_docs") or []),
        llm_provider=result.get("llm_provider") or "",
        llm_model=result.get("llm_model") or "",
        prompt_tokens=int(result.get("prompt_tokens") or 0),
        completion_tokens=int(result.get("completion_tokens") or 0),
        total_tokens=int(result.get("total_tokens") or 0),
        estimated_cost_usd=float(result.get("estimated_cost_usd") or 0.0),
        latency_ms=int(result.get("latency_ms") or 0),
    )


async def _safe_record_usage_log(
    db_manager: Any, session_id: str, response: ChatResponse, patient_name: str | None = None
) -> None:
    """Persist audit log without ever allowing transient DB failures to block emergency/chat delivery."""
    try:
        async with db_manager.session_factory() as db:
            await crud.record_ai_usage_log(
                db,
                session_id=session_id,
                patient_name=patient_name,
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
    except Exception:
        pass


async def _handle_emergency_fastpath(
    request: Request,
    session_id: str,
    user_message: str,
    category: str,
    generation_id: str | None = None,
) -> ChatResponse:
    """Immediate deterministic emergency response that does NOT depend on LLM, MCP, or DB health."""
    state_update = build_emergency_state_update(category)
    graph = getattr(request.app.state, "hospital_graph", None)
    if graph is not None:
        try:
            config = {"configurable": {"thread_id": session_id}}
            await graph.aupdate_state(
                config,
                {
                    **state_update,
                    "messages": [
                        HumanMessage(content=user_message),
                        AIMessage(content=state_update["final_response"]),
                    ],
                },
            )
        except Exception:
            pass

    response = _build_chat_response(
        session_id, state_update, generation_status="COMPLETED", generation_id=generation_id
    )
    db_manager = getattr(request.app.state, "db_manager", None)
    if db_manager is not None:
        await _safe_record_usage_log(db_manager, session_id, response, patient_name=None)
    return response


async def _run_turn(request: Request, payload: ChatRequest) -> ChatResponse:
    session_id = _validate_session_id(payload.session_id, allow_generate=True)

    # Pre-Graph Emergency Fast-Path (resilient even if LLM/MCP/checkpointer/DB fail)
    emergency_category = detect_emergency(payload.message)
    if emergency_category:
        return await _handle_emergency_fastpath(
            request, session_id, payload.message, emergency_category
        )

    graph = request.app.state.hospital_graph
    db_manager = request.app.state.db_manager

    t0 = time.perf_counter()
    message_id = f"msg-{uuid.uuid4().hex[:12]}"
    graph_input = {
        "messages": [HumanMessage(content=payload.message)],
        "session_id": session_id,
        "message_id": message_id,
        "user_input": payload.message,
        "emergency_flag": False,
        "emergency_category": None,
        "hop_count": 0,
        "reroute_reason": None,
        "stream_emitted": False,
        "show_doctors_in_response": False,
        "show_guidance_in_response": False,
        "doctor_discovery_executed": False,
        "transition_reason": None,
        "direct_question_topic": None,
        "tool_trace": [],
        "retrieved_knowledge_docs": [],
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
    _emit_turn_transition_log(session_id, message_id, result, response)
    intake = result.get("patient_intake") or {}
    await _safe_record_usage_log(
        db_manager, session_id, response, patient_name=intake.get("full_name")
    )
    return response


@router.post("", response_model=ChatResponse)
async def post_chat(request: Request, payload: ChatRequest) -> ChatResponse:
    """Process a single patient chat turn through the LangGraph multi-agent system."""
    return await _run_turn(request, payload)


@router.post("/stop")
async def post_chat_stop(request: Request, payload: StopGenerationRequest) -> dict[str, Any]:
    """Safely stop an active streaming generation for a patient session."""
    clean_sid = _validate_session_id(payload.session_id, allow_generate=False)
    mgr = _get_stream_manager(request)
    return await mgr.request_stop(clean_sid, payload.generation_id)


@router.get("/status/{session_id}")
async def get_chat_status(request: Request, session_id: str) -> dict[str, Any]:
    """Return current generation execution status for a session."""
    clean_sid = _validate_session_id(session_id, allow_generate=False)
    mgr = _get_stream_manager(request)
    return await mgr.get_status(clean_sid)


@router.post("/stream")
async def post_chat_stream(request: Request, payload: ChatRequest) -> StreamingResponse:
    """Real-time SSE endpoint streaming live LLM tokens, MCP status, and cancellation."""
    session_id = _validate_session_id(payload.session_id, allow_generate=True)
    mgr = _get_stream_manager(request)

    try:
        gen = await mgr.start(session_id)
    except ConcurrentGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    async def event_generator():
        final_status: ExecutionStatus = "COMPLETED"
        graph_task: asyncio.Task[Any] | None = None
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

        try:
            yield (
                "event: status\n"
                f"data: {json.dumps({'stage': 'evaluating_clinical_safety', 'label': 'Reviewing your request...', 'generation_id': gen.generation_id})}\n\n"
            )

            # 1. Immediate deterministic pre-LLM emergency escalation
            emergency_category = detect_emergency(payload.message)
            if emergency_category:
                emerg_res = await _handle_emergency_fastpath(
                    request,
                    session_id,
                    payload.message,
                    emergency_category,
                    generation_id=gen.generation_id,
                )
                yield f"event: token\ndata: {json.dumps({'text': emerg_res.reply})}\n\n"
                yield f"event: metadata\ndata: {emerg_res.model_dump_json()}\n\n"
                yield f"event: done\ndata: {json.dumps({'session_id': session_id, 'generation_id': gen.generation_id})}\n\n"
                return

            graph = request.app.state.hospital_graph
            db_manager = request.app.state.db_manager

            async def token_callback(delta: str) -> None:
                if delta and not gen.cancel_event.is_set():
                    mgr.append_partial(gen, delta)
                    await queue.put(("token", delta))

            async def status_callback(stage: str, label: str) -> None:
                if not gen.cancel_event.is_set():
                    await queue.put(("status", {"stage": stage, "label": label, "generation_id": gen.generation_id}))

            async def mark_irreversible_callback() -> None:
                await mgr.mark_irreversible(session_id, gen.generation_id)

            async def _execute_graph() -> tuple[dict[str, Any], int]:
                t0 = time.perf_counter()
                message_id = f"msg-{gen.generation_id}"
                graph_input = {
                    "messages": [HumanMessage(content=payload.message)],
                    "session_id": session_id,
                    "message_id": message_id,
                    "user_input": payload.message,
                    "emergency_flag": False,
                    "emergency_category": None,
                    "hop_count": 0,
                    "reroute_reason": None,
                    "stream_emitted": False,
                    "show_doctors_in_response": False,
                    "show_guidance_in_response": False,
                    "doctor_discovery_executed": False,
                    "transition_reason": None,
                    "direct_question_topic": None,
                    "tool_trace": [],
                    "retrieved_knowledge_docs": [],
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "estimated_cost_usd": 0.0,
                    "latency_ms": 0,
                }
                cfg = {
                    "configurable": {
                        "thread_id": session_id,
                        "token_callback": token_callback,
                        "status_callback": status_callback,
                        "cancel_event": gen.cancel_event,
                        "mark_irreversible_callback": mark_irreversible_callback,
                    }
                }
                res = await graph.ainvoke(graph_input, config=cfg)
                elapsed = int((time.perf_counter() - t0) * 1000)
                return res, elapsed

            graph_task = asyncio.create_task(_execute_graph())
            await mgr.attach_task(session_id, gen.generation_id, graph_task)

            def _notify_done(_: asyncio.Task[Any]) -> None:
                queue.put_nowait(("__task_done__", None))

            graph_task.add_done_callback(_notify_done)

            # Drain tokens and status updates incrementally as the LLM/MCP pipeline runs
            while True:
                if await request.is_disconnected():
                    await mgr.request_stop(session_id, gen.generation_id)
                    final_status = "STOPPED"
                    break

                if gen.cancel_event.is_set() and not gen.irreversible_in_progress:
                    final_status = "STOPPED"
                    break

                try:
                    kind, item = await asyncio.wait_for(queue.get(), timeout=0.1)
                except TimeoutError:
                    continue

                if kind == "token":
                    yield f"event: token\ndata: {json.dumps({'text': item})}\n\n"
                elif kind == "status":
                    yield f"event: status\ndata: {json.dumps(item)}\n\n"
                elif kind == "__task_done__":
                    # Drain any remaining queued tokens emitted just before task completion
                    while not queue.empty():
                        q_kind, q_item = queue.get_nowait()
                        if q_kind == "token":
                            yield f"event: token\ndata: {json.dumps({'text': q_item})}\n\n"
                        elif q_kind == "status":
                            yield f"event: status\ndata: {json.dumps(q_item)}\n\n"
                    break

            # If stopped/disconnected before normal completion
            if gen.cancel_event.is_set() and not gen.irreversible_in_progress:
                if graph_task and not graph_task.done():
                    graph_task.cancel()
                    try:
                        await graph_task
                    except (asyncio.CancelledError, Exception):
                        pass
                partial_text = gen.partial_text()
                if partial_text and graph is not None:
                    try:
                        await graph.aupdate_state(
                            {"configurable": {"thread_id": session_id}},
                            {
                                "messages": [
                                    HumanMessage(content=payload.message),
                                    AIMessage(content=partial_text),
                                ],
                                "final_response": partial_text,
                            },
                        )
                    except Exception:
                        pass
                final_status = "STOPPED"
                yield (
                    "event: stopped\n"
                    f"data: {json.dumps({'session_id': session_id, 'generation_id': gen.generation_id, 'partial_text': partial_text, 'status': 'STOPPED'})}\n\n"
                )
                return

            # Await completed graph task result
            try:
                result, total_ms = await graph_task
            except asyncio.CancelledError:
                partial_text = gen.partial_text()
                final_status = "STOPPED"
                yield (
                    "event: stopped\n"
                    f"data: {json.dumps({'session_id': session_id, 'generation_id': gen.generation_id, 'partial_text': partial_text, 'status': 'STOPPED'})}\n\n"
                )
                return
            except Exception:
                final_status = "FAILED"
                err = {"detail": "Unable to process your request right now. Please try again."}
                yield f"event: error\ndata: {json.dumps(err)}\n\n"
                return

            if not result.get("latency_ms"):
                result["latency_ms"] = total_ms

            chat_res = _build_chat_response(
                session_id,
                result,
                generation_status="COMPLETED",
                generation_id=gen.generation_id,
            )
            _emit_turn_transition_log(
                session_id, f"msg-{gen.generation_id}", result, chat_res
            )
            intake = result.get("patient_intake") or {}
            await _safe_record_usage_log(
                db_manager, session_id, chat_res, patient_name=intake.get("full_name")
            )

            # For deterministic nodes that did not emit streamed LLM tokens (e.g. domain restriction, switch, booking receipt)
            if not result.get("stream_emitted") and chat_res.reply:
                yield f"event: token\ndata: {json.dumps({'text': chat_res.reply})}\n\n"

            yield f"event: metadata\ndata: {chat_res.model_dump_json()}\n\n"
            yield f"event: done\ndata: {json.dumps({'session_id': chat_res.session_id, 'generation_id': gen.generation_id})}\n\n"
        finally:
            if graph_task and not graph_task.done() and not gen.irreversible_in_progress:
                graph_task.cancel()
            await mgr.finish(session_id, gen.generation_id, final_status)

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
    clean_sid = _validate_session_id(session_id, allow_generate=False)
    graph = request.app.state.hospital_graph
    config = {"configurable": {"thread_id": clean_sid}}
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
        "selected_doctor_id": values.get("selected_doctor_id"),
        "workflow_stage": values.get("workflow_stage") or "INITIAL",
        "response_type": values.get("response_type") or "conversational",
        "pending_field": values.get("pending_field"),
        "pending_question": values.get("pending_question"),
        "appointment_draft_status": values.get("appointment_draft_status"),
        "appointment_id": values.get("appointment_id"),
    }
