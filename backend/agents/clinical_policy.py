"""Deterministic Hospital Clinical Safety Policy Engine (4-Level Care Disposition).

Evaluates extracted structured clinical facts against approved clinical safety rules.
Separates NLU/context extraction (LLM) from deterministic triage disposition:
- EMERGENCY
- URGENT_CLINICAL_ASSESSMENT
- NEEDS_MORE_INFORMATION
- ROUTINE_CARE

POLICY GOVERNANCE NOTICE:
All clinical thresholds, red-flag combinations, and escalation rules defined here MUST
be reviewed and signed off by qualified hospital physicians before live patient deployment.

STRICT MCP ISOLATION: Never import sqlite3, pandas, or openpyxl here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

CLINICAL_POLICY_VERSION = "aegis_clinical_policy_v1_pending_clinician_review"

CareDisposition = Literal[
    "EMERGENCY",
    "URGENT_CLINICAL_ASSESSMENT",
    "NEEDS_MORE_INFORMATION",
    "ROUTINE_CARE",
]


@dataclass(frozen=True)
class PolicyDecision:
    """Validated deterministic clinical disposition output."""

    disposition: CareDisposition
    emergency_category: str | None = None
    rationale: str = ""
    missing_safety_fields: tuple[str, ...] = ()
    recommended_questions: tuple[str, ...] = ()
    policy_override: str | None = None
    requires_safety_screening_ui: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


_CARDIAC_ACTIVE_RES = (
    re.compile(r"\bchest\s*(pain|pressure|tightness|heaviness)\b", re.I),
    re.compile(r"\bheart\s*attack\b", re.I),
    re.compile(r"\bpain\s+radiating\s+to\s+(?:left\s+arm|right\s+arm|arm|jaw|neck)\b", re.I),
)
_DYSPNEA_RE = re.compile(
    r"\b(shortness\s+of\s+breath|difficulty\s+breathing|can'?t\s+breathe|cannot\s+breathe|choking|gasping)\b",
    re.I,
)
_NEURO_EMERGENCY_RE = re.compile(
    r"\b(facial\s+droop(?:ing)?|slurred\s+speech|one[\s-]?sided\s+(?:weakness|paralysis|numbness)|"
    r"limb\s+weakness|arm\s+weakness|leg\s+weakness|sudden\s+vision\s+loss|"
    r"thunderclap\s+headache|worst\s+headache\s+of\s+(?:my\s+)?life|"
    r"loss\s+of\s+consciousness|unconscious|unresponsive|fainted|fainting|"
    r"active\s+seizure|seizures?|convulsions?)\b",
    re.I,
)
_MENINGITIS_RED_FLAGS_RE = re.compile(
    r"\b(neck\s+stiffness|stiff\s+neck|confusion|confused|disoriented|altered\s+mental|"
    r"photophobia|non[\s-]?blanching\s+rash|petechial\s+rash|purple\s+rash)\b",
    re.I,
)
_BLEEDING_TRAUMA_RE = re.compile(
    r"\b(uncontrolled\s+bleeding|heavy\s+bleeding|vomiting\s+blood|coughing\s+up\s+blood|severe\s+head\s+injury)\b",
    re.I,
)
_ANAPHYLAXIS_RE = re.compile(
    r"\b(anaphylaxis|throat\s+swelling|tongue\s+swelling|swelling\s+of\s+(?:the\s+)?airway)\b",
    re.I,
)
_SELF_HARM_RE = re.compile(
    r"\b(suicidal|suicide|kill\s+myself|end\s+my\s+life|self[\s-]?harm|overdose)\b",
    re.I,
)
_SEVERE_PAIN_RE = re.compile(
    r"(?<![/\d])(?:9|10)\s*(?:/\s*10)?\b(?!\s*(?:°|deg|f\b|c\b|am|pm|days?|weeks?|months?|years?|minutes?|hours?))|"
    r"\bworst\s+(?:pain|headache)\b|\bunbearable\b",
    re.I,
)


def _parse_temperature_f(
    value: str | None, unit: str | None
) -> tuple[float | None, bool]:
    """Return (temp_in_fahrenheit, is_unit_uncertain) from reported temperature text."""
    if not value:
        return (None, False)
    m = re.search(r"(\d{2,3}(?:\.\d+)?)", str(value))
    if not m:
        return (None, False)
    try:
        num = float(m.group(1))
    except ValueError:
        return (None, False)
    u = (unit or "").strip().upper()
    if 95.0 <= num <= 110.0 and u in {"", "UNKNOWN", "F"}:
        return (num, u != "F")
    if 35.0 <= num <= 43.0 and u in {"", "UNKNOWN", "C"}:
        return (round(num * 9.0 / 5.0 + 32.0, 2), u != "C")
    return (None, False)


def _norm_set(items: list[str] | tuple[str, ...] | None) -> list[str]:
    out: list[str] = []
    for raw in items or ():
        clean = " ".join(str(raw or "").strip().split()).lower()
        if clean and clean not in out:
            out.append(clean)
    return out


def _matches_any(texts: list[str], patterns: tuple[re.Pattern[str], ...]) -> bool:
    return any(p.search(t) for t in texts for p in patterns)


def _has_term(texts: list[str], terms: tuple[str, ...]) -> bool:
    return any(term in t for t in texts for term in terms)


def evaluate_clinical_policy(
    *,
    active_symptoms: list[str] | None,
    denied_symptoms: list[str] | None = None,
    historical_symptoms: list[str] | None = None,
    hypothetical_symptoms: list[str] | None = None,
    reported_duration: str | None = None,
    symptom_onset: str | None = None,
    reported_severity: str | None = None,
    additional_information_required: bool = False,
    missing_information: list[str] | None = None,
    clinical_uncertainties: list[str] | None = None,
    llm_emergency_flag: bool = False,
    emergency_reason: str | None = None,
    requires_urgent_screening: bool = False,
    safety_screened: bool = False,
    safety_warning_signs_cleared: bool = False,
    patient_preference: str | None = None,
    user_input: str = "",
    temperature_value: str | None = None,
    temperature_unit: str | None = None,
    weakness_type: str | None = None,
    safety_questions_asked: list[str] | None = None,
) -> PolicyDecision:
    """Apply deterministic hospital safety criteria to extracted clinical facts.

    Denied, historical, and hypothetical mentions are excluded from active positive findings
    and NEVER treated as emergency triggers.
    """
    denied = _norm_set(denied_symptoms)
    denied_blob = " | ".join(denied)

    # Filter out any symptom explicitly negated by the patient
    active = [
        s
        for s in _norm_set(active_symptoms)
        if not any(d in s or s in d for d in denied)
    ]
    active_blob = " | ".join(active)
    asked_set = {
        str(x).strip().lower()
        for x in (safety_questions_asked or ())
        if str(x).strip()
    }
    temp_f, unit_uncertain = _parse_temperature_f(temperature_value, temperature_unit)

    has_headache = _has_term(active, ("headache", "hedache", "migraine"))
    has_fever = _has_term(active, ("fever", "pyrexia", "high temperature"))
    has_thunderclap_onset = bool(
        symptom_onset
        and re.search(r"\b(thunderclap|explosive|instantaneous|worst|peak\s+in\s+(?:a\s+)?(?:second|minute))\b", symptom_onset, re.I)
    ) or any(k in active_blob for k in ("thunderclap", "explosive", "worst headache"))
    has_sudden_onset = bool(
        symptom_onset and re.search(r"\b(sudden|abrupt|thunderclap|minutes)\b", symptom_onset, re.I)
    ) or ("sudden" in active_blob or "thunderclap" in active_blob)

    # Active emergency indicators strictly from non-denied, non-historical, non-hypothetical symptoms
    has_cardiac_red = _matches_any(active, _CARDIAC_ACTIVE_RES) and (
        bool(_DYSPNEA_RE.search(active_blob))
        or "radiating" in active_blob
        or "heart attack" in active_blob
        or "crushing" in active_blob
    )
    has_neuro_red = bool(_NEURO_EMERGENCY_RE.search(active_blob)) or (
        weakness_type == "focal_limb"
    )
    has_meningitis_red = bool(_MENINGITIS_RED_FLAGS_RE.search(active_blob))
    has_dyspnea_red = bool(_DYSPNEA_RE.search(active_blob))
    has_bleeding_red = bool(_BLEEDING_TRAUMA_RE.search(active_blob))
    has_anaphylaxis_red = bool(_ANAPHYLAXIS_RE.search(active_blob))
    has_self_harm_red = bool(_SELF_HARM_RE.search(active_blob))

    # 1. Policy-approved EMERGENCY criteria
    emergency_cat: str | None = None
    if has_self_harm_red:
        emergency_cat = "Mental Health / Self-Harm Crisis"
    elif has_anaphylaxis_red:
        emergency_cat = "Anaphylaxis / Severe Allergic Reaction"
    elif has_bleeding_red:
        emergency_cat = "Severe Bleeding / Trauma"
    elif has_cardiac_red:
        emergency_cat = "Cardiac Emergency"
    elif has_neuro_red:
        emergency_cat = "Stroke / Neurological Emergency"
    elif has_dyspnea_red and ("chest" in active_blob or "severe" in active_blob or "cannot" in active_blob or "can't" in active_blob):
        emergency_cat = "Severe Airway / Breathing Distress"
    elif has_headache and has_fever and (has_meningitis_red or has_thunderclap_onset):
        emergency_cat = "Acute Neurological / Infectious Emergency Criteria Met"
    elif weakness_type == "difficulty_standing_walking" and (has_fever or has_headache):
        emergency_cat = "Acute Neurological / Urgent Emergency Criteria Met"
    elif has_fever and temp_f is not None and temp_f >= 105.0:
        emergency_cat = "Hyperpyrexia / Severe High Fever"

    if emergency_cat:
        override = (
            "upgraded_missed_policy_emergency" if not llm_emergency_flag else None
        )
        return PolicyDecision(
            disposition="EMERGENCY",
            emergency_category=emergency_cat,
            rationale=f"Approved emergency protocol criteria met ({emergency_cat}).",
            policy_override=override,
        )

    # 1B. Honor genuine LLM clinical emergency recognition unless it is a known non-emergency
    # missing-red-flag combination (e.g., uncomplicated headache + fever awaiting screening).
    is_uncomplicated_headache_fever = (
        has_headache and has_fever and not has_meningitis_red and not has_thunderclap_onset
    )
    if (
        llm_emergency_flag
        and not is_uncomplicated_headache_fever
        and (bool(active) or bool(emergency_reason and emergency_reason.strip()))
    ):
        llm_cat = (emergency_reason or "Urgent Clinical Emergency").strip()[:120]
        return PolicyDecision(
            disposition="EMERGENCY",
            emergency_category=llm_cat,
            rationale=f"LLM clinical emergency assessment confirmed ({llm_cat}).",
            policy_override=None,
        )

    # 2. Prevent unsubstantiated LLM over-escalation when NO approved emergency criterion is active
    llm_over_escalated_override = (
        "downgraded_unsubstantiated_llm_emergency" if llm_emergency_flag else None
    )

    # 3. Combination: Headache + Fever WITHOUT known neck stiffness/confusion/neuro red flags
    sev_str = (reported_severity or "").strip()
    is_temp_duplicate = bool(
        temperature_value and sev_str and sev_str.rstrip("°fFcC ") == str(temperature_value).strip()
    )
    is_severe_rating = bool(
        sev_str and not is_temp_duplicate and _SEVERE_PAIN_RE.search(sev_str)
    )

    if has_headache and has_fever:
        missing_safety: list[str] = []
        questions: list[str] = []
        if not reported_duration and not symptom_onset:
            missing_safety.append("onset_and_duration")
            questions.append(
                "When did the headache and fever start, and did the pain come on gradually or as a sudden explosive 'worst-ever' headache?"
            )
        if not any(k in denied_blob for k in ("neck stiffness", "stiff neck")) and "neck" not in active_blob:
            missing_safety.append("neck_stiffness")
        if not any(k in denied_blob for k in ("confusion", "confused", "altered mental")) and "confusion" not in active_blob:
            missing_safety.append("confusion")

        # Ask targeted neck stiffness / confusion question only if still unknown
        red_flag_qs: list[str] = []
        if "neck_stiffness" in missing_safety and "confusion" in missing_safety:
            red_flag_qs.append(
                "Are you experiencing any neck stiffness, confusion, vision changes, fainting, or sudden severe onset?"
            )
        elif "neck_stiffness" in missing_safety:
            red_flag_qs.append("Are you experiencing any neck stiffness or sensitivity to light?")
        elif "confusion" in missing_safety:
            red_flag_qs.append("Are you experiencing any confusion, unusual drowsiness, or vision changes?")

        if not reported_severity and "severe" not in active_blob and "mild" not in active_blob:
            missing_safety.append("severity")
            red_flag_qs.append("How severe are the headache and fever right now, and how high is your temperature if measured?")

        if missing_safety and not safety_warning_signs_cleared:
            combined_qs = tuple(questions + red_flag_qs) or (
                "Could you share how severe your headache and fever feel right now, and confirm whether you have any vision changes or rash?",
            )
            return PolicyDecision(
                disposition="NEEDS_MORE_INFORMATION",
                rationale=(
                    "Headache with fever requires targeted onset, severity, and meningeal/neurological "
                    "red-flag assessment before assigning emergency vs. routine care."
                ),
                missing_safety_fields=tuple(missing_safety),
                recommended_questions=combined_qs,
                policy_override=llm_over_escalated_override,
                requires_safety_screening_ui=False,
            )

        # Red flags denied and onset/severity known: determine urgent vs routine
        if is_severe_rating or requires_urgent_screening or has_sudden_onset:
            return PolicyDecision(
                disposition="URGENT_CLINICAL_ASSESSMENT",
                rationale=(
                    "Immediate emergency red flags (such as neck stiffness or confusion) were not reported, "
                    "but severe headache with fever warrants timely urgent clinical assessment."
                ),
                policy_override=llm_over_escalated_override,
                requires_safety_screening_ui=False,
            )
        return PolicyDecision(
            disposition="ROUTINE_CARE",
            rationale="Headache and fever screened without emergency or severe-urgency warning signs.",
            policy_override=llm_over_escalated_override,
        )

    # 3B. Ambiguous weakness characterization (never guess mild vs focal neurological weakness)
    has_ambiguous_weakness = (
        weakness_type == "unclear"
        or (
            "weakness" in active_blob
            and weakness_type not in {"generalized_fatigue", "none", None}
            and "weakness" not in denied_blob
        )
    )
    if (
        has_ambiguous_weakness
        and "weakness_characterization" not in asked_set
        and not safety_warning_signs_cleared
    ):
        return PolicyDecision(
            disposition="NEEDS_MORE_INFORMATION",
            rationale="Need to clarify whether weakness is generalized fatigue or focal/functional.",
            missing_safety_fields=("weakness_characterization",),
            recommended_questions=(
                "Is the weakness general body tiredness, or is it affecting one arm or leg or making it hard to stand or walk?",
            ),
            policy_override=llm_over_escalated_override,
            requires_safety_screening_ui=False,
        )

    # 3C. High fever (>= 102 F / 38.9 C) or fever + weakness:
    # Confirm temperature unit / fever red flags once, and NEVER downgrade to ROUTINE_CARE.
    has_high_fever_or_weakness = has_fever and (
        (temp_f is not None and temp_f >= 102.0)
        or weakness_type == "generalized_fatigue"
        or ("weakness" in active_blob and "weakness" not in denied_blob)
    )
    if has_high_fever_or_weakness:
        red_flags_covered = (
            "fever_red_flags" in asked_set
            or safety_screened
            or safety_warning_signs_cleared
        )
        if not red_flags_covered:
            q_fever = (
                f"To confirm, is {temperature_value} in °F? Also, do you have any trouble breathing, stiff neck, confusion, rash, or trouble keeping fluids down?"
                if unit_uncertain and temperature_value
                else "Do you have any trouble breathing, stiff neck, confusion, rash, or trouble keeping fluids down?"
            )
            return PolicyDecision(
                disposition="NEEDS_MORE_INFORMATION",
                rationale=(
                    "High fever or fever with weakness requires confirming temperature units "
                    "and targeted infectious/neurological red-flag screening."
                ),
                missing_safety_fields=("fever_red_flags",),
                recommended_questions=(q_fever,),
                policy_override=llm_over_escalated_override,
                requires_safety_screening_ui=False,
            )
        return PolicyDecision(
            disposition="URGENT_CLINICAL_ASSESSMENT",
            rationale=(
                "No emergency warning signs were reported, but high fever with weakness "
                "still warrants prompt same-day evaluation by a physician."
            ),
            policy_override=llm_over_escalated_override,
            requires_safety_screening_ui=False,
        )

    # 4. High-severity pain (e.g. 9-10/10 headache) or newly emerging blurred vision / neuro screening
    cleared_now = safety_screened or safety_warning_signs_cleared
    if (is_severe_rating or requires_urgent_screening) and not cleared_now:
        return PolicyDecision(
            disposition="NEEDS_MORE_INFORMATION",
            rationale=(
                "Severe symptom rating (9–10/10) or newly reported neurological symptoms require "
                "focused red-flag screening before routine scheduling."
            ),
            missing_safety_fields=("emergency_warning_signs",),
            recommended_questions=(
                "Are you experiencing any warning signs right now such as sudden explosive onset, "
                "fever with neck stiffness, confusion, fainting, blurred vision, or limb weakness?",
            ),
            policy_override=llm_over_escalated_override,
            requires_safety_screening_ui=True,
        )

    if (is_severe_rating or requires_urgent_screening) and cleared_now:
        return PolicyDecision(
            disposition="URGENT_CLINICAL_ASSESSMENT",
            rationale=(
                "Emergency warning signs were screened negative, while 9–10/10 severity warrants "
                "timely clinical evaluation; patient preferences can be coordinated safely."
            ),
            policy_override=llm_over_escalated_override,
            requires_safety_screening_ui=False,
        )

    # 5. Missing clinical context or unresolved contradictions / uncertainties
    if (additional_information_required or (clinical_uncertainties and not safety_screened)) and not patient_preference:
        return PolicyDecision(
            disposition="NEEDS_MORE_INFORMATION",
            rationale="Additional clinical context is needed before selecting a care pathway.",
            missing_safety_fields=tuple(missing_information or ()),
            policy_override=llm_over_escalated_override,
        )

    # 6. Safe for Routine Care Pathway Classification
    return PolicyDecision(
        disposition="ROUTINE_CARE",
        rationale="No emergency or unscreened urgent blocker present; routine care coordination appropriate.",
        policy_override=llm_over_escalated_override,
    )
