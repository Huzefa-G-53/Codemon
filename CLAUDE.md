# CLAUDE.md — Codemon Project Constitution

## 1. Project Identity & Core Thesis
- **Project Name:** Codemon (Cognitive-Adaptive Programming Platform)
- **Core Thesis (Decoupled Cognitive Orchestration):** The LLM is strictly a rendering engine—NOT the pedagogical brain. Our deterministic Python FastAPI backend tracks concept-level mastery via Bayesian Knowledge Tracing (BKT), parses multi-language compiler errors (`C`, `C++`, `Java`, `Python`) into an Error Taxonomy Vector, and compiles structured learner state into dynamic XML system prompts before invoking any LLM.
- **MVP Scope Rule:** Build **strictly one feature per prompt**. Do NOT scaffold database tables, UI routes, or stub logic for future features until explicitly instructed in that feature's dedicated prompt.

## 2. Locked Technological Stack
- **Frontend (`/frontend`):** Next.js 14+ (App Router), TypeScript (strict), Tailwind CSS, Shadcn UI, Zustand, `@monaco-editor/react`, `@xyflow/react` + `dagre`, YouTube IFrame Player API.
- **Backend (`/backend`):** Python 3.11+, FastAPI (Async), Pydantic v2, SQLAlchemy 2.0 (Async) + Alembic, `asyncpg`, `redis.asyncio`, `openai` (pointed at OmniRoute).
- **Infrastructure (`/infra` & root):** Docker Compose with PostgreSQL 16, Redis 7, and sandboxed code execution (Judge0 or isolated Docker runners).
- **LLM Gateway:** All LLM calls must use the OpenAI-compatible SDK configured via `OMNIROUTE_BASE_URL` and `OMNIROUTE_API_KEY` from `.env`. Never hardcode vendor URLs or keys.

## 3. Exact Monorepo File Architecture
Maintain this exact directory structure. Do not invent parallel folder structures:

```text
codemon/
├── CLAUDE.md
├── .env.example
├── .gitignore
├── docker-compose.yml
├── backend/
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py              # FastAPI app entrypoint & CORS
│   │   ├── core/
│   │   │   ├── config.py        # Pydantic BaseSettings
│   │   │   ├── database.py      # Async SQLAlchemy engine & session dependency
│   │   │   └── redis.py         # Async Redis client dependency
│   │   ├── models/              # SQLAlchemy ORM models (added feature-by-feature)
│   │   ├── schemas/             # Pydantic request/response DTOs (added feature-by-feature)
│   │   ├── services/            # Pure business logic (BKT, PromptCompiler, Sandbox, TCG)
│   │   ├── api/
│   │   │   └── v1/
│   │   │       └── router.py    # Central v1 API router
│   │   └── seed.py              # Idempotent seed runner
│   └── tests/                   # Pytest async test suite
└── frontend/
    ├── package.json
    ├── tsconfig.json
    ├── next.config.mjs
    └── src/
        ├── app/
        │   ├── layout.tsx
        │   ├── page.tsx
        │   └── globals.css
        ├── components/          # Feature-grouped UI components
        ├── store/               # Zustand state slices
        ├── lib/
        │   └── api.ts           # Typed backend fetch/SSE client
        └── types/               # Shared TypeScript interfaces
```

## 4. Environment & Hardware Guardrails
- **Drive & Storage:** Keep all Docker named volumes and project files on `D:\` (never bloat `C:\`).
- **WSL Safety:** NEVER run or suggest `wsl --shutdown`, `wsl --update`, or WSL kernel restarts (triggers host GPU driver Error Code 43).

## 5. Development Sequence (Feature-by-Feature)
- **Step 0 (Current):** Project initiation, file tree creation, Docker Compose (Postgres + Redis), FastAPI + Next.js skeleton, and `/health` verification.
- **Feature 1:** Cognitive Orchestration & BKT Adaptive AI Mentor Engine.
- **Feature 2:** Screen-Aware Split-Screen Learning Workspace (YouTube + Monaco + Sandbox + SSE Chat).
- **Feature 3:** Concept-Node Dependency Skill Tree (DAG + BKT unlock rules).
- **Feature 4:** Streamlined 1v1 TCG Boss Battle Code Duel & Elo Engine.
- **Feature 5:** Learner Telemetry Homepage & Diagnostic Placement Check.