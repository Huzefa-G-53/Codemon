# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

CS students and self-taught programmers mastering C17 and Python fundamentals (variables, call stack frames, contiguous arrays, pointers/dereferencing, recursion, and singly linked lists) who want structured mental-model instruction and Socratic debugging guidance rather than generic AI code generation.

## Product Purpose

Codemon helps learners build durable programming mastery—especially in manual memory, pointers, and algorithmic reasoning—by pairing deterministic cognitive modeling with an interactive coding studio, dependency skill tree, and competitive duel arena.

## Positioning

- **Decoupled Cognitive Orchestration:** The LLM is strictly a rendering engine, not the pedagogical brain. A deterministic Python FastAPI backend tracks concept-level mastery via Bayesian Knowledge Tracing (BKT), parses compiler/runtime errors into an Error Taxonomy Vector, and compiles structured learner state into dynamic XML system prompts.
- **Two-Stage Learn-First Studio then Socratic Practice IDE:** Learners first build intuition in `Learn Topic` (interactive memory diagrams, lecture video PiP, full-height scratchpad IDE, and 5-section Teach-mode lessons) before switching to `Practice Problems` (Socratic Coach mode that refuses to spoil Q1/Q2 solutions).
- **BKT-Powered FIFA Concept Cards & 1v1 Boss/Friend Duels:** Concept mastery and error-taxonomy history dynamically compute FIFA-style OVR ratings (`40–99`), rarity tiers (`BRONZE`–`FOIL`), and 6 sub-stats (`LOG`, `MEM`, `SYN`, `DBG`, `TRC`, `PWR`) for solo boss raids and 1v1 friend room duels.

## Operating Context

- Local-first desktop/web study studio running Next.js (`localhost:3000`), FastAPI (`127.0.0.1:8000`), PostgreSQL 16, Redis 7, and rootless Docker execution containers (`codemon-sandbox:latest`) via `docker-compose.yml`.
- LLM calls routed through an OpenAI-compatible gateway configured via `OMNIROUTE_BASE_URL` and `OMNIROUTE_API_KEY` in `.env`.

## Capabilities and Constraints

- **Languages:** C17 (`gcc -O1 -std=c17`) and Python.
- **BKT Mastery Gate:** Default priors `p_l0=0.25`, `p_t=0.08`, `p_g=0.15`, `p_s=0.10`. A concept requires both `p_mastery >= 0.80` and `valid_attempts_count >= 4` to reach `MASTERED`. Hint-assisted passes and repeat-question passes receive discounted BKT weight (`0.25x` delta).
- **Sandbox Security & Isolation:** All untrusted code runs in ephemeral rootless Docker containers (`--network=none --cap-drop=ALL --read-only`), never on the host. Hidden test cases (`is_hidden=True`) never expose `stdin`, `expected_stdout`, `actual_stdout`, or `stderr` in API responses.
- **Pure Services Rule:** Business logic in `/backend/app/services/` accepts plain Python dataclasses/primitives without SQLAlchemy ORM coupling.

## Brand Commitments

- **Name:** Codemon
- **Visual System:** Computational Atelier aesthetic (Warm Studio Paper `#F7F6F2`, Crisp Card Stock `#FFFFFF`, Carbon Ink `#141518`, Compiler Vermilion `#E04F33`, Blueprint Cobalt `#1D4ED8`, Forest Green `#15803D`, and Carbon Syntax Islands `#16181D` reserved exclusively for code editors, consoles, and code blocks).

## Evidence on Hand

- 6 seeded C17/Python concepts with verified reference solutions and hidden/visible test cases (`backend/app/seed.py`).
- 55 passing backend unit and integration tests (`backend/tests/`), including BKT, Docker sandbox, Teach-mode, Skill Tree DAG, and PvP/Boss Battle tests.
- Live 4-route Next.js frontend: Studio (`/`), Skill Tree (`/skill-tree`), Learning Workspace (`/workspace/[slug]`), and Boss & Friend Duel Arena (`/arena`).

## Product Principles

1. **Pedagogy Before Generation:** Deterministic cognitive state (BKT + error taxonomy + open doubts) always drives prompt compilation before invoking an LLM.
2. **Earn Mastery With Evidence:** Never inflate mastery on hints, repeat submissions, or unverified runs; require isolated sandbox verification.
3. **Calm Studio, Dark Code Islands:** Keep reading, telemetry, and navigation on daylight editorial paper; reserve dark syntax surfaces strictly for writing and inspecting code.
4. **Tactile & Kinetic Feedback:** Use physical keycap borders, animated telemetry gauges, and interactive memory traces so abstract runtime mechanics feel tangible.
