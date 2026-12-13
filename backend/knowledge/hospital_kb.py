"""Structured, Versioned Hospital Knowledge Store & Scoped Retriever.

STRICT BOUNDARY:
- Static hospital knowledge (policies, pathways, FAQs, hours, preparation) lives here
  with explicit source metadata, versions, and access levels (`patient` | `staff`).
- Live doctor rosters come ONLY from MCP servers (`SpecialistSQLService`, `GeneralExcelService`).
- Live slot availability & appointments come ONLY from `backend.database.crud`.
- NEVER import `sqlite3`, `pandas`, or `openpyxl` here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from backend.config import get_settings

KNOWLEDGE_BASE_VERSION = "aegis_kb_v1.0_pending_clinician_signoff"

KnowledgeCategory = Literal[
    "hospital_departments",
    "referral_pathways",
    "hospital_policies",
    "appointment_policies",
    "visiting_hours_contact",
    "triage_safety_guidance",
    "patient_preparation",
    "approved_faqs",
]

AccessLevel = Literal["patient", "staff"]


@dataclass(frozen=True)
class KnowledgeDocument:
    """Single versioned hospital knowledge document."""

    doc_id: str
    category: KnowledgeCategory
    title: str
    version: str
    access_level: AccessLevel
    clinical_review_status: str
    tags: tuple[str, ...]
    content: str


@dataclass(frozen=True)
class RetrievedKnowledge:
    """Ranked retrieved knowledge slice returned to the LLM with source metadata."""

    doc_id: str
    category: KnowledgeCategory
    title: str
    version: str
    clinical_review_status: str
    score: float
    content: str

    def to_metadata_dict(self) -> dict[str, str | float]:
        return {
            "doc_id": self.doc_id,
            "category": self.category,
            "title": self.title,
            "version": self.version,
            "clinical_review_status": self.clinical_review_status,
            "score": self.score,
        }


def _build_knowledge_corpus() -> tuple[KnowledgeDocument, ...]:
    cfg = get_settings()
    return (
        KnowledgeDocument(
            doc_id="KB-VISIT-01",
            category="visiting_hours_contact",
            title="Hospital Visiting Hours, Address & Emergency Contact",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="approved_hospital_ops",
            tags=(
                "visiting", "hours", "timing", "open", "schedule", "location",
                "address", "where", "phone", "contact", "helpline", "emergency",
                "desk", "number", "parking", "reception",
            ),
            content=(
                f"{cfg.hospital_name} is located at {cfg.hospital_location}. "
                f"Visiting Hours: {cfg.hospital_visiting_hours}. "
                f"Hospital Care Desk & Appointments Phone: {cfg.hospital_desk_phone}. "
                f"24/7 Emergency & Trauma Care Helpline: {cfg.hospital_emergency_phone}."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-DEPT-01",
            category="hospital_departments",
            title="Active Hospital Clinical Departments & Services",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="approved_hospital_ops",
            tags=(
                "department", "departments", "service", "services", "specialty",
                "specialties", "cardiology", "neurology", "orthopedics",
                "gastroenterology", "general", "medicine", "dermatology", "ent",
                "ophthalmology", "available", "what can you do",
            ),
            content=(
                f"{cfg.hospital_name} currently offers online doctor discovery and scheduling across "
                "four active specialist departments — Cardiology, Neurology, Orthopedics, and Gastroenterology — "
                "plus General Medicine (General Physicians) for initial primary-care assessment. "
                "Unlisted specialties (such as Dermatology, ENT, or Ophthalmology) are not registered for "
                f"direct specialist booking online; patients can contact Care Desk ({cfg.hospital_desk_phone}) for referrals."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-SURG-01",
            category="hospital_departments",
            title="Surgical Specialty Clarification & Verified Department Scope",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="approved_hospital_ops",
            tags=(
                "surgeon", "surgery", "surgical", "operation", "procedure",
                "orthopedics", "cardiology", "neurology", "gastroenterology",
                "plastic", "general surgery", "ent", "ophthalmology",
            ),
            content=(
                "Surgical requests span multiple specialties depending on the body part or condition — always clarify "
                "which condition or body part is involved rather than assuming one surgical department. "
                f"Active online specialist departments at {cfg.hospital_name} are Cardiology, Neurology, Orthopedics "
                "(including joint, bone, knee, and spine surgical evaluation), and Gastroenterology, alongside General Medicine. "
                "Unlisted surgical specialties (such as General Surgery, Plastic Surgery, ENT, or Ophthalmic Surgery) are not "
                f"registered for direct online booking; disclose that limitation honestly and offer our Care Desk ({cfg.hospital_desk_phone}) "
                "or verified initial evaluation when clinically appropriate."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-FEVER-01",
            category="triage_safety_guidance",
            title="Fever & Weakness Safety Coordination Guidance",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="pending_clinician_review",
            tags=(
                "fever", "temperature", "102", "high fever", "weakness", "fatigue",
                "tiredness", "weak", "red flags", "chills", "hydration",
            ),
            content=(
                "Fever & Weakness Coordination Policy (Pending Clinician Sign-Off): "
                "(1) Confirm body temperature units (°F vs °C) when omitted or uncertain; "
                "(2) Distinguish general mild tiredness/fatigue from focal limb weakness or inability to stand/walk; "
                "(3) Never falsely classify high fever (>=102°F / >=38.9°C) with weakness as safe or routine solely because "
                "initial emergency warning signs were denied — recommend prompt same-day physician evaluation and immediate emergency care "
                f"({cfg.hospital_emergency_phone}) if breathing trouble, stiff neck, confusion, focal weakness, or inability to keep fluids down develops."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-PATH-01",
            category="referral_pathways",
            title="Clinical Care-Pathway & Referral Routing Policy",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="pending_clinician_review",
            tags=(
                "pathway", "referral", "specialist", "general", "physician", "gp",
                "knee", "joint", "back", "orthopedics", "headache", "migraine",
                "neurology", "chest", "palpitation", "cardiology", "stomach",
                "reflux", "gastroenterology", "skin", "rash", "dermatology",
            ),
            content=(
                "Care-Pathway Guidance (Pending Clinician Sign-Off): "
                "(1) Joint, knee, spine, or musculoskeletal injuries evaluate Orthopedics first; "
                "(2) Chronic/severe headaches, migraines, numbness, or visual symptoms evaluate Neurology; "
                "(3) Palpitations or blood pressure concerns evaluate Cardiology; "
                "(4) Persistent abdominal discomfort or reflux evaluates Gastroenterology; "
                "(5) Acute uncomplicated primary-care issues route to General Medicine; "
                "(6) For unavailable specialist requests (e.g. Dermatology), disclose unavailability honestly and "
                "offer Care Desk referral or optional non-equivalent General Medicine initial evaluation."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-APPT-01",
            category="appointment_policies",
            title="Appointment Booking, Window, Reschedule & Cancellation Rules",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="approved_hospital_ops",
            tags=(
                "appointment", "book", "booking", "schedule", "reschedule", "cancel",
                "window", "days", "30", "slot", "slots", "requirements", "fee",
                "id", "required", "details", "name", "age", "gender", "phone", "email",
            ),
            content=(
                f"Appointments can be scheduled up to {cfg.max_booking_window_days} days in advance "
                "using live doctor slot availability. Required booking fields are: verified Doctor, "
                "Full Name, Age (0–120), Gender, valid Phone Number (8–15 digits), valid Email, "
                "Appointment Date (YYYY-MM-DD), and open Time Slot (HH:MM). "
                "Patients can reschedule or cancel an existing appointment by providing its Appointment ID (APT-...)."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-POLICY-01",
            category="hospital_policies",
            title="Patient Privacy, Verification & Non-Diagnostic Boundaries",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="approved_clinical_governance",
            tags=(
                "policy", "policies", "privacy", "diagnose", "diagnosis", "prescribe",
                "medication", "medicine", "safety", "record", "verify",
            ),
            content=(
                "Aegis Care Coordinator assists with clinical triage guidance, hospital information, "
                "physician discovery, and appointment coordination. It MUST NEVER establish a medical diagnosis, "
                "prescribe medications or dosages, fabricate doctor names or slot times, or expose another patient's data."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-TRIAGE-01",
            category="triage_safety_guidance",
            title="Clinical Red-Flag & Emergency Escalation Guidance",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="pending_clinician_review",
            tags=(
                "emergency", "red flag", "warning", "chest pain", "stroke", "bleeding",
                "breathing", "unconscious", "anaphylaxis", "severe", "urgent",
                "stiff neck", "confusion", "thunderclap",
            ),
            content=(
                "Four-level Care Dispositions: EMERGENCY (immediate 108/Emergency Department escalation), "
                "URGENT_CLINICAL_ASSESSMENT (prompt clinical review after red-flag screen), "
                "NEEDS_MORE_INFORMATION (clarifying questions required), and ROUTINE_CARE. "
                f"Active cardiac, stroke, airway, uncontrolled bleeding, anaphylaxis, or self-harm red flags bypass "
                f"booking and direct immediately to Emergency ({cfg.hospital_emergency_phone})."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-PREP-01",
            category="patient_preparation",
            title="General Consultation Preparation Checklist",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="approved_clinical_governance",
            tags=(
                "prepare", "preparation", "bring", "visit", "consultation", "before",
                "records", "medications", "reports", "mri", "x-ray", "arrive",
            ),
            content=(
                "Please arrive 15 minutes before your scheduled appointment time. "
                "Bring government-issued photo ID, a list of current medications and known allergies, "
                "and any prior lab tests, X-rays, MRI/CT scans, or discharge summaries relevant to your complaint."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-FAQ-01",
            category="approved_faqs",
            title="Approved Frequently Asked Questions (General Care & Assistance)",
            version="2026.12.1",
            access_level="patient",
            clinical_review_status="approved_hospital_ops",
            tags=(
                "faq", "help", "can you", "what can u do", "general physician", "gp",
                "problem with gp", "specialist", "human", "staff", "reception",
            ),
            content=(
                "Our General Physician (General Medicine) team evaluates broad primary-care symptoms and coordinates "
                "specialist referrals when needed — choosing a GP is appropriate for uncomplicated complaints, while "
                "persistent/complex symptoms may benefit from specialist review. "
                f"Patients may also speak with human Care Desk staff anytime at {cfg.hospital_desk_phone}."
            ),
        ),
        KnowledgeDocument(
            doc_id="KB-STAFF-01",
            category="hospital_policies",
            title="Internal Staff Admin Portal & Escalation SOP",
            version="2026.12.1",
            access_level="staff",
            clinical_review_status="approved_hospital_ops",
            tags=("admin", "staff", "internal", "x-admin-key", "audit", "override"),
            content=(
                "Staff-only operational SOP for protected /admin endpoints using X-Admin-Key, audit logs, "
                "and manual override beyond the standard booking window."
            ),
        ),
    )


_TOKEN_RE = re.compile(r"[a-z0-9]+")


def retrieve_knowledge(
    query: str,
    *,
    categories: list[str] | None = None,
    top_k: int = 3,
    access_level: AccessLevel = "patient",
) -> list[RetrievedKnowledge]:
    """Retrieve the top-k most relevant authorized knowledge documents for a query."""
    allowed_levels = {"patient", "staff"} if access_level == "staff" else {"patient"}
    q_low = (query or "").lower()
    q_tokens = set(_TOKEN_RE.findall(q_low))

    scored: list[RetrievedKnowledge] = []
    for doc in _build_knowledge_corpus():
        if doc.access_level not in allowed_levels:
            continue
        if categories and doc.category not in categories:
            continue

        score = 0.0
        for tag in doc.tags:
            if " " in tag and tag in q_low:
                score += 3.0
            elif tag in q_tokens:
                score += 2.0

        title_tokens = set(_TOKEN_RE.findall(doc.title.lower()))
        content_tokens = set(_TOKEN_RE.findall(doc.content.lower()))
        score += 1.2 * len(q_tokens & title_tokens)
        score += 0.4 * len(q_tokens & content_tokens)

        if categories and doc.category in categories:
            score += 1.5

        if score > 0.0:
            scored.append(
                RetrievedKnowledge(
                    doc_id=doc.doc_id,
                    category=doc.category,
                    title=doc.title,
                    version=doc.version,
                    clinical_review_status=doc.clinical_review_status,
                    score=round(score, 2),
                    content=doc.content,
                )
            )

    scored.sort(key=lambda d: d.score, reverse=True)
    return scored[: max(1, top_k)]
