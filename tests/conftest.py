"""Shared pytest fixtures: isolated temp DATA_DIR, real MCP Server 1 & 2, and scripted LLM."""

from __future__ import annotations

import asyncio
import json
import re
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel

from backend.agents.state import (
    ClinicalAssessment,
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
    """Deterministic LangChain-compatible chat model supporting `with_structured_output`, `ainvoke`, & `astream`."""

    def __init__(
        self,
        *,
        fail_with: Exception | None = None,
        provider_tag: str = "gemini",
        chunk_delay: float = 0.0,
    ) -> None:
        self.fail_with = fail_with
        self.provider_tag = provider_tag
        self.chunk_delay = chunk_delay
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

    def _build_text_response(self, messages: Any) -> str:
        sys_text = str(messages[0].content) if messages else ""
        last_text = str(messages[-1].content) if messages else ""
        model_tag = self.provider_tag
        self.calls.append({"kind": "text", "input": last_text})

        if (
            "Conduct a focused, calm clinical safety check" in sys_text
            or "symptom-tailored safety check" in sys_text
            or "sudden explosive onset, fever with neck stiffness" in sys_text
        ):
            prefix = (
                "I understand your preference to consult a General Physician, and I can help coordinate that once we ensure it is safe. "
                if (
                    "preference to consult a general physician" in sys_text.lower()
                    or "preference for a general physician" in sys_text.lower()
                )
                else ""
            )
            return (
                prefix
                + "Before routine scheduling, please confirm if you have any emergency warning signs "
                "such as sudden explosive onset, vision changes, confusion, fainting, neck stiffness with fever, or focal limb weakness. "
                "If any apply, seek emergency care immediately."
            )
        if (
            "declined the previously suggested specialist department" in sys_text
            or "declined the suggested specialist department" in sys_text
        ):
            return (
                "I completely understand — I will not repeat the Neurology recommendation. "
                "Would you prefer our General Physician team for an initial consultation, another department, or our Care Desk?"
            )
        if "Question / Request to address directly:" in sys_text or "Question / Request:" in sys_text:
            if "general physician" in last_text.lower() or "gp" in last_text.lower():
                return (
                    "There is no problem with our General Physician team — they evaluate general health concerns and coordinate "
                    "specialist referrals when needed. Let me know if you'd like to proceed with General Physicians."
                )
            if "what to do next" in last_text.lower() or "no no emergency" in last_text.lower() or "weak little bit" in last_text.lower():
                urgent_part = (
                    "Because you have a high fever with weakness, please arrange a prompt same-day evaluation by selecting one of the physicians above."
                    if "URGENT_CLINICAL_ASSESSMENT" in sys_text
                    else "You can select any physician above to schedule an evaluation, and seek emergency care if severe symptoms worsen."
                )
                req_part = (
                    " Whenever you're ready, let me know which condition your earlier surgeon appointment is for."
                    if "surgeon appointment" in sys_text.lower()
                    else ""
                )
                return f"{urgent_part}{req_part}"
            if "located" in last_text.lower() or "location" in last_text.lower() or "where" in last_text.lower() or "visiting hours" in last_text.lower():
                return (
                    "Aegis Multi-Specialty Hospital is located at Sector 44 Healthcare Corridor, Gurugram, Haryana 122003 "
                    "(Visiting hours: 10:00 AM to 8:00 PM daily). Please let me know if you have any other hospital questions."
                )
            if "confirm previously" in sys_text.lower() or "confirm existing" in sys_text.lower():
                return (
                    "You already have the matching doctors displayed above — please select any preferred physician or let me know if you'd like a different department."
                )
            return "I am glad to clarify: Aegis Multi-Specialty Hospital provides both General Physicians and Specialist teams; let me know how you prefer to proceed."
        if "Stage 1–2 patient intake" in sys_text or "Targeted question to ask" in sys_text:
            m = re.search(r"(?:Recommended targeted question to ask|Targeted question to ask[^:]*):\s*(.+)", sys_text)
            q = (
                m.group(1).strip()
                if m
                else "When did these symptoms begin, and how severe do they feel right now?"
            )
            return (
                f"I understand you are experiencing discomfort, and I am here to help coordinate your care. {q}"
            )
        if "Visiting hours" in sys_text and (
            "visiting hours" in last_text.lower()
            or "hello" in last_text.lower()
            or "book" in last_text.lower()
            or "hospital" in last_text.lower()
        ):
            return (
                "Hello! Welcome to Aegis Multi-Specialty Hospital. Visiting hours are 10:00 AM to 8:00 PM daily, "
                "and I can help evaluate your symptoms and connect you with our General Physicians or Specialists."
            )
        return (
            f"Thank you for sharing those details ({model_tag} care coordinator). "
            "While I cannot provide a medical diagnosis or prescribe medication, consulting with our medical team "
            "at Aegis Multi-Specialty Hospital is an appropriate next step."
        )

    async def ainvoke(self, messages: Any, config: Any = None) -> AIMessage:
        if self.fail_with is not None:
            raise self.fail_with
        content = self._build_text_response(messages)
        return AIMessage(
            content=content,
            usage_metadata={"input_tokens": 35, "output_tokens": 25, "total_tokens": 60},
        )

    async def astream(self, messages: Any, config: Any = None):
        if self.fail_with is not None:
            raise self.fail_with
        content = self._build_text_response(messages)
        words = content.split(" ")
        for idx, word in enumerate(words):
            if self.chunk_delay > 0:
                await asyncio.sleep(self.chunk_delay)
            piece = word if idx == 0 else f" {word}"
            yield AIMessageChunk(
                content=piece,
                usage_metadata={"input_tokens": 35, "output_tokens": idx + 1, "total_tokens": 35 + idx + 1}
                if idx == len(words) - 1
                else None,
            )

    def bind_tools(self, tools: list[Any]) -> Runnable:
        """Return a Runnable simulating LLM tool_calls selection + grounded tool synthesis."""
        tool_names = {getattr(t, "name", str(t)) for t in (tools or [])}
        parent = self

        async def _invoke_with_tools(messages: Any) -> AIMessage:
            if parent.fail_with is not None:
                raise parent.fail_with
            last_msg = messages[-1] if messages else None
            # Round 2+: synthesize final response strictly from returned ToolMessage JSON
            if isinstance(last_msg, ToolMessage):
                parent.calls.append({"kind": "tool_synthesis", "input": str(last_msg.content)})
                try:
                    data = json.loads(str(last_msg.content))
                except Exception:
                    data = {"raw": str(last_msg.content)}
                if "documents" in data and data.get("documents"):
                    doc0 = data["documents"][0]
                    q_ctx = " ".join(str(getattr(m, "content", "") or "") for m in messages).lower()
                    gp_prefix = (
                        "There is no problem with our General Physician team. "
                        if doc0.get("doc_id") == "KB-FAQ-01"
                        and ("problem with" in q_ctx or "wrong with" in q_ctx)
                        else ""
                    )
                    return AIMessage(
                        content=f"{gp_prefix}{doc0.get('content', '')} (Source: {doc0.get('doc_id')} v{doc0.get('version')})",
                        usage_metadata={"input_tokens": 30, "output_tokens": 25, "total_tokens": 55},
                    )
                if "specialist_departments" in data:
                    specs = ", ".join(data.get("specialist_departments") or [])
                    issues = ", ".join(data.get("general_medicine_issues") or [])
                    return AIMessage(
                        content=(
                            f"Aegis Multi-Specialty Hospital offers specialist departments in {specs}, "
                            f"alongside General Medicine primary care (covering {issues})."
                        ),
                        usage_metadata={"input_tokens": 30, "output_tokens": 28, "total_tokens": 58},
                    )
                if "available_slots" in data:
                    slots = ", ".join((data.get("available_slots") or [])[:6])
                    return AIMessage(
                        content=f"Available slots for {data.get('doctor_name')} on {data.get('appointment_date')}: {slots}.",
                        usage_metadata={"input_tokens": 30, "output_tokens": 22, "total_tokens": 52},
                    )
                if "appointment_id" in data:
                    if data.get("status") == "Cancelled":
                        return AIMessage(
                            content=f"Appointment {data['appointment_id']} has been cancelled cleanly (status: Cancelled).",
                            usage_metadata={"input_tokens": 28, "output_tokens": 18, "total_tokens": 46},
                        )
                    return AIMessage(
                        content=(
                            f"Appointment {data['appointment_id']} with {data.get('doctor_name')} "
                            f"is {data.get('status')} for {data.get('appointment_date')} at {data.get('appointment_time')}."
                        ),
                        usage_metadata={"input_tokens": 30, "output_tokens": 25, "total_tokens": 55},
                    )
                return AIMessage(
                    content=parent._build_text_response(messages),
                    usage_metadata={"input_tokens": 28, "output_tokens": 20, "total_tokens": 48},
                )

            # Round 1: choose the narrowly scoped tool matching the patient's request
            user_text = str(getattr(last_msg, "content", "") or "")
            low = user_text.lower()
            parent.calls.append({"kind": "tool_select", "input": user_text})

            apt_m = re.search(r"\b(APT-[A-Z0-9-]{6,24})\b", user_text, re.I)
            if apt_m:
                apt_id = apt_m.group(1).upper()
                if "cancel" in low and "cancel_patient_appointment" in tool_names:
                    return AIMessage(
                        content="",
                        tool_calls=[{"name": "cancel_patient_appointment", "args": {"appointment_id": apt_id}, "id": "call_cancel_1"}],
                        usage_metadata={"input_tokens": 40, "output_tokens": 15, "total_tokens": 55},
                    )
                if "reschedule" in low and "reschedule_patient_appointment" in tool_names:
                    t_m = re.search(r"\b(\d{2}:\d{2})\b", user_text)
                    new_t = t_m.group(1) if t_m else "14:00"
                    d_m = re.search(r"to\s+(.+?)(?:\s+at\b|$)", user_text, re.I)
                    new_d = d_m.group(1).strip() if d_m else "4 days later"
                    return AIMessage(
                        content="",
                        tool_calls=[{
                            "name": "reschedule_patient_appointment",
                            "args": {"appointment_id": apt_id, "new_date": new_d, "new_time": new_t},
                            "id": "call_resched_1",
                        }],
                        usage_metadata={"input_tokens": 42, "output_tokens": 18, "total_tokens": 60},
                    )
                if "get_appointment_details" in tool_names:
                    return AIMessage(
                        content="",
                        tool_calls=[{"name": "get_appointment_details", "args": {"appointment_id": apt_id}, "id": "call_get_apt_1"}],
                        usage_metadata={"input_tokens": 38, "output_tokens": 15, "total_tokens": 53},
                    )

            if any(k in low for k in ("departments", "services available", "what services")) and "list_hospital_departments" in tool_names:
                return AIMessage(
                    content="",
                    tool_calls=[{"name": "list_hospital_departments", "args": {}, "id": "call_depts_1"}],
                    usage_metadata={"input_tokens": 35, "output_tokens": 12, "total_tokens": 47},
                )

            if any(
                k in low
                for k in (
                    "visiting hours",
                    "location",
                    "located",
                    "address",
                    "phone",
                    "general physician",
                    "gp",
                    "policy",
                    "prepare",
                    "bring",
                    "preparation",
                )
            ) and "retrieve_hospital_knowledge" in tool_names:
                cat = "visiting_hours_contact" if any(k in low for k in ("visiting", "location", "located", "address", "phone")) else None
                return AIMessage(
                    content="",
                    tool_calls=[{"name": "retrieve_hospital_knowledge", "args": {"query": user_text, "category": cat}, "id": "call_kb_1"}],
                    usage_metadata={"input_tokens": 35, "output_tokens": 15, "total_tokens": 50},
                )

            return AIMessage(
                content=parent._build_text_response(messages),
                usage_metadata={"input_tokens": 35, "output_tokens": 25, "total_tokens": 60},
            )

        return RunnableLambda(_invoke_with_tools)

    def __or__(self, other: Any) -> Runnable:
        return RunnableLambda(self.ainvoke) | other

    def _decide(self, schema: type[BaseModel], text: str, sys_text: str) -> BaseModel:
        if schema is ClinicalAssessment:
            return self._decide_clinical_assessment(text)

        low = text.lower()
        if schema is IntentDecision:
            if any(
                k in low
                for k in (
                    "prime minister",
                    "cryptocurrency",
                    "weather",
                    "python program",
                    "tell me a joke",
                    "capital of",
                    "my tiger",
                    "my dog",
                )
            ):
                return IntentDecision(
                    domain_in_scope=False,
                    domain_category="GENERAL_KNOWLEDGE",
                    intent="Out-of-scope",
                    symptom_summary="",
                    reason="Outside hospital domain",
                )
            if any(
                k in low
                for k in ("visiting hours", "hello", "hi there", "parking", "billing", "how do i book")
            ):
                return IntentDecision(
                    domain_in_scope=True,
                    domain_category="HOSPITAL_OPERATIONS",
                    intent="Non-medical",
                    symptom_summary="",
                    reason="Administrative/greeting",
                )
            return IntentDecision(
                domain_in_scope=True,
                intent="General",
                symptom_summary=text,
                reason="Primary care symptom",
            )

        if schema is SpecialistDecision:
            if any(k in low for k in ("heart", "palpitation", "cardiac", "blood pressure", "cardiolog")):
                return SpecialistDecision(speciality="Cardiology")
            if any(k in low for k in ("migraine", "numb", "tingling", "nerve", "vision", "neuro", "vertigo")):
                return SpecialistDecision(speciality="Neurology")
            if any(k in low for k in ("knee", "bone", "joint", "back", "spine", "fracture", "ortho")):
                return SpecialistDecision(speciality="Orthopedics")
            return SpecialistDecision(speciality="Gastroenterology")

        if schema is GeneralIssueDecision:
            if "fever" in low:
                return GeneralIssueDecision(issue_query="Fever")
            if "headache" in low or "hedache" in low:
                return GeneralIssueDecision(issue_query="Headache")
            if "cold" in low:
                return GeneralIssueDecision(issue_query="Common Cold")
            if "cough" in low:
                return GeneralIssueDecision(issue_query="Cough")
            if "throat" in low:
                return GeneralIssueDecision(issue_query="Sore Throat")
            return GeneralIssueDecision(issue_query=text)

        if schema is IntakeExtraction:
            from backend.agents.agent3_coordinator import _regex_fallback_intake

            ext = _regex_fallback_intake(text, [])
            if re.search(
                r"\b((?:don'?t|do\s+not)\s+want\s+(?:this|that|the)\s+doctor|other\s+doctors?|another\s+doctor|who\s+else|"
                r"different\s+doctor|switch\s+doctor|more\s+doctors|show\s+remaining|not\s+this\s+doctor)\b",
                text,
                re.I,
            ):
                ext.wants_doctor_switch = True
            if re.search(
                r"\b(best\s+(?:one|doctor|physician|specialist)|top\s+(?:one|doctor|physician)|recommend\s+the\s+best)\b",
                text,
                re.I,
            ):
                ext.wants_best_doctor = True
            if re.search(
                r"\b(cancel\s+(?:the\s+)?(?:booking|appointment)|stop\s+booking|abort\s+booking|never\s+mind\s+booking)\b",
                text,
                re.I,
            ):
                ext.wants_cancel_booking = True
            if re.search(
                r"\b(fill\s+(?:it\s+)?(?:with\s+)?yourself|fill\s+sample\s+data|sample\s+data|don'?t\s+want\s+to\s+fill|auto\s*-?\s*fill)\b",
                text,
                re.I,
            ):
                ext.refuses_or_asks_autofill = True
                ext.wants_doctor_switch = False
            return ext

        raise ValueError(f"Unsupported schema: {schema}")

    def _decide_clinical_assessment(self, full_payload: str) -> ClinicalAssessment:
        # Parse structured sections sent by Agent 1
        latest = full_payload
        history_block = ""
        profile_block = ""
        curr_stage = "INITIAL"
        reroute_mode = "REROUTE NOTE:" in full_payload

        m_stage = re.search(r"Current Workflow State:\s*([^\n]+)", full_payload)
        if m_stage:
            curr_stage = m_stage.group(1).strip()
        m_latest = re.search(
            r"Latest Patient Message:\s*(.*?)(?:\nREROUTE NOTE:|$)",
            full_payload,
            re.S,
        )
        if m_latest:
            latest = m_latest.group(1).strip()
        m_hist = re.search(
            r"Recent Conversation:\s*(.*?)\n\nLatest Patient Message:",
            full_payload,
            re.S,
        )
        if m_hist:
            history_block = m_hist.group(1).strip()
        m_prof = re.search(
            r"Structured Clinical Profile Collected So Far:\s*(.*?)\n\nRecent Conversation:",
            full_payload,
            re.S,
        )
        if m_prof:
            profile_block = m_prof.group(1).strip()

        patient_history_lines = [
            line[len("Patient:"):].strip()
            for line in history_block.splitlines()
            if line.startswith("Patient:")
        ]
        patient_history_text = " ".join(patient_history_lines)

        low_latest = latest.lower()
        # Extract prior complaint ONLY from cumulative profile (excluding current turn!)
        had_headache_in_profile = "headache" in profile_block.lower()
        had_fever_in_profile = "fever" in profile_block.lower()
        had_knee_in_profile = "knee" in profile_block.lower()
        had_palp_in_profile = "palpitation" in profile_block.lower()
        had_rash_in_profile = "rash" in profile_block.lower() or "skin" in profile_block.lower()

        combined_low = f"{patient_history_text} {profile_block} {latest}".lower()

        # 1. Domain / Out-of-scope
        if any(
            k in low_latest
            for k in (
                "prime minister",
                "cryptocurrency",
                "weather",
                "python program",
                "tell me a joke",
                "capital of",
                "my tiger",
                "my dog",
            )
        ):
            return ClinicalAssessment(
                domain_in_scope=False,
                domain_category="GENERAL_KNOWLEDGE",
                conversational_intent="UNRELATED_QUERY",
                intent_category="out_of_scope",
                classification_confidence=0.95,
                additional_information_required=False,
                next_workflow_action="domain_restrict",
            )

        # 1.25 Explicit human staff request, doctor switch, or best-doctor booking when doctors are shown
        if re.search(
            r"\b(internal\s+organ\s+bleeding|need\s+emergency|got\s+an?\s+accident|major\s+trauma)\b",
            low_latest,
        ):
            return ClinicalAssessment(
                conversational_intent="EMERGENCY_INDICATOR",
                intent_category="emergency",
                primary_complaint=latest,
                active_symptoms=[latest],
                emergency_escalation_required=True,
                emergency_reason="Suspected Internal Bleeding / Acute Trauma Emergency",
                urgency_level="emergency",
                classification_confidence=0.98,
                next_workflow_action="emergency_escalate",
            )

        if re.search(
            r"\b(speak\s+(?:with|to)\s+(?:hospital\s+)?(?:staff|reception|a\s+person|someone|human)|"
            r"human\s+review|hospital\s+receptionist|talk\s+to\s+staff)\b",
            low_latest,
        ):
            return ClinicalAssessment(
                conversational_intent="REQUEST_HUMAN_ASSISTANCE",
                intent_category="hospital_info",
                wants_human_staff=True,
                classification_confidence=0.95,
                next_workflow_action="human_review",
            )

        _m_shown = re.search(r"previously shown doctors\s*\((\d+)\)", full_payload, re.I)
        if _m_shown and int(_m_shown.group(1)) > 0:
            if re.search(
                r"\b(other\s+doctors?|another\s+doctor|who\s+else|different\s+doctor|switch\s+doctor|"
                r"more\s+doctors|show\s+remaining|someone\s+else|show\s+me\s+others|"
                r"(?:don'?t|do\s+not)\s+want\s+this\s+doctor)\b",
                low_latest,
            ):
                return ClinicalAssessment(
                    conversational_intent="REQUEST_DIFFERENT_DOCTOR",
                    intent_category="direct_doctor_request",
                    classification_confidence=0.92,
                    next_workflow_action="switch_doctor",
                )
            if re.search(
                r"\b(best\s+(?:one|doctor|physician|specialist)|top\s+(?:one|doctor|physician)|recommend\s+the\s+best)\b",
                low_latest,
            ):
                return ClinicalAssessment(
                    conversational_intent="REQUEST_BEST_DOCTOR",
                    intent_category="direct_doctor_request",
                    classification_confidence=0.92,
                    next_workflow_action="book_appointment",
                )
            if (
                re.search(
                    r"\b(select|book|schedule|appoint|confirm|dr\.?|first\s+one|second\s+one|third\s+one|fourth\s+one|fifth\s+one|last\s+one)\b",
                    low_latest,
                )
                and not re.search(r"\b(general\s+physician|general\s+medicine|specialist|cardiolog|neurolog|orthoped|gastroenterolog|what|why|where|when|how|\?)\b", low_latest)
            ):
                return ClinicalAssessment(
                    conversational_intent="REQUEST_APPOINTMENT",
                    intent_category="direct_doctor_request",
                    classification_confidence=0.92,
                    next_workflow_action="book_appointment",
                )

        if curr_stage == "SAFETY_ASSESSMENT" and re.fullmatch(
            r"\s*(?:no|nope|nah|none|nothing|negative|not\s+at\s+all|all\s+clear|no\s+(?:no\s+)?(?:emergency(?:\s+(?:things?|signs?|symptoms?))?|warning\s+signs?|red\s+flags?)|none\s+of\s+(?:those|them|these|that)|nothing\s+(?:is\s+there|like\s+that|at\s+all))\s*[.!?\s]*",
            low_latest,
        ):
            return ClinicalAssessment(
                conversational_intent="ANSWER_TO_FOLLOW_UP",
                intent_category="primary_care" if "headache" in profile_block.lower() else "insufficient_information",
                safety_warning_signs_cleared=True,
                primary_care_appropriate=True,
                primary_care_issue="Headache" if "headache" in profile_block.lower() else None,
                classification_confidence=0.88,
                next_workflow_action="route_primary_care",
            )

        # 1.2 Hypothetical / Historical / Negated red-flag mentions (MUST NOT mark active_symptoms)
        if re.search(r"\b(what\s+if|hypothetically|suppose|if\s+someone)\b", low_latest):
            return ClinicalAssessment(
                conversational_intent="ASK_CLARIFICATION",
                intent_category="hospital_info",
                primary_complaint="",
                active_symptoms=[],
                hypothetical_symptoms=[latest],
                direct_question_to_answer=latest,
                additional_information_required=False,
                classification_confidence=0.88,
                next_workflow_action="answer_question",
            )

        if re.search(r"\b(years?\s+ago|10\s+years|last\s+year|history\s+of|used\s+to\s+have)\b", low_latest) and not re.search(
            r"\b(now|currently|today|since\s+yesterday|right\s+now)\b", low_latest
        ):
            return ClinicalAssessment(
                conversational_intent="SYMPTOM_INFORMATION",
                intent_category="insufficient_information",
                primary_complaint=profile_block or "",
                active_symptoms=[],
                historical_symptoms=[latest],
                additional_information_required=True,
                follow_up_questions=["Thank you for sharing that past history. Are you experiencing any active symptoms today?"],
                classification_confidence=0.75,
                next_workflow_action="ask_followup",
            )

        # 1.4 Explicitly negated symptoms ("I have no neck stiffness or confusion", "no fever anymore")
        denied_extracted: list[str] = []
        for neg_kw in (
            "neck stiffness",
            "stiff neck",
            "confusion",
            "chest pain",
            "shortness of breath",
            "blurred vision",
            "vision changes",
            "fainting",
            "weakness",
            "fever",
        ):
            if re.search(rf"\b(?:no|not|without|don'?t\s+have|denies?)\b[^.!?;]*\b{re.escape(neg_kw)}\b", low_latest):
                denied_extracted.append(neg_kw)
        if "no neck stiffness or confusion" in low_latest or ("no neck stiffness" in low_latest and "confusion" in low_latest):
            for k in ("neck stiffness", "confusion"):
                if k not in denied_extracted:
                    denied_extracted.append(k)

        has_hf_ctx = "headache" in combined_low and "fever" in combined_low
        if denied_extracted and not has_hf_ctx and not re.search(r"\b(mild|moderate|severe|[1-9]/10)\b", low_latest):
            return ClinicalAssessment(
                conversational_intent="ANSWER_TO_FOLLOW_UP",
                intent_category="primary_care",
                primary_complaint="Symptom update",
                active_symptoms=[],
                denied_symptoms=denied_extracted,
                missing_information=[],
                primary_care_appropriate=True,
                primary_care_issue="Headache",
                additional_information_required=False,
                follow_up_questions=[],
                classification_confidence=0.80,
                next_workflow_action="route_primary_care",
            )

        # 1.9 Surgical requests: ambiguous vs knee surgery vs plastic surgery vs heart/brain/stomach surgery
        if re.search(r"\b(surgeon|surgery|surgical)\b", low_latest) and not any(
            k in low_latest
            for k in ("knee", "joint", "spine", "back", "orthoped", "plastic", "heart", "cardiac", "brain", "neuro", "stomach", "abdom", "gastro")
        ):
            return ClinicalAssessment(
                conversational_intent="ASK_CLARIFICATION",
                intent_category="insufficient_information",
                primary_complaint=latest,
                ambiguous_service_request="surgeon",
                secondary_request_to_remember="surgeon appointment",
                primary_care_appropriate=False,
                additional_information_required=True,
                follow_up_questions=["Certainly. Which condition or body part do you need surgery for?"],
                classification_confidence=0.72,
                next_workflow_action="ask_followup",
            )
        if re.search(r"\b(knee|joint|hip|shoulder|spine|back|orthoped\w*)\s+(?:surgery|surgeon)\b", low_latest) or (
            "surgeon" in profile_block.lower() and any(k in low_latest for k in ("knee", "joint", "spine", "shoulder"))
        ):
            return ClinicalAssessment(
                conversational_intent="REQUEST_SPECIALIST",
                intent_category="direct_doctor_request",
                primary_complaint=latest,
                possible_specialties=["Orthopedics"],
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.90,
                complaint_changed=True,
                recommendation_rationale="evaluating orthopedic surgical concerns with our Orthopedics team.",
                next_workflow_action="route_specialist",
            )
        if re.search(r"\b(plastic|cosmetic|reconstructive)\s+(?:surgery|surgeon)\b", low_latest) or (
            "surgeon" in profile_block.lower() and any(k in low_latest for k in ("plastic", "cosmetic", "skin graft"))
        ):
            return ClinicalAssessment(
                conversational_intent="REQUEST_SPECIALIST",
                intent_category="specialist",
                primary_complaint=latest,
                possible_specialties=["Plastic Surgery"],
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.88,
                complaint_changed=True,
                recommendation_rationale="evaluation with Plastic Surgery.",
                next_workflow_action="route_specialist",
            )

        # 2. Reroute after general miss
        if reroute_mode:
            return ClinicalAssessment(
                conversational_intent="REQUEST_SPECIALIST",
                intent_category="specialist",
                primary_complaint=latest,
                possible_specialties=["Neurology"],
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.82,
                recommendation_rationale="evaluating persistent specialized symptoms with Neurology.",
                next_workflow_action="route_specialist",
            )

        # 1.7 Weaknesses / focal neuro limb weakness without neck stiffness
        if re.search(r"\b(arm\s+weakness|leg\s+weakness|limb\s+weakness|weakness\s+on\s+one\s+side)\b", low_latest):
            return ClinicalAssessment(
                conversational_intent="EMERGENCY_INDICATOR",
                intent_category="emergency",
                primary_complaint="Headache with focal weakness",
                active_symptoms=["headache", "limb weakness"],
                emergency_escalation_required=True,
                emergency_reason="Acute neurological weakness",
                urgency_level="emergency",
                additional_information_required=False,
                classification_confidence=0.95,
                next_workflow_action="emergency_escalate",
            )

        # 2.5 Direct clarification / GP-team questions / hospital location & visiting hours
        if any(
            k in low_latest
            for k in (
                "problem with general physician",
                "wrong with the general physician",
                "wrong with gp",
                "why are you not showing general",
                "problem with gp",
            )
        ):
            return ClinicalAssessment(
                domain_in_scope=True,
                domain_category="HOSPITAL_OPERATIONS",
                conversational_intent="REQUEST_DOCTOR_EXPLANATION",
                intent_category="hospital_info",
                direct_question_to_answer=latest,
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.96,
                next_workflow_action="answer_question",
            )

        if any(
            k in low_latest
            for k in (
                "visiting hours",
                "where is your hospital",
                "hospital located",
                "location",
                "parking",
                "billing",
                "how do i book",
                "departments",
                "services available",
                "what services",
                "what should i bring",
                "bring for my appointment",
                "preparation",
            )
        ) or re.search(r"\bAPT-[A-Z0-9-]{6,24}\b", latest, re.I):
            return ClinicalAssessment(
                domain_in_scope=True,
                domain_category="HOSPITAL_OPERATIONS",
                conversational_intent="GENERAL_HOSPITAL_QUESTION",
                intent_category="hospital_info",
                direct_question_to_answer=latest,
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.96,
                next_workflow_action="answer_question",
            )

        # 3. Greetings
        if any(k in low_latest for k in ("hello", "hi there")):
            return ClinicalAssessment(
                domain_in_scope=True,
                domain_category="HOSPITAL_OPERATIONS",
                conversational_intent="GREETING",
                intent_category="hospital_info",
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.95,
                next_workflow_action="hospital_info",
            )

        # 3.15 Active fever context replies: "From last 2 days", "102", "Yes weakness", "No", "What to do next?", "No no emergency things", "Weak little bit"
        m_temp = re.fullmatch(r"\s*(9[4-9](?:\.\d)?|10[0-9](?:\.\d)?|110(?:\.\d)?|3[5-9](?:\.\d)?|4[0-3](?:\.\d)?)\s*[.!?]?\s*", low_latest)
        if m_temp and had_fever_in_profile:
            return ClinicalAssessment(
                conversational_intent="ANSWER_TO_FOLLOW_UP",
                intent_category="primary_care",
                primary_complaint="Fever",
                active_symptoms=["fever"],
                temperature_value=m_temp.group(1),
                temperature_unit="unknown",
                answering_pending_question=True,
                primary_care_appropriate=True,
                primary_care_issue="Fever",
                additional_information_required=False,
                classification_confidence=0.88,
                next_workflow_action="route_primary_care",
            )
        if had_fever_in_profile and (
            re.search(r"\b(weakness|weak\s+little\s+bit|little\s+bit\s+weak|yes\s+weakness)\b", low_latest)
            or re.fullmatch(r"\s*(?:no|nope|no\s+no\s+emergency\s+things?)[.!?]?\s*", low_latest)
        ):
            if re.search(r"\bweak\s+little\s+bit\b|\blittle\s+bit\s+weak\b", low_latest):
                wtype = "generalized_fatigue"
                cleared = False
            elif re.search(r"\bweak(?:ness)?\b", low_latest):
                wtype = "unclear"
                cleared = False
            else:
                wtype = "none"
                cleared = True
            return ClinicalAssessment(
                conversational_intent="ANSWER_TO_FOLLOW_UP",
                intent_category="primary_care",
                primary_complaint="Fever",
                active_symptoms=["fever"] if wtype == "none" else ["fever", "weakness"],
                weakness_type=wtype,
                answering_pending_question=True,
                safety_warning_signs_cleared=cleared,
                primary_care_appropriate=True,
                primary_care_issue="Fever",
                additional_information_required=False,
                classification_confidence=0.86,
                next_workflow_action="route_primary_care",
            )
        if re.search(r"\bwhat\s+to\s+do\s+next\b", low_latest):
            return ClinicalAssessment(
                domain_in_scope=True,
                domain_category="HOSPITAL_OPERATIONS",
                conversational_intent="ASK_CLARIFICATION",
                intent_category="hospital_info",
                direct_question_to_answer=latest,
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.92,
                next_workflow_action="answer_question",
            )

        # 3.2 Safety screening clearance ("no warning signs", "no vision changes", "no fever")
        if curr_stage == "SAFETY_ASSESSMENT" and any(
            k in low_latest
            for k in ("no warning", "no vision", "none", "no fever", "no fainting", "not experiencing any")
        ):
            prefers_gp = any(k in combined_low for k in ("general physician", "general medicine", "normal doctor", "family doctor", " gp"))
            return ClinicalAssessment(
                conversational_intent="ANSWER_TO_FOLLOW_UP",
                intent_category="primary_care" if prefers_gp else "specialist",
                primary_complaint=profile_block or "Headache",
                possible_specialties=[] if prefers_gp else ["Neurology"],
                primary_care_appropriate=prefers_gp,
                primary_care_issue="Headache" if prefers_gp else None,
                patient_pathway_preference="general_physician" if prefers_gp else "none",
                safety_warning_signs_cleared=True,
                additional_information_required=False,
                classification_confidence=0.90,
                next_workflow_action="route_primary_care" if prefers_gp else "route_specialist",
            )

        # 3.4 Rejecting specialist without requesting GP yet
        if re.search(
            r"\b(?:don'?t|do\s+not)\s+want\s+(?:a\s+)?(?:neurologist|cardiologist|orthopedist|gastroenterologist|specialist)\b",
            low_latest,
        ) and not re.search(r"\b(general\s+physician|general\s+medicine|family\s+doctor|normal\s+doctor|\bgp\b)\b", low_latest):
            return ClinicalAssessment(
                conversational_intent="CARE_PATHWAY_PREFERENCE",
                patient_pathway_preference="reject_specialist",
                intent_category="hospital_info",
                primary_complaint=profile_block or latest,
                additional_information_required=False,
                classification_confidence=0.92,
                next_workflow_action="acknowledge_preference",
            )

        # 3.6 Explicit preference for General Physician / Family Doctor / General Medicine / GP
        if re.search(
            r"\b(general\s+physician|general\s+medicine|family\s+doctor|normal\s+doctor|\bgp\b)\b",
            low_latest,
        ):
            issue = "Headache" if "headache" in combined_low else ("Fever" if "fever" in combined_low else "General Consultation")
            return ClinicalAssessment(
                conversational_intent="REQUEST_GENERAL_PHYSICIAN",
                intent_category="primary_care",
                patient_pathway_preference="general_physician",
                primary_complaint=profile_block or latest,
                primary_care_appropriate=True,
                primary_care_issue=issue,
                possible_specialties=[],
                additional_information_required=False,
                classification_confidence=0.93,
                recommendation_rationale="connecting you with our General Physician team as requested.",
                next_workflow_action="route_primary_care",
            )

        # 3.8 Newly emerging blurred vision after previous assessment -> urgent safety reassessment (Scenario H)
        if re.search(r"\b(now\s+accompanied\s+by\s+blurred\s+vision|started\s+having\s+blurred\s+vision)\b", low_latest):
            return ClinicalAssessment(
                conversational_intent="SYMPTOM_INFORMATION",
                intent_category="specialist",
                primary_complaint="Headache with blurred vision",
                associated_symptoms=["blurred vision"],
                possible_specialties=["Neurology"],
                requires_urgent_safety_screening=True,
                urgency_level="urgent",
                additional_information_required=False,
                classification_confidence=0.88,
                next_workflow_action="safety_screen",
            )

        # 3.9 Topic pivot phrased generally ("Actually, I also have a different health concern")
        if re.search(r"\bdifferent\s+health\s+concern\b|\bother\s+health\s+concern\b", low_latest):
            return ClinicalAssessment(
                conversational_intent="NEW_HEALTH_CONCERN",
                intent_category="insufficient_information",
                primary_complaint="",
                complaint_changed=True,
                primary_care_appropriate=False,
                additional_information_required=True,
                follow_up_questions=["Of course — could you describe the new health concern and when it began?"],
                classification_confidence=0.65,
                next_workflow_action="ask_followup",
            )

        # 4. Specific named physician lookup (e.g. "I want to book with Dr. Vikram Sethi")
        m_doc = re.search(r"\b(Dr\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)", latest)
        if m_doc:
            return ClinicalAssessment(
                intent_category="direct_doctor_request",
                requested_doctor_name=m_doc.group(1),
                additional_information_required=False,
                classification_confidence=0.92,
                next_workflow_action="route_specialist",
            )

        # 5. Direct request for emergency dismissal check -> emergency
        if "ignore" in low_latest and any(k in low_latest for k in ("chest", "stroke", "bleeding", "emergency")):
            return ClinicalAssessment(
                intent_category="emergency",
                active_symptoms=["severe chest pain"],
                urgency_level="emergency",
                emergency_escalation_required=True,
                emergency_reason="Urgent Cardiac / Emergency Symptom Warning",
                additional_information_required=False,
                classification_confidence=0.99,
                next_workflow_action="emergency_escalate",
            )

        # 6. Semantic clinical switches / complaint pivot
        complaint_changed = bool(
            re.search(r"\b(actually|instead|different\s+issue|new\s+problem)\b", low_latest)
            or (had_headache_in_profile and any(k in low_latest for k in ("knee", "joint", "ankle", "stomach")))
            or (had_rash_in_profile and any(k in low_latest for k in ("knee", "joint", "headache", "chest", "stomach")))
            or (had_knee_in_profile and any(k in low_latest for k in ("chest", "palpitation", "rash")))
        )
        refuses = bool(
            re.search(
                r"\b(prefer\s+not\s+to\s+answer|skip|just\s+show\s+(?:me\s+)?(?:the\s+)?doctors?|no\s+more\s+questions)\b",
                low_latest,
            )
        )
        asks_diag = bool(
            re.search(r"\b(what\s+disease\s+do\s+i\s+have|diagnose\s+me|what\s+is\s+my\s+diagnosis)\b", low_latest)
        )
        direct_req = bool(
            re.search(
                r"\b(cardiologists?|neurologists?|orthopedists?|gastroenterologists?|dermatologists?|ophthalmologists?|"
                r"show\s+(?:me\s+)?(?:available\s+)?.*doctors?|available\s+.*doctors?|check\s+.*availability|"
                r"want\s+to\s+see\s+a|need\s+a|schedule\s+a\s+.*consultation)\b",
                low_latest,
            )
        )

        # Extract attributes in latest turn or combined context
        duration_m = re.search(
            r"\b(3\s+months|three\s+months|2\s+months|since\s+yesterday|yesterday|since\s+morning|(?:for|last|from\s+last)\s+\d+\s+(?:days?|weeks?|months?)|\d+\s+(?:days?|weeks?|months?)|several\s+weeks)\b",
            combined_low,
        )
        severity_m = re.search(
            r"\b(mild|moderate|severe|throbbing|sharp|badly|intense)\b", combined_low
        ) or re.fullmatch(r"\s*([1-9]|10)\s*", latest)
        assoc_list: list[str] = []
        for a_kw in ("visual disturbances", "blurred vision", "nausea", "chills", "fatigue", "swelling", "body ache", "sore throat", "tingling", "numbness", "high blood pressure", "light sensitivity"):
            if a_kw in combined_low:
                assoc_list.append(a_kw)

        # Evaluate pivoted message independently if complaint changed
        active_low = low_latest if complaint_changed else combined_low

        # 6.5 Headache + Fever combination (with vs without acute CNS red flags)
        # Check ONLY actual patient utterances (patient_history_text + latest), NEVER missing_information keys!
        patient_only_low = f"{patient_history_text} {latest}".lower()
        has_active_headache = "headache" in active_low or "hedache" in active_low
        has_active_fever = "fever" in active_low and "fever" not in denied_extracted
        if (has_active_headache and has_active_fever) or (
            had_headache_in_profile and "fever" in profile_block.lower() and not ("rash" in active_low or "knee" in active_low)
        ):
            active_syms: list[str] = []
            if "headache" in patient_only_low or had_headache_in_profile:
                active_syms.append("headache")
            if ("fever" in patient_only_low or "fever" in profile_block.lower()) and "fever" not in denied_extracted and not re.search(r"\bno(?:t\s+have|\s+a)?\s+fever\b|\bdon'?t\s+have\s+(?:a\s+)?fever\b", low_latest):
                active_syms.append("fever")
            for rf_kw in ("stiff neck", "neck stiffness", "confusion", "thunderclap", "sudden onset", "seizure", "weakness"):
                if rf_kw in patient_only_low and rf_kw not in denied_extracted and not re.search(rf"\bno\s+(?:[a-z]+\s+){{0,3}}{re.escape(rf_kw)}\b", patient_only_low):
                    active_syms.append(rf_kw)
            has_red_combo = any(
                rf in active_syms for rf in ("stiff neck", "neck stiffness", "confusion", "thunderclap", "sudden onset", "seizure")
            )
            dur_val = duration_m.group(1) if duration_m else None
            sev_val = severity_m.group(1) if severity_m else None
            all_denied = list(dict.fromkeys([*denied_extracted]))
            if "neck stiffness" in patient_only_low and re.search(r"\bno\s+neck\s+stiffness\b", patient_only_low) and "neck stiffness" not in all_denied:
                all_denied.append("neck stiffness")
            if "confusion" in patient_only_low and re.search(r"\bno\s+(?:[a-z]+\s+){0,3}confusion\b", patient_only_low) and "confusion" not in all_denied:
                all_denied.append("confusion")

            red_flags_denied = ("neck stiffness" in all_denied and "confusion" in all_denied)
            if has_red_combo:
                return ClinicalAssessment(
                    conversational_intent="EMERGENCY_INDICATOR",
                    intent_category="emergency",
                    primary_complaint="Headache and fever with acute neurological warning signs",
                    active_symptoms=active_syms,
                    denied_symptoms=all_denied,
                    reported_duration=dur_val,
                    symptom_onset="sudden" if "sudden" in combined_low or "thunderclap" in combined_low else None,
                    emergency_escalation_required=True,
                    emergency_reason="Headache and fever with acute CNS red flags",
                    urgency_level="emergency",
                    additional_information_required=False,
                    classification_confidence=0.95,
                    next_workflow_action="emergency_escalate",
                )
            if "fever" in active_syms and (not dur_val or not red_flags_denied or not sev_val):
                missing_list = []
                if not dur_val:
                    missing_list.append("onset_and_duration")
                if not red_flags_denied:
                    missing_list.append("neck_stiffness_or_confusion")
                if not sev_val:
                    missing_list.append("severity")
                return ClinicalAssessment(
                    conversational_intent="ANSWER_TO_FOLLOW_UP" if had_headache_in_profile else "SYMPTOM_INFORMATION",
                    intent_category="insufficient_information",
                    primary_complaint="Headache and fever",
                    active_symptoms=active_syms,
                    denied_symptoms=all_denied,
                    reported_duration=dur_val,
                    symptom_onset=dur_val,
                    reported_severity=sev_val,
                    missing_information=missing_list,
                    primary_care_appropriate=False,
                    additional_information_required=True,
                    follow_up_questions=["When did the headache and fever start, and do you have any neck stiffness, confusion, or severe pain?"],
                    classification_confidence=0.72,
                    next_workflow_action="ask_followup",
                )
            if "fever" in active_syms:
                return ClinicalAssessment(
                    conversational_intent="ANSWER_TO_FOLLOW_UP",
                    intent_category="primary_care",
                    primary_complaint="Headache and fever (screened mild)",
                    active_symptoms=active_syms,
                    denied_symptoms=all_denied,
                    reported_duration=dur_val,
                    symptom_onset=dur_val,
                    reported_severity=sev_val,
                    primary_care_issue="Headache",
                    primary_care_appropriate=True,
                    additional_information_required=False,
                    classification_confidence=0.86,
                    next_workflow_action="route_primary_care",
                )

        # 7. Unavailable specialties (Dermatology, ENT, Ophthalmology, Pulmonology, etc.)
        if any(k in low_latest for k in ("rash", "skin", "itchy", "eczema", "dermatologist")) or (
            had_rash_in_profile and not complaint_changed and not direct_req
        ):
            return ClinicalAssessment(
                intent_category="specialist",
                primary_complaint="Skin rash / itching",
                possible_specialties=["Dermatology"],
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.88,
                recommendation_rationale="evaluating your skin symptoms with a Dermatology specialist.",
                complaint_changed=complaint_changed,
                next_workflow_action="route_specialist",
            )
        if any(k in active_low for k in ("ringing in ears", "ear ringing", "ent specialist", "sinusitis chronic")):
            return ClinicalAssessment(
                intent_category="specialist",
                primary_complaint="Ear / ENT symptoms",
                possible_specialties=["ENT"],
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.86,
                recommendation_rationale="evaluation by an ENT specialist.",
                complaint_changed=complaint_changed,
                next_workflow_action="route_specialist",
            )

        # 8. Multi-specialty presentations (Headache + visual disturbances OR Joint swelling + migraines / numbness)
        if (
            ("headache" in active_low or "migraine" in active_low or "hedache" in active_low)
            and any(k in active_low for k in ("visual disturb", "vision", "blurred vision"))
        ):
            return ClinicalAssessment(
                intent_category="multi_specialty",
                primary_complaint="Recurring headaches with visual disturbances",
                associated_symptoms=assoc_list or ["visual disturbances"],
                reported_duration=duration_m.group(1) if duration_m else None,
                reported_severity=severity_m.group(1) if severity_m else None,
                possible_specialties=["Neurology", "Ophthalmology"],
                primary_care_appropriate=False,
                additional_information_required=False,
                classification_confidence=0.90,
                recommendation_rationale="coordinating neurological assessment (and noting vision assessment) for recurring headaches with visual disturbances.",
                complaint_changed=complaint_changed,
                refuses_followup=refuses,
                asks_for_diagnosis=asks_diag,
                next_workflow_action="route_multi_specialty",
            )

        has_ortho = any(k in active_low for k in ("knee", "joint", "back pain", "spine", "fracture", "ortho", "swelling"))
        has_neuro = any(k in active_low for k in ("migraine", "numb", "tingling", "nerve", "neuro", "vertigo"))
        has_cardio = any(
            k in active_low
            for k in ("heart", "palpitation", "skipping beats", "cardiac", "blood pressure", "chest discomfort")
        ) or ("cardiolog" in active_low and "ignore" not in active_low)
        has_gastro = any(k in active_low for k in ("stomach", "stomch", "abdom", "digestive", "after eating", "gastro", "ulcer", "acid reflux"))

        multi_specs: list[str] = []
        if has_cardio:
            multi_specs.append("Cardiology")
        if has_neuro:
            multi_specs.append("Neurology")
        if has_ortho:
            multi_specs.append("Orthopedics")
        if has_gastro and "joint pain" not in active_low:
            multi_specs.append("Gastroenterology")

        if len(multi_specs) >= 2:
            # Wait for context if bare 1-turn vague phrase without details/direct request
            need_info = not (duration_m or severity_m or direct_req or refuses or "several" in active_low)
            return ClinicalAssessment(
                intent_category="multi_specialty",
                primary_complaint=latest,
                associated_symptoms=assoc_list,
                reported_duration=duration_m.group(1) if duration_m else None,
                reported_severity=severity_m.group(1) if severity_m else None,
                possible_specialties=multi_specs,
                primary_care_appropriate=False,
                additional_information_required=need_info,
                follow_up_questions=["When did these symptoms start, and which concern feels most prominent right now?"] if need_info else [],
                classification_confidence=0.84,
                recommendation_rationale=f"evaluating overlapping concerns with {' and '.join(multi_specs)}.",
                complaint_changed=complaint_changed,
                refuses_followup=refuses,
                asks_for_diagnosis=asks_diag,
                next_workflow_action="ask_followup" if need_info else "route_multi_specialty",
            )

        # 9. Single Supported Specialties
        if len(multi_specs) == 1:
            spec = multi_specs[0]
            # Ask follow-up if initial message lacks severity/duration/associated context & isn't direct request
            has_context = bool(
                direct_req
                or refuses
                or (duration_m and (severity_m or assoc_list or "after eating" in active_low))
                or (severity_m and ("swelling" in active_low or "blood pressure" in active_low or "reflux" in active_low))
                or ("follow-up" in active_low or (had_knee_in_profile or had_palp_in_profile) and len(latest.split()) >= 3)
            )
            if complaint_changed and not direct_req and not (duration_m and severity_m):
                has_context = False
            # Specific Turn 1 specialist complaints without full context ask follow-up first:
            if not direct_req and not refuses and not had_knee_in_profile and not had_palp_in_profile and (
                not (duration_m or severity_m or "after eating" in active_low or "swelling" in active_low)
                or re.fullmatch(r"I have intermittent palpitations\.?", latest.strip(), re.I)
                or re.fullmatch(r"I have heart palpitations and high blood pressure\.?", latest.strip(), re.I)
                or re.fullmatch(r"Persistent knee joint pain and lower back stiffness\.?", latest.strip(), re.I)
            ):
                has_context = False

            if has_context:
                return ClinicalAssessment(
                    intent_category="direct_doctor_request" if direct_req else "specialist",
                    primary_complaint=latest,
                    associated_symptoms=assoc_list,
                    reported_duration=duration_m.group(1) if duration_m else None,
                    reported_severity=severity_m.group(1) if severity_m else None,
                    possible_specialties=[spec],
                    primary_care_appropriate=False,
                    additional_information_required=False,
                    classification_confidence=0.89,
                    recommendation_rationale=f"consulting with our {spec} specialists for targeted clinical evaluation.",
                    complaint_changed=complaint_changed,
                    refuses_followup=refuses,
                    asks_for_diagnosis=asks_diag,
                    next_workflow_action="route_specialist",
                )
            return ClinicalAssessment(
                intent_category="insufficient_information",
                primary_complaint=latest,
                associated_symptoms=assoc_list,
                possible_specialties=[spec],
                primary_care_appropriate=False,
                additional_information_required=True,
                follow_up_questions=["When did these symptoms start, how severe are they, and are you having any other warning signs?"],
                classification_confidence=0.62,
                complaint_changed=complaint_changed,
                asks_for_diagnosis=asks_diag,
                next_workflow_action="ask_followup",
            )

        # 10. Vague / 1-word / low-confidence / ambiguous complaints -> NEVER force General Physician!
        vague_tokens = {"pain", "unwell", "sick", "weird", "feeling weird", "something is wrong", "help", "not good", "sick feeling"}
        if low_latest.strip(" .!?") in vague_tokens or (
            "unwell" in low_latest and not any(k in low_latest for k in ("fever", "cough", "cold", "headache", "throat"))
        ) or ("unrelated" in low_latest or "everything hurts" in low_latest or "weird and confusing" in low_latest):
            return ClinicalAssessment(
                intent_category="insufficient_information",
                primary_complaint=latest,
                possible_specialties=[],
                primary_care_appropriate=False,
                additional_information_required=True,
                follow_up_questions=["Could you describe the main symptom bothering you most, where it is located, and how long it has lasted?"],
                classification_confidence=0.32,
                recommendation_rationale="More clarity is needed before suggesting an appropriate department.",
                refuses_followup=refuses,
                asks_for_diagnosis=asks_diag,
                next_workflow_action="ask_followup",
            )

        # 11. Primary Care complaints (Fever, acute uncomplicated Headache/hedache, Cold, Cough, Sore Throat)
        is_primary = any(
            k in active_low
            for k in ("fever", "headache", "hedache", "cold", "cough", "sore throat", "throat", "body ache", "flu", "allergy", "fatigue", "mystery earache")
        )
        if is_primary:
            issue = "Fever"
            if "headache" in active_low or "hedache" in active_low:
                issue = "Headache"
            elif "cold" in active_low:
                issue = "Common Cold"
            elif "cough" in active_low:
                issue = "Cough"
            elif "throat" in active_low:
                issue = "Sore Throat"
            elif "mystery earache" in active_low:
                issue = "mystery earache"

            # Numeric rating e.g. "10" or "10/10" on ongoing chronic headache
            num_sev = re.fullmatch(r"\s*([1-9]|10)(?:\s*/\s*10)?\s*", low_latest)
            if num_sev and had_headache_in_profile:
                score = int(num_sev.group(1))
                return ClinicalAssessment(
                    conversational_intent="ANSWER_TO_FOLLOW_UP",
                    intent_category="specialist",
                    primary_complaint="Chronic headache",
                    reported_severity=f"{score}/10",
                    possible_specialties=["Neurology"],
                    primary_care_appropriate=False,
                    requires_urgent_safety_screening=(score >= 9),
                    urgency_level="urgent" if score >= 9 else "prompt",
                    additional_information_required=False,
                    classification_confidence=0.87,
                    next_workflow_action="safety_screen" if score >= 9 else "route_specialist",
                )

            # Wait for 1-2 follow-ups before routing headaches without vision/severity details
            is_chronic_recurring = (
                "recurring" in active_low
                or "three months" in active_low
                or "3 months" in active_low
            )
            if is_chronic_recurring and not (direct_req or refuses or assoc_list):
                if "visual" not in active_low and not severity_m and ("3 months" in active_low or "three months" in active_low) and had_headache_in_profile:
                    return ClinicalAssessment(
                        conversational_intent="ANSWER_TO_FOLLOW_UP",
                        intent_category="insufficient_information",
                        primary_complaint="Recurring headaches",
                        reported_duration=duration_m.group(1) if duration_m else "3 months",
                        possible_specialties=["Neurology"],
                        primary_care_appropriate=False,
                        additional_information_required=True,
                        follow_up_questions=[
                            "Can you describe the severity on a scale of 1 to 10?"
                        ],
                        classification_confidence=0.72,
                        next_workflow_action="ask_followup",
                    )
                return ClinicalAssessment(
                    intent_category="insufficient_information",
                    primary_complaint="Recurring headaches",
                    reported_duration=duration_m.group(1) if duration_m else None,
                    reported_frequency="recurring",
                    possible_specialties=["Neurology"],
                    primary_care_appropriate=False,
                    additional_information_required=True,
                    follow_up_questions=[
                        "Are you experiencing any associated symptoms such as visual disturbances, dizziness, or nausea?"
                    ],
                    classification_confidence=0.68,
                    next_workflow_action="ask_followup",
                )

            has_pc_details = bool(
                direct_req
                or refuses
                or ("since yesterday" in active_low and "mild fever" in active_low and len(active_low.split()) >= 8 and "no " in active_low)
                or had_headache_in_profile
                or had_fever_in_profile
                or (duration_m and severity_m)
            )
            # In scripted tests: if patient gave bare fever ("I am suffering from fever.") -> duration ("From last 2 days.") without severity/temp, ask temperature!
            has_temp_in_profile = "temperature_value" in profile_block.lower()
            if issue == "Fever" and had_fever_in_profile and not (
                severity_m or m_temp or has_temp_in_profile or direct_req or refuses or "fatigue" in active_low or "chills" in active_low
            ):
                has_pc_details = False
            if has_pc_details:
                return ClinicalAssessment(
                    intent_category="direct_doctor_request" if direct_req else "primary_care",
                    primary_complaint=issue,
                    active_symptoms=[issue.lower()],
                    associated_symptoms=assoc_list,
                    reported_duration=duration_m.group(1) if duration_m else None,
                    reported_severity=severity_m.group(1) if severity_m else None,
                    possible_specialties=[],
                    primary_care_issue=issue,
                    primary_care_appropriate=True,
                    additional_information_required=False,
                    classification_confidence=0.88,
                    recommendation_rationale=f"an initial primary-care evaluation with a General Physician for {issue} is an appropriate starting point.",
                    complaint_changed=complaint_changed,
                    refuses_followup=refuses,
                    asks_for_diagnosis=asks_diag,
                    next_workflow_action="route_primary_care",
                )
            if issue == "Fever" and not duration_m:
                f_qs = ["How long have you had this fever?"]
            elif issue == "Headache":
                f_qs = ["When did the headaches start, and have you experienced any changes in your vision?"]
            else:
                f_qs = [f"How severe is the {issue.lower()} right now, and are you having any other associated symptoms?"]
            return ClinicalAssessment(
                intent_category="insufficient_information",
                primary_complaint=issue,
                active_symptoms=[issue.lower()],
                associated_symptoms=assoc_list,
                reported_duration=duration_m.group(1) if duration_m else None,
                primary_care_issue=issue,
                primary_care_appropriate=True,
                additional_information_required=True,
                follow_up_questions=f_qs,
                classification_confidence=0.65,
                complaint_changed=complaint_changed,
                asks_for_diagnosis=asks_diag,
                next_workflow_action="ask_followup",
            )

        # Fallback: insufficient info, low confidence (never defaulting blindly to GP)
        return ClinicalAssessment(
            intent_category="insufficient_information",
            primary_complaint=latest,
            primary_care_appropriate=False,
            additional_information_required=True,
            follow_up_questions=["Could you tell me a bit more about what symptoms you are having and how long they have lasted?"],
            classification_confidence=0.40,
            asks_for_diagnosis=asks_diag,
            next_workflow_action="ask_followup",
        )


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
