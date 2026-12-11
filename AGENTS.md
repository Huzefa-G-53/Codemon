# AGENTS.md — Codemon Project Constitution

## 1. Project Identity & Core Thesis
- **Project Name:** Codemon (Cognitive-Adaptive Programming Platform)
- **Core Thesis (Decoupled Cognitive Orchestration):** The LLM is strictly a rendering engine—NOT the pedagogical brain. Our deterministic Python FastAPI backend tracks concept-level mastery via Bayesian Knowledge Tracing (BKT), parses multi-language compiler errors (`C`, `C++`, `Java`, `Python`) into an Error Taxonomy Vector, and compiles structured learner state into dynamic XML system prompts before invoking any LLM.

## 2. Technological Stack
- **Frontend (`/frontend`):** Next.js 16+ (App Router), React 19, TypeScript (strict), Tailwind CSS v4, Zustand, `@monaco-editor/react`, `@xyflow/react` + `dagre`, YouTube IFrame Player API + local lecture fallback.
- **Backend (`/backend`):** Python 3.12+, FastAPI (Async), Pydantic v2, SQLAlchemy 2.0 (Async) + Alembic, `asyncpg`, `redis.asyncio`, `openai` (pointed at OmniRoute / OpenAI-compatible gateway), `tree-sitter` (C/C++/Java AST tracing).
- **Infrastructure (`docker-compose.yml` & `/sandbox`):** Docker Compose with PostgreSQL 16, Redis 7, and rootless Docker execution (`codemon-sandbox:latest`).
- **LLM Gateway:** All LLM calls use the OpenAI-compatible SDK configured lazily via `OMNIROUTE_BASE_URL` and `OMNIROUTE_API_KEY` from `.env` (returning HTTP `503` `MENTOR_UNAVAILABLE` if unconfigured). Never hardcode vendor URLs or keys.

## 3. Monorepo File Architecture
```text
Codemon/
├── .github/workflows/ci.yml
├── README.md
├── AGENTS.md
├── DESIGN.md
├── PRODUCT.md
├── .env.example
├── .gitignore
├── docker-compose.yml
├── sandbox/Dockerfile
├── backend/
│   ├── requirements.txt
│   ├── requirements-tts.txt
│   ├── requirements-dev.txt
│   ├── pyproject.toml
│   ├── alembic/
│   ├── content/tracks/core-systems/   # 22 concepts, 100 exercises, 110 Arena challenges
│   ├── scripts/                       # Optional LeetCode DSA importer
│   ├── app/
│   │   ├── main.py                    # FastAPI app, lifespan, prod guards, CORS, JSON errors
│   │   ├── core/                      # config, database, redis, security, rate_limit
│   │   ├── models/                    # SQLAlchemy ORM models
│   │   ├── schemas/                   # Pydantic DTOs
│   │   ├── services/                  # Pure BKT, PromptCompiler, Sandbox, TCG, DSA & Guest cleanup
│   │   └── api/v1/                    # Auth, Analytics, Arena, Battle, Cognitive, Mentor, Profile, Review, SkillTree, Workspace
│   └── tests/                         # Isolated codemon_test Pytest suite
└── frontend/
    ├── package.json
    └── src/
        ├── app/                       # 10 App Router routes (/, /landing, /login, /studio, /skill-tree, /workspace/[slug], /arena, /analytics, /profile)
        ├── components/                # Auth, Studio, Workspace, Skill Tree, Arena, Motion UI
        ├── store/                     # Zustand stores
        ├── lib/                       # Typed API client (`api.ts`) & auth storage helpers
        └── types/                     # Shared TypeScript interfaces
```

## 4. Core Backend & Cognitive Invariants
- **Auth & Ownership:** All non-public endpoints enforce `require_authenticated_user` (JWT Bearer token or `codemon_session` HTTP-only cookie) and verify caller identity (`403` on cross-user access). Production refuses startup on default/weak `SECRET_KEY` or `SANDBOX_MODE="mock"`.
- **BKT Parameter Calibration & Minimum Evidence:** Default BKT priors (`p_l0=0.25`, `p_t=0.08`, `p_g=0.15`, `p_s=0.10`). A concept node reaches `MASTERED` only when `p_mastery >= mastery_threshold` (`0.80`) AND `valid_attempts_count >= 4`. Hint-assisted passes and duplicate resubmissions receive discounted BKT weight (`0.25x` delta). Daily Review items are strictly single-attempt.
- **Pure Services Rule:** Domain services in `/backend/app/services/` accept plain Python dataclasses/primitives without SQLAlchemy ORM coupling where practical.
- **XML Injection & Line-Numbering Safety:** Truncate (`code` max 150 lines / 6,000 chars; `stderr` max 40 lines / 2,000 chars), number lines `1 | `, and XML-escape untrusted code/stderr before interpolating into XML prompts.
- **Streaming DB Lifecycle:** Never hold an open request-scoped DB session across an async LLM streaming generator. Persist logs using `async_session_factory()` after streaming finishes.
- **Sandbox Isolation & Zero-Lock Execution:** Ephemeral rootless containers (`--network=none --cap-drop=ALL --security-opt=no-new-privileges --user 1000:1000 --pull=never --read-only`), executing before opening short DB write transactions. Hidden test cases (`is_hidden=True`) never expose `stdin`, `actual_stdout`, `expected_stdout`, or `stderr` in API responses.
