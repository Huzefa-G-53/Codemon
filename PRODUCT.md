# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

CS students and self-taught programmers mastering C17, C++17/20, Java, and Python fundamentals—along with algorithmic data structures, recursion, graphs, dynamic programming, and manual memory—who want structured mental-model instruction and Socratic debugging guidance rather than generic AI code generation.

## Product Purpose

Codemon helps learners build durable programming mastery—especially in manual memory, pointers, and algorithmic reasoning—by pairing deterministic cognitive modeling with an interactive coding studio, dependency skill tree, daily decay review, and competitive duel arena.

## Positioning

- **Decoupled Cognitive Orchestration:** The LLM is strictly a rendering engine, not the pedagogical brain. A deterministic FastAPI backend tracks concept-level mastery via Bayesian Knowledge Tracing (BKT), classifies compiler/runtime errors, and compiles learner state into structured XML prompts.
- **Two-Stage Learn-First Studio then Socratic Practice IDE:** Learners build intuition in `Learn Topic` (interactive memory diagrams, coordinated lesson beats, offline lecture markdown, optional neural voice TTS, and scratchpad execution/tracing) before switching to `Practice Problems` (Socratic Coach mode that guards solutions).
- **BKT-Powered FIFA Concept Cards, Boss Raids, Bug Hunt, 1v1 Duels & DSA Arena:** Concept mastery and telemetry dynamically compute FIFA-style OVR ratings (`40–99`), rarity tiers (`BRONZE`–`FOIL`), and 6 sub-stats (`LOG`, `MEM`, `SYN`, `DBG`, `TRC`, `PWR`) for solo boss raids (separate from ranked Elo), Bug Hunt adversarial code-review practice ("Break the AI's Code" with ASan/UBSan probing and `code-review` M-Elo/FSRS tracking), authenticated 1v1 friend rooms, ranked matchmaking, and optional 250-problem DSA practice.

## Operating Context

- Local-first web study studio running Next.js 16 (`localhost:3000`), FastAPI (`127.0.0.1:8000`), PostgreSQL 16, Redis 7, and rootless Docker execution containers (`codemon-sandbox:latest`) via `docker-compose.yml`.
- LLM calls routed lazily through an OpenAI-compatible gateway configured via `OMNIROUTE_BASE_URL` and `OMNIROUTE_API_KEY` in `.env` (graceful HTTP `503` + inline retry UX when offline).

## Capabilities and Constraints

- **Languages:** Python, C17 (`gcc -O1 -std=c17`), C++20 (`g++ -O1 -std=c++20`), and Java (`openjdk-17`), with multi-language execution and step tracing.
- **BKT Mastery Gate:** Default priors `p_l0=0.25`, `p_t=0.08`, `p_g=0.15`, `p_s=0.10`. Reaching `MASTERED` requires `p_mastery >= 0.80` and `valid_attempts_count >= 4`; hint-assisted and repeat submissions receive `0.25x` BKT weight.
- **Sandbox Security & Auth Isolation:** Untrusted code runs in ephemeral rootless Docker containers (`--network=none --cap-drop=ALL --read-only`), never on the host. Hidden test cases mask `stdin`/`stdout`/`stderr`. API routes require authenticated JWT/cookie sessions and sliding-window rate limits.

## Evidence on Hand

- 22 seeded concepts with 31 prerequisite edges, 100 curriculum exercises, and 110 Arena code-patch challenges (`>= 5` challenges/concept, `>= 3` verified test cases each), plus an optional 250-problem C++17/Python DSA SQLite bank.
- Automated backend pytest suite (`218+` tests across isolated `codemon_test` DB) and frontend typecheck/lint/unit/build checks (`10` App Router routes).
