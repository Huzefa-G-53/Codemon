# Codemon
# Codemon

Codemon is a local-first, cognitive-adaptive programming studio and competitive arena for mastering C17, C++17, Python, and Java fundamentals—pairing deterministic Bayesian Knowledge Tracing (BKT) and runtime error classification with an interactive Learn/Practice workspace, prerequisite Skill Tree DAG, and 1v1 Boss & PvP Arena.

---

## Architecture

- **Frontend (`frontend/`)**: Next.js 16 (React 19, TypeScript, Tailwind CSS v4, Monaco Editor, React Flow / Dagre, Zustand). Runs at `http://localhost:3000`.
- **Backend (`backend/`)**: FastAPI + async SQLAlchemy 2 (`asyncpg`) + Redis 7. Runs at `http://127.0.0.1:8000`.
  - **Cognitive Engine**: Pure Python BKT mastery tracking, deterministic mistake taxonomy, scoped doubt tracking, daily spaced-repetition prediction review, and 8-module XML mentor prompt compilation.
  - **Code Execution & Tracing**: Isolated AST step tracing (Python, C, C++20, Java) and ephemeral rootless Docker execution (`codemon-sandbox:latest`, `--network=none --cap-drop=ALL --read-only`).
- **Curriculum Content (`backend/content/tracks/`)**: YAML curriculum packs defining concepts, prerequisites, lecture notes, exercises, and verification suites.
- **Data Stores (`docker-compose.yml`)**: PostgreSQL 16 (`localhost:5432`) and Redis 7 (`localhost:6379`).

---

## Prerequisites

- **Docker & Docker Compose** (for PostgreSQL 16, Redis 7, and building/running `codemon-sandbox:latest`)
- **Python 3.12+**
- **Node.js 20+** (Node 22+ recommended) and `npm`

---

## Local Setup

### 1. Start PostgreSQL and Redis

```bash
docker compose up -d
```

### 2. Build the Sandboxed Runner Image

```bash
docker build -t codemon-sandbox:latest ./sandbox
```

> For CI or offline environments without Docker execution, set `SANDBOX_MODE=mock` in `.env` (`SANDBOX_MODE=mock` is rejected when `ENV=production`).

### 3. Configure Environment Variables

```bash
cp .env.example .env
```

Edit `.env` to set `OMNIROUTE_API_KEY` (or set `MENTOR_MODE=mock` to test without a live LLM gateway). If `MENTOR_MODE=live` with no `OMNIROUTE_API_KEY`, the API still boots cleanly and returns HTTP `503` (`MENTOR_UNAVAILABLE`) with an inline retry banner in the workspace.

### 4. Set Up & Start the Backend

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

# Apply database migrations and seed curriculum + demo accounts (development only)
alembic upgrade head
python -m app.seed

# Start FastAPI server
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 5. Set Up & Start the Frontend

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000).

---

## Optional Extras

### Neural Voice / TTS (`requirements-tts.txt`)

Voice synthesis degrades gracefully if local TTS packages are not installed. To enable Pocket TTS locally:

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-tts.txt
```

Or configure `ELEVENLABS_API_KEY` in `.env`.

### 250-Problem Arena DSA Practice Bank (`requirements-dev.txt`)

The DSA Practice Arena tab is optional. When `backend/content/arena/dsa_bank.sqlite` is not present, `/api/v1/arena/dsa/status` reports `available: false`, endpoints return structured HTTP `503` (`DSA_BANK_NOT_INSTALLED`), and the Arena UI automatically hides the DSA tab.

To build the SQLite bank locally:

```bash
cd backend
source .venv/bin/activate
pip install -r requirements-dev.txt
python scripts/import_leetcode_dataset.py
```

---

## Authentication, Security & Production Configuration

- **Bearer / Cookie Sessions**: Authenticated endpoints require a valid HS256 JWT (`Authorization: Bearer <token>` or `codemon_session` HTTP-only cookie). Cross-user access returns `403 Forbidden`.
- **Production Guards (`ENV=production`)**:
  - `SECRET_KEY` must be overridden with a secret of **at least 32 characters** (startup refuses the default dev secret).
  - `SANDBOX_MODE=mock` is rejected at startup.
  - Passwordless demo-user quick login is disabled outside non-production environments.
- **Rate Limiting**: Sliding-window per-user/per-IP limits guard code execution/tracing, AI mentor calls, TTS synthesis, guest creation, and failed login attempts (`HTTP 429`).
- **CORS**: Configure allowed origins via `CORS_ORIGINS` (defaults to `["http://localhost:3000","http://127.0.0.1:3000"]`).

---

## Testing & Verification

### Backend

Runs automatically against an isolated `codemon_test` PostgreSQL database (configured in [backend/tests/conftest.py](backend/tests/conftest.py)):

```bash
cd backend
.venv/bin/alembic check
.venv/bin/pytest -q --tb=short
```

Includes security, authorization, IDOR, rate-limit, guest-cleanup, and resilience regression checks in [backend/tests/test_security_regression.py](backend/tests/test_security_regression.py).

### Frontend

```bash
cd frontend
npx tsc --noEmit
npm run lint
npm test
npm run build
npm run test:e2e   # Optional Playwright E2E smoke suite (requires API + built app)
```

CI checks both backend and frontend workflows on push/PR to `main` in [.github/workflows/ci.yml](.github/workflows/ci.yml).

---

## Project Structure

```text
Codemon/
├── .github/workflows/ci.yml   # GitHub Actions backend + frontend CI
├── docker-compose.yml         # PostgreSQL 16 + Redis 7 services
├── sandbox/Dockerfile         # Rootless C/C++/Python/Java execution image
├── backend/
│   ├── alembic/               # Database schema migrations
│   ├── app/
│   │   ├── api/v1/            # FastAPI route handlers (auth, workspace, mentor, skill-tree, arena, battle, review, profile, analytics)
│   │   ├── core/              # Settings, database, Redis, JWT security, sliding-window rate limiter
│   │   ├── models/            # SQLAlchemy ORM models
│   │   ├── schemas/           # Pydantic request/response contracts
│   │   └── services/          # Pure cognitive, BKT, tracer, mentor, arena, and battle domain logic
│   ├── content/tracks/        # YAML curriculum packs
│   ├── scripts/               # Optional DSA dataset importer
│   └── tests/                 # Backend unit, integration, and security regression tests
└── frontend/
    └── src/
        ├── app/               # App Router pages (/, /login, /workspace/[slug], /skill-tree, /arena, /review, /profile)
        ├── components/        # Studio, Workspace, Mentor, Skill Tree, and Arena UI components
        ├── store/             # Zustand state management
        └── lib/               # Typed API client & auth storage helpers
```
