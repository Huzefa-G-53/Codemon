from types import SimpleNamespace
import uuid

from httpx import ASGITransport, AsyncClient
import numpy as np
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.deps import get_current_user
from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.core.redis import get_redis
from app.main import app
from tests.conftest import auth_headers
from app.models.cognitive import MentorInteractionLog
from app.models.concept import ConceptNode, Question
from app.models.user import User
from app.services.bkt_engine import default_error_counts
from app.services.domain_types import ConceptSnapshot, LearnerStateSnapshot
from app.services.mentor_service import MentorLLMClient, SpokenSentenceStreamSplitter
from app.services.prompt_compiler import (
    compile_spoken_teacher_prompt,
    compile_whiteboard_prompt,
)
from app.services.tts_service import (
    PERSONA_NEURAL_VOICES,
    preprocess_kokoro_text,
    sanitize_tts_text,
)


class _OfflineRedis:
    def pipeline(self, transaction: bool = True):
        raise ConnectionError("offline")


def _sample_snapshots() -> tuple[ConceptSnapshot, LearnerStateSnapshot]:
    concept = ConceptSnapshot(
        slug="pointers-references",
        title="Pointers, Addresses & Dereferencing",
        description="Memory addresses, pointer arithmetic, and null safety",
        mastery_threshold=0.80,
        bkt_p_t=0.08,
        bkt_p_g=0.15,
        bkt_p_s=0.10,
    )
    state = LearnerStateSnapshot(
        p_mastery=0.35,
        error_taxonomy_counts=default_error_counts(),
        consecutive_failures=1,
        valid_attempts_count=2,
        preferred_pedagogy="analogy_first",
        last_strategy_used=None,
        last_strategy_helped=None,
        last_error_tag="null_deref",
    )
    return concept, state


def test_compile_spoken_teacher_prompt_all_four_personas_and_spoken_context() -> None:
    """compile_spoken_teacher_prompt produces distinct pure-speech styles; spoken_context injects into whiteboard."""
    concept, state = _sample_snapshots()
    expected_markers = {
        "systems_architect": ("Systems Architect", "cause-and-effect reasoning"),
        "study_buddy": ("Study Buddy", "collaborative programming peer"),
        "storyteller_prof": ("Storyteller Prof", "structural mental models"),
        "oversmart_rival": ("Over-Smart Rival", "dryly competitive peer"),
    }
    for persona, (style_name, phrase) in expected_markers.items():
        prompt = compile_spoken_teacher_prompt(
            concept=concept,
            state=state,
            language="c",
            code_snapshot="int *p = NULL;\n*p = 5;",
            stderr_snapshot="Segmentation fault",
            active_error_tag="null_deref",
            video_context=None,
            mode="teach",
            persona=persona,  # type: ignore[arg-type]
        )
        assert f'<spoken_persona id="{persona}" style="{style_name}">' in prompt
        assert phrase in prompt
        assert "STRICTLY FORBIDDEN: NO Markdown headers" in prompt
        assert "NO emojis" in prompt
        assert "Target 30-70 words" in prompt

    wb_prompt = compile_whiteboard_prompt(
        concept=concept,
        state=state,
        language="c",
        code_snapshot="int *p = NULL;",
        stderr_snapshot=None,
        active_error_tag=None,
        video_context=None,
        mode="coach",
        persona="systems_architect",
        spoken_context="We used the cafeteria tray stack analogy.",
    )
    assert "<recent_spoken_context" in wb_prompt
    assert "cafeteria tray stack analogy" in wb_prompt
    assert "<strict_guardrails>" in wb_prompt


def test_spoken_sentence_splitter_strips_code_hex_and_emojis() -> None:
    """SpokenSentenceStreamSplitter strips accidental code/hex/emojis and emits clean sentences."""
    splitter = SpokenSentenceStreamSplitter()
    chunks = [
        "Wait—pause right here... 🚀 ",
        "Glance at the middle block on your screen! ",
        "```c\nint leaked = 1;\n``` ",
        "Never read 0x7fff1234 out loud. What happens next?",
    ]
    emitted: list[str] = []
    for ch in chunks:
        emitted.extend(splitter.feed(ch))
    emitted.extend(splitter.flush())

    joined = " ".join(emitted)
    assert len(emitted) >= 3
    assert "```" not in joined
    assert "int leaked" not in joined
    assert "0x7fff1234" not in joined
    assert "🚀" not in joined
    assert "that memory address" in joined
    assert "What happens next?" in joined


@pytest.mark.asyncio
async def test_speech_script_endpoint_is_ephemeral_and_enforces_coach_guardrail() -> None:
    """POST /api/v1/mentor/speech-script returns clean sentences, guards coach leaks, and inserts zero DB logs."""
    base, _, _ = settings.DATABASE_URL.rpartition("/")
    engine = create_async_engine(f"{base}/codemon_test", poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    user_id = uuid.uuid4()
    concept_id = uuid.uuid4()
    ref_py = "def double_val(n):\n    if n < 0:\n        n = -n\n    return n * 2\n"

    async with session_factory() as db:
        db.add(User(id=user_id, username="speech_tester", email="speech@test.dev"))
        db.add(
            ConceptNode(
                id=concept_id,
                slug="variables-control-flow",
                title="Variables & Control Flow",
                description="Basics",
                difficulty_tier=1,
                concept_type="foundational_logic",
            )
        )
        db.add(
            Question(
                id="vars-q1",
                concept_node_id=concept_id,
                title="Double Absolute",
                difficulty=1,
                supported_languages=["python"],
                prompt_markdown="Double and take abs.",
                starter_code_json={"python": "def double_val(n):\n    pass\n"},
                reference_solution_json={"python": ref_py},
                test_cases_json=[{"stdin": "-3\n", "expected_stdout": "6\n", "is_hidden": False}],
            )
        )
        await db.commit()

    class _FakeSpeechClient:
        def __init__(self, reply_text: str) -> None:
            self.reply_text = reply_text

        async def complete_spoken_script(self, **kwargs) -> str:
            return self.reply_text

    async def override_get_db():
        async with session_factory() as session:
            yield session

    async def override_get_redis():
        yield _OfflineRedis()

    orig_client = getattr(app.state, "mentor_client", None)
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_redis] = override_get_redis

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
            headers=auth_headers(user_id),
        ) as client:
            # 1. Teach mode strips stray code/markdown and returns clean sentences
            app.state.mentor_client = _FakeSpeechClient(
                "Look—pause right here... ```python\nx = 1\n``` Glance at your editor! What changes next?"
            )
            teach_resp = await client.post(
                "/api/v1/mentor/speech-script",
                json={
                    "concept_slug": "variables-control-flow",
                    "stage": "learn",
                    "mode": "teach",
                    "persona": "storyteller_prof",
                    "user_message": "Explain control flow",
                    "editor_code": "x = 1\n",
                    "language": "python",
                    "user_id": str(user_id),
                },
            )
            assert teach_resp.status_code == 200, teach_resp.text
            tdata = teach_resp.json()
            assert tdata["persona"] == "storyteller_prof"
            assert len(tdata["sentences"]) >= 2
            assert "```" not in tdata["full_script"]
            assert "x = 1" not in tdata["full_script"]

            # 2. Coach mode enforces solution_guard.py so leaked code is redacted before returning
            app.state.mentor_client = _FakeSpeechClient(
                f"Here is the answer:\n```python\n{ref_py}```\nTry running it."
            )
            coach_resp = await client.post(
                "/api/v1/mentor/speech-script",
                json={
                    "concept_slug": "variables-control-flow",
                    "stage": "practice",
                    "mode": "coach",
                    "persona": "study_buddy",
                    "user_message": "Just give me the code",
                    "editor_code": "def double_val(n):\n    return n\n",
                    "language": "python",
                    "question_id": "vars-q1",
                    "user_id": str(user_id),
                },
            )
            assert coach_resp.status_code == 200, coach_resp.text
            cdata = coach_resp.json()
            assert "return n * 2" not in cdata["full_script"]
            assert "Guardrail" in cdata["full_script"] or len(cdata["sentences"]) >= 1

        # 3. Verify ZERO rows were persisted to MentorInteractionLog
        async with session_factory() as db:
            log_count = (
                await db.execute(select(func.count(MentorInteractionLog.id)))
            ).scalar_one()
            assert log_count == 0
    finally:
        app.dependency_overrides.clear()
        if orig_client is not None:
            app.state.mentor_client = orig_client
        await engine.dispose()


@pytest.mark.asyncio
async def test_mentor_tts_endpoint_returns_wav_for_locked_kokoro_voices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """POST /api/v1/mentor/tts returns valid RIFF audio/wav bytes for all 4 Pocket TTS persona voices."""
    assert sanitize_tts_text("   ... --- *** 🚀 ") == ""
    assert PERSONA_NEURAL_VOICES["systems_architect"].voice == "marius"
    assert PERSONA_NEURAL_VOICES["study_buddy"].voice == "cosette"
    assert PERSONA_NEURAL_VOICES["storyteller_prof"].voice == "fantine"
    assert PERSONA_NEURAL_VOICES["oversmart_rival"].voice == "javert"

    class _FakePocketModel:
        sample_rate = 24000

        def get_state_for_audio_prompt(self, voice_name: str):
            return {"voice": voice_name}

        def generate_audio(self, voice_state, text: str):
            t = np.linspace(0, 0.1, 2400, endpoint=False, dtype=np.float32)
            return np.sin(2 * np.pi * 440.0 * t).astype(np.float32)

    monkeypatch.setattr("app.services.tts_service._TTS_MODEL", _FakePocketModel())
    monkeypatch.setattr("app.services.tts_service._VOICE_STATES", {})

    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=uuid.uuid4(), username="tts_tester", is_guest=False
    )
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for persona in ("systems_architect", "study_buddy", "storyteller_prof", "oversmart_rival"):
                resp = await client.post(
                    "/api/v1/mentor/tts",
                    json={"text": "Wait—pause right here... look at line four.", "persona": persona},
                )
                assert resp.status_code == 200
                assert resp.headers["content-type"].startswith("audio/wav")
                assert resp.content[:4] == b"RIFF"
                assert resp.content[8:12] == b"WAVE"
                assert len(resp.content) > 1000
    finally:
        app.dependency_overrides.pop(get_current_user, None)
