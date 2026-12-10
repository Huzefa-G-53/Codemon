"""End-to-end verification tests for Arena DSA Practice (250 bank, C++17 default, Elo/BKT/Telemetry)."""

from __future__ import annotations

import sqlite3
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.cognitive import (
    ArenaDsaAttempt,
    AttemptLog,
    LearnerBktState,
    LearnerDiagnosticEvent,
    UserSkillState,
)
from app.models.concept import ConceptNode
from app.models.user import User
from app.schemas.cognitive import MentorChatRequest, SpeechScriptRequest
from app.services.battle_engine import select_challenge_for_concept
from app.services.dsa_bank import DSA_BANK_DB_PATH
from tests.conftest import auth_headers

_needs_dsa_bank = pytest.mark.skipif(
    not DSA_BANK_DB_PATH.exists(),
    reason="Optional dsa_bank.sqlite not installed",
)


@_needs_dsa_bank
def test_dsa_sqlite_bank_counts_and_cpp_signatures() -> None:
    assert DSA_BANK_DB_PATH.exists(), f"Missing {DSA_BANK_DB_PATH}"
    conn = sqlite3.connect(str(DSA_BANK_DB_PATH))
    try:
        rows = conn.execute(
            "SELECT slug, difficulty, cpp_starter_code, signature_meta FROM dsa_problems"
        ).fetchall()
        assert len(rows) == 250
        counts: dict[str, int] = {"easy": 0, "medium": 0, "hard": 0}
        for slug, diff, cpp_code, sig_meta in rows:
            assert diff in counts
            counts[diff] += 1
            assert "class Solution" in cpp_code, f"{slug} missing C++ class Solution"
            assert '"method_name"' in sig_meta, f"{slug} missing signature_meta"
        assert counts == {"easy": 100, "medium": 100, "hard": 50}
    finally:
        conn.close()


def test_cpp_default_language_in_schemas_and_battle() -> None:
    uid = uuid4()
    mentor_req = MentorChatRequest(
        user_id=uid,
        concept_slug="variables-control-flow",
        message="Explain loops",
    )
    assert mentor_req.language == "cpp"

    speech_req = SpeechScriptRequest(
        concept_slug="variables-control-flow",
        user_message="Explain loops",
    )
    assert speech_req.language == "cpp"

    ch = select_challenge_for_concept("variables-control-flow", [])
    assert ch.language == "cpp"


@_needs_dsa_bank
@pytest.mark.asyncio
async def test_arena_dsa_list_detail_run_submit_cpp_and_python_telemetry() -> None:
    engine = create_async_engine(settings.DATABASE_URL)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    user_id = uuid4()
    uname = f"dsa_test_{uuid4().hex[:8]}"
    async with session_factory() as db:
        existing_slugs = set((await db.execute(select(ConceptNode.slug))).scalars().all())
        required_concepts = [
            ("variables-control-flow", "Variables, Loops & Control Flow", 1, "foundational_logic"),
            ("pointers-references", "Pointers, Addresses & Dereferencing", 2, "memory_and_pointers"),
            ("arrays-memory-layout", "Arrays, Indexing & Contiguous Memory", 2, "memory_and_pointers"),
            ("hash-maps-and-sets", "Hash Maps, Sets & Frequency Lookup", 2, "pointer_data_structures"),
            ("stacks-queues", "Stacks, Queues & Monotonic Patterns", 2, "pointer_data_structures"),
            ("recursion-base-cases", "Recursion, Call Stack & Base Cases", 2, "recursive_abstraction"),
        ]
        for slug, title, tier, ctype in required_concepts:
            if slug not in existing_slugs:
                db.add(
                    ConceptNode(
                        slug=slug,
                        title=title,
                        description=title,
                        difficulty_tier=tier,
                        concept_type=ctype,
                    )
                )
        db.add(User(id=user_id, username=uname, email=f"{uname}@example.com", elo_rating=1000))
        await db.commit()

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=auth_headers(user_id),
        ) as client:
            # 1. List & paginate
            res_list = await client.get(
                "/api/v1/arena/dsa/problems",
                params={"difficulty": "easy", "page": 1, "page_size": 10, "user_id": str(user_id)},
            )
            assert res_list.status_code == 200
            list_body = res_list.json()
            assert list_body["total"] == 100
            assert list_body["counts_by_difficulty"] == {
                "all": 250,
                "easy": 100,
                "medium": 100,
                "hard": 50,
            }
            assert len(list_body["items"]) == 10
            assert list_body["items"][0]["slug"] == "two-sum"

            # 2. Detail before solve: no reference_solution leaked, explanation is None, default cpp
            res_det = await client.get(
                "/api/v1/arena/dsa/problems/two-sum",
                params={"user_id": str(user_id)},
            )
            assert res_det.status_code == 200
            det = res_det.json()
            assert det["default_language"] == "cpp"
            assert "cpp" in det["starter_code_by_language"]
            assert "python" in det["starter_code_by_language"]
            assert "reference_solution" not in det
            assert det["explanation"] is None
            assert det["solved"] is False

            # 3. Compile Error in C++17
            res_ce = await client.post(
                "/api/v1/arena/dsa/problems/two-sum/submit",
                json={
                    "user_id": str(user_id),
                    "code": "class Solution { public: vector<int> twoSum(vector<int>& nums, int target) { broken_syntax } };",
                },
            )
            assert res_ce.status_code == 200
            ce_body = res_ce.json()
            assert ce_body["verdict"] == "Compile Error"
            assert ce_body["passed"] is False
            assert ce_body["error_tag"] == "compile_error"
            assert ce_body["xp_awarded"] == 0

            # 4. Wrong Answer in C++17
            res_wa = await client.post(
                "/api/v1/arena/dsa/problems/two-sum/submit",
                json={
                    "user_id": str(user_id),
                    "code": "class Solution { public: vector<int> twoSum(vector<int>& nums, int target) { return {0, 0}; } };",
                },
            )
            assert res_wa.status_code == 200
            wa_body = res_wa.json()
            assert wa_body["verdict"] == "Wrong Answer"
            assert wa_body["passed"] is False
            assert wa_body["error_tag"] == "logic_mismatch"
            assert wa_body["failing_detail"]

            # 5. Run sample cases in C++17 (default language omitted -> cpp) with cout stdout capture
            valid_cpp_two_sum = (
                "class Solution {\n"
                "public:\n"
                "    vector<int> twoSum(vector<int>& nums, int target) {\n"
                "        unordered_map<int, int> seen;\n"
                "        for (int i = 0; i < (int)nums.size(); ++i) {\n"
                "            int need = target - nums[i];\n"
                "            if (seen.count(need)) {\n"
                '                cout << "matched " << i << "\\n";\n'
                "                return {seen[need], i};\n"
                "            }\n"
                "            seen[nums[i]] = i;\n"
                "        }\n"
                "        return {};\n"
                "    }\n"
                "};\n"
            )
            res_run = await client.post(
                "/api/v1/arena/dsa/problems/two-sum/run",
                json={"code": valid_cpp_two_sum},
            )
            assert res_run.status_code == 200
            run_body = res_run.json()
            assert run_body["all_passed"] is True
            assert len(run_body["cases"]) == 3
            assert all(c["passed"] for c in run_body["cases"])
            assert "matched" in run_body["cases"][0]["stdout"]

            # 6. First Accepted C++17 submit -> XP + Elo + Primary & Code-Detected Concept Cards
            res_acc = await client.post(
                "/api/v1/arena/dsa/problems/two-sum/submit",
                json={"user_id": str(user_id), "code": valid_cpp_two_sum},
            )
            assert res_acc.status_code == 200
            acc = res_acc.json()
            assert acc["verdict"] == "Accepted"
            assert acc["passed"] is True
            assert acc["tests_passed"] == acc["tests_total"] > 10
            assert acc["xp_awarded"] == 50
            assert acc["elo_delta"] > 0
            roles = {(c["slug"], c["role"]): c for c in acc["updated_concept_cards"]}
            assert ("arrays-memory-layout", "primary") in roles
            assert ("hash-maps-and-sets", "primary") in roles
            assert ("variables-control-flow", "detected_in_code") in roles
            assert roles[("variables-control-flow", "detected_in_code")]["delta"] > 0
            assert acc["explanation"] is not None

            # 7. Repeat Accepted submit -> anti-farming 0 XP & 0 Elo delta
            res_repeat = await client.post(
                "/api/v1/arena/dsa/problems/two-sum/submit",
                json={"user_id": str(user_id), "language": "cpp", "code": valid_cpp_two_sum},
            )
            assert res_repeat.status_code == 200
            rep = res_repeat.json()
            assert rep["passed"] is True
            assert rep["xp_awarded"] == 0
            assert rep["elo_delta"] == 0

            # 8. Second C++17 problem (valid-parentheses)
            valid_cpp_parens = (
                "class Solution {\n"
                "public:\n"
                "    bool isValid(string s) {\n"
                "        stack<char> st;\n"
                "        for (char ch : s) {\n"
                "            if (ch == '(' || ch == '[' || ch == '{') st.push(ch);\n"
                "            else {\n"
                "                if (st.empty()) return false;\n"
                "                char t = st.top(); st.pop();\n"
                "                if ((ch == ')' && t != '(') || (ch == ']' && t != '[') || (ch == '}' && t != '{')) return false;\n"
                "            }\n"
                "        }\n"
                "        return st.empty();\n"
                "    }\n"
                "};\n"
            )
            res_vp = await client.post(
                "/api/v1/arena/dsa/problems/valid-parentheses/submit",
                json={"user_id": str(user_id), "language": "cpp", "code": valid_cpp_parens},
            )
            assert res_vp.status_code == 200
            assert res_vp.json()["verdict"] == "Accepted"

            # 9. Python fallback submit on two-sum
            valid_py_two_sum = (
                "class Solution:\n"
                "    def twoSum(self, nums: List[int], target: int) -> List[int]:\n"
                "        seen = {}\n"
                "        for i, x in enumerate(nums):\n"
                "            if target - x in seen:\n"
                "                return [seen[target - x], i]\n"
                "            seen[x] = i\n"
                "        return []\n"
            )
            res_py = await client.post(
                "/api/v1/arena/dsa/problems/two-sum/submit",
                json={"user_id": str(user_id), "language": "python", "code": valid_py_two_sum},
            )
            assert res_py.status_code == 200
            assert res_py.json()["verdict"] == "Accepted"

        # 10. Confirm DB telemetry persisted: AttemptLog, ArenaDsaAttempt, LearnerBktState, UserSkillState, DiagnosticEvents
        async with session_factory() as check_db:
            att_rows = (
                await check_db.execute(
                    select(AttemptLog).where(AttemptLog.user_id == user_id)
                )
            ).scalars().all()
            dsa_rows = (
                await check_db.execute(
                    select(ArenaDsaAttempt).where(ArenaDsaAttempt.user_id == user_id)
                )
            ).scalars().all()
            diag_rows = (
                await check_db.execute(
                    select(LearnerDiagnosticEvent).where(
                        LearnerDiagnosticEvent.user_id == user_id,
                        LearnerDiagnosticEvent.source_mode == "arena_dsa",
                    )
                )
            ).scalars().all()
            skill_rows = (
                await check_db.execute(
                    select(UserSkillState).where(UserSkillState.user_id == user_id)
                )
            ).scalars().all()
            bkt_rows = (
                await check_db.execute(
                    select(LearnerBktState).where(LearnerBktState.user_id == user_id)
                )
            ).scalars().all()

            assert len(att_rows) == 6
            assert len(dsa_rows) == 6
            assert len(diag_rows) >= 6
            assert len(skill_rows) >= 2
            assert len(bkt_rows) >= 3
    finally:
        app.dependency_overrides.clear()
        async with session_factory() as cleanup_db:
            await cleanup_db.execute(delete(User).where(User.id == user_id))
            await cleanup_db.commit()
        await engine.dispose()
