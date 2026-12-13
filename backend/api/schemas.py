"""Pydantic v2 request and response contracts for Patient Portal & Super-Admin Portal."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ChatRequest(BaseModel):
    session_id: str | None = Field(default=None, max_length=128)
    message: str = Field(min_length=1, max_length=4000)


class StopGenerationRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=128)
    generation_id: str | None = Field(default=None, max_length=128)


class DoctorItem(BaseModel):
    id: int | None = None
    doctor_name: str
    speciality_name: str | None = None
    issue_name: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    emergency_flag: bool = False
    emergency_category: str | None = None
    intent: str = "Non-medical"
    care_type: str | None = None
    speciality_or_issue: str | None = None
    mcp_server_used: str | None = None
    doctors: list[dict[str, Any]] = Field(default_factory=list)
    rejected_doctors: list[str] = Field(default_factory=list)
    guidance_steps: list[str] = Field(default_factory=list)
    selected_doctor: str | None = None
    selected_doctor_id: str | int | None = None
    pending_field: str | None = None
    pending_question: str | None = None
    extracted_field: str | None = None
    appointment_draft_status: str | None = None
    booking_confirmed: bool = False
    appointment_id: str | None = None
    fallback_triggered: bool = False
    workflow_stage: str = "INITIAL"
    response_type: str = "conversational"
    care_pathway: str | None = None
    care_disposition: str | None = None
    policy_rationale: str | None = None
    conversational_intent: str | None = None
    transition_reason: str | None = None
    possible_specialties: list[str] = Field(default_factory=list)
    unsupported_specialties: list[str] = Field(default_factory=list)
    classification_confidence: float | None = None
    confidence_band: str | None = None
    generation_status: str = "COMPLETED"
    generation_id: str | None = None
    agent_route: str = ""
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    retrieved_knowledge_docs: list[dict[str, Any]] = Field(default_factory=list)
    llm_provider: str = ""
    llm_model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: int = 0


class BookAppointmentRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    age: int = Field(ge=0, le=120)
    gender: str = Field(min_length=1, max_length=32)
    phone: str = Field(min_length=7, max_length=32)
    email: EmailStr
    doctor_name: str = Field(min_length=3, max_length=200)
    speciality_or_issue: str | None = Field(default=None, max_length=160)
    care_type: Literal["Specialised", "General"] | None = None
    appointment_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    appointment_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    symptoms_summary: str = Field(default="", max_length=2000)
    blood_group: str | None = Field(default=None, max_length=16)
    emergency_contact: str | None = Field(default=None, max_length=120)


class AppointmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    appointment_id: str
    patient_id: str
    patient_name: str
    doctor_name: str
    speciality_or_issue: str
    care_type: str
    appointment_date: str
    appointment_time: str
    symptoms_summary: str
    status: str
    created_at: datetime
    updated_at: datetime


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    patient_id: str
    full_name: str
    age: int
    gender: str
    phone: str
    email: str
    blood_group: str | None = None
    emergency_contact: str | None = None
    created_at: datetime


class AdminAppointmentCreate(BaseModel):
    patient_id: str | None = Field(default=None, max_length=64)
    full_name: str = Field(min_length=2, max_length=200)
    age: int = Field(ge=0, le=120)
    gender: str = Field(min_length=1, max_length=32)
    phone: str = Field(min_length=7, max_length=32)
    email: EmailStr
    doctor_name: str = Field(min_length=3, max_length=200)
    speciality_or_issue: str = Field(min_length=2, max_length=160)
    care_type: Literal["Specialised", "General"]
    appointment_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    appointment_time: str = Field(pattern=r"^\d{2}:\d{2}$")
    symptoms_summary: str = Field(default="", max_length=2000)
    status: Literal["Scheduled", "Completed", "Cancelled", "Rescheduled"] = "Scheduled"
    blood_group: str | None = Field(default=None, max_length=16)
    emergency_contact: str | None = Field(default=None, max_length=120)


class AdminAppointmentUpdate(BaseModel):
    doctor_name: str | None = Field(default=None, min_length=3, max_length=200)
    speciality_or_issue: str | None = Field(default=None, min_length=2, max_length=160)
    care_type: Literal["Specialised", "General"] | None = None
    appointment_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    appointment_time: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    status: Literal["Scheduled", "Completed", "Cancelled", "Rescheduled"] | None = None
    symptoms_summary: str | None = Field(default=None, max_length=2000)


class AdminPatientCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    age: int = Field(ge=0, le=120)
    gender: str = Field(min_length=1, max_length=32)
    phone: str = Field(min_length=7, max_length=32)
    email: EmailStr
    blood_group: str | None = Field(default=None, max_length=16)
    emergency_contact: str | None = Field(default=None, max_length=120)


class AdminPatientUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    age: int | None = Field(default=None, ge=0, le=120)
    gender: str | None = Field(default=None, min_length=1, max_length=32)
    phone: str | None = Field(default=None, min_length=7, max_length=32)
    email: EmailStr | None = None
    blood_group: str | None = Field(default=None, max_length=16)
    emergency_contact: str | None = Field(default=None, max_length=120)


class SpecialistDoctorPayload(BaseModel):
    speciality_name: Literal[
        "Cardiology", "Neurology", "Orthopedics", "Gastroenterology"
    ]
    doctor_name: str = Field(min_length=3, max_length=200)


class SpecialistGuidancePayload(BaseModel):
    description: str = Field(min_length=10, max_length=4000)


class GeneralPhysicianPayload(BaseModel):
    issue_name: str = Field(min_length=2, max_length=160)
    doctor_name: str = Field(min_length=3, max_length=200)


class AIUsageLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    log_id: str
    session_id: str
    patient_name: str | None = None
    llm_provider: str
    llm_model: str
    agent_route: str
    intent_classified: str
    speciality_or_issue: str | None = None
    mcp_server_used: str | None = None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    latency_ms: int
    emergency_flag: bool
    created_at: datetime


class AdminAuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    audit_id: str
    actor: str
    action: str
    entity_type: str
    entity_id: str
    details_json: str
    created_at: datetime
