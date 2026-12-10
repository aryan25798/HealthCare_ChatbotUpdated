# Aegis Multi-Specialty Hospital — AI Triage Chatbot & Super-Admin Portal

Welcome! **Aegis Multi-Specialty Hospital** is a full-stack healthcare conversational assistant and hospital operations portal built with **FastAPI**, **LangGraph**, **MCP (Model Context Protocol)**, **SQLite**, **Excel (`openpyxl` + `watchdog`)**, and **React 18 + TypeScript + Tailwind CSS**.

It supports **Google Gemini** (`gemini-2.5-flash` — **100% free tier** via Google AI Studio) and **OpenAI** (`gpt-4o-mini`) with automatic provider detection and runtime failover.

> **New to AI / Full-Stack Projects?** Check out our complete 30-chapter textbook in [`docs/AEGIS_COMPLETE_PROJECT_LEARNING_GUIDE.md`](docs/AEGIS_COMPLETE_PROJECT_LEARNING_GUIDE.md) to learn every concept and every line of code from scratch.

---

## Table of Contents

1. [What You Will Run](#1-what-you-will-run)
2. [Prerequisites (Install on a New Laptop)](#2-prerequisites-install-on-a-new-laptop)
3. [Step-by-Step Setup After Cloning](#3-step-by-step-setup-after-cloning)
4. [Running the Application Locally](#4-running-the-application-locally)
5. [Testing Your Setup (Try These Flows)](#5-testing-your-setup-try-these-flows)
6. [Running the Automated Test Suite (`pytest`)](#6-running-the-automated-test-suite-pytest)
7. [Beginner Troubleshooting Guide](#7-beginner-troubleshooting-guide)
8. [Deploying for $0/Month (Render / Hugging Face Spaces)](#8-deploying-for-0month-render--hugging-face-spaces)
9. [Free-Tier & Production Limitations](#9-free-tier--production-limitations)

---

## 1. What You Will Run

When you start this project locally, **3 lightweight services** run on your laptop:

| Service | Port | What It Does |
|---|---|---|
| **MCP Server 1 (Specialist SQL)** | `8001` (`/mcp`) | Serves 100 Specialist Doctors (Cardiology, Neurology, Orthopedics, Gastroenterology) & 3–4 step pre-consultation checklists from `data/specialists.db`. |
| **MCP Server 2 (General Excel)** | `8002` (`/mcp`) | Serves 100 General Physicians from `data/general_physicians.xlsx` with live file-watcher hot-reload. |
| **FastAPI Backend + React UI** | `8000` | Runs the LangGraph multi-agent triage pipeline, appointment booking database (`data/hospital_ops.db`), and serves the web UI at `/` and `/admin`. |

---

## 2. Prerequisites (Install on a New Laptop)

Before starting, make sure you have these 4 things installed:

### A. Git
- Download & install from [https://git-scm.com/downloads](https://git-scm.com/downloads).
- Verify in terminal:
  ```powershell
  git --version
  ```

### B. Python (3.11 or newer)
- Download & install from [https://www.python.org/downloads/](https://www.python.org/downloads/).
- **Windows Important:** On the first screen of the Python installer, **check the box `"Add python.exe to PATH"`** before clicking Install.
- Verify in terminal:
  ```powershell
  python --version
  ```
  *(On macOS/Linux, you may use `python3 --version`.)*

### C. Node.js (18 or 20+)
- Download & install the **LTS** version from [https://nodejs.org/](https://nodejs.org/).
- Verify in terminal:
  ```powershell
  node --version
  npm --version
  ```

### D. At Least One LLM API Key (Free Option Available)
You need **either** a Google Gemini API key **or** an OpenAI API key (or both for automatic failover):
- **Free Option — Google Gemini API Key:**
  1. Go to [Google AI Studio](https://aistudio.google.com/).
  2. Sign in with your Google account and click **Get API Key -> Create API key**.
  3. Copy the key (you will paste it into `.env` in Step 3).
- **Optional — OpenAI API Key:**
  - Create a key at [platform.openai.com](https://platform.openai.com/) if you want OpenAI primary or automatic fallback.

---

## 3. Step-by-Step Setup After Cloning

Open **PowerShell** (Windows) or **Terminal** (macOS / Linux) and follow these steps in order.

### Step 1: Clone the Repository
```bash
git clone https://github.com/aryan25798/HealthCare_ChatbotUpdated.git
cd HealthCare_ChatbotUpdated
```

### Step 2: Create Your `.env` Configuration File

- **Windows (PowerShell):**
  ```powershell
  Copy-Item .env.example .env
  ```
- **macOS / Linux (Bash):**
  ```bash
  cp .env.example .env
  ```

Now open `.env` in any text editor (Notepad, VS Code, etc.) and fill in:
1. `GEMINI_API_KEY=paste_your_gemini_key_here` *(and/or `OPENAI_API_KEY=...`)*
2. `ADMIN_SECRET_KEY=choose-any-strong-password-here` *(you will use this to unlock `/admin`)*

Save and close `.env`. *(Note: `.env` is listed in `.gitignore`, so your secret keys are never pushed to GitHub.)*

### Step 3: Create a Python Virtual Environment & Install Backend Dependencies

- **Windows (PowerShell):**
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install --upgrade pip
  .\.venv\Scripts\pip.exe install -r requirements.txt
  ```

- **macOS / Linux (Bash):**
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  pip install --upgrade pip
  pip install -r requirements.txt
  ```

*(This installs FastAPI, LangGraph, MCP SDK, SQLAlchemy, Gemini/OpenAI connectors, `openpyxl`, `watchdog`, and `pytest` inside `.venv` without affecting your system Python.)*

### Step 4: Install & Build the React Frontend

```bash
cd frontend
npm install
npm run build
cd ..
```

Wait until you see `✓ built in ...` and verify `frontend/dist/index.html` was created.

### Step 5: Seed the 200-Doctor Dataset

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\python.exe scripts/seed_hospital_data.py
  ```
- **macOS / Linux (Bash):**
  ```bash
  python scripts/seed_hospital_data.py
  ```

Expected output:
```text
Hospital seed complete: {'specialists_seeded': 100, 'specialists_total': 100, 'guidance_seeded': 4, 'guidance_total': 4, 'general_seeded': 100, 'general_total': 100}
```
This creates `data/specialists.db` (100 specialists across Cardiology, Neurology, Orthopedics, Gastroenterology) and `data/general_physicians.xlsx` (100 general physicians across 10 common issues).

---

## 4. Running the Application Locally

### Option A: Standard Local Run (3 Terminals — Easiest)

Open **3 separate terminal windows** in the project root folder (`HealthCare_ChatbotUpdated`):

#### Terminal 1 — Start MCP Server 1 (Specialist SQL on `:8001`)
- **Windows:** `.\.venv\Scripts\python.exe -m mcp_servers.specialist_sql_server`
- **macOS/Linux:** `source .venv/bin/activate && python -m mcp_servers.specialist_sql_server`

#### Terminal 2 — Start MCP Server 2 (General Excel on `:8002`)
- **Windows:** `.\.venv\Scripts\python.exe -m mcp_servers.general_excel_server`
- **macOS/Linux:** `source .venv/bin/activate && python -m mcp_servers.general_excel_server`

#### Terminal 3 — Start FastAPI Backend & Web UI (`:8000`)
- **Windows:** `.\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000`
- **macOS/Linux:** `source .venv/bin/activate && uvicorn backend.main:app --host 127.0.0.1 --port 8000`

Now open your web browser:
- **Patient Care & Triage Portal:** [http://127.0.0.1:8000/](http://127.0.0.1:8000/)
- **Hospital Super-Admin Portal:** [http://127.0.0.1:8000/admin](http://127.0.0.1:8000/admin) *(enter the `ADMIN_SECRET_KEY` you set in `.env`)*

---

### Option B: Frontend Developer Mode (4 Terminals — With Live Hot-Reload)

If you want to edit React files in `frontend/src/` and see instant updates without running `npm run build`:
1. Keep **Terminals 1, 2, and 3** running from Option A.
2. Open **Terminal 4**:
   ```bash
   cd frontend
   npm run dev
   ```
3. Open [http://127.0.0.1:5173/](http://127.0.0.1:5173/) (Vite automatically proxies `/api/*` requests to FastAPI on `:8000`).

---

## 5. Testing Your Setup (Try These Flows)

1. **General Care Flow:** Click **"Explore symptoms"** or type *"I have had a fever and body ache since yesterday."* You will see pre-consultation steps and all 10 matching General Physicians from Excel.
2. **Specialist Flow:** Type *"I have heart palpitations and high blood pressure."* You will see 4 Cardiology preparation steps and all 25 Cardiology specialists from SQL.
3. **Doctor Switching:** Click **Exclude** on any doctor or type *"Show me other doctors"* to filter them out while keeping conversation context.
4. **Guided 6-Stage Appointment Booking:** Click **Select & Book** on any doctor card, complete the 5 required intake fields + real date/slot picker, and receive an official `APT-YYYYMMDD-XXXXXX` confirmation ID.
5. **Emergency Safety Gate:** Start a **New Chat** and type *"I have severe chest pain radiating to my left arm."* The deterministic safety gate halts before calling any AI model and shows immediate emergency instructions.
6. **Super-Admin Portal (`/admin`):** Log in with `ADMIN_SECRET_KEY` to inspect live KPIs, manage appointments/patients, edit Specialist SQL or General Excel doctors via MCP, and export AI usage logs to CSV.

---

## 6. Running the Automated Test Suite (`pytest`)

You can run the full 23-test suite at any time (even without live API keys, as tests use isolated temp databases and a deterministic test model):

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\pytest.exe -v
  ```
- **macOS / Linux (Bash):**
  ```bash
  source .venv/bin/activate && pytest -v
  ```

---

## 7. Beginner Troubleshooting Guide

| Problem | Why It Happens | How to Fix It |
|---|---|---|
| `python is not recognized` on Windows | Python wasn't added to `PATH` during install | Re-run Python installer -> Modify -> check **"Add python.exe to PATH"**, then restart PowerShell. |
| `LLMConfigurationError: No LLM API key configured` | `.env` is missing or `GEMINI_API_KEY` / `OPENAI_API_KEY` is blank | Make sure `.env` exists in the root folder and has a valid `GEMINI_API_KEY` or `OPENAI_API_KEY`. |
| `MCPServiceError` or MCP Mesh shows Offline | Terminal 1 (`:8001`) or Terminal 2 (`:8002`) isn't running | Start both `specialist_sql_server` and `general_excel_server` before chatting or booking. |
| `&&` error in Windows PowerShell | Windows PowerShell 5.1 uses `;` instead of `&&` | Run commands one by one or separate them with `;` instead of `&&`. |
| `/admin` returns `503 Service Unavailable` | `ADMIN_SECRET_KEY` is empty in `.env` | Set `ADMIN_SECRET_KEY=my-secret-key` in `.env` and restart Terminal 3 (`uvicorn`). |
| Browser shows blank page or old UI at `:8000` | `frontend/dist` wasn't built yet | Run `cd frontend; npm run build; cd ..` and refresh the browser. |
| `409 Conflict` when booking an appointment | Another booking already occupies that doctor + date + time | Pick a different available time slot shown in Stage 4 of the booking modal. |

---

## 8. Deploying for $0/Month (Render / Hugging Face Spaces)

The repository includes [`Dockerfile`](Dockerfile), [`start_production.sh`](start_production.sh), and [`render.yaml`](render.yaml) to run MCP Server 1, MCP Server 2, FastAPI, and the built React SPA inside **one free Docker container**:

### Render Free Web Service
1. Fork or push this repo to your GitHub account.
2. In [Render](https://render.com/), click **New + -> Blueprint** (uses `render.yaml`) or **Web Service -> Docker**.
3. Set environment variables in the Render Dashboard:
   - `GEMINI_API_KEY` (and/or `OPENAI_API_KEY`)
   - `LLM_PROVIDER=auto`
   - `ADMIN_SECRET_KEY` (auto-generated or your chosen secret)
4. Deploy! Render exposes `$PORT` automatically and health-checks `/api/health`.

### Hugging Face Spaces (Free Docker)
1. Create a new Space with **Docker** SDK.
2. Add `GEMINI_API_KEY` / `OPENAI_API_KEY` and `ADMIN_SECRET_KEY` in Space **Secrets**, and set `PORT=7860`.
3. Push the repository; Docker builds the frontend and starts `start_production.sh`.

---

## 9. Free-Tier & Production Limitations

- **Ephemeral Disk on Free Hosting:** Free Docker containers on Render Free / HF Spaces Free reset `/app/data` whenever the container restarts or redeploys. `scripts/seed_hospital_data.py` automatically re-seeds the 200-doctor roster on every boot, **but runtime `patients`, `appointments`, and `ai_usage_logs` are not persisted across container restarts** without a paid persistent disk or external database.
- **Cold Starts & Single-Node SQLite:** Free web services sleep after inactivity (30–60s cold start on first visit) and run single-node SQLite WAL.
- **Clinical & Privacy Notice:** This assistant provides triage routing, pre-consultation preparation, and appointment scheduling only—it never diagnoses or prescribes. Live hospital patient deployments require institutional TLS, RBAC/MFA, encrypted backups, LLM Business Associate Agreements (BAAs), and clinical governance sign-off.
