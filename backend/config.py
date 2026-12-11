"""Central configuration loader using python-dotenv and environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    try:
        return int(value.strip())
    except ValueError:
        return default


def _parse_float(value: str | None, default: float) -> float:
    if value is None or not value.strip():
        return default
    try:
        return float(value.strip())
    except ValueError:
        return default


def _parse_csv(value: str | None, default: list[str]) -> list[str]:
    if not value or not value.strip():
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    """Immutable application settings resolved from environment variables."""

    project_root: Path
    data_dir: Path
    specialists_db_path: Path
    hospital_ops_db_path: Path
    checkpoints_db_path: Path
    general_excel_path: Path

    llm_provider: str
    gemini_api_key: str | None
    openai_api_key: str | None
    gemini_model: str
    openai_model: str
    allow_no_llm_startup: bool

    admin_secret_key: str

    mcp_specialist_url: str
    mcp_general_url: str
    mcp_specialist_host: str
    mcp_specialist_port: int
    mcp_general_host: str
    mcp_general_port: int

    hospital_name: str
    hospital_emergency_phone: str
    hospital_desk_phone: str
    hospital_location: str
    hospital_visiting_hours: str
    hospital_timezone: str
    max_booking_window_days: int

    port: int
    cors_origins: list[str]
    rate_limit_per_minute: int
    admin_auth_max_failures_per_minute: int
    trust_proxy_headers: bool
    log_level: str

    confidence_high_threshold: float
    confidence_medium_threshold: float
    max_intake_followup_turns: int
    doctor_discovery_max_per_specialty: int


def get_settings() -> Settings:
    """Load environment variables via python-dotenv and construct Settings."""
    load_dotenv(override=False)

    raw_data_dir = os.getenv("DATA_DIR", "./data").strip() or "./data"
    data_dir = Path(raw_data_dir)
    if not data_dir.is_absolute():
        data_dir = (PROJECT_ROOT / data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    gemini_key = (
        os.getenv("GEMINI_API_KEY", "").strip()
        or os.getenv("GOOGLE_API_KEY", "").strip()
        or None
    )
    openai_key = os.getenv("OPENAI_API_KEY", "").strip() or None

    raw_provider = os.getenv("LLM_PROVIDER", "auto").strip().lower() or "auto"
    if raw_provider not in {"auto", "gemini", "openai"}:
        raw_provider = "auto"

    return Settings(
        project_root=PROJECT_ROOT,
        data_dir=data_dir,
        specialists_db_path=data_dir / "specialists.db",
        hospital_ops_db_path=data_dir / "hospital_ops.db",
        checkpoints_db_path=data_dir / "langgraph_checkpoints.db",
        general_excel_path=data_dir / "general_physicians.xlsx",
        llm_provider=raw_provider,
        gemini_api_key=gemini_key,
        openai_api_key=openai_key,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
        or "gemini-2.5-flash",
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini",
        allow_no_llm_startup=_parse_bool(os.getenv("ALLOW_NO_LLM_STARTUP"), False),
        admin_secret_key=os.getenv("ADMIN_SECRET_KEY", "").strip(),
        mcp_specialist_url=os.getenv(
            "MCP_SPECIALIST_URL", "http://127.0.0.1:8001/mcp"
        ).strip(),
        mcp_general_url=os.getenv(
            "MCP_GENERAL_URL", "http://127.0.0.1:8002/mcp"
        ).strip(),
        mcp_specialist_host=os.getenv("MCP_SPECIALIST_HOST", "127.0.0.1").strip(),
        mcp_specialist_port=_parse_int(os.getenv("MCP_SPECIALIST_PORT"), 8001),
        mcp_general_host=os.getenv("MCP_GENERAL_HOST", "127.0.0.1").strip(),
        mcp_general_port=_parse_int(os.getenv("MCP_GENERAL_PORT"), 8002),
        hospital_name=os.getenv(
            "HOSPITAL_NAME", "Aegis Multi-Specialty Hospital"
        ).strip(),
        hospital_emergency_phone=os.getenv(
            "HOSPITAL_EMERGENCY_PHONE", "108 / +91-11-4000-0911"
        ).strip(),
        hospital_desk_phone=os.getenv(
            "HOSPITAL_DESK_PHONE", "+91-11-4000-0100"
        ).strip(),
        hospital_location=os.getenv(
            "HOSPITAL_LOCATION",
            "Aegis Multi-Specialty Hospital, Sector 44 Healthcare Corridor, Gurugram, Haryana 122003",
        ).strip(),
        hospital_visiting_hours=os.getenv(
            "HOSPITAL_VISITING_HOURS", "10:00 AM to 8:00 PM daily"
        ).strip(),
        hospital_timezone=os.getenv("HOSPITAL_TIMEZONE", "Asia/Kolkata").strip()
        or "Asia/Kolkata",
        max_booking_window_days=max(
            1,
            min(365, _parse_int(os.getenv("MAX_BOOKING_WINDOW_DAYS"), 30)),
        ),
        port=_parse_int(os.getenv("PORT"), 8000),
        cors_origins=_parse_csv(
            os.getenv("CORS_ORIGINS"),
            [
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                "http://localhost:8000",
                "http://127.0.0.1:8000",
            ],
        ),
        rate_limit_per_minute=_parse_int(os.getenv("RATE_LIMIT_PER_MINUTE"), 120),
        admin_auth_max_failures_per_minute=_parse_int(
            os.getenv("ADMIN_AUTH_MAX_FAILURES_PER_MINUTE"), 15
        ),
        trust_proxy_headers=_parse_bool(os.getenv("TRUST_PROXY_HEADERS"), False),
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        confidence_high_threshold=max(
            0.1,
            min(1.0, _parse_float(os.getenv("CLINICAL_CONFIDENCE_HIGH"), 0.78)),
        ),
        confidence_medium_threshold=max(
            0.05,
            min(0.95, _parse_float(os.getenv("CLINICAL_CONFIDENCE_MEDIUM"), 0.50)),
        ),
        max_intake_followup_turns=max(
            1,
            min(6, _parse_int(os.getenv("MAX_INTAKE_FOLLOWUP_TURNS"), 3)),
        ),
        doctor_discovery_max_per_specialty=max(
            1,
            min(200, _parse_int(os.getenv("DOCTOR_DISCOVERY_MAX_PER_SPECIALTY"), 25)),
        ),
    )
