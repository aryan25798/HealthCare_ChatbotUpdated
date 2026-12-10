"""LangGraph state definition and structured output contracts for hospital agents."""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class HospitalAgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    session_id: str
    user_input: str
    hop_count: int

    emergency_flag: bool
    emergency_category: str | None

    intent: str  # "Specialised" | "General" | "Non-medical" | "Emergency"
    speciality_or_issue: str | None
    care_type: str | None  # "Specialised" | "General"
    mcp_server_used: str | None

    retrieved_doctors: list[dict[str, Any]]
    rejected_doctors: list[str]
    guidance_steps: list[str]
    selected_doctor: str | None

    patient_intake: dict[str, Any]
    booking_confirmed: bool
    appointment_id: str | None

    fallback_triggered: bool
    doctor_switch_requested: bool
    reroute_reason: str | None
    next_route: str | None

    final_response: str
    agent_route: str

    llm_provider: str
    llm_model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    latency_ms: int


class IntentDecision(BaseModel):
    """Agent 1 structured classification output."""

    intent: Literal["Specialised", "General", "Non-medical"] = Field(
        description=(
            "Specialised for heart/chest/cardiac, brain/nerve/seizure/dizziness/migraine, "
            "bone/joint/spine/fracture, or persistent GI/liver/abdominal specialist issues; "
            "General for common primary-care symptoms like fever, cold, cough, sore throat, "
            "mild headache, body ache, seasonal flu, mild acidity, fatigue, or allergies; "
            "Non-medical for greetings, hospital hours, billing, or non-clinical topics."
        )
    )
    symptom_summary: str = Field(
        default="",
        description="Brief, non-diagnostic clinical summary of the user's reported symptoms.",
    )
    reason: str = Field(
        default="",
        description="Short rationale for routing.",
    )


class SpecialistDecision(BaseModel):
    """Agent 2A structured speciality mapping output."""

    speciality: Literal[
        "Cardiology", "Neurology", "Orthopedics", "Gastroenterology"
    ] = Field(
        description="Best matching clinical speciality from the 4 supported departments."
    )
    clarifying_note: str = Field(
        default="",
        description="Optional neutral clarifying question if symptom duration/severity is unclear.",
    )


class GeneralIssueDecision(BaseModel):
    """Agent 2B structured general symptom extraction output."""

    issue_query: str = Field(
        description="Concise symptom or issue phrase to query the general physician roster (e.g. 'Fever', 'Headache', 'Cough')."
    )
    clarifying_note: str = Field(
        default="",
        description="Optional neutral clarifying question if symptom details are brief.",
    )


class IntakeExtraction(BaseModel):
    """Agent 3 structured extraction for doctor switching, selection, and intake details."""

    wants_doctor_switch: bool = Field(
        default=False,
        description="True if the patient asks to see other/different doctors or rejects a suggested doctor.",
    )
    rejected_doctor_names: list[str] = Field(
        default_factory=list,
        description="Specific doctor names the patient declined, if named.",
    )
    selected_doctor: str | None = Field(
        default=None,
        description="Exact doctor name the patient chose for booking, if stated.",
    )
    full_name: str | None = Field(default=None, description="Patient full name if provided.")
    age: int | None = Field(default=None, description="Patient age in years if provided.")
    gender: str | None = Field(default=None, description="Patient gender if provided.")
    phone: str | None = Field(default=None, description="Patient phone number if provided.")
    email: str | None = Field(default=None, description="Patient email address if provided.")
    appointment_date: str | None = Field(
        default=None,
        description="Requested appointment date in YYYY-MM-DD format if provided.",
    )
    appointment_time: str | None = Field(
        default=None,
        description="Requested appointment time in HH:MM 24-hour format if provided.",
    )
    blood_group: str | None = Field(default=None, description="Blood group if provided.")
    emergency_contact: str | None = Field(
        default=None, description="Emergency contact name/phone if provided."
    )
    confirm_booking: bool = Field(
        default=False,
        description="True when the patient explicitly confirms booking or provides complete booking details to schedule.",
    )
