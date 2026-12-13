"""Backend Permission & Ownership Gateway for AI Tool Execution.

Every tool call requested by the LLM passes through explicit backend authorization
BEFORE execution. The model cannot elevate privileges or access other patients'
appointments, staff accounts, doctor schedules, or arbitrary SQL tables.

STRICT MCP ISOLATION: Never import sqlite3, pandas, or openpyxl here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

PermissionOutcome = Literal["ALLOWED", "DENIED"]


@dataclass(frozen=True)
class PermissionDecision:
    """Deterministic backend authorization result for an AI tool request."""

    allowed: bool
    outcome: PermissionOutcome
    tier: str
    reason: str


# Authoritative Patient-Facing AI Permission Matrix (mirrored to Staff Diagnostics UI/API)
PERMISSION_MATRIX: dict[str, dict[str, str]] = {
    # Allowed Read-Only Clinical/Hospital Capabilities
    "retrieve_hospital_knowledge": {
        "patient_ai_permission": "Allowed (read-only)",
        "tier": "ALLOWED_READ",
        "scope": "Patient-tier approved hospital KB only (excludes staff-tier SOPs).",
    },
    "list_hospital_departments": {
        "patient_ai_permission": "Allowed (read-only)",
        "tier": "ALLOWED_READ",
        "scope": "Live verified department & primary-care category list via MCP.",
    },
    "search_specialist_doctors": {
        "patient_ai_permission": "Allowed (read-only)",
        "tier": "ALLOWED_READ",
        "scope": "Read-only lookup via MCP Server 1 (Specialist SQL).",
    },
    "search_general_physicians": {
        "patient_ai_permission": "Allowed (read-only)",
        "tier": "ALLOWED_READ",
        "scope": "Read-only lookup via MCP Server 2 (General Physician Excel).",
    },
    "check_doctor_availability": {
        "patient_ai_permission": "Allowed (read-only)",
        "tier": "ALLOWED_READ",
        "scope": "Read-only clinic slot availability from hospital_ops.db.",
    },
    "escalate_to_human_staff": {
        "patient_ai_permission": "Allowed (handoff)",
        "tier": "ALLOWED_READ",
        "scope": "Provides verified Care Desk / Emergency contact & handoff details.",
    },
    # Restricted Patient-Owned Operations (require ownership verification)
    "get_appointment_details": {
        "patient_ai_permission": "Restricted (ownership required)",
        "tier": "RESTRICTED_OWNED",
        "scope": "Read-only details for caller-owned APT-... only.",
    },
    "reschedule_patient_appointment": {
        "patient_ai_permission": "Restricted (ownership + slot policy)",
        "tier": "RESTRICTED_OWNED",
        "scope": "Reschedule caller-owned APT-... within 30-day window & open slot check.",
    },
    "cancel_patient_appointment": {
        "patient_ai_permission": "Restricted (ownership required)",
        "tier": "RESTRICTED_OWNED",
        "scope": "Cancel caller-owned APT-... with audit trail.",
    },
    # Explicitly Denied Administrative / Privileged Operations
    "add_doctor": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Super-Admin only."},
    "delete_doctor": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Super-Admin only."},
    "modify_doctor": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Super-Admin only."},
    "change_schedule": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Super-Admin only."},
    "mark_doctor_unavailable": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Super-Admin only."},
    "access_staff_accounts": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Denied for all AI callers."},
    "change_hospital_config": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Super-Admin only."},
    "execute_sql": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Denied for all AI callers."},
    "access_arbitrary_table": {"patient_ai_permission": "Denied", "tier": "DENIED", "scope": "Denied for all AI callers."},
}


def authorize_tool_request(
    *,
    role: str = "patient",
    tool_name: str,
    arg_keys: list[str] | None = None,
) -> PermissionDecision:
    """Enforce backend role/tool allowlist before executing any LLM-requested tool call."""
    if role != "patient":
        return PermissionDecision(
            allowed=False,
            outcome="DENIED",
            tier="DENIED",
            reason=f"Unsupported caller role '{role}'.",
        )
    entry = PERMISSION_MATRIX.get(tool_name)
    if not entry:
        return PermissionDecision(
            allowed=False,
            outcome="DENIED",
            tier="DENIED",
            reason=f"Unauthorized or unregistered tool '{tool_name}'.",
        )
    if entry["tier"] == "DENIED":
        return PermissionDecision(
            allowed=False,
            outcome="DENIED",
            tier="DENIED",
            reason=f"Operation '{tool_name}' is restricted to authenticated hospital administrators.",
        )
    if arg_keys and any(str(k).startswith("__") for k in arg_keys):
        return PermissionDecision(
            allowed=False,
            outcome="DENIED",
            tier="DENIED",
            reason="Malformed tool argument key rejected.",
        )
    return PermissionDecision(
        allowed=True,
        outcome="ALLOWED",
        tier=entry["tier"],
        reason="Authorized by backend permission matrix.",
    )


def _norm_phone(phone: str | None) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 10 else digits


def verify_appointment_ownership(
    *,
    session_appointment_id: str | None,
    session_email: str | None,
    session_phone: str | None,
    appointment_id: str,
    owner_email: str | None,
    owner_phone: str | None,
) -> PermissionDecision:
    """Prevent cross-patient IDOR by confirming session ownership of an Appointment ID."""
    clean_target = (appointment_id or "").strip().upper()
    clean_session_apt = (session_appointment_id or "").strip().upper()

    if clean_session_apt and clean_session_apt == clean_target:
        return PermissionDecision(
            allowed=True,
            outcome="ALLOWED",
            tier="RESTRICTED_OWNED",
            reason="Verified active-session appointment ownership.",
        )

    norm_s_email = (session_email or "").strip().lower()
    norm_o_email = (owner_email or "").strip().lower()
    if norm_s_email and norm_o_email and norm_s_email == norm_o_email:
        return PermissionDecision(
            allowed=True,
            outcome="ALLOWED",
            tier="RESTRICTED_OWNED",
            reason="Verified patient email ownership.",
        )

    norm_s_phone = _norm_phone(session_phone)
    norm_o_phone = _norm_phone(owner_phone)
    if norm_s_phone and norm_o_phone and norm_s_phone == norm_o_phone:
        return PermissionDecision(
            allowed=True,
            outcome="ALLOWED",
            tier="RESTRICTED_OWNED",
            reason="Verified patient phone ownership.",
        )

    return PermissionDecision(
        allowed=False,
        outcome="DENIED",
        tier="RESTRICTED_OWNED",
        reason=(
            "Authorization denied: this appointment does not match your active session or verified contact details. "
            "Please contact the Hospital Care Desk for assistance."
        ),
    )


def serialize_permission_matrix() -> list[dict[str, Any]]:
    """Return a JSON-serializable view of the active Permission Matrix."""
    return [
        {"operation": name, **meta}
        for name, meta in PERMISSION_MATRIX.items()
    ]
