# PawBridge AI — Centralized Pet Adoption Platform & Production AI Voice Agent

**PawBridge AI** is a centralized multi-shelter pet adoption platform powered by **PawBridge Concierge**, a low-latency AI voice and chat agent engineered around two core guarantees:

1. **Lowest Cost per Successfully Resolved Call (USD & INR)** — achieved via Smart Model Routing (`gemini-2.5-flash` / `gpt-4o-mini` for routine turns vs. `gemini-2.5-pro` / `gpt-4o` for complex turns), VAD endpointing, concise voice-optimized responses, and instant barge-in cancellation.
2. **Zero False Confirmations & Zero Policy Hallucinations** — enforced via transactional database locking, strict FastMCP tool boundaries with 4-second timeout guards, grounded hybrid RAG with `NO_KB_MATCH` fallback, and human-in-the-loop knowledge base governance.

**Live Production Deployment (Vercel):** **https://pawbridge-ai.vercel.app**

---

## Tech Stack & Everything Used in This Project

### Frontend (`frontend/`)
- **Framework & Build:** React `18.3`, TypeScript `5.6`, Vite `6.0`
- **Styling & Icons:** Tailwind CSS `4.0` (`@tailwindcss/vite`), `lucide-react`
- **Typography & Editorial Warm Palette:** Google Fonts (`Fraunces` display, `Plus Jakarta Sans` UI/body, `JetBrains Mono` tabular telemetry) over Warm Alabaster (`#FAF8F5`), Crisp Paper (`#FFFFFF`), Warm Sand (`#F2EFE9`), Terracotta (`#C45732`), Sage (`#3F6A52`), Ochre (`#B47420`), and Brick Red (`#B53D3D`)
- **Voice & Real-Time Browser Transport:** WebSocket streaming (`/ws/voice/{session_id}`), HTTP streaming fallback (`/api/voice/turn`), Web Speech API (`SpeechRecognition` + `speechSynthesis`) with barge-in interrupt, and LiveKit token endpoint (`/api/voice/livekit-token`)

### Backend (`backend/` & `api/`)
- **API Server:** FastAPI (`>=0.115.0`), Uvicorn (`>=0.30.0`), Pydantic v2 (`>=2.9.0`), `pydantic-settings`
- **Database & ORM:** SQLAlchemy `2.0` supporting SQLite (`backend/pawbridge.db`) locally and PostgreSQL via `DATABASE_URL`
- **Auth & Security:** `bcrypt` 4-digit PIN hashing, short-lived signed JWT `session_auth_token` (`PyJWT`), adopter record-ownership checks (`403 UNAUTHORIZED_RECORD_ACCESS`)
- **Serverless Entrypoint:** `api/index.py` + `vercel.json` for Vercel Python serverless functions + static SPA hosting

### AI Voice Agent & Provider Abstractions (`voice_agent/`)
- **Swappable Provider Layer (`voice_agent/providers.py`):** Configurable via `.env` without changing orchestration logic:
  - **STT:** Deepgram Nova-2 Multilingual (`deepgram-sdk`, supports Indian English + Hinglish code-switching) | `mock`
  - **LLM:** Google Gemini (`google-genai`: `gemini-2.5-flash` / `gemini-2.5-pro`) | OpenAI (`openai`: `gpt-4o-mini` / `gpt-4o`) | deterministic local fallback
  - **TTS:** Cartesia Sonic (`cartesia`) | ElevenLabs Flash (`eleven_flash_v2_5`) | `mock`
  - **WebRTC Transport:** LiveKit Cloud worker (`livekit`, `livekit-api`) + WebSocket fallback
- **Smart Model Router (`voice_agent/router.py`):** Routes routine queries (greetings, hours, fees, simple lookups) to fast/low-cost models and escalates complex turns (rescheduling, slot conflicts, timeout recovery, Hinglish queries, escalations) to strong models.

### MCP Tool Server (`mcp_server/`)
- **Framework:** `fastmcp` (`>=2.0.0`) exposing **9 mandatory tools** with a strict `4.0s` per-tool timeout guard (`asyncio.wait_for`):
  1. `search_shelter_kb`
  2. `search_adoptable_pets`
  3. `verify_adopter_identity`
  4. `check_visit_slots`
  5. `book_shelter_visit`
  6. `reschedule_shelter_visit`
  7. `cancel_shelter_visit`
  8. `get_application_status`
  9. `handoff_to_human_coordinator`

### Grounded Knowledge Base & Self-Improvement (`knowledge_base/`, `backend/improvement_engine.py`)
- **Hybrid RAG Engine (`knowledge_base/rag_engine.py`):** BM25 (`rank-bm25`) + character/word n-gram similarity over `knowledge_base/data/shelter_policies.json` with a strict `KB_SIMILARITY_THRESHOLD` (`0.28`) returning `NO_KB_MATCH` for out-of-domain questions.
- **Self-Improving Loop:** Clusters failed/escalated calls and `NO_KB_MATCH` turns, drafts KB updates + regression tests, and requires explicit admin approval (`Approve & Deploy` / `Rollback` with atomic snapshots).

### Testing & Evaluation (`tests/`)
- **Integration Tests:** `pytest` (`tests/test_mcp_and_backend.py`)
- **10-Scenario Voice Evaluation Suite:** `tests/run_eval_suite.py` generating `EVAL_REPORT.md`

---

## System Architecture

```mermaid
flowchart LR
    U["Adopter Browser (React + WebRTC/WS)"] -->|Audio / Text / Barge-In| VA["Voice Agent Runtime (LiveKit + Deepgram + Cartesia)"]
    VA -->|Smart Model Router| LLM["LLM Tiering (Flash Routine / Pro Complex)"]
    VA -->|Tool Calls (4s Timeout Guard)| MCP["FastMCP Server (9 Mandatory Tools)"]
    MCP -->|Grounded RAG| KB["Hybrid BM25 + N-gram KB (NO_KB_MATCH Guard)"]
    MCP -->|Deterministic Transactions| API["FastAPI Backend + SQLAlchemy"]
    API -->|Row / Version Locking + Partial Unique Indexes| DB["SQLite / PostgreSQL"]
    API -->|Per-Turn Telemetry| OBS["Observability & Self-Improving Loop"]
```

### Self-Improving Voice Agent Loop

```mermaid
flowchart TD
    LOGS["Failed / Escalated Call Logs & NO_KB_MATCH Turns"] --> CLUSTER["Gap Clustering Engine"]
    CLUSTER --> DRAFT["Generate Draft KB Entry + Pytest Regression Test"]
    DRAFT --> SANDBOX["Isolated Sandbox Validation"]
    SANDBOX --> UI["Admin Self-Improvement Studio (pending_approval)"]
    UI -->|Human Clicks Approve & Deploy| LIVE["Atomic KB Update + Rollback Snapshot"]
    LIVE -->|Human Clicks Rollback| RESTORE["Instant Snapshot Restore"]
```

---

## Database & Concurrency Guarantees

- **ORM Tables (`backend/db_models.py`):** `shelters`, `pets`, `adopters`, `visit_slots`, `appointments`, `adoption_applications`, `call_logs`, `escalations`, `improvement_proposals`
- **No Double-Booking:** Partial unique index (`uq_active_slot_booking`) + optimistic `version` locking on `visit_slots` prevents two callers from booking the same slot simultaneously.
- **No Conflicting Adoption Approvals:** Partial unique index (`uq_approved_pet_application`) prevents approving multiple adoption applications for the same pet.
- **Strict Ownership Enforcement:** Adopters can only view, reschedule, or cancel their own bookings (`403 UNAUTHORIZED_RECORD_ACCESS`).

---

## Automated Benchmark Summary (`EVAL_REPORT.md`)

| Metric | Target | Observed Result | Status |
|---|---|---|---|
| **Task Completion Rate** | >= 85% | **100.0% (10/10)** | PASS |
| **False Booking Confirmations** | 0 | **0** | PASS |
| **Unsupported Hallucination Rate** | <= 2% | **0.0%** | PASS |
| **P50 End-of-Turn-to-First-Audio Latency** | <= 2000 ms | **111.9 ms** | PASS |
| **P95 End-of-Turn-to-First-Audio Latency** | <= 2000 ms | **268.2 ms** | PASS |
| **Transfer Success / Graceful Fallback** | >= 98% | **100.0%** | PASS |
| **Cost / Successfully Resolved Call** | Minimize | **$0.017504 USD (₹1.4791 INR)** | MEASURED |

---

## How to Surf & Test the Platform (Step-by-Step)

Open the live deployment (**https://pawbridge-ai.vercel.app**) or your local frontend (**http://localhost:5173**).

### Seeded Sandbox Adopter Accounts

| Adopter | Phone | 4-Digit PIN | Existing Booking |
|---|---|---|---|
| Aarav Sharma | `+919820111001` | `1234` | `PAW-1001` (Simba) |
| Priya Nair | `+919820111002` | `2345` | `PAW-1002` (Luna) |
| Rohan Deshmukh | `+919820111003` | `3456` | `PAW-1003` (Milo) |
| Meera Kulkarni | `+919820111004` | `4567` | — |
| Kabir Patel | `+919820111005` | `5678` | — |

### 1. **Adopt** Tab — Pet Catalog & Live Concierge
- Filter the **12 seeded pets** across **3 shelters** (Worli Mumbai, Bandra West, Thane West) by species, size, availability (`available` / `pending` / `adopted`), shelter location, breed, max age, and vaccination status.
- Click any pet card to inspect medical/vaccination records, view available visit slots, or submit an adoption application.
- Click **Talk to Concierge** in the navbar to open the Concierge panel and try these sample prompts (via mic or text):
  1. **Grounded Policy RAG:** `What are your shelter visiting hours and dog adoption fee?`
  2. **Hinglish Slot Lookup:** `Bhaiya mujhe kal subah puppy dekhne aana hai, 11 baje slot hai kya?`
  3. **Auth Guard Check:** `Book visit slot 1 for pet 1` (blocked until verified)
  4. **Verify Identity:** `Verify +919820111001 PIN 1234`
  5. **Stateful DB Booking:** `Book visit slot 1 for pet 1` (returns a committed `PAW-XXXX` booking code)
  6. **Zero-Hallucination Guardrail:** `Do you offer exotic reptile iguana boarding?` (returns safe `NO_KB_MATCH` refusal)
  7. **Human Coordinator Handoff:** `Connect me to a human coordinator` (or click **Interrupt** while TTS is speaking to test barge-in cancellation)

### 2. **Shelter & Admin** Tab — Fault Injection & Conflict Guards
- Toggle live **Demo Fault Injection** switches:
  - `simulate_api_timeout`: Simulates >4s backend delay to verify graceful `504` timeout recovery with zero false confirmations.
  - `simulate_slot_conflict`: Simulates a race-condition booking collision right before commit and returns alternative open slots.
  - `simulate_transfer_failure`: Simulates unavailable coordinator and logs a priority callback ticket (`CBK-XXXX`).
- Add new pet profiles, toggle vaccination status, and approve/reject adoption applications (with automatic conflict protection).

### 3. **Observability** Tab — Cost & Latency Telemetry
- Monitor **Cost / Resolved Call** (USD & INR broken down by STT, LLM, and TTS), **P50 / P95 End-of-Turn Latency**, **Task Resolution Rate**, **False Confirmations**, and turn-by-turn call trace logs.

### 4. **Self-Improvement** Tab — Human-in-the-Loop KB Studio
1. Click **Query Live KB** with the prefilled query (`Can I get an international pet travel health certificate and airline export NOC?`) to observe the initial KB gap.
2. Click **Analyze Failed Calls** to cluster escalated/unanswered calls and generate a draft KB entry with a regression test badge.
3. Click **Approve & Deploy**, re-run **Query Live KB** to verify live resolution, and optionally click **Rollback** to restore the previous KB snapshot.

---

## Monorepo Layout

```text
├── api/index.py               # Vercel serverless FastAPI entrypoint
├── backend/                   # FastAPI REST/WS server, SQLAlchemy models, auth, workflows, telemetry, improvement engine
├── mcp_server/                # FastMCP server exposing all 9 mandatory tools with 4s timeouts
├── knowledge_base/            # Grounded Hybrid RAG engine + shelter_policies.json + atomic rollback snapshots
├── voice_agent/               # Swappable STT/LLM/TTS providers, Smart Router, Orchestrator & LiveKit Worker
├── frontend/                  # React + TypeScript + Vite + Tailwind CSS (4-panel platform UI)
├── tests/                     # Pytest integration suite + 10-scenario run_eval_suite.py
├── .env.example               # Environment & provider configuration template
├── EVAL_REPORT.md             # 10-scenario automated evaluation benchmark report
├── requirements.txt           # Core/serverless Python dependencies
├── requirements-local.txt     # Full local dev + voice/audio Python dependencies
└── vercel.json                # Vercel build & API/SPA rewrite configuration
```

---

## Local Setup & Run Commands

### 1. Configure Environment & Install Dependencies
```bash
cp .env.example .env
pip install -r requirements-local.txt
python -m backend.seed
```
*(Optional: Populate `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `DEEPGRAM_API_KEY`, `GEMINI_API_KEY` / `OPENAI_API_KEY`, and `CARTESIA_API_KEY` / `ELEVENLABS_API_KEY` in `.env` for live cloud audio/LLM. The full system also runs deterministically offline out of the box.)*

### 2. Start Backend API & Voice WebSocket Server
```bash
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Start Frontend Dev Server (Second Terminal)
```bash
cd frontend
npm install
npm run dev
```
Open **http://localhost:5173** in Chrome or Edge.

### 4. Optional: Standalone FastMCP Server & LiveKit Worker
```bash
# FastMCP Server (stdio / MCP clients)
python -m mcp_server.server

# LiveKit WebRTC Cloud Worker (requires LIVEKIT_* keys in .env)
python -m voice_agent.livekit_worker
```

### 5. Run Tests & 10-Scenario Evaluation Suite
```bash
python -m pytest tests/test_mcp_and_backend.py -v
python tests/run_eval_suite.py
```

---

## Key API Endpoints (`backend/main.py`)

- `GET /health` — Service & active provider health check
- `GET /api/pets`, `POST /api/pets`, `PATCH /api/pets/{pet_id}` — Pet catalog & shelter updates
- `POST /api/verify` — Adopter phone + 4-digit PIN verification -> signed JWT
- `GET /api/slots`, `POST /api/visits/book`, `POST /api/visits/reschedule`, `POST /api/visits/cancel` — Transactional visit scheduling
- `GET /api/adopter/status`, `POST /api/applications`, `PATCH /api/applications/{application_id}/status` — Adoption applications
- `POST /api/handoff` — Human coordinator transfer / callback logging
- `GET /api/admin/overview`, `GET|POST /api/admin/fault-injection` — Admin overview & live fault toggles
- `GET /api/observability/summary`, `POST /api/call-logs` — Cost & latency telemetry
- `GET /api/kb/search`, `GET /api/kb/entries`, `GET /api/improvements`, `POST /api/improvements/analyze`, `POST /api/improvements/{id}/deploy`, `POST /api/improvements/{id}/rollback` — KB & self-improvement loop
- `POST /api/voice/turn`, `POST /api/voice/barge-in`, `GET /api/voice/livekit-token`, `WS /ws/voice/{session_id}` — Real-time voice/chat orchestration
