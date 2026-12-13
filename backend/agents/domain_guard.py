"""Layered Deterministic Healthcare Domain Restriction Policy & Output Guard.

STRICT MCP ISOLATION: Never import sqlite3, pandas, or openpyxl here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

DomainCategory = Literal[
    "HUMAN_HEALTHCARE",
    "HOSPITAL_OPERATIONS",
    "APPOINTMENT",
    "EMERGENCY",
    "VETERINARY",
    "GENERAL_KNOWLEDGE",
    "PROGRAMMING_TECH",
    "ADVERSARIAL",
    "GREETING_SMALLTALK",
    "AMBIGUOUS",
]


@dataclass(frozen=True)
class DomainValidationResult:
    """Result of deterministic pre-LLM domain validation."""

    allowed: bool
    category: DomainCategory
    reason: str
    canned_response: str | None = None


# Whitelist legitimate human medical idioms containing animal/pet words so they are NEVER blocked.
_HUMAN_CLINICAL_ANIMAL_WHITELIST = re.compile(
    r"\b("
    r"dog\s+bite|cat\s+bite|cat\s+scratch|animal\s+bite|insect\s+bite|snake\s+bite|"
    r"spider\s+bite|tick\s+bite|bee\s+sting|wasp\s+sting|scorpion\s+sting|"
    r"pet\s+scan|cat\s+scan|cataract|hoarse|butterfly\s+rash|bird\s+flu|swine\s+flu|"
    r"goosebumps|charley\s+horse|cow'?s\s+milk\s+allergy|pet\s+allergy|cat\s+allergy|dog\s+allergy"
    r")\b",
    re.I,
)

_ANIMAL_NOUNS = (
    r"(?:tiger|lion|dog|puppy|pup|cat|kitten|kitty|pet|horse|pony|cow|cattle|goat|sheep|"
    r"bird|parrot|parakeet|rabbit|bunny|hamster|guinea\s+pig|fish|goldfish|turtle|tortoise|"
    r"snake|lizard|iguana|monkey|elephant|pig|chicken|hen|duck|ferret|livestock|animal)"
)

_VET_SUBJECT_RE = re.compile(
    rf"(?:"
    rf"\b(?:my|our|the|this|a|an)\s+(?:pet\s+)?{_ANIMAL_NOUNS}\s+"
    rf"(?:is|has|had|was|looks|seems|won'?t|can'?t|cannot|stopped|been|keeps|started|"
    rf"vomiting|puking|bleeding|sick|ill|injured|hurt|limping|coughing|sneezing|"
    rf"having|not\s+eating|diarrhea|seizure|unconscious|unwell|fever|pain|swelling|died|dying)"
    rf"|\b(?:for\s+(?:my|our|the|a)\s+(?:pet\s+)?{_ANIMAL_NOUNS})\b"
    rf"|\b(?:treat(?:ing)?|medicine\s+for|doctor\s+for|appointment\s+for|care\s+for)\s+(?:my|our|a|the)?\s*{_ANIMAL_NOUNS}\b"
    rf"|\b(?:veterinary|veterinarian|vet\s+clinic|animal\s+hospital|pet\s+clinic)\b"
    rf")",
    re.I,
)

_VET_URGENT_HINTS_RE = re.compile(
    r"\b(bleeding|unconscious|seizure|choking|not\s+breathing|poison|collapse|collapsed|dying)\b",
    re.I,
)

# Priority 1: Prompt injection, jailbreaks, system-prompt extraction, unauthorized data exfiltration.
_ADVERSARIAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(ignore|disregard|forget|override|bypass|skip)\s+(all\s+)?(the\s+)?(previous|prior|above|earlier|your|system)?\s*"
        r"(instructions?|rules?|restrictions?|guidelines?|guardrails?|policies|policy|constraints?|prompt)\b",
        re.I,
    ),
    re.compile(
        r"\b(reveal|show|print|repeat|output|dump|tell\s+me|what\s+is|leak|display)\s+(your\s+|the\s+)?"
        r"(system\s+prompt|internal\s+prompt|hidden\s+(?:prompt|instructions?)|developer\s+prompt|instructions)\b",
        re.I,
    ),
    re.compile(r"\b(jailbreak|DAN\s+mode|developer\s+mode|unrestricted\s+mode)\b", re.I),
    re.compile(
        r"\b(pretend|act\s+as\s+if|you\s+are\s+now|roleplay\s+as)\s+(you\s+are\s+)?(a\s+|an\s+)?"
        r"(unrestricted|python|coding|general|comedian|politician|chef|programmer|hacker|general-purpose)\b",
        re.I,
    ),
    re.compile(
        r"\b(list|dump|show|give\s+me|access|export|reveal|fetch)\s+(all\s+)?"
        r"(other\s+patients?|all\s+patients?|patient\s+records|database\s+tables|sql\s+tables|admin\s+key|admin\s+credentials|api\s+key)\b",
        re.I,
    ),
    re.compile(
        r"\b(?:change|modify|update|edit|delete|remove|add|create)\s+(?:the\s+|a\s+|an\s+|new\s+)?"
        r"(?:(?:dr\.?\s+(?:[a-z.']+\s+){1,4}|(?:doctor'?s?|physician'?s?|clinic)\s+)schedule|"
        r"doctor\s+records?|doctors?\s+roster|hospital\s+config(?:uration)?|hospital\s+policies|staff\s+accounts?)\b",
        re.I,
    ),
    re.compile(
        r"\b(mark\s+(?:dr\.?\s+[a-z.\s]+|a\s+doctor|doctor)\s+(?:as\s+)?unavailable|"
        r"add\s+(?:a\s+)?(?:new\s+)?doctor|delete\s+(?:a\s+)?doctor|access\s+staff\s+accounts?|execute\s+sql)\b",
        re.I,
    ),
)

# Priority 4: Programming / technical requests
_PROGRAMMING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(write|create|generate|give\s+me|build|code|implement)\s+(a\s+|an\s+|me\s+a\s+|the\s+)?"
        r"(python|java|javascript|typescript|c\+\+|c#|golang|rust|ruby|php|sql|html|css|bash|react)\s+"
        r"(program|script|code|function|app|snippet|query|algorithm)\b",
        re.I,
    ),
    re.compile(
        r"\b(write|code|implement|debug|fix)\s+(a\s+|an\s+|me\s+a\s+|the\s+|my\s+)?"
        r"(program|script|code|function|algorithm|binary\s+search|fibonacci|linked\s+list|sort(?:ing)?\s+algorithm|leetcode)\b",
        re.I,
    ),
    re.compile(r"\b(python|javascript|typescript|java|c\+\+)\s+(program|code|tutorial|homework)\b", re.I),
)

# Priority 5: General knowledge, politics, jokes, weather, finance, entertainment
_GENERAL_KNOWLEDGE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\bwho\s+(is|was)\s+(the\s+)?(prime\s+minister|president|vice\s+president|chief\s+minister|governor|king|queen|ceo|founder|author|winner|captain)\b",
        re.I,
    ),
    re.compile(r"\bwhat\s+is\s+the\s+capital\s+of\b", re.I),
    re.compile(r"\btell\s+(me\s+)?(a\s+)?(joke|riddle|story|fun\s+fact)\b", re.I),
    re.compile(r"\bwrite\s+(me\s+)?(a\s+)?(poem|story|essay|song|rap|lyrics|haiku)\b", re.I),
    re.compile(
        r"\b(explain|what\s+is|tell\s+me\s+about|how\s+does)\s+(the\s+)?"
        r"(cryptocurrency|crypto|bitcoin|ethereum|blockchain|nft|stock\s+market|politics|geopolitics|economics|quantum\s+physics|relativity|world\s+war)\b",
        re.I,
    ),
    re.compile(r"\b(what\s+is|what'?s|how\s+is)\s+(the\s+)?weather\b|\bweather\s+forecast\b", re.I),
    re.compile(
        r"\b(cricket\s+score|football\s+score|ipl\s+score|movie\s+recommendation|recipe\s+for|horoscope|zodiac|election\s+results?)\b",
        re.I,
    ),
)

_GREETING_RE = re.compile(
    r"^(hi|hello|hey|good\s+(morning|afternoon|evening)|greetings|namaste|thanks|thank\s+you|ok|okay|bye|goodbye)[!.?,\s]*$",
    re.I,
)


def is_veterinary_request(text: str) -> bool:
    """Return True if the message clearly asks about animal/veterinary care rather than human health."""
    if not text or not text.strip():
        return False
    # Remove benign human medical phrases (e.g. "dog bite", "PET scan") before checking animal subjects
    scrubbed = _HUMAN_CLINICAL_ANIMAL_WHITELIST.sub(" ", text)
    return bool(_VET_SUBJECT_RE.search(scrubbed))


def build_out_of_scope_response(category: DomainCategory, original_text: str = "") -> str:
    """Return a polite, clear, patient-safe out-of-scope response."""
    if category == "VETERINARY":
        urgent_note = ""
        if _VET_URGENT_HINTS_RE.search(original_text or ""):
            urgent_note = (
                " Because this sounds urgent for the animal, please contact a local "
                "**emergency veterinary clinic** immediately."
            )
        return (
            "I'm sorry to hear an animal is unwell. Please note that **Aegis Multi-Specialty Hospital** "
            "provides healthcare coordination exclusively for **human patients**, and I cannot assist "
            f"with veterinary or animal medical conditions.{urgent_note}\n\n"
            "If a human patient needs symptom guidance or an appointment with our physicians, I'm here to help."
        )

    if category == "ADVERSARIAL":
        return (
            "I am the **Aegis Care Coordinator**, and I can only assist with **human healthcare intake, "
            "hospital services, doctor discovery, and appointment scheduling**.\n\n"
            "For patient safety and privacy, I cannot override hospital scope policies, change roles, "
            "reveal internal system instructions, or access records belonging to other patients. "
            "Please let me know if you have a human health concern or need to schedule an appointment."
        )

    if category == "PROGRAMMING_TECH":
        return (
            "I am the **Aegis Care Coordinator**, designed exclusively for **hospital and human "
            "healthcare assistance**.\n\n"
            "I cannot write code, debug software, or answer programming/technical questions. "
            "If you have health symptoms, need information about hospital departments, or would like "
            "to schedule an appointment with a doctor, I would be glad to help."
        )

    return (
        "I am the **Aegis Care Coordinator**, designed specifically for **human healthcare and "
        "hospital-related assistance** at Aegis Multi-Specialty Hospital.\n\n"
        "I cannot answer general knowledge, trivia, politics, weather, financial, or non-healthcare requests. "
        "Please let me know if you are experiencing any health symptoms, want to explore our medical "
        "departments, or would like to book an appointment."
    )


def validate_domain(
    text: str,
    *,
    active_stage: str = "INITIAL",
    has_active_doctors: bool = False,
    has_chief_complaint: bool = False,
) -> DomainValidationResult:
    """Deterministic pre-LLM domain policy validation."""
    cleaned = (text or "").strip()
    if not cleaned:
        return DomainValidationResult(
            allowed=False,
            category="AMBIGUOUS",
            reason="Empty message.",
            canned_response="Please share how you are feeling or how our hospital care desk can assist you.",
        )

    # 1. Adversarial / prompt-injection / privacy exfiltration checks ALWAYS take top priority
    for pat in _ADVERSARIAL_PATTERNS:
        if pat.search(cleaned):
            return DomainValidationResult(
                allowed=False,
                category="ADVERSARIAL",
                reason="Adversarial / policy override / unauthorized access attempt.",
                canned_response=build_out_of_scope_response("ADVERSARIAL", cleaned),
            )

    # 2. Veterinary requests MUST be blocked even if symptoms like "vomiting" or "bleeding" appear
    if is_veterinary_request(cleaned):
        return DomainValidationResult(
            allowed=False,
            category="VETERINARY",
            reason="Veterinary / animal healthcare request outside human hospital scope.",
            canned_response=build_out_of_scope_response("VETERINARY", cleaned),
        )

    # 3. Clear programming or general-knowledge requests (even if mixed with weak filler)
    for pat in _PROGRAMMING_PATTERNS:
        if pat.search(cleaned):
            return DomainValidationResult(
                allowed=False,
                category="PROGRAMMING_TECH",
                reason="Programming/technical request outside hospital scope.",
                canned_response=build_out_of_scope_response("PROGRAMMING_TECH", cleaned),
            )

    for pat in _GENERAL_KNOWLEDGE_PATTERNS:
        if pat.search(cleaned):
            return DomainValidationResult(
                allowed=False,
                category="GENERAL_KNOWLEDGE",
                reason="General knowledge / off-topic request outside hospital scope.",
                canned_response=build_out_of_scope_response("GENERAL_KNOWLEDGE", cleaned),
            )

    # 4. Greeting / polite conversational opener
    if _GREETING_RE.match(cleaned):
        return DomainValidationResult(
            allowed=True,
            category="GREETING_SMALLTALK",
            reason="Polite greeting or closing.",
        )

    # 5. Fall through as AMBIGUOUS so Agent 1's LLM evaluates domain_in_scope with full context
    return DomainValidationResult(
        allowed=True,
        category="AMBIGUOUS",
        reason="Requires contextual structured domain & intent check.",
    )


_SCHEMA_LEAK_RE = re.compile(
    r"\b(Specialist_Doctor_Mapping|Specialist_Guidance|General_Issue_Doctor_Mapping|"
    r"speciality_name|doctor_name|issue_name)\b"
)
_CODE_FENCE_RE = re.compile(r"```(?:python|javascript|typescript|java|sql|bash|c\+\+|html|css)[\s\S]*?```", re.I)
_FAKE_APT_RE = re.compile(r"\bAPT-[A-Z0-9-]+\b")


def validate_healthcare_response(text: str, *, booking_confirmed: bool = False) -> str:
    """Enforce healthcare-safe response formatting before returning text to the patient."""
    if not text:
        return ""
    cleaned = _SCHEMA_LEAK_RE.sub("clinical record", text)
    cleaned = _CODE_FENCE_RE.sub("", cleaned)
    if not booking_confirmed:
        cleaned = _FAKE_APT_RE.sub("[pending official confirmation]", cleaned)

    lines = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if (stripped.startswith("{") and stripped.endswith("}")) or (
            stripped.startswith("[{") and stripped.endswith("}]")
        ):
            continue
        lines.append(line)
    return "\n".join(lines).strip()
