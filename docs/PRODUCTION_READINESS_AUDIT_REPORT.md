# Aegis Multi-Specialty Hospital — Production Readiness Audit Report

**Audit Scope:** Full-Stack Functional, Non-Functional, Clinical Safety, Security, Scale, Cost-Efficiency, and Operational Verification  
**Environment Audited:** Local Workspace (`e:\Industry Grade projects\HospitalChatbot`), Python 3.14.2 (`.venv`), React 18 / TypeScript / Vite 6.4.6  
**Overall Release Verdict:** **CONDITIONAL GO** *(All 78 automated tests across 18 suites, frontend TypeScript/Vite build, secret scan, concurrency stress, and 8 defect remediations passed after final edits; release to live real-patient hospital traffic remains gated on the external security, accessibility, clinical, and regulatory sign-offs documented in Section 7.)*

---

## 1. Executive Release Decision

| Gate Area | Measured Status | Basis |
| :--- | :--- | :--- |
| Automated Backend & Integration Suite (`test_01`–`test_18`) | **PASS (78 / 78, 0 failed, 0 skipped)** | Executed via `.\.venv\Scripts\pytest.exe -v` after final edit |
| Static Analysis (`ruff`, `mypy`, `bandit -ll`, `pip-audit`) | **PASS (`0` lint, `0` type, `0` Med/High SAST, `0` CVEs)** | Verified locally in `.venv` (`7,722` LOC scanned, `28` modules checked) & wired into CI |
| Frontend TypeScript & Production Build | **PASS (0 TS errors, built in `6.96s`)** | Executed via `npx tsc --noEmit` + `npm run build` (`vite v6.4.6`) |
| Production Bundle Secret & Localhost Leak Scan | **PASS (`0` matches)** | Case-sensitive scan across `frontend/dist/` |
| Booking Atomicity & Concurrency Protection | **PASS (`1 x 201 Created`, `19 x 409 Conflict`)** | 20 simultaneous booking attempts on the same doctor/date/slot |
| Clinical Emergency Priority & Domain Restriction | **PASS** | Pre-LLM deterministic safety gate & domain guard verified (`test_01`, `test_11`, `test_13`) |
| 1,000+ Doctor Scale & Corrupted Excel Resilience | **PASS (`1,100+` specialists, `350` GP rows)** | Verified in `test_17` with preserved roster & `degraded` telemetry |
| External Browser / Live Cloud Load / Clinical / Legal Gates | **CI-CONFIGURED / PENDING HUMAN SIGN-OFF** | Playwright+`axe-core` & Locust configured in [ci.yml](file:///e:/Industry%20Grade%20projects/HospitalChatbot/.github/workflows/ci.yml); physician & HIPAA/DPDP reviews require human sign-off |

---

## 2. Verified System Architecture Map & Data-Flow Boundaries

```mermaid
flowchart TB
    User["Patient / Admin Browser (React 18 + Vite SPA)"] -->|HTTPS REST & SSE /api/*| GW["FastAPI API Gateway (backend/main.py)"]
    GW --> SEC["SecurityAndRateLimitMiddleware (backend/security.py)"]
    SEC -->|Patient Chat + SSE| CHAT["backend/api/chat.py + StreamSessionManager"]
    SEC -->|Slots & Booking| APPT["backend/api/appointments.py"]
    SEC -->|Protected X-Admin-Key| ADM["backend/api/admin.py"]

    CHAT -->|Pre-LLM Safety Gate| EMERG["backend/agents/emergency_gate.py"]
    CHAT -->|Normal Triage Turn| LG["LangGraph Pipeline (AsyncSqliteSaver checkpoints)"]
    LG --> A1["Agent 1 Orchestrator + domain_guard.py"]
    A1 --> A2A["Agent 2A Specialist Discovery"]
    A1 --> A2B["Agent 2B General Medicine Discovery"]
    A1 --> A3["Agent 3 Care Coordinator & Intake"]
    A2A & A2B & A3 -.->|DualLLMProvider + Fallback| LLM["Gemini / OpenAI APIs"]

    A2A & APPT & ADM -->|Streamable HTTP :8001/mcp| MCP1["MCP Server 1: specialist_sql_server.py (specialists.db)"]
    A2B & APPT & ADM -->|Streamable HTTP :8002/mcp| MCP2["MCP Server 2: general_excel_server.py (general_physicians.xlsx + Watchdog)"]
    APPT & ADM & CHAT -->|SQLAlchemy Async + WAL| OPS["hospital_ops.db (patients, appointments, ai_usage_logs, admin_audit_logs)"]
```

**Verified Isolation Boundary (`test_02_specialist_mcp_flow.py`):**
- `backend/agents/` and `backend/api/` contain zero direct imports of `sqlite3`, `pandas`, or `openpyxl`. All doctor discovery, verification, and roster mutations traverse `MCPClientManager` over Streamable HTTP.

---

## 3. Defect Register & Verified Remediations

| Defect ID | Severity | Area | Root Cause Identified | Implemented Fix (File & Symbol) | Verification Test |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **DEFECT-001** | **HIGH** | Appointment Scheduling & Timezone Window | `_validate_slot()` and `get_available_slots()` validated date format (`YYYY-MM-DD`) and calendar validity only, permitting past dates and arbitrary far-future bookings beyond the clinic window. | Added `hospital_timezone` (default `Asia/Kolkata`) & `max_booking_window_days` (default `30`) in [config.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/config.py); added `_hospital_today()` (with safe fixed-offset fallback when `tzdata` is absent) and `enforce_window` bounds in `_validate_slot()`, `get_available_slots()`, `book_appointment()`, and `update_appointment()` in [crud.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/database/crud.py); passed `enforce_window=False` on admin manual overrides in [admin.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/api/admin.py). | `test_16::test_booking_window_validation_and_admin_override` |
| **DEFECT-002** | **HIGH** | Network Security, Spoofing, Headers & Path Validation | `_extract_client_ip()` trusted spoofable `X-Forwarded-For` headers by default; `SlidingWindowTracker` lacked stale-IP cleanup; responses lacked CSP and `Permissions-Policy`; `redact_pii()` omitted SSN/12-digit national IDs; `serve_spa()` lacked explicit `is_relative_to()` boundary check; `chat.py` lacked `session_id` pattern enforcement; no `/api/ready` readiness probe existed. | Gated `X-Forwarded-For` behind `trust_proxy_headers` (`False` by default), added stale-IP eviction above `2,000` keys, added `_SSN_RE`/`_NATIONAL_ID_RE` masking, and added `Content-Security-Policy` + `Permissions-Policy` in [security.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/security.py); added `/api/ready` and `cand_resolved.is_relative_to(dist_resolved)` plus per-app `SlidingWindowTracker` isolation in [main.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/main.py); added `_validate_session_id()` (`^[A-Za-z0-9_-]{4,128}$`) in [chat.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/api/chat.py). | `test_16::test_security_headers_and_system_status_redaction`, `test_readiness_probe_healthy`, `test_xff_spoofing_blocked_and_admin_lockout`, `test_session_id_and_path_traversal_guards`, `test_pii_redaction_and_stream_manager_bounded_cache` |
| **DEFECT-003** | **HIGH** | Information Disclosure | Public unauthenticated `GET /api/system/status` returned `llm` provider/model internals and `mcp_servers` booleans without administrative credentials. | Restricted unauthenticated `GET /api/system/status` in [main.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/main.py) to return only `hospital_name`, `emergency_phone`, and `desk_phone`; gated `llm` and `mcp_servers` behind constant-time `X-Admin-Key` check. Updated [types/index.ts](file:///e:/Industry%20Grade%20projects/HospitalChatbot/frontend/src/types/index.ts) (`LlmStatusInfo` + optional fields on `SystemStatus`). | `test_16::test_security_headers_and_system_status_redaction` |
| **DEFECT-004** | **MEDIUM** | Memory Growth (SSE State) | `StreamSessionManager._last_status` grew without bound over long-running uptime across unique session IDs. | Converted `_last_status` to a bounded `OrderedDict` capped at `MAX_LAST_STATUS_ENTRIES = 2000` with `_record_last_status()` LRU eviction in [stream_manager.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/api/stream_manager.py). | `test_16::test_pii_redaction_and_stream_manager_bounded_cache` |
| **DEFECT-005** | **MEDIUM** | Token & Latency Overhead on Greetings | Pure greetings (`GREETING_SMALLTALK`) invoked 2 MCP metadata lookups + a full `ClinicalAssessment` structured LLM call prior to Agent 3's conversational reply. | Added fresh `GREETING_SMALLTALK` fast-path routing directly to `agent3_coordinator` (0 structured LLM calls, 0 MCP calls) and compacted `_CLINICAL_ASSESSMENT_PROMPT` (`2,581` chars) in [agent1_orchestrator.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/agents/agent1_orchestrator.py). | `test_18::test_greeting_fastpath_skips_structured_llm_and_compact_prompt` |
| **DEFECT-006** | **MEDIUM** | Excel Hot-Reload Fault Tolerance | `ExcelRosterStore.reload()` allowed unhandled exceptions from a temporarily corrupted/partially written `.xlsx` file to fail live physician queries. | Caught workbook read failures in `ExcelRosterStore.reload()`, preserved the last-known-good `self._rows` roster, marked `health()` with `status="degraded"`, `degraded=True`, and `last_error`, and exposed degraded readiness on `/api/ready` in [general_excel_server.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/mcp_servers/general_excel_server.py). | `test_17::test_corrupted_excel_preserves_last_known_good_roster` |
| **DEFECT-007** | **MEDIUM** | Frontend Timezone Date Shift | `getOffsetDate()` used `d.toISOString().slice(0, 10)`, converting local midnight/morning timestamps to UTC and shifting selectable appointment dates backward by 1 day in positive UTC offsets (e.g., IST). | Replaced UTC ISO slicing with local `getFullYear()`, `getMonth() + 1`, and `getDate()` zero-padded formatting in [GuidedBookingFlow.tsx](file:///e:/Industry%20Grade%20projects/HospitalChatbot/frontend/src/components/patient/GuidedBookingFlow.tsx). | `tsc --noEmit` + Vite production build |
| **DEFECT-008** | **MEDIUM** | Telemetry & Cost Visibility | `get_admin_overview_metrics()` omitted prompt vs. completion token splits, per-conversation averages, cost per booked appointment, model breakdown, and MCP server invocation counts. | Extended `crud.get_admin_overview_metrics()` in [crud.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/backend/database/crud.py) with `total_prompt_tokens`, `total_completion_tokens`, `avg_tokens_per_conversation`, `avg_calls_per_conversation`, `cost_per_conversation_usd`, `cost_per_appointment_usd`, `model_distribution`, and `mcp_invocation_counts`. | `test_18::test_admin_overview_granular_token_cost_telemetry` |

---

## 4. Complete Automated Verification Matrix (`78 / 78 Passed`)

**Command Executed:** `.\.venv\Scripts\pytest.exe -v -s`  
**Observed Result:** `78 passed, 311 warnings in 297.91s (0:04:57)` (`0` failed, `0` skipped)

| Module | Cases Passed | Verified Coverage Scope |
| :--- | :---: | :--- |
| [test_01_emergency_gate.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_01_emergency_gate.py) | 7 / 7 | Pre-LLM deterministic cardiac, stroke, bleeding, dyspnea, anaphylaxis, unconsciousness & self-harm emergency fast-path |
| [test_02_specialist_mcp_flow.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_02_specialist_mcp_flow.py) | 5 / 5 | Strict MCP isolation (`sqlite3`/`pandas`/`openpyxl` absent in `agents`/`api`) + all 25 specialists across 4 departments |
| [test_03_general_excel_mcp_flow.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_03_general_excel_mcp_flow.py) | 1 / 1 | Excel GP retrieval + live mtime/watchdog hot-reload without restart |
| [test_04_unmatched_general_reroute.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_04_unmatched_general_reroute.py) | 2 / 2 | Unmatched general symptom specialist rerouting + `hop_count <= 2` care-desk safeguard |
| [test_05_mcp_unavailable_fallback.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_05_mcp_unavailable_fallback.py) | 1 / 1 | Dead MCP port handling without hallucinated physicians |
| [test_06_doctor_switching_and_intake.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_06_doctor_switching_and_intake.py) | 1 / 1 | Alternative doctor switching + mandatory intake field checks |
| [test_07_booking_and_concurrency.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_07_booking_and_concurrency.py) | 1 / 1 | Fabricated doctor rejection + slot concurrency protection |
| [test_08_admin_crud_and_security.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_08_admin_crud_and_security.py) | 1 / 1 | Admin authentication guard, full CRUD, MCP doctor/Excel synchronization, audit log |
| [test_09_llm_provider_and_failover.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_09_llm_provider_and_failover.py) | 3 / 3 | Fail-fast missing-key guard, `auto`/`gemini`/`openai` modes, primary-to-secondary failover |
| [test_10_spa_and_sse.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_10_spa_and_sse.py) | 1 / 1 | SSE streaming + SPA routes |
| [test_11_domain_restriction_and_security.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_11_domain_restriction_and_security.py) | 18 / 18 | Veterinary/general-knowledge/coding rejection, human medical idioms allowed, prompt-injection & DB exfiltration blocked pre-LLM |
| [test_12_clinical_intake_workflow.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_12_clinical_intake_workflow.py) | 9 / 9 | Turn-1 symptom clarity check (no premature doctor dump), 2-stage intake, complaint pivot reset, direct doctor skip/refusal |
| [test_13_emergency_priority_and_resilience.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_13_emergency_priority_and_resilience.py) | 3 / 3 | Emergency override mid-intake, emergency SSE fast-path, outage resilience (LLM/MCP/DB failure) |
| [test_14_streaming_and_cancellation.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_14_streaming_and_cancellation.py) | 4 / 4 | Real multi-token streaming, `/api/chat/stop` cancellation recovery, concurrent same-session `409` guard, stream failure lock release |
| [test_15_clinical_routing_and_evaluation.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_15_clinical_routing_and_evaluation.py) | 7 / 7 | Multi-turn Neurology routing, unsupported specialty honesty, low-confidence human review, multi-specialty discovery, benchmark dataset |
| [test_16_security_privacy_and_api_audit.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_16_security_privacy_and_api_audit.py) | 7 / 7 | CSP/headers, status redaction, `/api/ready`, XFF spoofing defense, admin lockout, traversal/`session_id` checks, 30d booking window, PII masking, bounded SSE cache, XSS/SQLi input safety |
| [test_17_database_scale_excel_and_reliability.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_17_database_scale_excel_and_reliability.py) | 4 / 4 | 20-way race (`1 x 201`, `19 x 409`), corrupted `.xlsx` recovery, `1,100+` specialists + `350` GP scale benchmark, MCP outage `503` readiness + grounded fallback |
| [test_18_token_cost_efficiency_and_load_benchmark.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/tests/test_18_token_cost_efficiency_and_load_benchmark.py) | 3 / 3 | Greeting fast-path (`0` structured LLM calls), compact prompt (`2,581` chars), granular overview telemetry, concurrent HTTP load benchmark |

---

## 5. Measured Scale, Token Efficiency & Load Benchmarks

> **Measurement Note:** Load and telemetry tests executed against the in-process ASGI FastAPI app + real local MCP Server 1 & 2 subprocesses + `ScriptedChatModel` (no external network LLM round-trip latency included in `chat_40x10`).

### A. Large Dataset Scale (`test_17` — `[SCALE-BENCH]`)
- **Dataset Size:** `1,100+` specialist rows in `specialists.db` + `350` total GP rows (`100` seed + `250` injected) in `general_physicians.xlsx`
- **Cardiology Specialist MCP Lookup (275+ matches):** `383.6 ms`
- **Fever GP Excel MCP Lookup (250+ matches):** `463.5 ms`
- **Admin Paginated Specialist Endpoint (`page=3, page_size=50`):** `482.1 ms` (`total >= 1100`, `50` items returned)

### B. Token, Cost & Route Efficiency (`test_18` — `[TELEMETRY-BENCH]`)
Across 3 standardized test conversations (fresh greeting fast-path, Cardiology doctor discovery + appointment booking, deterministic emergency escalation):
- **Total AI Interactions:** `3` | **Unique Conversations:** `3` (`1.00` call/conversation in benchmark)
- **Prompt Tokens:** `112` | **Completion Tokens:** `68` | **Total Tokens:** `180` (`60.0` avg tokens/conversation in `ScriptedChatModel` run)
- **Prompt Efficiency:** Greeting fast-path invoked `0` structured LLM calls and `0` MCP metadata calls (`1` text call); Emergency gate invoked `0` LLM calls and `0` MCP calls (`model=clinical_safety_gate_v1`, `provider=deterministic`). `_CLINICAL_ASSESSMENT_PROMPT` footprint reduced to `2,581` chars.
- **Granular Metrics Verified in `/api/admin/overview`:** `intent_distribution` (`Emergency: 1, Non-medical: 1, Specialised: 1`), `provider_distribution` (`deterministic: 1, gemini: 2`), `model_distribution` (`clinical_safety_gate_v1: 1, gemini-2.5-flash: 2`), `mcp_invocation_counts` (`mcp_specialist_sql: 1, none: 2`).

### C. Concurrent API Load Benchmark (`test_18` — `[LOAD-BENCH]`)

| Workload Batch | Requests | Concurrency | HTTP Errors | Throughput (RPS) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `health_100x20` (`GET /api/health`) | 100 | 20 | `0` | `522.3` | `18.29` | `79.27` | `80.43` | `80.74` |
| `slots_60x10` (`GET /api/appointments/slots`) | 60 | 10 | `0` | `129.4` | `62.34` | `153.26` | `167.05` | `167.05` |
| `chat_40x10` (`POST /api/chat`) | 40 | 10 | `0` | `8.6` | `357.74` | `3565.13` | `3598.56` | `3598.56` |

**Architectural Bottleneck Identified:** While `health_100x20` (`522.3 RPS`) and read-heavy `slots_60x10` (`p95 = 153.26 ms`) scale cleanly with `0` errors, 10-way concurrent `POST /api/chat` shows a p95 tail of `3,565.13 ms` due to serialized SQLite WAL checkpoint writes (`langgraph_checkpoints.db` + `hospital_ops.db`) and per-turn Streamable HTTP client session handshakes. This is acceptable for single-container clinic/small-hospital traffic; high-concurrency hospital deployments should migrate `hospital_ops.db` and checkpoints to pooled PostgreSQL and maintain persistent MCP client sessions.

---

## 6. CI/CD Quality, Security, Type Safety & Frontend Build

### A. Python Lint, SAST Security, Dependency CVE & Static Type Verification (`.venv`)
- **`ruff check backend mcp_servers scripts tests loadtests`:** `All checks passed!` (`0` errors remaining)
- **`bandit -r backend mcp_servers scripts -ll`:** `No issues identified.` (`0` Medium, `0` High across `7,722` lines of code)
- **`pip-audit -r requirements.txt`:** `No known vulnerabilities found` (`0` CVEs across production dependencies)
- **`mypy backend mcp_servers`:** `Success: no issues found in 28 source files`

### B. CI Pipeline, E2E Accessibility & Load Testing Configs
- **GitHub Actions CI ([ci.yml](file:///e:/Industry%20Grade%20projects/HospitalChatbot/.github/workflows/ci.yml)):** Runs `ruff`, `bandit`, `pip-audit`, `mypy`, `pytest` on Python 3.11; `tsc --noEmit`, `vite build`, dist secret scan, and Playwright + `@axe-core/playwright` (`frontend/e2e/smoke.spec.ts`) on Node 20; plus manual `workflow_dispatch` Locust smoke load testing (`loadtests/locustfile.py`).
- **Configuration Files:** [pyproject.toml](file:///e:/Industry%20Grade%20projects/HospitalChatbot/pyproject.toml), [requirements-dev.txt](file:///e:/Industry%20Grade%20projects/HospitalChatbot/requirements-dev.txt), [playwright.config.ts](file:///e:/Industry%20Grade%20projects/HospitalChatbot/frontend/playwright.config.ts), [smoke.spec.ts](file:///e:/Industry%20Grade%20projects/HospitalChatbot/frontend/e2e/smoke.spec.ts), [locustfile.py](file:///e:/Industry%20Grade%20projects/HospitalChatbot/loadtests/locustfile.py).

### C. Frontend Production Build & Artifact Hygiene
- **`npx tsc --noEmit` & `npm run build` (`vite v6.4.6`):** Exit code `0`, `1,615` modules transformed, built in `6.96s`:
  - `frontend/dist/index.html`: `1.72 kB` (gzip `0.79 kB`)
  - `frontend/dist/assets/index-Db4l1a8Z.css`: `48.14 kB` (gzip `8.89 kB`)
  - `frontend/dist/assets/index-BjVGDvDi.js`: `319.29 kB` (gzip `85.95 kB`)
- **Bundle Secret & Hardcoded URL Scan:** Case-sensitive `Select-String` across `frontend/dist/` matching `GEMINI_API_KEY`, `OPENAI_API_KEY`, `AIza`, `AQ.Ab8`, `sk-proj-`, `http://localhost:8000`, and `http://127.0.0.1:8000` returned **0 matches**.

---

## 7. Honest Scope Limitations & Mandatory Pre-Go-Live Gates

The following gates remain pending external execution or human authorization prior to admitting live real-world patients:

1. **Automated Browser E2E (`playwright` / `axe-core`) & Live Cloud Load (`locust`):** Configured in [ci.yml](file:///e:/Industry%20Grade%20projects/HospitalChatbot/.github/workflows/ci.yml) and ready to run on GitHub Actions; Chromium browser download and live staging load tests were not executed locally against a remote deployment.
2. **External Clinical Safety & Medical Governance Sign-Off:** Deterministic emergency phrases in `backend/agents/emergency_gate.py`, pre-consultation `Specialist_Guidance` steps, and non-diagnostic phrasing require formal review and written sign-off by a licensed hospital clinician / medical director.
3. **Regulatory Privacy & Data Compliance Review (HIPAA / India DPDP Act):** Real patient PII/PHI persistence (`patients`, `appointments`, `langgraph_checkpoints.db`), retention/deletion SLAs, encryption-at-rest on persistent cloud volumes, TLS termination, and BAAs with LLM vendors (Google Gemini / OpenAI) require legal/InfoSec approval.
4. **Live Cloud Staging Endurance & Live LLM Cost Run:** Execute live staging load tests against Render/cloud storage with real Gemini/OpenAI endpoints (`workflow_dispatch` Locust job) to verify real external LLM latency distribution, SSE buffering through cloud reverse proxies, and `TRUST_PROXY_HEADERS=true` client-IP accuracy behind the production ingress proxy.
