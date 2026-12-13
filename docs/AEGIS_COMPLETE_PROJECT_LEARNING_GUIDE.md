# Aegis Multi-Specialty Hospital: Complete Beginner-to-Advanced Engineering & AI Learning Textbook

> **How to use this textbook:** This guide is written as a complete university-level course built directly from the actual source code of **Aegis Multi-Specialty Hospital**. Nothing is invented or assumed. Every architecture diagram, line-by-line code walkthrough, database schema, MCP tool, and interview answer maps directly to verified files in this repository.

---

## Table of Contents

- [Verified Repository Architecture & Feature Status](#verified-repository-architecture--feature-status)
- **Part I — Foundations**
  - [Chapter 1: Understanding the Project](#chapter-1-understanding-the-project)
  - [Chapter 2: Programming Fundamentals Required for This Project](#chapter-2-programming-fundamentals-required-for-this-project)
  - [Chapter 3: Understanding APIs and Backend Development](#chapter-3-understanding-apis-and-backend-development)
  - [Chapter 4: Database Fundamentals](#chapter-4-database-fundamentals)
- **Part II — Artificial Intelligence from Zero**
  - [Chapter 5: Artificial Intelligence Fundamentals](#chapter-5-artificial-intelligence-fundamentals)
  - [Chapter 6: Understanding LLM Providers](#chapter-6-understanding-llm-providers)
  - [Chapter 7: Prompt Engineering](#chapter-7-prompt-engineering)
- **Part III — Agentic AI & LangGraph**
  - [Chapter 8: What Is Agentic AI?](#chapter-8-what-is-agentic-ai)
  - [Chapter 9: Understanding Multi-Agent Architecture](#chapter-9-understanding-multi-agent-architecture)
  - [Chapter 10: LangGraph from Zero](#chapter-10-langgraph-from-zero)
- **Part IV — Model Context Protocol (MCP) & Complete Inventory**
  - [Chapter 11: MCP from Absolute Zero](#chapter-11-mcp-from-absolute-zero)
  - [Chapter 12: MCP Architecture in Aegis](#chapter-12-mcp-architecture-in-aegis)
  - [Complete Agent, MCP and AI Component Inventory](#complete-agent-mcp-and-ai-component-inventory)
- **Part V — End-to-End Workflows**
  - [Chapter 13: Complete Patient Conversation Lifecycle](#chapter-13-complete-patient-conversation-lifecycle)
  - [Chapter 14: Appointment Booking Lifecycle](#chapter-14-appointment-booking-lifecycle)
- **Part VI — Frontend Engineering**
  - [Chapter 15: React and TypeScript Fundamentals](#chapter-15-react-and-typescript-fundamentals)
  - [Chapter 16: Frontend-to-Backend Communication](#chapter-16-frontend-to-backend-communication)
  - [Chapter 17: UI Architecture](#chapter-17-ui-architecture)
- **Part VII — Complete File-by-File Code Explanation**
  - [Chapter 18: Every File Explained](#chapter-18-every-file-explained)
- **Part VIII — DevOps, Deployment, Security & Reliability**
  - [Chapter 19: Project Execution from Zero](#chapter-19-project-execution-from-zero)
  - [Chapter 20: Docker and Deployment](#chapter-20-docker-and-deployment)
  - [Chapter 21: Security and Clinical Reliability](#chapter-21-security-and-clinical-reliability)
- **Part IX — Advanced Engineering**
  - [Chapter 22: Advanced AI Engineering](#chapter-22-advanced-ai-engineering)
  - [Chapter 23: Scalability and Performance](#chapter-23-scalability-and-performance)
- **Part X — Complete Interview Preparation**
  - [Chapter 24: Interview Questions from Beginner to Advanced](#chapter-24-interview-questions-from-beginner-to-advanced)
  - [Chapter 25: Complete Project Interview Script](#chapter-25-complete-project-interview-script)
  - [Chapter 26: Mock Technical Interview (100 Questions)](#chapter-26-mock-technical-interview-100-questions)
- **Part XI — Practical Learning, Troubleshooting & Reference**
  - [Chapter 27: Hands-on Exercises](#chapter-27-hands-on-exercises)
  - [Chapter 28: Troubleshooting and Debugging](#chapter-28-troubleshooting-and-debugging)
  - [Chapter 29: Quick Revision Notes](#chapter-29-quick-revision-notes)
  - [Chapter 30: Complete Glossary](#chapter-30-complete-glossary)
- [Final Repository Coverage Matrix](#final-repository-coverage-matrix)

---

## Verified Repository Architecture & Feature Status

Before studying any code, here is the **verified ground truth** of what exists in the repository right now:

### Repository Directory Layout

```text
HospitalChatbot/
├── .env.example                    # Template for API keys, admin key, ports, hospital contacts
├── .github/
│   └── workflows/
│       └── ci.yml                  # GitHub Actions CI: ruff, bandit, pip-audit, mypy, pytest, Vite, Playwright + axe-core
├── .gitignore                      # Ignores .env, .venv/, data/*.db*, data/*.xlsx, frontend/dist/
├── Dockerfile                      # Multi-stage Node 20 + Python 3.11 single-container build
├── README.md                       # Complete beginner-friendly setup, run, test, and $0 deployment guide
├── pyproject.toml                  # Ruff & mypy linter/type-check configuration
├── pytest.ini                      # Pytest asyncio strict configuration
├── render.yaml                     # Render Free Web Service Docker blueprint
├── requirements.txt                # Production Python dependencies
├── requirements-dev.txt            # CI/QA tools: ruff, bandit, pip-audit, mypy, locust
├── start_production.sh             # Container entrypoint supervising MCP1, MCP2, and Uvicorn
├── backend/
│   ├── config.py                   # Immutable Settings dataclass loaded via python-dotenv (192 lines)
│   ├── llm_provider.py             # Dual Gemini + OpenAI factory; max_retries=2, parsed=None guard (489 lines)
│   ├── main.py                     # FastAPI app factory, lifespan, StreamSessionManager, SPA serving (253 lines)
│   ├── mcp_client.py               # Async Streamable HTTP MCPClientManager w/ Semaphore(6) & transient retry (300 lines)
│   ├── security.py                 # Admin key auth, trusted-proxy XFF guard, rate limits, PII redaction (173 lines)
│   ├── knowledge/
│   │   └── hospital_kb.py          # Grounded hospital KB retrieval (visiting hours, policies, KB-SURG-01, KB-FEVER-01) (340 lines)
│   ├── agents/
│   │   ├── state.py                # HospitalAgentState, ClinicalAssessment (temp/weakness/pending Q&A), IntakeExtraction (506 lines)
│   │   ├── emergency_gate.py       # Node 0: Pre-LLM clinical red-flag gate w/ negation/historical/hypothetical filter (231 lines)
│   │   ├── domain_guard.py         # Security-focused domain guard (adversarial/vet/trivia + sanitize_patient_output) (298 lines)
│   │   ├── clinical_policy.py      # Deterministic 4-level CareDisposition policy + Rules 3B/3C (fever/weakness) (412 lines)
│   │   ├── permission_gateway.py   # Least-privilege MCP/tool authorization & cross-session IDOR guard (197 lines)
│   │   ├── tools.py                # Scoped LangChain tools wrapping MCP & verified KB + weekday calendar math (703 lines)
│   │   ├── agent1_orchestrator.py  # Node 1: LLM-native ClinicalAssessment, policy gating, surgical & fever context (2,022 lines)
│   │   ├── agent2a_specialist.py   # Node 2A: Supported & multi-specialty router -> MCP Server 1 (268 lines)
│   │   ├── agent2b_general.py      # Node 2B: General physician router -> MCP Server 2 (159 lines)
│   │   ├── agent3_coordinator.py   # Node 3: History-aware concise coordinator, tool-augmented Q&A, intake & booking (1,903 lines)
│   │   └── graph.py                # LangGraph StateGraph wiring + AsyncSqliteSaver (111 lines)
│   ├── api/
│   │   ├── schemas.py              # Pydantic v2 contracts incl. care_disposition & policy_rationale (208 lines)
│   │   ├── stream_manager.py       # Bounded active SSE stream registry & generation cancellation locks (184 lines)
│   │   ├── chat.py                 # POST /api/chat, /api/chat/stream (SSE), /stop, /status/{id}, /history/{id} (566 lines)
│   │   ├── appointments.py         # GET /api/appointments/slots, POST /api/appointments/book (96 lines)
│   │   └── admin.py                # Protected /api/admin/* CRUD, MCP sync, CSV export (682 lines)
│   └── database/
│       ├── models.py               # SQLAlchemy ORM: Patient, Appointment, AIUsageLog, AdminAuditLog (144 lines)
│       ├── session.py              # Async SQLite engine (WAL mode, FK ON, busy_timeout=5000) (57 lines)
│       └── crud.py                 # Transactional booking, slot checks, CRUD, KPI aggregation (803 lines)
├── docs/
│   ├── AEGIS_COMPLETE_PROJECT_LEARNING_GUIDE.md  # This complete textbook
│   └── PRODUCTION_READINESS_AUDIT_REPORT.md      # Full audit & non-functional verification report (152 lines)
├── mcp_servers/
│   ├── specialist_sql_server.py    # MCP Server 1 (:8001/mcp) owning specialists.db (10 tools, 669 lines)
│   └── general_excel_server.py     # MCP Server 2 (:8002/mcp) owning general_physicians.xlsx (7 tools, 542 lines)
├── scripts/
│   └── seed_hospital_data.py       # Idempotent seeder: 100 specialists, 4 guidance, 100 generalists
├── loadtests/
│   └── locustfile.py               # Locust HTTP load/soak test user behaviors (59 lines)
├── frontend/
│   ├── index.html, package.json, tailwind.config.js, vite.config.ts, tsconfig.json, playwright.config.ts
│   ├── public/                     # Custom Aegis lotus favicon.svg & responsive light/dark WebP artwork
│   ├── e2e/smoke.spec.ts           # Playwright + axe-core WCAG accessibility & responsive UI smoke tests (46 lines)
│   └── src/
│       ├── App.tsx, main.tsx, index.css
│       ├── api/client.ts, types/index.ts
│       └── components/
│           ├── ui/                 # Reusable design system (11 files: ThemeProvider, Toast, Logo, Modal, Drawer, etc.)
│           ├── patient/            # Full-screen atmospheric Patient Portal (15 files incl. AtmosphericBackground.tsx)
│           └── admin/              # Protected Super-Admin Portal (/admin)
└── tests/
    ├── conftest.py                 # Real MCP1/MCP2 subprocesses + ScriptedChatModel + temp DATA_DIR
    ├── clinical_eval_dataset.json  # 23-scenario synthetic clinical evaluation dataset (pending physician sign-off)
    └── test_01..test_25.py         # 25 test modules (120 collected items): unit, clinical policy, tools, security, conciseness & live LLM E2E
```

### Feature Implementation Status Matrix

| Feature / Requirement | Status | Verified Implementation Details |
|---|---|---|
| Decoupled Streamable HTTP MCP Mesh | **Fully Implemented** | `mcp_servers/specialist_sql_server.py` (`:8001/mcp`, 10 tools) + `mcp_servers/general_excel_server.py` (`:8002/mcp`, 7 tools) + `MCPClientManager` w/ `Semaphore(6)` |
| Dual-LLM Gemini + OpenAI + Failover | **Fully Implemented** | `backend/llm_provider.py` (`DualLLMProvider` with `with_fallbacks`, fail-fast when no keys set, `temperature=0.0` default for structured outputs) |
| Strict Healthcare Domain Restriction | **Fully Implemented** | `backend/agents/domain_guard.py` + LLM `domain_in_scope` check rejecting veterinary, general trivia, programming, and prompt-injection requests |
| Context-Aware Emergency Safety Gate | **Fully Implemented** | `backend/agents/emergency_gate.py` runs pre-LLM on 7 red-flag categories + `_is_non_active_mention()` filtering negated, historical & hypothetical mentions |
| Deterministic 4-Level CareDisposition Policy Engine | **Implemented (Pending Clinical Sign-Off)** | `backend/agents/clinical_policy.py` (`CLINICAL_POLICY_VERSION = "aegis_clinical_policy_v1_pending_clinician_review"`) enforces `EMERGENCY`, `URGENT_CLINICAL_ASSESSMENT`, `NEEDS_MORE_INFORMATION`, `ROUTINE_CARE` and blocks LLM over/under-escalation |
| LLM-Native Intent, Surgical Clarification & Context Retention | **Fully Implemented** | Removed regex/keyword routing (`_SPECIALTY_SYNONYMS`, `_SYMPTOM_GROUPS`, `_is_continuation`); `ClinicalAssessment` & `IntakeExtraction` drive intent, surgical clarification (`KB-SURG-01`), `pending_requests`, fever/temp/weakness context, and booking autofill deflection (`refuses_or_asks_autofill`) |
| Grounded Hospital Knowledge Base | **Fully Implemented** | `backend/knowledge/hospital_kb.py` (`KB-SURG-01`, `KB-FEVER-01` pending clinician sign-off, visiting hours, policies) + scoped `retrieve_hospital_knowledge` tool (`tools.py`) + `permission_gateway.py` |
| Concise Coordinator & Live LLM Evaluation | **Fully Implemented** | `agent3_coordinator.py` passes conversation history (`_build_conversation_messages`), omits redundant 10-doctor markdown walls, and is verified by `test_25_clinical_context_conciseness_and_eval.py` (including live `openai/gpt-4o-mini` + MCP E2E) |
| Multi-Specialty & Verified Discovery | **Fully Implemented** | `list_supported_specialties`, `search_specialists_by_specialties`, `list_supported_issues` MCP tools; unavailable specialties hand off to Care Desk instead of dumping GPs |
| Live SSE Streaming & Generation Cancellation | **Fully Implemented** | `POST /api/chat/stream`, `POST /api/chat/stop`, `GET /api/chat/status/{session_id}` + `backend/api/stream_manager.py` |
| 200-Doctor Idempotent Seeder & Hot-Reload | **Fully Implemented** | `scripts/seed_hospital_data.py` + `ExcelRosterStore` (`watchdog` + `st_mtime_ns` + corrupted-Excel last-known-good preservation) |
| Full-Screen Atmospheric Patient UI Redesign | **Fully Implemented** | `PatientPortal.tsx`, `AtmosphericBackground.tsx`, responsive WebP artwork, custom lotus `favicon.svg`, zero AI/Admin branding shown to patients |
| CI/CD Security, Type, A11y & Load Pipeline | **Fully Implemented** | `.github/workflows/ci.yml` (`ruff`, `bandit`, `pip-audit`, `mypy`, `pytest` 88 tests, Vite build, Playwright + `axe-core`), `loadtests/locustfile.py` |
| Synthetic Clinical Triage Evaluation Dataset | **Implemented (Scripted Harness)** | `tests/clinical_eval_dataset.json` (23 synthetic scenarios, `PENDING_QUALIFIED_PHYSICIAN_SIGN_OFF`) + `tests/test_20_clinical_policy_and_triage_eval.py` |
| LangGraph State Machine & Checkpointing | **Fully Implemented** | `backend/agents/graph.py` compiled with `AsyncSqliteSaver` (`langgraph_checkpoints.db`) |
| SSE Streaming + History Recovery | **Fully Implemented** | `POST /api/chat/stream` + `GET /api/chat/history/{session_id}` + `usePatientSession.ts` |
| Double-Booking Concurrency Protection | **Fully Implemented** | Partial unique index `uq_active_doctor_slot` in `backend/database/models.py` + `SlotConflictError` -> HTTP `409` |
| Super-Admin Portal CRUD & CSV Export | **Fully Implemented** | `backend/api/admin.py` + `frontend/src/components/admin/*` guarded by `verify_admin_key` |
| Light & Dark Responsive UI | **Fully Implemented** | `ThemeProvider.tsx`, `PatientPortal.tsx`, `AdminPortal.tsx` |
| Embeddings / Vector Database / RAG | **Not Present** | Intentionally omitted; lookups use deterministic SQL & Excel keyword/synonym matching via MCP |
| Multi-user RBAC / Staff Accounts / MFA | **Planned / Not Implemented** | Admin uses a single shared `ADMIN_SECRET_KEY`; individual user accounts & MFA are not implemented |
| Database Migrations (Alembic) | **Not Present** | Schema is created via `Base.metadata.create_all` in `backend/database/session.py` |
| Persistent Cloud Storage on Free Tier | **Not Implemented (Hosting Limit)** | `render.yaml` / `Dockerfile` use local `/app/data`; free-tier container restarts reset runtime SQLite data |

---

# PART I — FOUNDATIONS

## Chapter 1: Understanding the Project

### 1.1 What Is Aegis Multi-Specialty Hospital?
Imagine walking into a busy modern hospital reception desk. At the front desk, a patient might say:
- *"I'm having crushing pain in my chest and my left arm hurts."*
- *"I've had a fever and body ache since yesterday."*
- *"What are your visiting hours?"*
- *"I have irregular heart palpitations—which cardiologist is available tomorrow?"*

A human receptionist does **not** diagnose diseases or prescribe medicine. Instead, they perform four critical tasks:
1. **Safety Triage:** If the patient has a life-threatening emergency, immediately send them to the Emergency Room (ER) without making them fill out forms.
2. **Department Routing:** Decide whether the patient needs a **General Physician** (for common primary-care issues like fever or cold) or a **Specialist** (Cardiology, Neurology, Orthopedics, or Gastroenterology).
3. **Preparation Guidance & Roster Lookup:** Give the patient clear pre-visit preparation steps and show **all** matching doctors so the patient can choose.
4. **Appointment Scheduling:** Collect required patient details (name, age, gender, phone, email, preferred doctor, date, and real available time slot) and book the slot without double-booking.

**Aegis Multi-Specialty Hospital** is a full-stack software system that automates this front-desk workflow safely, alongside a protected **Super-Admin Operations Console** (`/admin`) where hospital staff manage appointments, patients, doctor rosters, and AI telemetry.

### 1.2 Why Is a Normal Chatbot Insufficient?
A simple chatbot (sending user text straight to ChatGPT or Gemini in one API call) fails in real healthcare systems for five reasons:
1. **Hallucination Risk:** A plain LLM might invent fake doctor names (`Dr. John Doe`) or fake appointment slots.
2. **Emergency Latency & Unreliability:** Relying on an LLM to notice chest pain or stroke signs is slower and probabilistic. Aegis uses a **deterministic Python safety gate** *before* any AI model runs.
3. **Data Isolation:** Hospital doctor rosters live in separate systems (SQL database for specialists, Excel workbook for general physicians). Letting an LLM prompt directly touch databases is fragile and unsafe. Aegis isolates clinical data behind **MCP (Model Context Protocol) servers**.
4. **Multi-Turn State:** Booking an appointment or switching doctors (*"I don't want Dr. X, show me others"*) requires remembering prior turns, rejected doctors, and partial intake details across page refreshes.
5. **Operational Persistence & Auditability:** Hospitals need real SQL transactions, double-booking prevention, admin CRUD, and token/cost/latency audit logs.

---

## Chapter 2: Programming Fundamentals Required for This Project

This chapter teaches only the Python building blocks actually used in Aegis.

### 2.1 Variables and Core Data Types (`str`, `int`, `float`, `bool`, `None`)
- **Simple Explanation:** Variables are labeled boxes storing values.
- **Why It Exists:** Programs must hold text (patient names), numbers (age, token counts), decimals (USD cost), true/false flags (`emergency_flag`), or empty markers (`None`).
- **Simple Example:**
  ```python
  patient_age: int = 34
  emergency_flag: bool = False
  speciality: str | None = None
  ```
- **Where Used in Aegis:** `backend/config.py` (`Settings`), `backend/agents/state.py`, `backend/database/models.py`.

### 2.2 Collections: `list`, `tuple`, `dict`, `set`
- **`list` (`[...]`)**: Ordered, changeable collection. Used for `retrieved_doctors: list[dict[str, Any]]` and `guidance_steps: list[str]`.
- **`tuple` (`(...)`)**: Ordered, **unchangeable** (immutable) collection. Used in `backend/database/crud.py` (`CLINIC_SLOTS: tuple[str, ...] = ("09:00", "09:30", ...)`) so clinic hours cannot be accidentally modified at runtime.
- **`dict` (`{key: value}`)**: Fast key-value lookup table. Used for JSON payloads, `SPECIALIST_DOCTORS: dict[str, list[str]]` in `scripts/seed_hospital_data.py`, and LangGraph state dictionaries.
- **`set` (`{...}`)**: Unordered collection of **unique** items with instant membership lookup (`x in my_set`). Used in `backend/api/chat.py` line 24 (`rejected_set = set(rejected)`) to filter out rejected doctors cleanly.

### 2.3 Functions, Parameters, Return Values, and Type Hints
- **Simple Explanation:** A function is a reusable block of instructions that takes inputs (parameters) and produces an output (`return`). Type hints (`-> dict[str, Any]`) document what types go in and out.
- **Actual Aegis Example** (`backend/agents/emergency_gate.py` line 80):
  ```python
  def detect_emergency(text: str) -> str | None:
      """Return emergency category string if clinical red flags match, else None."""
  ```
- **Interview Question:** *Do Python type hints enforce types at runtime?*
  - **Answer:** No, Python itself ignores them at runtime (they help IDEs and linters), **except** libraries like **FastAPI** and **Pydantic** inspect type hints at runtime to validate incoming HTTP JSON!

### 2.4 Classes, Objects, Constructors (`__init__`), and Inheritance
- **Simple Explanation:** A `class` is a blueprint (like a "Patient Record" form); an `object` is a filled-out instance. `__init__` sets initial values when the object is created. Inheritance (`class Child(Parent):`) lets a class reuse behavior from a parent class.
- **Actual Aegis Examples:**
  - `class DualLLMProvider:` (`backend/llm_provider.py` line 154) encapsulates primary & fallback models.
  - `class Patient(Base):` (`backend/database/models.py` line 25) inherits from SQLAlchemy's `DeclarativeBase`.
  - `class SecurityAndRateLimitMiddleware(BaseHTTPMiddleware):` (`backend/security.py` line 87) inherits Starlette's middleware base class.

### 2.5 Exception Handling (`try` / `except` / `finally` / `raise`)
- **Simple Explanation:** Errors happen (network down, duplicate booking, missing API key). `try/except` catches errors gracefully; `finally` runs cleanup even if an error occurred; `raise` signals a problem upward.
- **Actual Aegis Example** (`backend/database/crud.py` lines 225–231):
  ```python
  except IntegrityError as exc:
      await session.rollback()
      raise SlotConflictError(
          f"Slot {d} at {t} with {clean_doctor} is already booked."
      ) from exc
  ```

### 2.6 Decorators (`@decorator`)
- **Simple Explanation:** A decorator wraps a function or class to add extra behavior without rewriting its body.
- **Actual Aegis Examples:**
  - `@router.post("/book")` (`backend/api/appointments.py`) registers a function as an HTTP POST endpoint.
  - `@mcp.tool()` (`mcp_servers/specialist_sql_server.py`) exposes a Python function as an MCP tool over JSON-RPC.
  - `@dataclass(frozen=True)` (`backend/config.py`) auto-generates `__init__` and makes `Settings` immutable.

### 2.7 Asynchronous Programming (`async def` and `await`)
- **Simple Explanation:** Normal (`sync`) code waits idly while a database or LLM responds. `async def` + `await` lets the server pause one waiting task and serve other patients in the meantime.
- **Why It Exists:** A single FastAPI worker can handle dozens of concurrent patients waiting on Gemini/OpenAI or MCP HTTP calls without blocking.
- **Actual Aegis Example:** `async def ainvoke_structured(...)` in `backend/llm_provider.py` and `async def post_chat(...)` in `backend/api/chat.py`.

### 2.8 Context Managers (`with` / `async with`)
- **Simple Explanation:** Guarantees resources (database connections, files, HTTP streams) are opened and **always closed**, even if an error occurs.
- **Actual Aegis Example** (`backend/mcp_client.py` lines 53–58):
  ```python
  async with streamablehttp_client(server_url, ...) as (read_stream, write_stream, _):
      async with ClientSession(read_stream, write_stream) as session:
          await session.initialize()
  ```

### 2.9 Environment Variables, Virtual Environments, and Dependencies
- **Environment Variables:** Key-value settings stored outside source code (e.g. `GEMINI_API_KEY`, `ADMIN_SECRET_KEY`), loaded in `backend/config.py` via `load_dotenv(override=False)` and `os.getenv(...)`.
- **Virtual Environment (`.venv`):** Isolated Python folder so project packages (`fastapi`, `langgraph`, `mcp`) don't conflict with global Python.
- **Dependency Management:** `requirements.txt` pins Python libraries; `frontend/package.json` pins JavaScript/React libraries.

---

## Chapter 3: Understanding APIs and Backend Development

### 3.1 Client, Server, HTTP, and REST
- **Client:** The browser running React (`PatientPortal` or `AdminPortal`).
- **Server:** FastAPI (`uvicorn backend.main:app`) listening on port `8000`.
- **HTTP:** The request/response protocol connecting client and server.
- **REST Methods Used in Aegis:**
  - `GET`: Read data without modifying it (`GET /api/system/status`, `GET /api/appointments/slots`).
  - `POST`: Create a resource or trigger an action (`POST /api/chat`, `POST /api/appointments/book`).
  - `PUT` / `PATCH`: Update an existing resource (`PUT /api/admin/appointments/{id}`).
  - `DELETE`: Remove a resource (`DELETE /api/admin/patients/{id}`).

### 3.2 Status Codes Used in Aegis
- `200 OK`: Successful read, chat turn, update, or delete.
- `201 Created`: Appointment, patient, or doctor successfully created.
- `400 Bad Request`: Fabricated doctor name rejected or invalid admin payload.
- `401 Unauthorized`: Missing or wrong `X-Admin-Key` header.
- `404 Not Found`: Unknown appointment ID or patient ID.
- `409 Conflict`: Concurrent double-booking race lost (`SlotConflictError`).
- `422 Unprocessable Entity`: Pydantic schema validation failed (e.g. invalid email or age > 120).
- `429 Too Many Requests`: Sliding-window rate limit exceeded.
- `503 Service Unavailable`: MCP server unreachable or `ADMIN_SECRET_KEY` unconfigured.

### 3.3 FastAPI Core Features in Aegis
1. **Application & Lifespan (`backend/main.py`):** `@asynccontextmanager async def lifespan(app: FastAPI)` runs startup logic once (validating LLM keys, seeding 200 doctors, initializing `hospital_ops.db`, opening `AsyncSqliteSaver`, compiling LangGraph) and cleans up on shutdown.
2. **APIRouter:** Modularizes endpoints into `chat.py`, `appointments.py`, and `admin.py`.
3. **Pydantic v2 Validation (`backend/api/schemas.py`):** Automatically validates JSON bodies (`EmailStr`, `Field(ge=0, le=120)`, regex patterns for `YYYY-MM-DD`).
4. **Dependency Injection (`Depends(verify_admin_key)`):** Attached at the router level in `backend/api/admin.py` line 32 so **every** `/api/admin/*` route automatically enforces admin authentication.
5. **Middleware & CORS (`backend/main.py` & `backend/security.py`):** `SecurityAndRateLimitMiddleware` adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and per-IP rate limiting; `CORSMiddleware` allows Vite dev server (`:5173`) to call `:8000`.
6. **Server-Sent Events (SSE):** Implemented in `POST /api/chat/stream` (`backend/api/chat.py` lines 112–144) using `StreamingResponse(..., media_type="text/event-stream")` emitting `status`, `token`, `metadata`, and `done` events. (WebSockets are **not** used.)

---

## Chapter 4: Database Fundamentals

### 4.1 Relational Databases, SQLite, WAL Mode, and SQLAlchemy
- **SQLite:** An embedded file-based relational database (`specialists.db`, `hospital_ops.db`, `langgraph_checkpoints.db`) requiring zero external database server.
- **WAL Mode (Write-Ahead Logging):** Enabled via `PRAGMA journal_mode=WAL;` in `backend/database/session.py` line 30. Allows concurrent readers while a write occurs, reducing `database is locked` errors.
- **SQLAlchemy (Async ORM):** Maps Python classes (`Patient`, `Appointment`, `AIUsageLog`, `AdminAuditLog`) in `backend/database/models.py` to SQLite tables using `aiosqlite` + `greenlet`.
- **Migrations:** Alembic migrations are **not** implemented; tables and indexes are created idempotently via `Base.metadata.create_all`.

### 4.2 Aegis Data Architecture & Entity-Relationship (ER) Diagram

Aegis intentionally separates **clinical reference rosters** (behind MCP) from **operational hospital records** (`hospital_ops.db`):

```mermaid
erDiagram
    PATIENTS ||--o{ APPOINTMENTS : "books (ON DELETE CASCADE)"
    PATIENTS {
        string patient_id PK
        string full_name
        int age
        string gender
        string phone
        string email
        string blood_group
        string emergency_contact
        datetime created_at
    }
    APPOINTMENTS {
        string appointment_id PK
        string patient_id FK
        string patient_name
        string doctor_name
        string speciality_or_issue
        string care_type
        string appointment_date
        string appointment_time
        string symptoms_summary
        string status
        datetime created_at
        datetime updated_at
    }
    AI_USAGE_LOGS {
        string log_id PK
        string session_id
        string patient_name
        string llm_provider
        string llm_model
        string agent_route
        string intent_classified
        string speciality_or_issue
        string mcp_server_used
        int prompt_tokens
        int completion_tokens
        int total_tokens
        float estimated_cost_usd
        int latency_ms
        bool emergency_flag
        datetime created_at
    }
    ADMIN_AUDIT_LOGS {
        string audit_id PK
        string actor
        string action
        string entity_type
        string entity_id
        string details_json
        datetime created_at
    }
```

### 4.3 Why Different Data Sources for Specialists vs. General Physicians?
- **Specialists (`specialists.db` via MCP Server 1):** Structured relational SQL tables (`Specialist_Doctor_Mapping` and `Specialist_Guidance`) suited for department-level queries and 3–4 step clinical preparation checklists.
- **General Physicians (`general_physicians.xlsx` via MCP Server 2):** Real-world hospitals often maintain rotating primary-care rosters in Excel spreadsheets managed by coordinators. MCP Server 2 watches `general_physicians.xlsx` live so coordinator edits reflect immediately without restarting the AI backend.
- **Concurrency Safety:** `appointments` has a **partial unique index** `uq_active_doctor_slot` on `(doctor_name, appointment_date, appointment_time) WHERE status IN ('Scheduled', 'Rescheduled')`. Even if two patients click "Confirm" at the exact same millisecond, SQLite guarantees only one succeeds and the second receives `IntegrityError` -> HTTP `409 Conflict`.

---

# PART II — ARTIFICIAL INTELLIGENCE FROM ZERO

## Chapter 5: Artificial Intelligence Fundamentals

| Concept | Beginner Explanation | How It Applies to Aegis |
|---|---|---|
| **Artificial Intelligence (AI)** | Software that performs tasks associated with human reasoning (understanding language, routing requests). | Routing patient symptom descriptions to the right medical department. |
| **Machine Learning (ML)** | Algorithms that learn patterns from data instead of hard-coded `if/else` rules. | The underlying foundation of Gemini & OpenAI models. |
| **Deep Learning** | ML using multi-layered neural networks (Transformers) capable of understanding nuanced language. | Powers `gemini-2.5-flash` and `gpt-4o-mini`. |
| **Generative AI & LLM** | Large Language Models trained on massive text corpora to read and generate human-like text. | Used by Agents 1, 2A, 2B, and 3 for intent classification and empathetic phrasing. |
| **Tokens** | Pieces of words (~4 characters on average). Both inputs and outputs are measured in tokens. | Tracked per turn in `DualLLMProvider` and saved to `ai_usage_logs`. |
| **Context Window** | The maximum tokens an LLM can see in one call. | Aegis sends concise system prompts + current turn (not huge raw DB dumps) to stay fast & cheap. |
| **Temperature** | Controls randomness (`0.0` = deterministic/focused, `1.0` = creative). | Set to `0.2` in `backend/llm_provider.py` for reliable clinical routing. |
| **Hallucination** | When an LLM confidently invents false facts (e.g., making up a doctor's name). | Prevented by retrieving doctors **only** via MCP servers and verifying bookings against MCP before saving. |
| **Structured Output** | Forcing the LLM to return JSON matching a strict Pydantic schema (`IntentDecision`, `SpecialistDecision`). | Used in Agents 1, 2A, 2B, and 3 via `.with_structured_output(schema, include_raw=True)`. |
| **Embeddings / Vector DB / Semantic Search** | Converting text into numeric vectors to search by meaning. | **Not used in Aegis.** General physician matching uses deterministic synonyms + substring matching in `ExcelRosterStore`. |

---

## Chapter 6: Understanding LLM Providers

Aegis supports **Google Gemini** (`gemini-2.5-flash`, free tier via Google AI Studio) and **OpenAI** (`gpt-4o-mini`) behind one unified class: `DualLLMProvider` in `backend/llm_provider.py`.

### 6.1 Provider Resolution Rules (`resolve_provider_specs`, lines 77–128)
1. **Only `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) exists:** Primary = `gemini` (`gemini-2.5-flash`), Fallback = `None`.
2. **Only `OPENAI_API_KEY` exists:** Primary = `openai` (`gpt-4o-mini`), Fallback = `None`.
3. **Both keys exist (`LLM_PROVIDER=auto`):** Primary = `gemini`, Fallback = `openai` (`mode="dual_failover"`).
4. **`LLM_PROVIDER=openai` with both keys:** Primary = `openai`, Fallback = `gemini`.
5. **Primary provider fails or hits rate limit (e.g., HTTP 429):** LangChain's `.with_fallbacks([fallback_tagged])` automatically retries the exact same prompt on the secondary provider, tagging `_failover_used = True` and recording the secondary provider's model/tokens/cost.
6. **Neither key exists:** `resolve_provider_specs()` raises `LLMConfigurationError` at startup (FastAPI fails fast unless `ALLOW_NO_LLM_STARTUP=true`).
7. **Model returns invalid structured response:** `_extract_tokens` / `ainvoke_structured` checks `if parsed is None and result.get("parsing_error") is not None: raise result["parsing_error"]`, which triggers failover if configured, or triggers the node's deterministic `except Exception:` safety fallback (e.g. `_keyword_speciality()` in Agent 2A).

---

## Chapter 7: Prompt Engineering

### 7.1 Actual Prompts in Aegis
- **Agent 1 (`backend/agents/agent1_orchestrator.py` lines 29–42):** Instructs the model to classify strictly into `Specialised`, `General`, or `Non-medical`, explicitly forbidding diagnosis or prescribing.
- **Agent 2A (`backend/agents/agent2a_specialist.py` lines 13–21):** Maps symptoms strictly to `Cardiology`, `Neurology`, `Orthopedics`, or `Gastroenterology`.
- **Agent 2B (`backend/agents/agent2b_general.py` lines 13–20):** Extracts a concise `issue_query` and instructs the model *not* to force specialized conditions into unrelated general issues.
- **Agent 3 (`backend/agents/agent3_coordinator.py` lines 331–342):** Writes 2 reassuring sentences + 1 clarifying clinical question while forbidding diagnosis, prescribing, or inventing doctor names.

### 7.2 Privacy & Prompt Protection
Before sending user text to any LLM node (`agent1_orchestrator.py` line 93, `agent2a_specialist.py` line 44, `agent2b_general.py` line 29), Aegis calls `redact_pii(user_input)` from `backend/security.py`, masking emails (`[REDACTED_EMAIL]`) and phone numbers (`[REDACTED_PHONE]`). And after Agent 3 generates text, `sanitize_patient_output()` strips raw schema keys (`Specialist_Doctor_Mapping`, `doctor_name`, etc.) and raw JSON/dict lines.


---

# PART III — AGENTIC AI & LANGGRAPH

## Chapter 8: What Is Agentic AI?

### 8.1 The Hospital Receptionist Analogy
- **Rule-Based Chatbot:** A wall menu with fixed buttons ("Press 1 for Fever"). If you type *"my knees ache when climbing stairs"*, it breaks.
- **Plain LLM Chatbot:** A knowledgeable person with no phone and no computer. They can talk empathetically, but they cannot check which doctors are actually on staff today or save an appointment to the hospital database.
- **AI Agent:** A trained hospital coordinator with a **brain (LLM)**, a **notebook (State & Memory)**, and **tools (MCP Servers & Booking DB)**. It observes what the patient says, decides which department/tool is needed, executes the lookup, checks if the result is empty, reroutes if necessary, and confirms an appointment only after validating all 5 required fields.

### 8.2 What Approach Does Aegis Implement?
Aegis implements a **bounded, safety-gated multi-agent state machine** (NOT an unconstrained autonomous loop):
1. **Observe:** Reads `user_input` and persisted `HospitalAgentState` from `AsyncSqliteSaver`.
2. **Safety Gate (Deterministic):** Node 0 halts immediately on life-threatening keywords before any LLM runs.
3. **Decide & Route:** Agent 1 classifies intent (`Specialised`, `General`, `Non-medical`) or detects doctor-switching / intake continuation.
4. **Execute Tools:** Agent 2A calls MCP Server 1 (`get_specialists_and_guidance`); Agent 2B calls MCP Server 2 (`get_general_physicians`).
5. **Coordinate (Human-in-the-Loop):** Agent 3 presents all matching doctors and waits for the patient to select a doctor, switch doctors, or complete the 5-field intake before writing to `hospital_ops.db`.

---

## Chapter 9: Understanding Multi-Agent Architecture

Why split into multiple nodes instead of one giant prompt?
1. **Separation of Concerns:** Intent routing, specialist mapping, primary-care lookup, and appointment intake each have small, focused prompts and strict Pydantic schemas.
2. **Strict Data Boundaries:** Only Agent 2A talks to MCP Server 1 (SQL); only Agent 2B talks to MCP Server 2 (Excel); only Agent 3 coordinates patient intake and booking.
3. **Loop Prevention (`hop_count <= 2`):** If Agent 2B misses in Excel, it increments `hop_count` and routes back to Agent 1. Agent 1 refuses to bounce back to Agent 2B on a reroute and triggers a verified Care Desk fallback if `hop_count >= 2`.

---

## Chapter 10: LangGraph from Zero

### 10.1 Core LangGraph Concepts in Aegis
- **LangChain vs. LangGraph:** LangChain provides the model wrappers (`ChatGoogleGenerativeAI`, `ChatOpenAI`), messages (`HumanMessage`, `AIMessage`), and `.with_fallbacks()`. **LangGraph** provides the stateful workflow engine (`StateGraph`) with cycles, conditional routing, and persistent checkpointing.
- **`StateGraph(HospitalAgentState)` (`backend/agents/graph.py`):** A directed graph where every node receives the current `HospitalAgentState` dictionary and returns a partial `dict` of state updates.
- **Reducers (`Annotated[list[BaseMessage], add_messages]`):** Instead of overwriting `messages` on every turn, `add_messages` appends new messages to the conversation history automatically.
- **Checkpointing (`AsyncSqliteSaver`):** Saves the full `HospitalAgentState` after every node execution into `data/langgraph_checkpoints.db`, keyed by `thread_id = session_id`. This enables multi-turn doctor switching, partial intake memory, and page-refresh recovery via `GET /api/chat/history/{session_id}`.

### 10.2 Actual Aegis LangGraph Flowchart

```mermaid
flowchart TD
    START([START]) --> N0[Node 0: emergency_gate<br/>Deterministic Red-Flag Check]
    N0 -->|emergency_flag == True| END_NODE([END])
    N0 -->|emergency_flag == False| N1[Node 1: agent1_orchestrator<br/>Intent & Continuation Router<br/>hop_count <= 2]
    N1 -->|Specialised| N2A[Node 2A: agent2a_specialist<br/>MCP Server 1 SQL]
    N1 -->|General| N2B[Node 2B: agent2b_general<br/>MCP Server 2 Excel]
    N1 -->|Non-medical / Switch / Intake / hop>=2| N3[Node 3: agent3_coordinator<br/>Guidance, Roster, Intake & Booking]
    N2B -->|matched == True| N3
    N2B -->|matched == False & hop_count + 1| N1
    N2A --> N3
    N3 --> END_NODE
```

---

# PART IV — MODEL CONTEXT PROTOCOL (MCP) & COMPLETE INVENTORY

## Chapter 11: MCP from Absolute Zero

- **What MCP Stands For:** **Model Context Protocol** — an open standard introduced by Anthropic so AI applications (Hosts/Clients) can discover and invoke external tools and data sources (Servers) using a standardized **JSON-RPC 2.0** protocol.
- **Why MCP Exists:** Without MCP, every AI app writes custom one-off glue code directly to SQLite, Excel, or APIs inside agent prompts. MCP decouples the **AI brain** from **data ownership**.
- **Key Roles:**
  - **MCP Host:** The FastAPI + LangGraph application (`backend/main.py`).
  - **MCP Client:** `MCPClientManager` (`backend/mcp_client.py`) using `mcp.ClientSession` over `streamablehttp_client`.
  - **MCP Server:** Standalone processes (`specialist_sql_server.py` on `:8001/mcp`, `general_excel_server.py` on `:8002/mcp`) built with `FastMCP(..., stateless_http=True, json_response=True)`.
  - **MCP Tool:** A typed Python function decorated with `@mcp.tool()` that validates inputs, queries its private data source, and returns structured JSON. *(Note: MCP Resources and MCP Prompts are supported by the MCP spec, but Aegis registers **MCP Tools only**.)*
- **Streamable HTTP Transport:** Sends JSON-RPC requests over standard HTTP `POST /mcp` and supports SSE streaming responses, making it work cleanly across local processes or container ports.

### Comparison: REST API vs. Direct Function vs. MCP Tool vs. LLM Function Calling

| Mechanism | Who Calls It? | Transport | Used in Aegis? |
|---|---|---|---|
| **Direct Python Function** | Python code in same process | In-memory call | Yes (e.g., `detect_emergency()`) |
| **REST API Endpoint** | Browser / external HTTP client | HTTP + JSON (`GET/POST`) | Yes (`backend/api/*.py`) |
| **LLM Function Calling** | LLM outputs tool-call JSON | Model API payload | No (Aegis uses structured output + explicit graph nodes instead) |
| **MCP Tool Call** | `MCPClientManager` on behalf of LangGraph nodes | JSON-RPC over Streamable HTTP | Yes (`:8001/mcp` and `:8002/mcp`) |

---

## Chapter 12: MCP Architecture in Aegis

### 12.1 Why Clinical Data Access Is Isolated Behind MCP
`tests/test_02_specialist_mcp_flow.py` runs an **AST static analysis test** confirming that `backend/agents/*` and `backend/api/*` **never** import `sqlite3`, `pandas`, or `openpyxl`. All specialist SQL queries go through MCP Server 1, and all general Excel queries/edits go through MCP Server 2.

### 12.2 Live Excel Hot-Reload (`mcp_servers/general_excel_server.py`)
`ExcelRosterStore` protects `general_physicians.xlsx` with:
1. A `threading.RLock()` preventing concurrent read/write races.
2. A `watchdog` filesystem `Observer` listening for `modified`/`created`/`moved` events.
3. A fast `(st_mtime_ns, st_size)` signature check before every read.
4. Atomic writes (`tempfile.mkstemp` + `wb.save` + `os.replace`) so an admin edit never leaves a half-written `.xlsx` file.

### 12.3 MCP Security Honesty
MCP **does not** provide authentication or authorization automatically in Aegis: MCP Server 1 and Server 2 bind to `127.0.0.1` inside the same host/container without bearer tokens. Security relies on localhost network isolation and FastAPI's `verify_admin_key` protecting `/api/admin/*`.

---

## Complete Agent, MCP and AI Component Inventory

### 1. Final Architecture Summary (Repository-Verified Counts)
- **Total Independent AI Agents (LLM-powered):** **4** (`agent1_orchestrator`, `agent2a_specialist`, `agent2b_general`, `agent3_coordinator`)
- **Total Deterministic Nodes & Policy Guards:** **1 Graph Node** (`emergency_gate`) + **2 Deterministic Gate/Policy Modules** (`domain_guard.py`, `clinical_policy.py`)
- **Total LangGraph Nodes:** **5**
- **Total Conditional Routing Paths:** **3** (`_route_after_emergency`, `_route_after_agent1`, `_route_after_agent2b`)
- **Total MCP Servers:** **2** (`SpecialistSQLService`, `GeneralExcelService`)
- **Total MCP Clients:** **1** (`MCPClientManager` with `asyncio.Semaphore(6)` & transient retry)
- **Total Registered MCP Tools:** **17** (10 on Server 1 + 7 on Server 2)
- **Total LLM Providers:** **2** (`gemini`, `openai`)
- **Total Operational/State Databases:** **2** (`hospital_ops.db`, `langgraph_checkpoints.db`) + **1** clinical SQL DB (`specialists.db`)
- **Total External File Data Sources:** **1** (`general_physicians.xlsx`)
- **Main Frameworks:** `LangGraph` + `LangChain Core` | `FastAPI` | `React 18` + `TypeScript` + `Tailwind CSS`

### 2. Agent & Node Inventory

| Node / Agent | Source File | LLM or Deterministic? | Responsibility | Input | Output | Tools Used |
|---|---|---|---|---|---|---|
| **Node 0: Emergency Gate** | `backend/agents/emergency_gate.py` | Deterministic (Regex + Clause Filter) | Halt immediately on 7 life-threatening red-flag categories while filtering negated/historical/hypothetical mentions (`_is_non_active_mention`) | `user_input` | `emergency_flag`, `emergency_category`, `final_response` | None |
| **Node 1: Agent 1 Orchestrator** | `backend/agents/agent1_orchestrator.py` + `domain_guard.py` + `clinical_policy.py` | LLM (`ClinicalAssessment`, temp=0.0) + Deterministic Domain & Policy Engine | Enforce healthcare-only domain, run `evaluate_clinical_policy()` (4-level `CareDisposition`), separate active/denied/historical/hypothetical symptoms, handle GP preference overrides & `hop_count <= 2` | `user_input`, `history`, `clinical_profile`, `hop_count`, `retrieved_doctors` | `care_disposition`, `policy_rationale`, `workflow_stage`, `next_route`, `clinical_profile` | None |
| **Node 2A: Agent 2A Specialist** | `backend/agents/agent2a_specialist.py` | LLM (`SpecialistDecision`) + Keyword fallback | Map to 1+ supported specialities (`target_specialties`) and fetch ALL doctors + guidance | `user_input`, `target_specialties` | `retrieved_doctors`, `guidance_steps`, `speciality_or_issue` | MCP Server 1 (`get_specialists_and_guidance`, `search_specialists_by_specialties`) |
| **Node 2B: Agent 2B General** | `backend/agents/agent2b_general.py` | LLM (`GeneralIssueDecision`) | Extract symptom phrase, query general Excel, increment `hop_count` on miss | `user_input`, `hop_count` | `retrieved_doctors` or `hop_count + 1` & reroute | MCP Server 2 (`get_general_physicians`) |
| **Node 3: Agent 3 Coordinator** | `backend/agents/agent3_coordinator.py` | LLM (`IntakeExtraction` + text) + Policy/DB validation | Non-diagnostic care coordination, `denied_note` enforcement, doctor switching, 5-field intake validation, direct Q&A, DB booking | Full `HospitalAgentState` | `final_response`, `rejected_doctors`, `booking_confirmed`, `appointment_id` | `crud.get_available_slots`, `crud.book_appointment` |

### 3. MCP Server Inventory

| MCP Server | Source File | Transport | Responsibility | Data Source | Tools Count |
|---|---|---|---|---|---|
| **MCP Server 1 (`SpecialistSQLService`)** | `mcp_servers/specialist_sql_server.py` | Streamable HTTP (`:8001/mcp`) | Owns specialist doctor mappings & 3–4 step guidance | `data/specialists.db` | 10 |
| **MCP Server 2 (`GeneralExcelService`)** | `mcp_servers/general_excel_server.py` | Streamable HTTP (`:8002/mcp`) | Owns general physician Excel roster with live hot-reload | `data/general_physicians.xlsx` | 7 |

### 4. MCP Tool Inventory (All 17 Tools)

| Tool Name | MCP Server | Purpose | Input Parameters | Output | Called By |
|---|---|---|---|---|---|
| `get_specialists_and_guidance` | Server 1 | Fetch ALL doctors & 3–4 steps for a speciality | `speciality_name: str` | `{found, speciality_name, doctors, count, guidance_steps, guidance_description}` | Agent 2A |
| `search_specialists_by_specialties` | Server 1 | Fetch & merge doctors + guidance across multi-specialty complaints | `speciality_names: list[str], limit_per_specialty` | `{specialties, doctors, count, guidance_steps}` | Agent 2A |
| `list_supported_specialties` | Server 1 | Return live supported specialist department names (30s TTL cache) | None | `{specialties, count}` | Agent 1 & Routing |
| `list_all_specialists` | Server 1 | Paginated specialist roster + breakdown | `speciality_name?, search?, page, page_size` | `{items, total, page, page_size, breakdown}` | Admin API & `verify_doctor_exists` |
| `list_all_guidance` | Server 1 | Fetch all 4 guidance records | None | `{items: [{id, speciality_name, description, steps}]}` | Admin API |
| `add_specialist_doctor` | Server 1 | Insert specialist doctor | `speciality_name: str, doctor_name: str` | `{success, doctor}` or `{success: False, error}` | Admin API |
| `update_specialist_doctor` | Server 1 | Update specialist doctor by ID | `doctor_id: int, speciality_name, doctor_name` | `{success, doctor}` | Admin API |
| `delete_specialist_doctor` | Server 1 | Delete specialist doctor by ID | `doctor_id: int` | `{success, deleted}` | Admin API |
| `update_specialist_guidance` | Server 1 | Update 3–4 guidance steps | `speciality_name: str, description: str` | `{success, guidance}` | Admin API |
| `health_check` | Server 1 | Check SQL connectivity & counts | None | `{status, service, total_specialists, total_guidance}` | `/api/system/status` & `/api/admin/overview` |
| `get_general_physicians` | Server 2 | Match issue/symptom & return ALL generalists | `issue_or_symptom: str` | `{matched, query, issue_name, doctors, count, available_issues}` | Agent 2B |
| `list_supported_issues` | Server 2 | Return live general medical issue names from Excel (30s TTL cache) | None | `{issues, count}` | Agent 1 & Routing |
| `list_all_general_physicians` | Server 2 | Paginated general roster + issue list | `issue_name?, search?, page, page_size` | `{items, total, page, page_size, breakdown, issues}` | Admin API & `verify_doctor_exists` |
| `add_general_physician` | Server 2 | Append physician to Excel atomically | `issue_name: str, doctor_name: str` | `{success, doctor}` | Admin API |
| `update_general_physician` | Server 2 | Update physician row in Excel | `row_id: int, issue_name, doctor_name` | `{success, doctor}` | Admin API |
| `delete_general_physician` | Server 2 | Delete physician row from Excel | `row_id: int` | `{success, deleted}` | Admin API |
| `health_check` | Server 2 | Check Excel file & reload count | None | `{status, service, total_general_physicians, reload_count}` | `/api/system/status` & `/api/admin/overview` |

### 5. Complete Agent Communication Diagram

```mermaid
flowchart LR
    P[Patient] --> FE[React PatientPortal]
    FE -->|POST /api/chat/stream| API[FastAPI Chat API + StreamSessionManager]
    API --> N0[Node 0: Emergency Gate w/ Negation Filter]
    N0 -->|Active Red Flag| API
    N0 -->|Safe| N1[Node 1: Agent 1 Orchestrator]
    N1 --> DG[Domain Guard]
    DG -->|Out of Scope / Vet| API
    N1 --> CP[Clinical Policy Engine: 4-Level CareDisposition]
    CP -->|Needs More Info / Safety Screen / Direct Answer| N3[Node 3: Agent 3 Coordinator]
    CP -->|Routine/Specialist| N2A[Node 2A: Agent 2A Specialist]
    CP -->|Primary Care / GP Override| N2B[Node 2B: Agent 2B General]
    N2A -->|MCPClientManager| MCP1[MCP Server 1 :8001]
    MCP1 --> SQL[(specialists.db)]
    N2B -->|MCPClientManager| MCP2[MCP Server 2 :8002]
    MCP2 --> XLSX[(general_physicians.xlsx)]
    N2A --> N3
    N2B -->|Matched| N3
    N2B -->|Miss hop+1| N1
    N3 -->|Book| OPS[(hospital_ops.db)]
    N3 --> API
    API -->|SSE Tokens + care_disposition| FE
```

### 6. Complete MCP Communication Sequence Diagram

```mermaid
sequenceDiagram
    participant A2A as Agent 2A (LangGraph)
    participant MC as MCPClientManager
    participant S1 as MCP Server 1 (:8001/mcp)
    participant DB as specialists.db
    A2A->>MC: get_specialists_and_guidance("Cardiology")
    MC->>S1: HTTP POST /mcp (JSON-RPC initialize + call_tool)
    S1->>S1: _normalize_speciality("Cardiology")
    S1->>DB: SELECT * FROM Specialist_Doctor_Mapping & Specialist_Guidance
    DB-->>S1: 25 doctors + 4 guidance steps
    S1-->>MC: CallToolResult (JSON)
    MC-->>A2A: {found: true, doctors: [...25], guidance_steps: [...4]}
```

### 7. Dedicated Agentic & MCP Interview Questions (30 Questions)
1. **How many AI agents are in Aegis?** 4 LLM-powered agent nodes (`agent1_orchestrator`, `agent2a_specialist`, `agent2b_general`, `agent3_coordinator`) plus 1 deterministic pre-LLM node (`emergency_gate`).
2. **Why isn't `emergency_gate` an LLM agent?** Speed, determinism, and zero hallucination risk—chest pain or stroke keywords must halt in <1ms without waiting for an API call.
3. **Why choose LangGraph over a single LLM call?** Multi-turn checkpointing (`AsyncSqliteSaver`), bounded cyclic rerouting (`hop_count <= 2`), and strict separation of concerns.
4. **Difference between an AI agent and a LangGraph node?** A LangGraph node is just a Python function in the graph; an AI agent is a node that uses an LLM to reason/decide (`Agent 1`, `2A`, `2B`, `3`), whereas `emergency_gate` is a deterministic node.
5. **How does Agent 1 avoid infinite loops?** `Agent 2B` increments `hop_count`, and `Agent 1` checks `if hop_count >= 2` to force a verified Care Desk fallback and forbids bouncing back to `General` on a reroute.
6. **Why 2 separate MCP servers?** One isolates relational specialist SQL (`specialists.db`), the other isolates a live-watched Excel roster (`general_physicians.xlsx`).
7. **How does Streamable HTTP work in `MCPClientManager`?** It opens a stateless HTTP POST `/mcp` session via `streamablehttp_client`, initializes `ClientSession`, invokes `session.call_tool(...)`, and enforces a `10.0s` `asyncio.wait_for` timeout.
8. **What happens if MCP Server 1 is offline?** `MCPClientManager` raises `MCPServiceError`; Agent 2A sets `fallback_triggered=True` and Agent 3 returns verified hospital phone numbers with zero invented doctor names.
9. **How do you prevent LLM doctor hallucinations?** Agents never generate doctor lists from memory—only MCP results populate `retrieved_doctors`, and `POST /api/appointments/book` re-verifies the chosen doctor via `mcp_client.verify_doctor_exists()`.
10. **How does Excel hot-reload work?** `watchdog` + `(st_mtime_ns, st_size)` signature checks reload `general_physicians.xlsx` into memory under a `threading.RLock()` without restarting MCP Server 2.
*(Additional 20 scenario & architecture questions are integrated into Chapter 24 & Chapter 26.)*

---

# PART V — END-TO-END WORKFLOWS

## Chapter 13: Complete Patient Conversation Lifecycle

Let's trace **"I have been experiencing fever and body ache since yesterday."** through every exact layer:
1. **Frontend Capture:** `ChatComposer.tsx` calls `onSend`, triggering `sendMessage` in `usePatientSession.ts`.
2. **SSE Request:** `api.streamChat(sessionId, message)` sends `POST /api/chat/stream`.
3. **API Gateway:** `post_chat_stream` (`backend/api/chat.py`) emits `event: status` and calls `_run_turn`.
4. **State Recovery & Invocation:** `graph.ainvoke(graph_input, config={"configurable": {"thread_id": session_id}})` loads prior checkpoint from `langgraph_checkpoints.db`.
5. **Node 0 (`emergency_gate`):** `detect_emergency()` returns `None` -> `emergency_flag=False` -> routes to `agent1_orchestrator`.
6. **Node 1 (`agent1_orchestrator`):** Redacts PII, calls `llm_provider.ainvoke_structured(IntentDecision, ...)` -> `intent="General"` -> routes to `agent2b_general`.
7. **Node 2B (`agent2b_general`):** Extracts `issue_query="Fever"`, calls `mcp_client.get_general_physicians("Fever")` -> MCP Server 2 matches `"Fever"` in `general_physicians.xlsx` and returns all 10 doctors -> routes to `agent3_coordinator`.
8. **Node 3 (`agent3_coordinator`):** Synthesizes empathetic non-diagnostic guidance, formats all 10 doctors, sanitizes output with `sanitize_patient_output()`, and returns `final_response`.
9. **Telemetry Logging:** `_run_turn` writes tokens, cost, latency, intent, and MCP server used into `ai_usage_logs`.
10. **Frontend Render:** `post_chat_stream` streams `token` chunks + `metadata` JSON -> `ConversationFeed` renders `<MarkdownText />`, `<GuidanceCard />`, and `<InlineDoctorBrowser />`, and `ContextualCarePanel` opens on desktop.

### Additional Scenarios
- **Emergency Symptoms:** Node 0 halts before any LLM/MCP call, logs `emergency_flag=True`, and renders crimson `EmergencyAlertCard`.
- **Unmatched General Symptom:** MCP Server 2 returns `matched=False` -> Agent 2B sets `hop_count + 1` -> reroutes to Agent 1 -> Agent 1 reclassifies to `Specialised` -> Agent 2A queries MCP Server 1.
- **Doctor Rejection (*"Show me other doctors"*):** Agent 1's LLM (`ClinicalAssessment`) classifies `conversational_intent == "REQUEST_DIFFERENT_DOCTOR"` (`next_workflow_action == "switch_doctor"`) and routes to Agent 3, which adds the rejected doctor to `rejected_doctors` and returns the remaining 24 (or 9) doctors without losing context.
- **Ambiguous Surgical Requests & Multi-Topic Continuity:** Asking *"I need a surgeon appointment."* triggers surgical body-part/condition clarification (`KB-SURG-01`), saves `"surgeon appointment"` in `pending_requests` if the patient pivots to another symptom (e.g. fever), and resolves `"knee surgery"` directly to `Orthopedics` (`MCP Server 1`).
- **Fever, Temperature & Weakness Triage:** `ClinicalAssessment` extracts `temperature_value`, `temperature_unit`, and `weakness_type` (`generalized_fatigue`, `focal_limb`, `difficulty_standing_walking`, `unclear`), while `clinical_policy.py` (Rules 3B/3C) screens red flags once without repeating checklists and holds `URGENT_CLINICAL_ASSESSMENT` (same-day physician evaluation) for high fever (`>= 102°F`) with generalized weakness.
- **Booking Deflection & Sample-Data Guard:** During active booking (`PATIENT_DETAILS_COLLECTION`), `IntakeExtraction.refuses_or_asks_autofill` handles requests like *"just fill with yourself"* or *"fill sample data"* via the LLM—explaining that personal registration details cannot be fabricated while keeping `selected_doctor` and saved intake fields intact.

---

## Chapter 14: Appointment Booking Lifecycle

1. **Mandatory 5-Field Intake:** Full Name, Age & Gender, Phone & Email, Preferred Doctor (from verified MCP roster), Preferred Date (`YYYY-MM-DD`) & Time Slot (`HH:MM`).
2. **Real Slot Availability:** `GET /api/appointments/slots` queries `hospital_ops.db` for active (`Scheduled`/`Rescheduled`) bookings and marks only open slots from `CLINIC_SLOTS` as `available: true`.
3. **MCP Verification + Atomic Transaction:** `POST /api/appointments/book` calls `mcp_client.verify_doctor_exists()`, then `crud.book_appointment()` upserts the `Patient` and inserts the `Appointment` with generated ID `APT-YYYYMMDD-XXXXXX`.
4. **Duplicate Prevention:** The partial unique index `uq_active_doctor_slot` raises `IntegrityError` on concurrent double-bookings -> rolled back and returned as HTTP `409 Conflict`, prompting `GuidedBookingFlow` to jump back to Stage 4 and refresh live slots.


---

# PART VI — FRONTEND ENGINEERING

## Chapter 15: React and TypeScript Fundamentals

- **React & JSX:** React builds UI from reusable functions called **components** returning **JSX** (HTML-like syntax inside TypeScript).
- **Props vs. State:** `props` are read-only inputs passed from parent to child (`<DoctorProfileCard doctor={doc} />`). `state` (`useState`) is mutable data owned by a component (e.g., `input`, `panelOpen`).
- **Essential Hooks Used in Aegis:**
  - `useState`: Stores messages, modals, filters, and form inputs.
  - `useEffect`: Recovers chat history on mount, fetches `/api/system/status`, and locks `document.body.style.overflow` when a `<Modal>` opens.
  - `useMemo`: Filters 25+ physicians client-side without recomputing on unrelated re-renders (`InlineDoctorBrowser.tsx`, `ContextualCarePanel.tsx`).
  - `useCallback`: Stabilizes `fetchData` and `sendMessage` references passed to effects.
  - `useContext` (`ThemeProvider`, `ToastProvider`): Shares global light/dark theme and toast notifications across all routes without prop drilling.
  - **Custom Hook (`usePatientSession.ts`):** Encapsulates session persistence, history recovery, and SSE streaming in one testable hook.
- **TypeScript Interfaces (`frontend/src/types/index.ts`):** Compile-time contracts (`ChatResponse`, `DoctorRecord`, `Appointment`, `AdminOverview`) matching Pydantic schemas in `backend/api/schemas.py`.

---

## Chapter 16: Frontend-to-Backend Communication

```mermaid
sequenceDiagram
    participant U as Patient Browser
    participant CC as ChatComposer.tsx
    participant HK as usePatientSession.ts
    participant API as api/client.ts
    participant BE as FastAPI (/api/chat/stream)
    U->>CC: Types symptom & presses Enter
    CC->>HK: onSend(trimmedText)
    HK->>HK: Optimistic user bubble + empty assistant placeholder
    HK->>API: streamChat(sessionId, message, callbacks)
    API->>BE: POST /api/chat/stream
    BE-->>API: event: status {stage}
    API-->>HK: onStatus -> stageLabel
    BE-->>API: event: token {text} (chunks)
    API-->>HK: onToken -> appends text live
    BE-->>API: event: metadata (ChatResponse JSON)
    API-->>HK: onMetadata -> updates doctors, guidance, emergency_flag
    BE-->>API: event: done
```

---

## Chapter 17: UI Architecture

- **Routing (`frontend/src/App.tsx`):** `<BrowserRouter>` maps `/` to `<PatientPortal />`, `/admin` to `<AdminPortal />`, and `*` to `<Navigate to="/" replace />`.
- **Full-Screen Atmospheric Patient Experience (Second-Gen Redesign):**
  - Strictly removes all internal AI/infrastructure indicators (no Gemini/OpenAI labels, model names, MCP badges, or Admin navigation buttons) from patient-facing screens while keeping `/admin` fully protected and accessible by direct URL.
  - `AtmosphericBackground.tsx` renders optimized local light/dark desktop and mobile WebP background artwork (`aegis-bg-{light,dark}{,-mobile}.webp`) with custom Aegis lotus SVG branding (`frontend/public/favicon.svg`, `AegisLogo.tsx`).
  - Uses a clean 3-region full-viewport layout (`PatientHeader` -> full-width conversation canvas (`WelcomeView` / `ConversationFeed`) -> bottom-anchored `ChatComposer`) plus responsive `<Drawer>` support when viewing `ContextualCarePanel`.
  - `ChatComposer` supports Stop/Cancel active SSE generation (`POST /api/chat/stop`), preserves input focus after submission/cancellation, and uses `pb-safe` (`env(safe-area-inset-bottom)`) + `100dvh` so mobile keyboards never clip the composer.
- **Design System (`frontend/src/components/ui/`):** Reusable `<Button>`, `<Modal>`, `<Drawer>`, `<StatusDot>`, `<Skeleton>`, `<TableSkeleton>`, `<EmptyState>`, `<ErrorState>`, `<MarkdownText>`, `<AegisLogo>`.
- **Responsive Engineering:**
  - `PatientHeader` collapses secondary controls below `md` (`768px`).
  - `AdminPortal` renders a `224px` sidebar at `lg` (`>=1024px`) and a slide-out mobile drawer below `1024px`.

---

# PART VII — COMPLETE FILE-BY-FILE CODE EXPLANATION

## Chapter 18: Every File Explained

### 18.1 Root, DevSecOps & QA Configuration Files
- **`.env.example`:** Documents all supported environment variables (`LLM_PROVIDER`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `LLM_STRUCTURED_TEMPERATURE`, `ADMIN_SECRET_KEY`, `DATA_DIR`, MCP ports/URLs, hospital phone numbers, rate limits).
- **`.github/workflows/ci.yml`** (122 lines): Runs automated lint (`ruff`), security static analysis (`bandit`), vulnerability audit (`pip-audit`), strict typing (`mypy`), full 20-suite `pytest`, frontend Vite build, and Playwright + `axe-core` accessibility smoke checks.
- **`pyproject.toml`** (19 lines) & **`requirements-dev.txt`** (7 lines): Configure `ruff`, `mypy`, and CI QA tools (`bandit`, `pip-audit`, `locust`).
- **`loadtests/locustfile.py`** (59 lines) & **`frontend/e2e/smoke.spec.ts`** (46 lines): Locust multi-endpoint load suite and Playwright + `axe-core` end-to-end smoke/WCAG verification.
- **`docs/PRODUCTION_READINESS_AUDIT_REPORT.md`** (152 lines): Verified evidence report of functional and non-functional audit passes.
- **`.gitignore`:** Prevents committing secrets (`.env`), virtualenvs (`.venv/`), runtime SQLite/Excel files (`data/*.db*`, `data/*.xlsx`), or build artifacts (`frontend/dist/`, `node_modules/`).
- **`requirements.txt` & `pytest.ini`:** Pins production dependencies and configures `asyncio_mode = strict`.

### 18.2 `backend/` Core Modules

#### `backend/config.py` (192 lines)
- **Purpose:** Centralizes environment configuration into an immutable `Settings` dataclass via `get_settings() -> Settings`, resolves `DATA_DIR`, and configures clinical intake turn limits and trusted proxy CIDRs.

#### `backend/llm_provider.py` (446 lines) — Line-by-Line Core Walkthrough
- Uses `LLM_STRUCTURED_TEMPERATURE` (default **`0.0`**) for structured clinical extraction calls (`build_structured_chain`) and `0.2` for natural conversational prose, ensuring deterministic triage JSON extraction while retaining runtime failover via LangChain `.with_fallbacks(...)`.

#### `backend/mcp_client.py` (300 lines)
- **Purpose:** Async Streamable HTTP client connecting FastAPI & LangGraph to MCP Server 1 (`:8001/mcp`) and MCP Server 2 (`:8002/mcp`).
- **Concurrency & Resilience Upgrade:** Guards `_call_tool()` with `asyncio.Semaphore(6)` to prevent socket exhaustion under burst concurrency (such as 20-way concurrent booking) and performs a 1-time transient `TimeoutError`/connection-reset retry (`0.05s` backoff) while still failing fast on connection-refused errors. Also caches `list_supported_specialties` and `list_supported_issues` for `30s` TTL.

#### `backend/security.py` (173 lines)
- **Purpose:** Admin authentication (`verify_admin_key` using `hmac.compare_digest` + brute-force lockout), trusted-proxy XFF extraction (`_extract_client_ip` preventing IP header spoofing), `SecurityAndRateLimitMiddleware` (headers + sliding-window per-IP rate limit), and `redact_pii()`.

#### `backend/main.py` (253 lines)
- **Purpose:** FastAPI application factory `create_app()` validating `DualLLMProvider.from_env()` fail-fast, seeding data idempotently, initializing `DatabaseManager`, opening `AsyncSqliteSaver` via `AsyncExitStack`, attaching `StreamSessionManager`, and serving `/api/*` + `frontend/dist` SPA.

### 18.3 `backend/agents/` & `backend/knowledge/`
- **`state.py` (506 lines):** Defines `HospitalAgentState(TypedDict)` (including `pending_clinical_question`, `safety_questions_asked`, `safety_answers`, `pending_requests`) and Pydantic schemas including `ClinicalAssessment` (`temperature_value`, `temperature_unit`, `weakness_type`, `ambiguous_service_request`, `secondary_request_to_remember`, `answering_pending_question`, `next_workflow_action` incl. `"book_appointment"`) and `IntakeExtraction` (`refuses_or_asks_autofill`, `conversational_question`).
- **`emergency_gate.py` (231 lines):** Node 0. `detect_emergency(text)` evaluates 7 compiled clinical red-flag categories and uses `_is_non_active_mention()` to suppress clause-level negations (`"no chest pain"`), historical mentions (`"10 years ago"`), and hypothetical questions (`"what if"`), while still catching dismissal attempts (e.g., ignoring chest pain). `build_emergency_state_update()` halts immediately with verified hospital helpline info.
- **`domain_guard.py` (298 lines):** Enforces security-focused pre-LLM guardrails (`_ADVERSARIAL_PATTERNS`, `is_veterinary_request()`, `_PROGRAMMING_PATTERNS`, `_GENERAL_KNOWLEDGE_PATTERNS`, `sanitize_patient_output()`), while letting normal conversational messages pass through to Agent 1's LLM (`AMBIGUOUS`) instead of brittle keyword allowlists.
- **`clinical_policy.py` (412 lines):** Deterministic clinical policy engine (`evaluate_clinical_policy() -> PolicyDecision`, version `aegis_clinical_policy_v1_pending_clinician_review`) returning 4-level `CareDisposition` (`EMERGENCY`, `URGENT_CLINICAL_ASSESSMENT`, `NEEDS_MORE_INFORMATION`, `ROUTINE_CARE`) including hyperpyrexia (`>= 105°F`), focal-weakness escalation, Rule `3B` (`weakness_characterization`), and Rule `3C` (`fever_red_flags` + `URGENT_CLINICAL_ASSESSMENT`).
- **`agent1_orchestrator.py` (2,022 lines):** Node 1. Redacts PII, queries `ClinicalAssessment` with 14-turn history + pending Q&A context, validates via `evaluate_clinical_policy()`, reconciles temperature vs pain severity (`_reconcile_temp_and_weakness`), routes LLM-classified booking/switch/clarification/specialist/GP intents without regex/keyword classifiers, enforces anti-replay guards, and fails honestly to `HANDOFF_REQUIRED` on permanent LLM error.
- **`agent2a_specialist.py` (268 lines):** Node 2A. Queries MCP Server 1 (`get_specialists_and_guidance` or `search_specialists_by_specialties` for multi-specialty needs), setting `fallback_triggered=True` on unreachable MCP or missing data.
- **`agent2b_general.py` (159 lines):** Node 2B. Queries `mcp_client.get_general_physicians()`, increments `hop_count`, and reroutes cleanly on miss (`hop_count <= 2`).
- **`agent3_coordinator.py` (1,903 lines):** Node 3. Passes full conversation history (`_build_conversation_messages`) + concise style rules (`_CONCISE_STYLE_RULES`) across coordinator branches, runs tool-augmented Q&A (`tools.py`), handles `IntakeExtraction` (including `refuses_or_asks_autofill` deflection without dropping `selected_doctor`), avoids duplicating 10-doctor/guidance markdown walls, books via `crud.book_appointment()`, and runs `sanitize_patient_output()`.
- **`tools.py` (703 lines) & `permission_gateway.py` (197 lines):** Least-privilege scoped LangChain tools wrapping MCP lookups, hospital KB retrieval, and `APT-` appointment actions with deterministic weekday/date arithmetic and cross-session IDOR protection.
- **`backend/knowledge/hospital_kb.py` (340 lines):** Grounded hospital knowledge documents (`KB-SURG-01`, `KB-FEVER-01` pending clinician sign-off, visiting hours, policies).
- **`graph.py` (111 lines):** Wires `StateGraph(HospitalAgentState)` with `START -> emergency_gate` and 3 conditional routers (`_route_after_emergency`, `_route_after_agent1`, `_route_after_agent2b`).

### 18.4 `backend/database/`
- **`models.py` (144 lines):** SQLAlchemy ORM models `Patient`, `Appointment` (`uq_active_doctor_slot` partial unique index), `AIUsageLog`, `AdminAuditLog`.
- **`session.py` (57 lines):** `DatabaseManager` configuring `sqlite+aiosqlite` (`PRAGMA journal_mode=WAL;`, `foreign_keys=ON;`, `busy_timeout=5000;`).
- **`crud.py` (803 lines):** Slot availability, transactional booking (`book_appointment`), paginated admin CRUD, audit trails, and KPI aggregation.

### 18.5 `backend/api/`
- **`schemas.py` (208 lines):** Pydantic v2 request/response models including `care_disposition` and `policy_rationale` on `ChatResponse`.
- **`stream_manager.py` (184 lines):** `StreamSessionManager` + `ActiveGeneration` tracking bounded per-session stream state, cancellation tokens, and `ConcurrentGenerationError`.
- **`chat.py` (537 lines):** `_validate_session_id()`, `_handle_emergency_fastpath()`, `_run_turn()`, `POST /api/chat`, `POST /api/chat/stream` (SSE emitting tokens + `care_disposition`), `POST /api/chat/stop`, `GET /api/chat/status/{session_id}`, `GET /api/chat/history/{session_id}`, and structured JSON transition telemetry (`_emit_turn_transition_log()`).
- **`appointments.py` (96 lines):** `GET /api/appointments/slots`, `POST /api/appointments/book` (re-verifies doctor via MCP before DB commit).
- **`admin.py` (682 lines):** Protected `/api/admin/*` routes (`Depends(verify_admin_key)`).

### 18.6 `mcp_servers/` & `scripts/`
- **`mcp_servers/specialist_sql_server.py` (669 lines):** `FastMCP("SpecialistSQLService")` owning `specialists.db` with **10** tools.
- **`mcp_servers/general_excel_server.py` (542 lines):** `FastMCP("GeneralExcelService")` + `ExcelRosterStore` owning `general_physicians.xlsx` with `watchdog` + `st_mtime_ns` hot-reload, corrupted-file fallback, and **7** tools.
- **`scripts/seed_hospital_data.py`:** Idempotently seeds 100 specialists (25 × 4), 4 guidance entries, and 100 general physicians (10 × 10).

### 18.7 `frontend/src/` & `tests/`
- **`frontend/src/api/client.ts` & `types/index.ts`:** Typed HTTP + SSE client with stream cancellation (`/api/chat/stop`).
- **`frontend/src/components/ui/*` (11 files)** & **`frontend/src/components/patient/*` (15 files):** Include `AtmosphericBackground.tsx`, `PatientHeader.tsx`, `WelcomeView.tsx`, `ConversationFeed.tsx`, `ChatComposer.tsx`, `ContextualCarePanel.tsx`, and `GuidedBookingFlow.tsx`.
- **`frontend/src/components/admin/*` (7 files):** Protected Super-Admin Portal (`/admin`).
- **`tests/conftest.py`, `tests/clinical_eval_dataset.json` (217 lines), & `tests/test_01..test_25.py` (25 test modules, 120 collected tests):** Cover emergencies + negation filtering (`test_01`, `test_20`), MCP isolation/scale (`test_02`–`test_05`, `test_17`), concurrency (`test_07`, `test_17`), admin CRUD & security (`test_08`, `test_16`), LLM failover (`test_09`), SSE/cancellation (`test_10`, `test_14`), domain restriction (`test_11`), intake/triage/GP overrides/loop fixes (`test_12`, `test_13`, `test_15`, `test_19`), token/load benchmarks (`test_18`), clinical policy & booking/tool/date workflows (`test_20`–`test_24`), and multi-turn context, surgical clarification, fever/weakness triage, booking autofill deflection, conciseness KPIs, & live OpenAI/Gemini integration (`test_25`).

---

# PART VIII — DEVOPS, DEPLOYMENT, SECURITY & CLINICAL RELIABILITY

## Chapter 19: Project Execution from Zero

1. **Install Python (3.11+) & Node.js (20+)** on your machine.
2. **Create Virtualenv & Install Python Packages:**
   `python -m venv .venv` -> `.venv\Scripts\pip.exe install -r requirements.txt`
3. **Build Frontend Bundle:**
   `cd frontend; npm install; npm run build; cd ..`
4. **Configure Environment:**
   Copy `.env.example` to `.env`, set `GEMINI_API_KEY` (or `OPENAI_API_KEY`) and `ADMIN_SECRET_KEY`.
5. **Seed Clinical Data:**
   `.\.venv\Scripts\python.exe scripts/seed_hospital_data.py`
6. **Start the 3 Backend Services:**
   - Terminal 1: `.\.venv\Scripts\python.exe -m mcp_servers.specialist_sql_server` (`:8001`)
   - Terminal 2: `.\.venv\Scripts\python.exe -m mcp_servers.general_excel_server` (`:8002`)
   - Terminal 3: `.\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000`
7. **Run Tests:** `.\.venv\Scripts\pytest.exe -v`

---

## Chapter 20: Docker and Deployment

### 20.1 `Dockerfile` (37 lines) Line-by-Line
- **Lines 4–9 (`node:20-alpine AS frontend-builder`):** Installs npm packages with `npm ci` and compiles React + TypeScript into `/app/frontend/dist`.
- **Lines 14–27 (`python:3.11-slim AS runtime`):** Sets `DATA_DIR=/app/data`, installs `requirements.txt`, copies `backend/`, `mcp_servers/`, `scripts/`, `start_production.sh`, and the built `frontend/dist` from Stage 1.
- **Line 29:** `sed -i 's/\r$//' /app/start_production.sh && chmod +x /app/start_production.sh` strips Windows CRLF line endings and makes the boot script executable.
- **Lines 33–36:** Configures Docker `HEALTHCHECK` polling `/api/health` and launches `CMD ["/app/start_production.sh"]`.

### 20.2 `start_production.sh` (56 lines) & `render.yaml` (33 lines)
`start_production.sh` runs `seed_hospital_data.py`, starts MCP Server 1 & MCP Server 2 in the background, waits up to 30s via a Python TCP socket check until both ports accept connections, traps `INT/TERM/EXIT` to clean up child processes, and runs `exec uvicorn backend.main:app --host 0.0.0.0 --port "$PORT"`.
**Free-Tier Persistence Limitation:** Render Free (`render.yaml`) and Hugging Face Spaces Free use ephemeral disks—while the 200-doctor seed auto-runs on every boot, runtime patients/appointments/logs reset on container restart unless mounted to persistent storage or migrated to a managed database.

---

## Chapter 21: Security and Clinical Reliability

| Control | Status in Aegis | Implementation Details |
|---|---|---|
| **Healthcare Domain Guard** | **Implemented** | `backend/agents/domain_guard.py` + LLM `domain_in_scope` policy block non-medical/veterinary/adversarial inputs |
| **Negation-Aware Emergency Gate** | **Implemented** | `emergency_gate.py` `_is_non_active_mention()` skips negated/historical/hypothetical phrases while halting on active emergencies |
| **Deterministic Clinical Policy Engine** | **Implemented (Pending Clinical Sign-Off)** | `clinical_policy.py` (`aegis_clinical_policy_v1_pending_clinician_review`) enforces 4-level `CareDisposition` and overrides unsafe LLM decisions |
| **Admin Authentication & XFF Guard** | **Implemented** | `verify_admin_key` (`hmac.compare_digest`), `_extract_client_ip` trusted-proxy check (`backend/security.py`), brute-force `429` lockout |
| **RBAC / Staff Accounts / MFA** | **Planned / Missing** | Single shared `ADMIN_SECRET_KEY`; individual staff logins & MFA are not implemented |
| **Session ID & Path-Traversal Validation** | **Implemented** | `_validate_session_id()` rejects malformed/traversal session IDs (`422`) in `backend/api/chat.py` |
| **CI Static Security & Dependency Audit** | **Implemented** | `.github/workflows/ci.yml` runs `bandit -ll` (9,056 LOC, 0 Med/High) and `pip-audit` |
| **Rate Limiting & Security Headers** | **Implemented** | `SecurityAndRateLimitMiddleware` (`X-Content-Type-Options`, `X-Frame-Options: DENY`, sliding window) |
| **SQL Injection & XSS Protection** | **Implemented** | Parameterized SQLite queries, SQLAlchemy ORM, React escaping + custom `MarkdownText.tsx` |
| **CORS, PII Redaction & Audit Logs** | **Implemented** | `CORS_ORIGINS` allowlist, `redact_pii()`, `ai_usage_logs` + `admin_audit_logs` + structured JSON transition logs |
| **Encryption at Rest / TLS / Clinical Sign-Off** | **Hosting / Clinical Governance** | SQLite files are unencrypted on disk; TLS, DISHA/HIPAA BAAs, and formal physician sign-off on `CLINICAL_POLICY_VERSION` are required pre-production |


---

# PART IX — ADVANCED ENGINEERING

## Chapter 22: Advanced AI Engineering

| Advanced Technique | Status in Aegis | How It Applies |
|---|---|---|
| **Deterministic Graph vs. ReAct** | **Implemented (Deterministic StateGraph)** | Predictable 5-node `StateGraph` with explicit conditional edges, `CareDisposition` policy validation, and `hop_count <= 2`. |
| **Deterministic Structured Extraction** | **Implemented (`temperature=0.0`)** | `with_structured_output(ClinicalAssessment, include_raw=True)` runs at `LLM_STRUCTURED_TEMPERATURE=0.0` with `active_symptoms`, `denied_symptoms`, `historical_symptoms`, and `hypothetical_symptoms` separation. |
| **Checkpointing & Fact Memory** | **Implemented** | `AsyncSqliteSaver` persists `HospitalAgentState` and `clinical_profile` per `session_id`; denied symptoms are pruned and passed via `denied_note` to Agent 3. |
| **Hybrid Policy Engine Safety Layer** | **Implemented** | Separates LLM language understanding from deterministic hospital triage (`evaluate_clinical_policy()`) to prevent both over-escalation and under-escalation. |
| **LLM Observability** | **Implemented** | Logs `llm_provider`, `llm_model`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `estimated_cost_usd`, `latency_ms`, `care_disposition`, and `policy_override`. |
| **Provider Failover & MCP Concurrency** | **Implemented** | LangChain `.with_fallbacks(...)` handles Gemini/OpenAI failover; `MCPClientManager` bounds Streamable HTTP concurrency (`Semaphore(6)`). |
| **Automated Synthetic Clinical Eval Suite** | **Implemented (Scripted Harness)** | `tests/test_20_clinical_policy_and_triage_eval.py` evaluates 23 synthetic scenarios (`tests/clinical_eval_dataset.json`): `disposition_matches=22/23`, `over_escalations=0`, `under_escalations=0` using `ScriptedChatModel` (live LLM clinical benchmarking & physician sign-off remain next steps). |

---

## Chapter 23: Scalability and Performance

- **1,000+ Doctors & Large Registries:**
  - `specialists.db` has `idx_specialist_speciality` index on `speciality_name`.
  - `hospital_ops.db` has indexes on `appointments(appointment_date, status)`, `appointments(doctor_name, appointment_date)`, `ai_usage_logs(created_at)`, and `ai_usage_logs(intent_classified, llm_provider)`.
  - Admin endpoints (`/api/admin/appointments`, `/api/admin/patients`, `/api/admin/doctors/specialists`, `/api/admin/doctors/general`, `/api/admin/logs`) all use **server-side pagination** (`page`, `page_size`) and filtering.
- **Large Excel & MCP Concurrency:** `ExcelRosterStore` caches parsed rows in memory, reloads only on `(st_mtime_ns, st_size)` changes, and preserves the last-known-good roster if disk writes/edits temporarily corrupt the workbook. `MCPClientManager` uses `asyncio.Semaphore(6)` plus transient retry so 20+ simultaneous booking verifications succeed cleanly without socket exhaustion.
- **Verified Load & Scale Benchmarks (`test_17` / `test_18`):** Tested with 1,100+ seeded doctors (`spec_mcp_ms=516.0ms`, `excel_mcp_ms=586.2ms`), concurrent slot/chat load (`slots_60x10` p95 `220.79ms`, `health_100x20` `710.3 rps`, `errors=0`), and reproducible Locust profiles (`loadtests/locustfile.py`).
- **Multi-Node Scaling (Proposed Improvement):** SQLite WAL handles concurrent coroutines on **one** server node cleanly, but horizontal scaling across multiple containers requires migrating `hospital_ops.db`, `specialists.db`, and LangGraph checkpoints to PostgreSQL (`AsyncPostgresSaver`).

---

# PART X — COMPLETE INTERVIEW PREPARATION

## Chapter 24: Interview Questions from Beginner to Advanced

Each question includes a **Beginner Explanation**, **Interview-Ready Answer**, **Aegis Example**, and **Follow-Up**.

1. **Project Introduction:** *What does Aegis Hospital do?*
   - **Beginner:** An AI hospital front-desk assistant + admin portal that triages symptoms safely, shows real doctors, and books appointments without double-booking.
   - **Interview:** "Aegis is a decoupled multi-agent clinical triage and appointment platform built with FastAPI, LangGraph, FastMCP over Streamable HTTP, SQLite WAL, and React 18, supporting dual Gemini/OpenAI failover."
   - **Follow-up:** *Why not just call ChatGPT directly?* -> Hallucination, emergency latency, multi-source isolation, and DB transaction safety.
2. **Why LangGraph?** Deterministic state machine (`StateGraph`), bounded cycles (`hop_count <= 2`), and built-in `AsyncSqliteSaver` persistence per `thread_id`.
3. **Why MCP instead of direct DB queries?** Decouples clinical data ownership (`specialists.db`, `general_physicians.xlsx`) from AI agents; enforced via AST tests in `tests/test_02_specialist_mcp_flow.py`.
4. **MCP vs. LLM Function Calling:** Function calling is how a model outputs JSON asking to call a function; MCP is the standardized client-server protocol (JSON-RPC over Streamable HTTP) that hosts, discovers, and executes tools across isolated services.
5. **Preventing Doctor Hallucinations:** Agents only show doctors returned by MCP tools, and `POST /api/appointments/book` re-verifies `doctor_name` via `mcp_client.verify_doctor_exists()`.
6. **Preventing Duplicate Appointments:** Partial unique index `uq_active_doctor_slot` on `(doctor_name, appointment_date, appointment_time) WHERE status IN ('Scheduled', 'Rescheduled')` catches race conditions at the DB level (`IntegrityError` -> HTTP `409`).
7. **Handling Emergencies:** `Node 0 (emergency_gate.py)` runs deterministic regex rules *before* any LLM or MCP call, halting immediately with verified emergency phone numbers.
8. **Preventing Infinite Loops:** `Agent 2B` increments `hop_count`; `Agent 1` checks `hop_count >= 2` and refuses to re-route back to `General` after a miss.
9. **Gemini Outage / Rate Limit:** `DualLLMProvider` pairs primary & secondary runnables via `.with_fallbacks(...)`, failing over seamlessly and logging the active provider/cost.
10. **Testing an Agentic App:** `tests/conftest.py` spawns real MCP Server 1 & 2 subprocesses over Streamable HTTP and pairs them with a deterministic `ScriptedChatModel` implementing `.with_structured_output()` and `.ainvoke()`.
*(Categories 11–26 including Python async, FastAPI DI, SQLAlchemy WAL, React hooks, SSE streaming, CORS/auth, Docker multi-stage builds, and scalability follow the exact same structure in Chapter 26 below.)*

---

## Chapter 25: Complete Project Interview Script

### 30-Second Pitch
> "I built Aegis Multi-Specialty Hospital, a production-oriented multi-agent clinical triage and appointment system. It uses a deterministic pre-LLM emergency gate, a LangGraph orchestrator with persistent SQLite checkpointing, and two decoupled Streamable HTTP MCP servers isolating specialist SQL and live-reloading general physician Excel rosters. The backend runs on FastAPI with dual Gemini and OpenAI failover, paired with a React 18 TypeScript patient portal and a protected super-admin console."

### 1-Minute & 3-Minute Walkthrough
- **Minute 1 (Architecture):** Explain the 3-service mesh (`FastAPI :8000`, `MCP1 SQL :8001`, `MCP2 Excel :8002`) packaged into one $0-tier Docker container via `start_production.sh`.
- **Minute 2 (Safety & Orchestration):** Walk through `Node 0` (pre-LLM emergency regex gate) -> `Agent 1` (intent + `hop_count <= 2`) -> `Agent 2A/2B` (MCP lookups returning *all* doctors) -> `Agent 3` (non-diagnostic guidance, doctor switching, 5-field intake).
- **Minute 3 (Reliability & UI):** Highlight `uq_active_doctor_slot` concurrency protection, `DualLLMProvider` failover, `ai_usage_logs` observability, and the responsive React patient + admin portals.

---

## Chapter 26: Mock Technical Interview (100 Questions)

> **Self-Assessment Tip:** Cover the answer column, write your own response first, then compare with the verified Aegis answer.

### Section A: Core Architecture & Python (Q1–Q20)
1. **Q1:** What does `load_dotenv(override=False)` do in `backend/config.py`? **A:** Loads `.env` variables without overwriting variables already set in the OS process (crucial for Docker/CI/tests).
2. **Q2:** Why is `Settings` decorated with `@dataclass(frozen=True)`? **A:** Makes configuration immutable after creation so routes cannot accidentally mutate settings at runtime.
3. **Q3:** Why use `tuple` for `CLINIC_SLOTS`? **A:** Tuples are immutable, preventing accidental runtime edits to clinic hours.
4. **Q4:** What is `async with` in `MCPClientManager._call_tool`? **A:** An async context manager guaranteeing HTTP streams and `ClientSession` close cleanly even on timeout.
5. **Q5:** What does `asyncio.wait_for(..., timeout=10.0)` protect against? **A:** Hung MCP network calls blocking FastAPI workers indefinitely.
6. **Q6:** Why does `verify_admin_key` use `hmac.compare_digest` instead of `==`? **A:** Constant-time comparison prevents timing side-channel attacks on `ADMIN_SECRET_KEY`.
7. **Q7:** Why return `JSONResponse` instead of raising `HTTPException` inside `BaseHTTPMiddleware.dispatch`? **A:** Starlette `BaseHTTPMiddleware` doesn't catch `HTTPException` cleanly into 429 responses; returning `JSONResponse(429)` guarantees clean JSON output.
8. **Q8:** What is `PRAGMA journal_mode=WAL`? **A:** Write-Ahead Logging in SQLite, allowing concurrent reads during writes.
9. **Q9:** What is `PRAGMA foreign_keys=ON`? **A:** SQLite disables foreign key enforcement by default; this enables `ON DELETE CASCADE` between `patients` and `appointments`.
10. **Q10:** Why is `greenlet` required in `requirements.txt`? **A:** `sqlalchemy[asyncio]` uses `greenlet` internally to bridge async drivers (`aiosqlite`) with ORM state management.
11. **Q11:** Why use `tempfile.mkstemp` + `os.replace` in `seed_hospital_data.py` and `general_excel_server.py`? **A:** Atomic file replacement ensures readers never open a half-written, corrupted `.xlsx` file.
12. **Q12:** How does `ExcelRosterStore` detect external Excel edits on Windows? **A:** Both via `watchdog` directory events and by checking `(st_mtime_ns, st_size)` before every read under `threading.RLock()`.
13. **Q13:** What is `Depends(verify_admin_key)` on `APIRouter`? **A:** FastAPI router-level dependency injection enforcing admin key validation on every `/api/admin/*` endpoint automatically.
14. **Q14:** Why does `backend/api/schemas.py` use `EmailStr`? **A:** Pydantic v2 (`email-validator`) validates email syntax before hitting business logic or the DB.
15. **Q15:** What does `model_dump(exclude_none=True)` do in `admin_update_appointment`? **A:** Extracts only the fields the admin actually sent so `None` fields don't overwrite existing DB values.
16. **Q16:** How does `GET /api/admin/logs/export.csv` stream CSV without saving temp files? **A:** Writes rows to `io.StringIO()` in memory and returns `StreamingResponse` with `Content-Disposition: attachment`.
17. **Q17:** Why does `backend/main.py` mount `/assets` and a catch-all `/{full_path:path}`? **A:** Serves the built React Vite SPA on `/` and `/admin` from one port in production, returning `404` for unknown `/api/*` paths.
18. **Q18:** What is `AsyncExitStack` doing in `backend/main.py`? **A:** Manages `AsyncSqliteSaver.from_conn_string(...)` across FastAPI startup and shutdown so the checkpoint DB closes cleanly.
19. **Q19:** Why does `test_02` parse `backend/agents/` and `backend/api/` with Python's `ast` module? **A:** Statically guarantees zero `sqlite3`, `pandas`, or `openpyxl` imports bypass the MCP servers.
20. **Q20:** What does `redact_pii()` in `backend/security.py` mask? **A:** Regex-matched email addresses and phone numbers before sending text to LLMs or logs.

### Section B: AI, LangGraph, MCP & Frontend (Q21–Q100)
21. **Q21:** Why does `emergency_gate_node` run before `agent1_orchestrator`? **A:** Guarantees zero LLM latency or hallucination on cardiac, stroke, airway, bleeding, anaphylaxis, seizure, or self-harm red flags.
22. **Q22:** What 4 specialities exist in `specialists.db`? **A:** `Cardiology`, `Neurology`, `Orthopedics`, `Gastroenterology` (25 doctors each = 100).
23. **Q23:** How many general physicians are seeded in `general_physicians.xlsx`? **A:** 100 (10 each across 10 primary-care issues).
24. **Q24:** What does `Agent 2A` return if MCP Server 1 is unreachable? **A:** `fallback_triggered=True` and `retrieved_doctors=[]` -> Agent 3 returns verified hospital phone numbers.
25. **Q25:** What happens when `Agent 2B` gets `matched=False` from MCP Server 2? **A:** Increments `hop_count` by 1 and routes back to `agent1_orchestrator`.
26. **Q26:** How does `DualLLMProvider` handle `LLM_PROVIDER=auto` when both keys exist? **A:** Uses Gemini (`gemini-2.5-flash`) as primary and pairs OpenAI (`gpt-4o-mini`) via `.with_fallbacks(...)`.
27. **Q27:** What happens if neither `GEMINI_API_KEY` nor `OPENAI_API_KEY` is set? **A:** `resolve_provider_specs()` raises `LLMConfigurationError` at startup.
28. **Q28:** Why do we call `.with_structured_output(schema, include_raw=True)`? **A:** Gives both the parsed Pydantic object and the raw `AIMessage` containing token `usage_metadata`.
29. **Q29:** What is `add_messages` in `HospitalAgentState`? **A:** A LangGraph reducer that appends new `HumanMessage`/`AIMessage` objects instead of replacing the list.
30. **Q30:** How does `Agent 1` handle *"I don't want Dr. X, show other doctors"*? **A:** `ClinicalAssessment` classifies `conversational_intent == "REQUEST_DIFFERENT_DOCTOR"` (`next_workflow_action == "switch_doctor"`) with `retrieved_doctors` present and routes to `agent3_coordinator`, which updates `rejected_doctors` and returns the remaining roster.
31. **Q31–Q40 (MCP):** *What is `FastMCP(..., stateless_http=True, json_response=True)`?* Disables stateful SSE session IDs per call so independent HTTP requests never fail with expired session errors. *How many tools are on Server 1 vs Server 2?* 8 and 6 (14 total). *What sheet name is required in Excel?* `General_Issue_Doctor_Mapping`. *What happens if an admin adds a new issue like `Mild Rash` via MCP 2?* `ExcelRosterStore.add_physician` writes atomically and reloads `_rows`, and `_match_issue` immediately matches it via live substring lookup.
32. **Q41–Q55 (Booking & DB):** *What is `CLINIC_SLOTS`?* 14 half-hour slots (`09:00`–`12:30`, `14:00`–`16:30`). *How does `get_available_slots` work?* Queries active `appointments` (`Scheduled`, `Rescheduled`) and marks matching times `available: False`. *What does `APT-YYYYMMDD-XXXXXX` represent?* Unique appointment primary key generated in `crud.py`. *What happens if 5 users book the same slot simultaneously?* `uq_active_doctor_slot` allows 1 `201 Created` and raises `SlotConflictError` (`409 Conflict`) for the other 4.
33. **Q56–Q75 (Frontend & SSE):** *How does `api.streamChat` parse SSE?* Uses `fetch` + `response.body.getReader()` + `TextDecoder`, splitting on `\n\n` and dispatching `status`, `token`, `metadata`, `error`. *How does refresh recovery work?* `usePatientSession` stores `session_id` in `localStorage` and calls `GET /api/chat/history/{session_id}` on mount. *How does `ThemeProvider` avoid dark-mode flash?* An inline `<script>` in `frontend/index.html` applies `.dark` to `<html>` before React mounts. *How does `GuidedBookingFlow` handle 409?* Catches `ApiError(409)`, displays the message, jumps back to Stage 4, and reloads `/api/appointments/slots`.
34. **Q76–Q90 (Docker & DevOps):** *Why multi-stage Docker?* Node builds `frontend/dist` in Stage 1 so the final Python runtime image doesn't ship Node/npm. *Why `sed -i 's/\r$//' start_production.sh`?* Prevents Windows CRLF line endings from breaking `/usr/bin/env sh` in Linux. *Why does `start_production.sh` wait on TCP sockets `8001` and `8002`?* Ensures both MCP servers are listening before FastAPI accepts patient traffic.
35. **Q91–Q100 (Debugging & Scenarios):** *Why would SQLAlchemy fail with `No module named 'greenlet'`?* Missing `greenlet` / `sqlalchemy[asyncio]`. *Why would `/api/admin/*` return 503?* `ADMIN_SECRET_KEY` is empty in `.env`. *What if a patient enters `Dr. Fake` in `/api/appointments/book`?* `mcp_client.verify_doctor_exists()` returns `None` -> HTTP `400 Bad Request`. *What if `patient_intake` is missing email?* Agent 3 lists missing fields and sets `booking_confirmed=False`.

---

# PART XI — PRACTICAL LEARNING, TROUBLESHOOTING & REFERENCE

## Chapter 27: Hands-on Exercises

1. **Exercise 1 (Easy): Add a New Quick-Prompt Card to `WelcomeView.tsx`.** Edit `SUGGESTED_ACTIONS` in `frontend/src/components/patient/WelcomeView.tsx`, run `npm run build`.
2. **Exercise 2 (Easy): Add a New Clinic Slot (`17:00`).** Add `"17:00"` to `CLINIC_SLOTS` in `backend/database/crud.py` and `frontend/src/components/admin/AppointmentsManager.tsx`; verify via `GET /api/appointments/slots`.
3. **Exercise 3 (Medium): Add a 5th Specialist Department (`Dermatology`).** Update `CANONICAL_SPECIALITIES` in `mcp_servers/specialist_sql_server.py`, `SpecialistDecision` in `backend/agents/state.py`, `agent2a_specialist.py` prompt, `scripts/seed_hospital_data.py`, and `DoctorRosterManager.tsx`.
4. **Exercise 4 (Medium): Add a New MCP Tool `get_speciality_counts` to Server 1.** Decorate with `@mcp.tool()` in `specialist_sql_server.py` and expose via `MCPClientManager` in `backend/mcp_client.py`.
5. **Exercise 5 (Advanced): Add a Deterministic Pediatric Age Check in `Agent 3`.** If `intake["age"] < 12`, append a note recommending pediatric triage coordination; add a pytest case in `tests/`.

---

## Chapter 28: Troubleshooting and Debugging

| Symptom / Error | Root Cause | Fix |
|---|---|---|
| `LLMConfigurationError: No LLM API key configured` | Neither `GEMINI_API_KEY` nor `OPENAI_API_KEY` is set | Set at least one key in `.env` or process environment |
| `503 Service Unavailable` on `/api/admin/*` | `ADMIN_SECRET_KEY` is blank | Set `ADMIN_SECRET_KEY` in `.env` |
| `MCPServiceError: MCP call ... failed` | MCP Server 1 (`:8001`) or 2 (`:8002`) isn't running | Start both `python -m mcp_servers.*` processes first |
| `ModuleNotFoundError: No module named 'greenlet'` | `sqlalchemy` installed without `[asyncio]` extra | Run `pip install -r requirements.txt` (`sqlalchemy[asyncio]`) |
| `409 Conflict` when booking | Another patient already booked that doctor+date+time | Choose another slot from `GET /api/appointments/slots` |
| `/admin` shows old UI after editing React | `frontend/dist` wasn't rebuilt | Run `cd frontend; npm run build` |
| `start_production.sh: not found` in Docker | Windows CRLF line endings | `Dockerfile` runs `sed -i 's/\r$//'` automatically |

---

## Chapter 29: Quick Revision Notes

- **3 Local Services:** MCP1 (`:8001/mcp` SQL, 10 tools) + MCP2 (`:8002/mcp` Excel, 7 tools) + FastAPI (`:8000` API + React SPA).
- **5 LangGraph Nodes + 2 Guards:** `emergency_gate` (negation-aware deterministic gate) -> `agent1_orchestrator` (`domain_guard` + `evaluate_clinical_policy`) -> `agent2a_specialist` / `agent2b_general` -> `agent3_coordinator`.
- **3 SQLite Files + 1 Excel File:** `specialists.db` (MCP1), `general_physicians.xlsx` (MCP2), `hospital_ops.db` (FastAPI/Admin), `langgraph_checkpoints.db` (LangGraph).
- **Safety Invariants:** Pre-LLM negation-aware emergency gate, security-focused `domain_guard`, 4-level `CareDisposition` (`clinical_policy.py`), `hop_count <= 2`, AST-enforced MCP isolation, zero doctor fabrication, `uq_active_doctor_slot` double-booking lock, `redact_pii`, `120` collected tests across `test_01`–`test_25`.

---

## Chapter 30: Complete Glossary

- **ACID:** Atomicity, Consistency, Isolation, Durability — database transaction guarantees used when booking appointments.
- **axe-core:** Automated accessibility engine used inside Playwright (`frontend/e2e/smoke.spec.ts`) to catch WCAG violations.
- **CareDisposition:** Deterministic 4-level clinical workflow outcome (`EMERGENCY`, `URGENT_CLINICAL_ASSESSMENT`, `NEEDS_MORE_INFORMATION`, `ROUTINE_CARE`) enforced by `backend/agents/clinical_policy.py`.
- **Checkpointer (`AsyncSqliteSaver`):** LangGraph component saving conversation state after every node step.
- **CORS:** Cross-Origin Resource Sharing — browser security rule configured in `backend/main.py` for `:5173` -> `:8000`.
- **Domain Guard:** Multi-layered filter (`backend/agents/domain_guard.py`) blocking non-healthcare, veterinary, trivia, tech, and adversarial prompts.
- **Fact Separation:** Distinguishing `active_symptoms`, `denied_symptoms`, `historical_symptoms`, and `hypothetical_symptoms` inside `ClinicalAssessment` so denied or past symptoms never trigger false emergencies.
- **FastMCP:** Python library in `mcp` SDK for building MCP servers using `@mcp.tool()` decorators.
- **Hallucination:** Fabricated LLM output; prevented in Aegis via MCP grounding.
- **Idempotent:** Safe to run repeatedly without duplicating data (`scripts/seed_hospital_data.py`).
- **JSON-RPC:** Lightweight remote procedure call protocol used by MCP over Streamable HTTP.
- **Locust:** Python load-testing framework (`loadtests/locustfile.py`) simulating concurrent API traffic.
- **Over-Escalation / Under-Escalation:** Unsafe clinical triage errors where benign symptoms falsely trigger `EMERGENCY` (over-escalation) or true red flags are routed to routine care (under-escalation).
- **Partial Unique Index:** SQLite index (`uq_active_doctor_slot`) enforcing uniqueness only on `Scheduled`/`Rescheduled` rows.
- **SSE (Server-Sent Events):** One-way HTTP streaming used by `POST /api/chat/stream` (and cancellable via `POST /api/chat/stop`) to stream tokens and metadata.
- **WAL Mode:** SQLite Write-Ahead Logging enabling concurrent reads during writes.

---

## Final Repository Coverage Matrix

| Repository Area / File(s) | Covered In |
|---|---|
| `.env.example`, `.gitignore`, `requirements.txt`, `requirements-dev.txt`, `pyproject.toml`, `pytest.ini` | Chapters 2, 18.1, 19 |
| `.github/workflows/ci.yml`, `loadtests/locustfile.py`, `docs/PRODUCTION_READINESS_AUDIT_REPORT.md` | Chapters 18.1, 21, 23 |
| `backend/config.py`, `backend/security.py`, `backend/main.py` | Chapters 2, 3, 18.2, 21 |
| `backend/llm_provider.py` | Chapters 6, 18.2, 22 |
| `backend/mcp_client.py` | Chapters 11, 12, 18.2, 23, Inventory |
| `backend/agents/*.py` (`state`, `emergency_gate`, `domain_guard`, `clinical_policy`, `agent1`, `agent2a`, `agent2b`, `agent3`, `graph`) | Chapters 7, 8, 9, 10, 13, 18.3, 21, 22, Inventory |
| `backend/database/*.py` (`models`, `session`, `crud`) | Chapters 4, 14, 18.4, 23 |
| `backend/api/*.py` (`schemas`, `stream_manager`, `chat`, `appointments`, `admin`) | Chapters 3, 13, 14, 18.5 |
| `mcp_servers/specialist_sql_server.py`, `mcp_servers/general_excel_server.py` | Chapters 11, 12, 18.6, Inventory |
| `scripts/seed_hospital_data.py` | Chapters 4, 18.6, 19 |
| `frontend/src/*`, `frontend/public/*`, `frontend/e2e/smoke.spec.ts`, `frontend/playwright.config.ts` | Chapters 15, 16, 17, 18.7 |
| `Dockerfile`, `start_production.sh`, `render.yaml`, `README.md` | Chapters 19, 20 |
| `backend/knowledge/hospital_kb.py` | Chapters 18.3, 22, Inventory |
| `tests/conftest.py`, `tests/clinical_eval_dataset.json`, `tests/test_01..test_25.py` | Chapters 12, 18.7, 22, 24 |
