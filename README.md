# MCP-Based Multi-Agent Hospital Chatbot & Super-User Admin Portal

A production-engineered, decoupled **Streamable HTTP MCP** hospital triage chatbot and protected Super-Admin Command Center built with **FastAPI**, **LangGraph**, **FastMCP**, **SQLite (WAL)**, **openpyxl + watchdog**, and **React 18 + TypeScript + Tailwind CSS**.

Supports **Google Gemini** (`gemini-2.5-flash`, 100% free tier via Google AI Studio) and **OpenAI** (`gpt-4o-mini`) with automatic environment detection and runtime failover (`with_fallbacks`).

---

## Architecture Overview (Option B: Decoupled Streamable HTTP MCP Mesh)

1. **MCP Server 1 (`mcp_servers/specialist_sql_server.py` — `:8001/mcp`)**
   - Exclusively owns `specialists.db`:
     - `Specialist_Doctor_Mapping(speciality_name, doctor_name)` — 100 specialists (25 each across `Cardiology`, `Neurology`, `Orthopedics`, `Gastroenterology`).
     - `Specialist_Guidance(speciality_name, description)` — 3–4 sequential pre-consultation steps per speciality.
2. **MCP Server 2 (`mcp_servers/general_excel_server.py` — `:8002/mcp`)**
   - Exclusively owns `general_physicians.xlsx` (`General_Issue_Doctor_Mapping(issue_name, doctor_name)` — 100 general physicians across 10 primary-care issues).
   - Watches the workbook with `watchdog` + `mtime_ns` verification for instant live hot-reload without restarting.
3. **LangGraph Multi-Agent Pipeline (`backend/agents/`)**
   - **Node 0 (`emergency_gate.py`)**: Deterministic pre-LLM clinical safety gate (cardiac, stroke/FAST, severe bleeding, airway distress, anaphylaxis, loss of consciousness/seizure, suicidal crisis). Halts immediately before any LLM or MCP call.
   - **Node 1 (`agent1_orchestrator.py`)**: Structured intent classifier (`Specialised` | `General` | `Non-medical`) enforcing `hop_count <= 2`.
   - **Node 2A (`agent2a_specialist.py`)**: Maps to one of the 4 specialist departments and retrieves **all** doctors + 3–4 guidance steps via MCP Server 1.
   - **Node 2B (`agent2b_general.py`)**: Queries MCP Server 2 (Excel) for general physicians; unmatched issues increment `hop_count` and reroute back to Agent 1.
   - **Node 3 (`agent3_coordinator.py`)**: Empathetic, non-diagnostic coordinator with doctor switching (*"show other doctors"*), mandatory 5-field patient intake validation, and transactional appointment booking.
4. **Operational Hospital DB (`hospital_ops.db`)**
   - SQLite in WAL mode with foreign keys and a partial unique index `uq_active_doctor_slot` preventing concurrent double-booking.
   - Stores `patients`, `appointments`, `ai_usage_logs`, and `admin_audit_logs`.
5. **Frontend Dual-Portal (`frontend/`)**
   - `/` — **Patient Care & Triage Portal**: SSE chat, interactive multi-doctor cards, live slot picker, intake validation modal, active LLM provider badge, emergency alert banner.
   - `/admin` — **Hospital Super-Admin Portal**: Protected by `ADMIN_SECRET_KEY` with live KPIs, Appointments CRUD, Patient Registry CRUD, MCP-synced Doctor & Guidance management, and AI Usage / Audit Logs with CSV export.

---

## 1. Install Backend & Frontend Dependencies

### Windows (PowerShell 5.1)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt

cd frontend
npm install
npm run build
cd ..
```

### Linux / macOS (Bash)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

cd frontend && npm install && npm run build && cd ..
```

---

## 2. Configure Environment & Run the 200-Doctor Seed Script

Copy `.env.example` to `.env` and fill in `ADMIN_SECRET_KEY` plus at least one API key (`GEMINI_API_KEY` and/or `OPENAI_API_KEY`).

```powershell
Copy-Item .env.example .env
# Edit .env with your GEMINI_API_KEY / OPENAI_API_KEY and ADMIN_SECRET_KEY
.\.venv\Scripts\python.exe scripts/seed_hospital_data.py
```

---

## 3. Start All Services Locally

Open 4 terminals (or 3 terminals if serving the built `frontend/dist` directly from FastAPI on `:8000`):

- **Terminal 1 — MCP Server 1 (Specialist SQL on `:8001/mcp`):**
  ```powershell
  .\.venv\Scripts\python.exe -m mcp_servers.specialist_sql_server
  ```
- **Terminal 2 — MCP Server 2 (General Excel on `:8002/mcp`):**
  ```powershell
  .\.venv\Scripts\python.exe -m mcp_servers.general_excel_server
  ```
- **Terminal 3 — FastAPI Backend (`:8000`):**
  ```powershell
  .\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000
  ```
- **Terminal 4 — React Dev Server (`:5173`, optional if `frontend/dist` is built):**
  ```powershell
  cd frontend
  npm run dev
  ```

Visit `http://127.0.0.1:5173/` (dev) or `http://127.0.0.1:8000/` (production bundle) for the **Patient Portal**, and `/admin` for the **Super-Admin Portal**.

---

## 4. Run the Automated Pytest Verification Suite

```powershell
.\.venv\Scripts\pytest.exe -v
```

Covers all 10 test suites: deterministic pre-LLM emergency gate, AST-enforced MCP isolation + 25-doctor specialist retrieval, Excel live hot-reload, general-to-specialist rerouting with `hop_count <= 2`, MCP unavailability fallback, doctor switching & 5-field intake enforcement, concurrent double-booking race protection, protected Admin CRUD + CSV export, Dual-LLM Gemini/OpenAI switching & failover, and SSE + SPA route serving.

---

## 5. Deploy for $0/Month (Single-Container Docker)

### Option A: Render Free Web Service
1. Push this repository to GitHub (`.env` is gitignored).
2. In Render, choose **New + -> Blueprint** (uses `render.yaml`) or **Web Service -> Docker** pointing to `Dockerfile`.
3. Add environment variables in Render Dashboard:
   - `GEMINI_API_KEY` (100% Free Tier from Google AI Studio) and/or `OPENAI_API_KEY`
   - `LLM_PROVIDER=auto`
   - `ADMIN_SECRET_KEY` (auto-generated or custom strong secret)
4. Deploy. Render routes traffic to `$PORT` automatically while `start_production.sh` supervises MCP Server 1, MCP Server 2, and FastAPI + React SPA inside one container.

### Option B: Hugging Face Spaces (Free Docker) or Koyeb Free Tier
1. Create a Docker Space on Hugging Face Spaces (or Koyeb Docker service).
2. Add `GEMINI_API_KEY` / `OPENAI_API_KEY` and `ADMIN_SECRET_KEY` as Space Secrets, and set `PORT=7860` (for HF Spaces).
3. Push the repo; `Dockerfile` builds `frontend/dist` and boots `start_production.sh`.

---

## Production Readiness, Security & Free-Tier Hosting Limitations

Be transparent about what **$0 free-tier hosting** provides versus full clinical production requirements:
- **Ephemeral Filesystem on Free Tiers:** Render Free, Hugging Face Spaces Free, and Koyeb Free containers use ephemeral local disks (`/app/data`). While `scripts/seed_hospital_data.py` automatically re-seeds the 200-doctor roster on every boot, **runtime `patients`, `appointments`, `ai_usage_logs`, and admin edits to `specialists.db` / `general_physicians.xlsx` will reset on container restart/redeploy** unless mounted to a persistent volume or backed by an external managed database.
- **Cold-Start Sleep & Single-Instance Concurrency:** Free web services spin down after ~15 minutes of inactivity (causing 30–60s cold starts) and run on a single instance (`SQLite WAL` is safe for multi-coroutine concurrency within one node, not multi-node horizontal scaling).
- **Healthcare Compliance (HIPAA / DISHA / GDPR):** Live real-patient clinical deployment requires HTTPS/TLS termination, encrypted-at-rest managed storage with automated backups, role-based access control (RBAC) with individual staff accounts & MFA (beyond a shared `ADMIN_SECRET_KEY`), Business Associate Agreements (BAAs) with LLM providers, and institutional clinical safety sign-off.
- **Clinical Scope Boundary:** This assistant provides triage routing, pre-consultation preparation, and appointment scheduling only; it must never be relied upon for diagnosis, prescribing, or emergency medical intervention.
