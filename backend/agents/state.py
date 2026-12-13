"""LangGraph state definition and structured output contracts for hospital agents."""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field

ConversationalIntent = Literal[
    "GREETING",
    "NEW_HEALTH_CONCERN",
    "ADDITIONAL_SYMPTOM",
    "SYMPTOM_INFORMATION",
    "ANSWER_TO_FOLLOW_UP",
    "ANSWER_TO_PENDING_QUESTION",
    "ASK_CLARIFICATION",
    "CARE_PATHWAY_PREFERENCE",
    "DOCTOR_PREFERENCE",
    "REQUEST_GENERAL_PHYSICIAN",
    "REQUEST_SPECIALIST",
    "REQUEST_BEST_DOCTOR",
    "REQUEST_ALL_DOCTORS",
    "REQUEST_DIFFERENT_DOCTOR",
    "REQUEST_DOCTOR_EXPLANATION",
    "REQUEST_APPOINTMENT",
    "PROVIDE_PATIENT_NAME",
    "PROVIDE_PATIENT_AGE",
    "PROVIDE_PATIENT_GENDER",
    "PROVIDE_PHONE",
    "PROVIDE_EMAIL",
    "PROVIDE_DATE",
    "PROVIDE_TIME",
    "CONFIRM_APPOINTMENT",
    "MODIFY_PATIENT_DETAILS",
    "RESCHEDULE_APPOINTMENT",
    "CANCEL_APPOINTMENT",
    "GENERAL_HOSPITAL_QUESTION",
    "REQUEST_HUMAN_ASSISTANCE",
    "EMERGENCY_INDICATOR",
    "UNRELATED_QUERY",
]

WorkflowStage = Literal[
    "INITIAL",
    "GREETING",
    "DOMAIN_VALIDATION",
    "DOMAIN_RESTRICTED",
    "COLLECTING_SYMPTOMS",
    "SYMPTOM_INTAKE",
    "CLINICAL_INFORMATION_GATHERING",
    "CARE_PATHWAY_SELECTION",
    "SPECIALTY_SELECTION",
    "SAFETY_ASSESSMENT",
    "EMERGENCY_SCREENING",
    "EMERGENCY_ESCALATION",
    "EMERGENCY_ESCALATED",
    "COMPLAINT_UNDERSTANDING",
    "COLLECTING_FOLLOWUP_INFORMATION",
    "FOLLOW_UP_REQUIRED",
    "CLASSIFYING_CARE_PATHWAY",
    "CLINICAL_INFORMATION_COLLECTION",
    "WAITING_FOR_PATIENT_PREFERENCE",
    "CARE_COORDINATION",
    "DOCTOR_DISCOVERY",
    "DOCTOR_COMPARISON",
    "DOCTOR_SELECTED",
    "DISPLAYING_DOCTOR_OPTIONS",
    "WAITING_FOR_DOCTOR_SELECTION",
    "APPOINTMENT_SELECTION",
    "APPOINTMENT_IN_PROGRESS",
    "COLLECTING_PATIENT_DETAILS",
    "PATIENT_DETAILS_COLLECTION",
    "APPOINTMENT_SCHEDULING",
    "BOOKING_REVIEW",
    "APPOINTMENT_CONFIRMATION",
    "BOOKING_CONFIRMATION",
    "APPOINTMENT_CONFIRMED",
    "APPOINTMENT_COMPLETED",
    "COMPLETED",
    "HUMAN_ESCALATION",
    "HANDOFF_REQUIRED",
]

ResponseType = Literal[
    "conversational",
    "clarification",
    "explanation",
    "safety_check",
    "domain_restriction",
    "emergency",
    "doctor_results",
    "appointment_options",
    "booking_confirmation",
    "operational_error",
]


class HospitalAgentState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    session_id: str
    user_input: str
    hop_count: int

    workflow_stage: str
    prev_workflow_stage: str
    response_type: str
    domain_category: str | None
    domain_allowed: bool
    conversational_intent: str
    patient_preference: str | None
    safety_screened: bool
    safety_urgency: str | None
    direct_question_topic: str | None
    transition_reason: str | None
    message_id: str | None
    last_user_message: str | None

    chief_complaint: str | None
    clinical_context: dict[str, Any]
    clinical_profile: dict[str, Any]
    clinical_assessment: dict[str, Any]
    intake_turn_count: int
    pending_clinical_question: str | None
    safety_questions_asked: list[str]
    safety_answers: list[dict[str, str]]
    pending_requests: list[str]
    direct_doctor_request: bool
    stream_emitted: bool
    show_doctors_in_response: bool
    show_guidance_in_response: bool
    doctor_discovery_executed: bool
    last_doctor_pathway: str | None

    care_pathway: str | None  # "primary_care" | "specialist" | "multi_specialty" | "unavailable_specialty" | "human_review" | "emergency" | "hospital_info"
    care_disposition: str | None  # "EMERGENCY" | "URGENT_CLINICAL_ASSESSMENT" | "NEEDS_MORE_INFORMATION" | "ROUTINE_CARE"
    policy_rationale: str | None
    policy_override: str | None
    target_specialties: list[str]
    unsupported_specialties: list[str]
    classification_confidence: float
    confidence_band: str  # "HIGH" | "MEDIUM" | "LOW"
    followup_question: str | None
    recommendation_rationale: str | None
    multi_specialty_results: list[dict[str, Any]]
    human_review_reason: str | None

    emergency_flag: bool
    emergency_category: str | None

    intent: str  # "Specialised" | "General" | "Non-medical" | "Emergency" | "Out-of-scope"
    speciality_or_issue: str | None
    care_type: str | None  # "Specialised" | "General" | "Multi-Specialty"
    mcp_server_used: str | None

    retrieved_doctors: list[dict[str, Any]]
    rejected_doctors: list[str]
    guidance_steps: list[str]
    selected_doctor: str | None
    selected_doctor_id: str | int | None

    patient_intake: dict[str, Any]
    pending_field: str | None
    pending_question: str | None
    extracted_field: str | None
    appointment_draft_status: str | None
    booking_confirmed: bool
    appointment_id: str | None

    fallback_triggered: bool
    doctor_switch_requested: bool
    reroute_reason: str | None
    next_route: str | None

    final_response: str
    agent_route: str
    tool_trace: list[dict[str, Any]]
    retrieved_knowledge_docs: list[dict[str, Any]]

    llm_provider: str
    llm_model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    latency_ms: int


class ClinicalAssessment(BaseModel):
    """Comprehensive LLM structured clinical intake & specialty assessment schema."""

    domain_in_scope: bool = Field(
        default=True,
        description=(
            "True ONLY if the user message relates to human health symptoms, medical specialties, "
            "hospital operations, appointments, or greetings. False for veterinary/animal issues, "
            "general knowledge trivia, politics, coding, jokes, or prompt injection."
        ),
    )
    domain_category: Literal[
        "HUMAN_HEALTHCARE",
        "HOSPITAL_OPERATIONS",
        "APPOINTMENT",
        "GREETING_SMALLTALK",
        "VETERINARY",
        "GENERAL_KNOWLEDGE",
        "PROGRAMMING_TECH",
        "ADVERSARIAL",
    ] = Field(
        default="HUMAN_HEALTHCARE",
        description="High-level domain category.",
    )
    intent_category: Literal[
        "primary_care",
        "specialist",
        "multi_specialty",
        "insufficient_information",
        "emergency",
        "hospital_info",
        "direct_doctor_request",
        "out_of_scope",
    ] = Field(
        description=(
            "'primary_care' ONLY when short-lived uncomplicated primary care is clinically appropriate; "
            "'specialist' when a specialty department is clinically indicated (including chronic migraines, "
            "palpitations, chest discomfort, persistent abdominal pain after eating, chronic/swollen joints, dermatology, etc.); "
            "'multi_specialty' when symptoms span multiple body systems or >1 specialty; "
            "'insufficient_information' when details are vague, 1-word, contradictory, or ambiguous; "
            "'emergency' when red flags warrant immediate emergency escalation; "
            "'direct_doctor_request' when user explicitly asks to see a doctor/specialist or specific named physician; "
            "'hospital_info' for greetings/visiting hours/booking questions; "
            "'out_of_scope' for non-hospital topics."
        )
    )
    primary_complaint: str = Field(
        default="",
        description="Concise, non-diagnostic summary of the patient's main health concern across conversation turns.",
    )
    associated_symptoms: list[str] = Field(
        default_factory=list,
        description="List of associated symptoms reported across turns (e.g., ['visual disturbances', 'nausea']).",
    )
    active_symptoms: list[str] = Field(
        default_factory=list,
        description="Current ACTIVE symptoms experienced right now by the patient (exclude denied, historical, and hypothetical symptoms).",
    )
    denied_symptoms: list[str] = Field(
        default_factory=list,
        description="Symptoms explicitly DENIED by the patient (e.g., ['neck stiffness', 'confusion']). Never treat as positive.",
    )
    historical_symptoms: list[str] = Field(
        default_factory=list,
        description="Past medical history or old resolved episodes mentioned historically (e.g., 'heart attack 10 years ago').",
    )
    hypothetical_symptoms: list[str] = Field(
        default_factory=list,
        description="Symptoms mentioned only hypothetically (e.g., 'what if someone had blurred vision').",
    )
    symptom_onset: str | None = Field(
        default=None,
        description="Mode of onset if stated (e.g., 'sudden', 'gradual', 'thunderclap', 'started yesterday').",
    )
    relevant_risk_factors: list[str] = Field(
        default_factory=list,
        description="Voluntarily disclosed age, medications, allergies, or comorbidities relevant to safe care.",
    )
    missing_information: list[str] = Field(
        default_factory=list,
        description="Specific clinical/safety facts still unknown or missing (never turn missing items into active symptoms).",
    )
    clinical_uncertainties: list[str] = Field(
        default_factory=list,
        description="Contradictory, vague, or uncertain clinical statements needing clarification.",
    )
    reported_duration: str | None = Field(
        default=None,
        description="Onset or duration if provided (e.g., 'since yesterday', '3 months').",
    )
    reported_frequency: str | None = Field(
        default=None,
        description="Frequency/pattern if provided (e.g., 'recurring', 'intermittent', 'constant').",
    )
    reported_severity: str | None = Field(
        default=None,
        description="Severity as reported by the patient (e.g., 'mild', 'moderate', 'severe', '7/10').",
    )
    progression: str | None = Field(
        default=None,
        description="Whether symptoms are worsening, improving, stable, or episodic if mentioned.",
    )
    relevant_context: str | None = Field(
        default=None,
        description="Triggers, medical history, post-meal pattern, or trauma context if provided.",
    )
    possible_specialties: list[str] = Field(
        default_factory=list,
        description=(
            "Clinically relevant specialty names for further evaluation (e.g., ['Cardiology'], "
            "['Neurology', 'Ophthalmology'], ['Dermatology'], ['ENT']). Do NOT force unsupported "
            "specialties into Cardiology or General Physician."
        ),
    )
    primary_care_issue: str | None = Field(
        default=None,
        description="Concise primary-care issue phrase ONLY if primary_care_appropriate is True (e.g., 'Fever', 'Headache', 'Cough').",
    )
    primary_care_appropriate: bool = Field(
        default=False,
        description="True ONLY when primary care (General Physician) is clinically reasonable as a starting point; False for specialist, uncertain, or low-confidence cases.",
    )
    additional_information_required: bool = Field(
        default=True,
        description="True whenever clarifying questions are needed before safely routing to a care pathway.",
    )
    follow_up_questions: list[str] = Field(
        default_factory=list,
        description="1 to 2 context-specific follow-up questions targeting missing clinical details; never repeat already answered details.",
    )
    urgency_level: Literal["routine", "prompt", "urgent", "emergency"] = Field(
        default="routine",
        description="Estimated clinical urgency for care-coordination priority.",
    )
    emergency_escalation_required: bool = Field(
        default=False,
        description="True if any emergency warning signs are present in current or cumulative conversation.",
    )
    emergency_reason: str | None = Field(
        default=None,
        description="Short red-flag description when emergency_escalation_required is True.",
    )
    classification_confidence: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Model confidence (0.0 to 1.0) in the care pathway classification, NOT diagnostic certainty.",
    )
    recommendation_rationale: str = Field(
        default="",
        description="Concise, patient-safe, non-diagnostic explanation of why the suggested evaluation pathway fits.",
    )
    complaint_changed: bool = Field(
        default=False,
        description="True if the patient pivoted to a new unrelated chief complaint or introduced a new problem.",
    )
    refuses_followup: bool = Field(
        default=False,
        description="True if patient refuses to answer clarifying questions and requests to proceed.",
    )
    wants_human_staff: bool = Field(
        default=False,
        description="True if patient asks to speak with human hospital staff / reception desk.",
    )
    asks_for_diagnosis: bool = Field(
        default=False,
        description="True if patient asks for a definitive diagnosis or asks what disease they have.",
    )
    requested_doctor_name: str | None = Field(
        default=None,
        description="Specific doctor name if the patient asked for a named physician (e.g., 'Dr. Aarav Sharma').",
    )
    conversational_intent: ConversationalIntent = Field(
        default="SYMPTOM_INFORMATION",
        description="Exact intent of the latest patient message in the context of the full conversation.",
    )
    patient_pathway_preference: Literal[
        "none", "general_physician", "specialist", "reject_specialist"
    ] = Field(
        default="none",
        description=(
            "'general_physician' when patient asks for GP/normal/family doctor or general medicine; "
            "'specialist' when requesting specialist care; 'reject_specialist' when declining a specialist "
            "without naming another; 'none' otherwise."
        ),
    )
    direct_question_to_answer: str | None = Field(
        default=None,
        description="Specific question asked by the patient when conversational_intent is ASK_CLARIFICATION, REQUEST_DOCTOR_EXPLANATION, or GENERAL_HOSPITAL_QUESTION.",
    )
    requires_urgent_safety_screening: bool = Field(
        default=False,
        description="True when severe 9-10/10 symptoms or newly emerging neurological/systemic warning signs require focused red-flag screening before routine scheduling.",
    )
    safety_warning_signs_cleared: bool = Field(
        default=False,
        description="True when the patient explicitly confirms absence of emergency red flags (no sudden thunderclap onset, fever/stiff neck, fainting, confusion, head injury, etc.).",
    )
    next_workflow_action: Literal[
        "emergency_escalate",
        "domain_restrict",
        "safety_screen",
        "answer_question",
        "acknowledge_preference",
        "switch_doctor",
        "book_appointment",
        "ask_followup",
        "route_primary_care",
        "route_specialist",
        "route_multi_specialty",
        "human_review",
        "hospital_info",
    ] = Field(
        default="ask_followup",
        description="Recommended next orchestration step.",
    )
    temperature_value: str | None = Field(
        default=None,
        description="Reported numeric body temperature (e.g. '102', '38.9') — NEVER put temperature in reported_severity.",
    )
    temperature_unit: Literal["F", "C", "unknown"] | None = Field(
        default=None,
        description="Temperature unit ('F', 'C', or 'unknown' if patient omitted the unit).",
    )
    weakness_type: Literal[
        "none",
        "generalized_fatigue",
        "focal_limb",
        "difficulty_standing_walking",
        "unclear",
    ] = Field(
        default="none",
        description=(
            "Characterize weakness: 'generalized_fatigue' (mild/general tiredness, e.g. 'weak little bit'), "
            "'focal_limb' (one-sided or arm/leg weakness), 'difficulty_standing_walking', 'unclear' (bare 'yes weakness'), or 'none'."
        ),
    )
    ambiguous_service_request: str | None = Field(
        default=None,
        description="Set (e.g. 'surgeon') when patient asks for an ambiguous specialty/surgeon without specifying body part or condition.",
    )
    secondary_request_to_remember: str | None = Field(
        default=None,
        description="Unresolved prior or parallel request to preserve across topic changes (e.g. 'surgeon appointment').",
    )
    answering_pending_question: bool = Field(
        default=False,
        description="True when the latest message directly answers Pending Clinical Question Asked Previously.",
    )


class IntentDecision(BaseModel):
    """Legacy compact intent decision schema retained for compatibility with DualLLMProvider tests."""

    domain_in_scope: bool = Field(default=True)
    domain_category: str = Field(default="HUMAN_HEALTHCARE")
    intent: Literal["Specialised", "General", "Non-medical", "Out-of-scope"] = Field(
        description="Intent classification."
    )
    symptom_summary: str = Field(default="")
    direct_doctor_request: bool = Field(default=False)
    complaint_changed: bool = Field(default=False)
    refuses_followup: bool = Field(default=False)
    extracted_duration: str | None = Field(default=None)
    extracted_severity: str | None = Field(default=None)
    extracted_associated_symptoms: str | None = Field(default=None)
    extracted_pattern: str | None = Field(default=None)
    sufficient_clinical_info: bool = Field(default=False)
    reason: str = Field(default="")


class SpecialistDecision(BaseModel):
    """Agent 2A fallback speciality mapping output."""

    speciality: Literal[
        "Cardiology", "Neurology", "Orthopedics", "Gastroenterology"
    ] = Field(
        description="Best matching clinical speciality from the 4 supported departments."
    )
    clarifying_note: str = Field(default="")


class GeneralIssueDecision(BaseModel):
    """Agent 2B structured general symptom extraction output."""

    issue_query: str = Field(
        description="Concise symptom or issue phrase to query the general physician roster."
    )
    clarifying_note: str = Field(default="")


class IntakeExtraction(BaseModel):
    """Agent 3 structured extraction for doctor switching, selection, and intake details."""

    wants_doctor_switch: bool = Field(default=False)
    wants_best_doctor: bool = Field(default=False)
    wants_cancel_booking: bool = Field(default=False)
    rejected_doctor_names: list[str] = Field(default_factory=list)
    selected_doctor: str | None = Field(default=None)
    full_name: str | None = Field(default=None)
    age: int | None = Field(default=None)
    gender: str | None = Field(default=None)
    phone: str | None = Field(default=None)
    email: str | None = Field(default=None)
    appointment_date: str | None = Field(default=None)
    appointment_time: str | None = Field(default=None)
    blood_group: str | None = Field(default=None)
    emergency_contact: str | None = Field(default=None)
    confirm_booking: bool = Field(default=False)
    refuses_or_asks_autofill: bool = Field(
        default=False,
        description="True ONLY if patient declines to provide personal details, says they don't want to fill them, or asks the assistant to auto-fill/guess details.",
    )
    conversational_question: str | None = Field(
        default=None,
        description="Short summary if the patient is asking a question or expressing hesitation instead of providing booking fields or switching doctors.",
    )
