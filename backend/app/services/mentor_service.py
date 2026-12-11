from collections.abc import AsyncGenerator
import asyncio
import json
import logging
import re
import time
from typing import Literal
from urllib.parse import urlparse

import httpx as httpx2
from openai import AsyncOpenAI
from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings
from app.schemas.lesson_beats import CoordinatedLessonPlan
from app.services.domain_types import MentorMode
from app.services.tts_service import normalize_code_for_speech, sanitize_tts_text

logger = logging.getLogger(__name__)

SPOKEN_SCRIPT_DELIMITER = "---SPOKEN_SCRIPT---"
_SPOKEN_DELIMITER_RE = re.compile(
    r"\*{0,2}\s*---\s*SPOKEN_SCRIPT\s*---\s*\*{0,2}",
    re.IGNORECASE,
)

_OPEN_SCREEN = "<screen>"
_CLOSE_SCREEN = "</screen>"
_OPEN_VOICE = "<voice>"
_CLOSE_VOICE = "</voice>"
_ALL_TAGS = (_OPEN_SCREEN, _CLOSE_SCREEN, _OPEN_VOICE, _CLOSE_VOICE)
_SENTENCE_BOUNDARY_RE = re.compile(r"(?:(?<!\.)[.!?](?!\.)(?=\s|$)|\n+)")


_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\uFE0F]+", flags=re.UNICODE
)


def _clean_voice_chunk(text: str) -> str:
    """Normalize C/C++/Python symbols to spoken English and strip stray markdown/code/emojis/XML."""
    return normalize_code_for_speech(text)


def validate_spoken_script(text: str) -> tuple[bool, str]:
    """Validate that spoken narration has >= 8 alphanumeric spoken chars and no unclosed code fences."""
    raw = (text or "").strip()
    if not raw:
        return False, "empty"
    if raw.count("```") % 2 != 0:
        return False, "unclosed_code_fence"
    stripped = re.sub(r"```[\s\S]*?```", " ", raw)
    stripped = normalize_code_for_speech(stripped)
    alnum_count = sum(1 for ch in stripped if ch.isalnum())
    if alnum_count < 8:
        return False, "insufficient_spoken_chars"
    return True, "ok"


def extract_or_synthesize_spoken_script(
    raw_output: str,
    visual_markdown: str,
    persona: str,
) -> tuple[str, str]:
    """Return (spoken_script, speech_source) in {'generated', 'fallback_extracted', 'unavailable'}."""
    _ = persona
    candidate = (raw_output or "").strip()
    if candidate:
        m = _SPOKEN_DELIMITER_RE.search(candidate)
        if m is not None:
            candidate = candidate[m.end() :].strip()
        if candidate:
            splitter = SpokenSentenceStreamSplitter()
            sents = splitter.feed(candidate) + splitter.flush()
            cleaned = " ".join(sents).strip()
            ok, _ = validate_spoken_script(cleaned)
            if ok:
                return cleaned, "generated"

    source_md = (visual_markdown or "").strip()
    if not source_md:
        return "", "unavailable"
    prose = re.sub(r"```[\s\S]*?```", " ", source_md)
    prose = re.sub(r"```[\s\S]*$", " ", prose)
    prose = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", prose)
    prose = re.sub(r"^\s*\|.*\|\s*$", " ", prose, flags=re.MULTILINE)
    prose = re.sub(r"^\s*#{1,6}\s+.*$", " ", prose, flags=re.MULTILINE)
    prose = re.sub(r"^\s*[-*+]\s+", "", prose, flags=re.MULTILINE)

    splitter = SpokenSentenceStreamSplitter()
    raw_sentences = splitter.feed(prose) + splitter.flush()
    picked: list[str] = []
    word_count = 0
    for sentence in raw_sentences:
        words = sentence.split()
        if not words:
            continue
        if picked and (len(picked) >= 4 or word_count + len(words) > 75):
            break
        picked.append(sentence)
        word_count += len(words)
        if len(picked) >= 4 or word_count >= 75:
            break
    fallback_text = " ".join(picked).strip()
    if not fallback_text:
        fallback_clean = normalize_code_for_speech(re.sub(r"```[\s\S]*?```", " ", source_md))
        fallback_text = " ".join(fallback_clean.split()[:75]).strip()
    ok, _ = validate_spoken_script(fallback_text)
    if ok:
        return fallback_text, "fallback_extracted"
    return "", "unavailable"


class DualOutputStreamSplitter:
    """Buffers a 32-char tail while streaming visual tokens to split out ---SPOKEN_SCRIPT--- cleanly."""

    _HOLD_CHARS = 32

    def __init__(self, delimiter: str = SPOKEN_SCRIPT_DELIMITER) -> None:
        self._delimiter = delimiter
        self._buf = ""
        self._in_spoken = False
        self._spoken_parts: list[str] = []

    def _find_delimiter(self, text: str) -> tuple[int, int] | None:
        idx = text.find(self._delimiter)
        if idx != -1:
            return idx, idx + len(self._delimiter)
        m = _SPOKEN_DELIMITER_RE.search(text)
        if m is not None:
            return m.start(), m.end()
        return None

    def feed(self, chunk: str) -> list[str]:
        if not chunk:
            return []
        if self._in_spoken:
            self._spoken_parts.append(chunk)
            return []

        self._buf += chunk
        found = self._find_delimiter(self._buf)
        if found is not None:
            start, end = found
            visual_before = self._buf[:start].rstrip("\r\n")
            after = self._buf[end:].lstrip("\r\n")
            self._buf = ""
            self._in_spoken = True
            if after:
                self._spoken_parts.append(after)
            return [visual_before] if visual_before else []

        safe_end = len(self._buf) - self._HOLD_CHARS
        if safe_end > 0:
            emit = self._buf[:safe_end]
            self._buf = self._buf[safe_end:]
            return [emit]
        return []

    def flush(self) -> tuple[list[str], str]:
        if self._in_spoken:
            return [], "".join(self._spoken_parts).strip()
        tail = self._buf
        self._buf = ""
        if not tail:
            return [], ""
        found = self._find_delimiter(tail)
        if found is not None:
            start, end = found
            visual_before = tail[:start].rstrip("\r\n")
            after = tail[end:].strip()
            self._in_spoken = True
            if after:
                self._spoken_parts.append(after)
            return ([visual_before] if visual_before else []), "".join(self._spoken_parts).strip()
        return [tail], ""


_MENTOR_TURN_OPEN = "<MENTOR_TURN_JSON>"
_MENTOR_TURN_CLOSE = "</MENTOR_TURN_JSON>"
_LESSON_BEATS_OPEN = "<LESSON_BEATS_JSON>"
_LESSON_BEATS_CLOSE = "</LESSON_BEATS_JSON>"


def _strip_json_code_fences(raw: str) -> str:
    s = (raw or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```\s*$", "", s)
    return s.strip()


def _escape_raw_newlines_in_json_strings(raw: str) -> str:
    """Repair unescaped newlines/tabs inside JSON string literals (common in model code blocks)."""
    out: list[str] = []
    in_string = False
    escape = False
    for ch in raw:
        if escape:
            out.append(ch)
            escape = False
            continue
        if ch == "\\" and in_string:
            out.append(ch)
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            out.append(ch)
            continue
        if in_string:
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                continue
            if ch == "\t":
                out.append("\\t")
                continue
        out.append(ch)
    return "".join(out)


def _remove_trailing_json_commas(raw: str) -> str:
    """Remove trailing commas before '}' or ']' outside JSON string literals."""
    out: list[str] = []
    in_string = False
    escape = False
    n = len(raw)
    i = 0
    while i < n:
        ch = raw[i]
        if escape:
            out.append(ch)
            escape = False
            i += 1
            continue
        if ch == "\\" and in_string:
            out.append(ch)
            escape = True
            i += 1
            continue
        if ch == '"':
            in_string = not in_string
            out.append(ch)
            i += 1
            continue
        if not in_string and ch == ",":
            j = i + 1
            while j < n and raw[j] in " \t\r\n":
                j += 1
            if j < n and raw[j] in ("}", "]"):
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def parse_coordinated_lesson_plan(
    raw_text: str,
) -> tuple[CoordinatedLessonPlan | None, Literal["coordinated_beats", "repaired_beats", "fallback_markdown"], str | None]:
    """Parse <LESSON_BEATS_JSON> (or balanced JSON object) with a deterministic repair pass."""
    text = (raw_text or "").strip()
    if not text:
        return None, "fallback_markdown", "Empty LLM response"

    candidate = text
    open_idx = text.find(_LESSON_BEATS_OPEN)
    if open_idx != -1:
        after_open = text[open_idx + len(_LESSON_BEATS_OPEN) :]
        close_idx = after_open.find(_LESSON_BEATS_CLOSE)
        candidate = after_open[:close_idx] if close_idx != -1 else after_open

    candidate = _strip_json_code_fences(candidate)
    balanced = _extract_balanced_json_object(candidate)
    if balanced is not None:
        candidate = balanced[0]
    else:
        brace_start = candidate.find("{")
        if brace_start != -1:
            sub_balanced = _extract_balanced_json_object(candidate[brace_start:])
            if sub_balanced is not None:
                candidate = sub_balanced[0]

    # Pass 1: strict parse
    try:
        plan = CoordinatedLessonPlan.model_validate(json.loads(candidate))
        return plan, "coordinated_beats", None
    except Exception as first_exc:
        # Pass 2: deterministic local repair (fences, raw newlines in code, trailing commas)
        repaired = _remove_trailing_json_commas(
            _escape_raw_newlines_in_json_strings(_strip_json_code_fences(candidate))
        )
        try:
            plan = CoordinatedLessonPlan.model_validate(json.loads(repaired))
            return plan, "repaired_beats", None
        except Exception as repair_exc:
            err_msg = f"Initial: {first_exc}; Repair: {repair_exc}"
            logger.warning("CoordinatedLessonPlan parse failed (%s)", err_msg)
            return None, "fallback_markdown", err_msg


class MentorTurnEnvelope(BaseModel):
    """Strict schema for the leading Speech-First JSON envelope emitted before visual Markdown."""

    turn_type: Literal[
        "micro_ack",
        "coach_nudge",
        "concept_beat",
        "deep_dive_beat",
        "celebration",
        "correction",
    ] = "concept_beat"
    spoken_text: str = Field(..., min_length=1, max_length=1800)
    emotion: Literal[
        "neutral",
        "curious",
        "encouraging",
        "reassuring",
        "patient",
        "excited",
        "playfully_impressed",
    ] = "encouraging"
    pace: Literal["slightly_slow", "natural", "energetic"] = "natural"
    visual_needed: bool = True
    await_student_response: bool = False
    referenced_lines: list[int] = Field(default_factory=list)
    suggested_replies: list[str] = Field(default_factory=list)

    @field_validator("turn_type", mode="before")
    @classmethod
    def _coerce_turn_type(cls, v: object) -> str:
        allowed = {
            "micro_ack",
            "coach_nudge",
            "concept_beat",
            "deep_dive_beat",
            "celebration",
            "correction",
        }
        s = str(v or "concept_beat").strip().lower()
        return s if s in allowed else "concept_beat"

    @field_validator("emotion", mode="before")
    @classmethod
    def _coerce_emotion(cls, v: object) -> str:
        allowed = {
            "neutral",
            "curious",
            "encouraging",
            "reassuring",
            "patient",
            "excited",
            "playfully_impressed",
        }
        s = str(v or "encouraging").strip().lower()
        return s if s in allowed else "encouraging"

    @field_validator("pace", mode="before")
    @classmethod
    def _coerce_pace(cls, v: object) -> str:
        allowed = {"slightly_slow", "natural", "energetic"}
        s = str(v or "natural").strip().lower()
        return s if s in allowed else "natural"

    @field_validator("referenced_lines", mode="before")
    @classmethod
    def _coerce_lines(cls, v: object) -> list[int]:
        if not isinstance(v, list):
            return []
        out: list[int] = []
        for item in v:
            try:
                out.append(int(item))
            except (TypeError, ValueError):
                continue
        return out

    @field_validator("suggested_replies", mode="before")
    @classmethod
    def _coerce_replies(cls, v: object) -> list[str]:
        if not isinstance(v, list):
            return []
        return [str(x).strip()[:80] for x in v if str(x).strip()][:3]


def _extract_balanced_json_object(buf: str) -> tuple[str, str] | None:
    """If buf starts with whitespace + '{', return (json_str, trailing_str) when balanced, else None."""
    stripped = buf.lstrip()
    if not stripped.startswith("{"):
        return None
    depth = 0
    in_string = False
    escape = False
    for idx, ch in enumerate(stripped):
        if escape:
            escape = False
            continue
        if ch == "\\" and in_string:
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return stripped[: idx + 1], stripped[idx + 1 :]
    return None


class SpeechFirstStreamParser:
    """Single-pass streaming parser: extracts leading <MENTOR_TURN_JSON> or {...} envelope, then yields raw Markdown."""

    _MAX_HEADER_PROBE_CHARS = 600

    def __init__(self) -> None:
        self._buf = ""
        self.mode: Literal["probing", "structured", "fallback_markdown"] = "probing"
        self.envelope: MentorTurnEnvelope | None = None

    def feed(self, chunk: str) -> tuple[MentorTurnEnvelope | None, list[str]]:
        """Feed an LLM delta. Returns (newly_parsed_envelope_if_just_resolved, visual_markdown_chunks)."""
        if not chunk:
            return None, []

        if self.mode == "structured":
            if self.envelope and not self.envelope.visual_needed:
                return None, []
            return None, [chunk]

        if self.mode == "fallback_markdown":
            return None, [chunk]

        self._buf += chunk
        stripped = self._buf.lstrip()
        if not stripped:
            return None, []

        # 1. Explicit <MENTOR_TURN_JSON>...</MENTOR_TURN_JSON>
        if stripped.startswith(_MENTOR_TURN_OPEN):
            close_idx = stripped.find(_MENTOR_TURN_CLOSE)
            if close_idx == -1:
                if len(stripped) > 2600:
                    self.mode = "fallback_markdown"
                    out = self._buf
                    self._buf = ""
                    return None, [out]
                return None, []
            raw_json = stripped[len(_MENTOR_TURN_OPEN) : close_idx].strip()
            tail = stripped[close_idx + len(_MENTOR_TURN_CLOSE) :].lstrip("\r\n")
            return self._try_commit_json(raw_json, tail)

        # Still could be a partial prefix of <MENTOR_TURN_JSON>
        if len(stripped) < len(_MENTOR_TURN_OPEN) and _MENTOR_TURN_OPEN.startswith(stripped):
            return None, []

        # 2. Bare leading balanced {...} JSON object (if model omitted wrapper tag)
        if stripped.startswith("{"):
            balanced = _extract_balanced_json_object(stripped)
            if balanced is None:
                if len(stripped) > 2400:
                    self.mode = "fallback_markdown"
                    out = self._buf
                    self._buf = ""
                    return None, [out]
                return None, []
            raw_json, tail = balanced
            return self._try_commit_json(raw_json, tail.lstrip("\r\n"))

        # 3. Neither <MENTOR_TURN_JSON> nor '{' -> plain Markdown fallback
        if len(stripped) >= 4 or (len(self._buf) >= self._MAX_HEADER_PROBE_CHARS):
            self.mode = "fallback_markdown"
            out = self._buf
            self._buf = ""
            return None, [out]
        return None, []

    def _try_commit_json(
        self, raw_json: str, tail: str
    ) -> tuple[MentorTurnEnvelope | None, list[str]]:
        try:
            parsed = json.loads(raw_json)
            env = MentorTurnEnvelope.model_validate(parsed)
        except Exception:
            self.mode = "fallback_markdown"
            out = self._buf
            self._buf = ""
            return None, [out]

        self.envelope = env
        self.mode = "structured"
        self._buf = ""
        if not env.visual_needed:
            return env, []
        return env, ([tail] if tail else [])

    def flush(self) -> tuple[MentorTurnEnvelope | None, list[str]]:
        if self.mode == "probing" and self._buf:
            stripped = self._buf.lstrip()
            if stripped.startswith("{"):
                balanced = _extract_balanced_json_object(stripped)
                if balanced is not None:
                    raw_json, tail = balanced
                    env, vis = self._try_commit_json(raw_json, tail.lstrip("\r\n"))
                    if env is not None:
                        return env, vis
            self.mode = "fallback_markdown"
            out = self._buf
            self._buf = ""
            return None, [out]
        self._buf = ""
        return None, []


class SpokenSentenceStreamSplitter:
    """Incremental sentence splitter + code/markdown sanitizer for the Spoken Teacher channel."""

    def __init__(self) -> None:
        self._buf = ""

    def feed(self, chunk: str) -> list[str]:
        if not chunk:
            return []
        self._buf += chunk
        return self._drain(final=False)

    def flush(self) -> list[str]:
        return self._drain(final=True)

    def _drain(self, *, final: bool) -> list[str]:
        if not self._buf:
            return []
        if not final and self._buf.count("```") % 2 == 1:
            return []
        self._buf = re.sub(r"```[\s\S]*?```", " ", self._buf)
        if final:
            self._buf = re.sub(r"```[\s\S]*$", " ", self._buf)

        out: list[str] = []
        cursor = 0
        for match in _SENTENCE_BOUNDARY_RE.finditer(self._buf):
            end_idx = match.end()
            cleaned = _clean_voice_chunk(self._buf[cursor:end_idx])
            if cleaned and re.search(r"[A-Za-z0-9]", cleaned):
                out.append(cleaned)
            cursor = end_idx

        self._buf = self._buf[cursor:]
        if final and self._buf.strip():
            cleaned = _clean_voice_chunk(self._buf)
            if cleaned and re.search(r"[A-Za-z0-9]", cleaned):
                out.append(cleaned)
            self._buf = ""
        return out


def _trailing_tag_prefix_len(buf: str) -> int:
    """Return length of the longest suffix of buf that is a strict prefix of any XML tag."""
    low = buf.lower()
    max_len = min(len(low), max(len(t) for t in _ALL_TAGS) - 1)
    for length in range(max_len, 0, -1):
        suffix = low[-length:]
        if any(tag.startswith(suffix) for tag in _ALL_TAGS):
            return length
    return 0


class DualChannelParser:
    """Stateful streaming parser separating <screen> Markdown tokens from <voice> spoken sentences."""

    def __init__(self) -> None:
        self._buf = ""
        self._channel: Literal["none", "screen", "voice"] = "none"
        self._saw_screen_tag = False
        self._saw_voice_tag = False
        self._voice_buf = ""
        self._screen_parts: list[str] = []
        self._voice_sentences_all: list[str] = []

    @property
    def screen_text(self) -> str:
        return "".join(self._screen_parts)

    @property
    def saw_voice_tag(self) -> bool:
        return self._saw_voice_tag

    @property
    def voice_sentences(self) -> list[str]:
        return list(self._voice_sentences_all)

    def _drain_voice_sentences(self, *, final: bool = False) -> list[str]:
        emitted: list[str] = []
        if not self._voice_buf:
            return emitted
        # Wait if an accidental fenced code block is still open unless flushing
        if not final and self._voice_buf.count("```") % 2 == 1:
            return emitted
        # Strip any complete (or trailing unclosed on flush) fenced code blocks before sentence splitting
        self._voice_buf = re.sub(r"```[\s\S]*?```", " ", self._voice_buf)
        if final:
            self._voice_buf = re.sub(r"```[\s\S]*$", " ", self._voice_buf)

        cursor = 0
        for match in _SENTENCE_BOUNDARY_RE.finditer(self._voice_buf):
            end_idx = match.end()
            raw_chunk = self._voice_buf[cursor:end_idx]
            cleaned = _clean_voice_chunk(raw_chunk)
            if cleaned and re.search(r"[A-Za-z0-9]", cleaned):
                emitted.append(cleaned)
                self._voice_sentences_all.append(cleaned)
            cursor = end_idx

        self._voice_buf = self._voice_buf[cursor:]
        if final and self._voice_buf.strip():
            cleaned = _clean_voice_chunk(self._voice_buf)
            if cleaned and re.search(r"[A-Za-z0-9]", cleaned):
                emitted.append(cleaned)
                self._voice_sentences_all.append(cleaned)
            self._voice_buf = ""
        return emitted

    def _emit_to_channel(self, text: str, screen_out: list[str]) -> None:
        if not text:
            return
        if self._channel == "voice":
            self._voice_buf += text
        elif self._channel == "screen":
            screen_out.append(text)
            self._screen_parts.append(text)
        else:
            # Before any tags appear, ignore pure leading whitespace; otherwise treat as untagged screen text
            if not self._saw_screen_tag and not self._saw_voice_tag:
                if not text.strip() and not self._screen_parts:
                    return
                screen_out.append(text)
                self._screen_parts.append(text)

    def feed(self, chunk: str) -> tuple[list[str], list[str]]:
        """Consume a raw stream chunk and return (screen_tokens, complete_voice_sentences)."""
        if not chunk:
            return [], []
        self._buf += chunk
        screen_out: list[str] = []

        while self._buf:
            low = self._buf.lower()
            next_idx = -1
            next_tag = ""
            for tag in _ALL_TAGS:
                idx = low.find(tag)
                if idx != -1 and (next_idx == -1 or idx < next_idx):
                    next_idx = idx
                    next_tag = tag

            if next_idx != -1:
                if next_idx > 0:
                    self._emit_to_channel(self._buf[:next_idx], screen_out)
                self._buf = self._buf[next_idx + len(next_tag) :]
                if next_tag == _OPEN_SCREEN:
                    self._saw_screen_tag = True
                    self._channel = "screen"
                elif next_tag == _CLOSE_SCREEN:
                    self._channel = "none"
                elif next_tag == _OPEN_VOICE:
                    self._saw_voice_tag = True
                    self._channel = "voice"
                elif next_tag == _CLOSE_VOICE:
                    self._channel = "none"
                continue

            # No full tag in buffer; emit everything except any potential partial tag prefix at the tail
            hold = _trailing_tag_prefix_len(self._buf)
            safe_end = len(self._buf) - hold
            if safe_end > 0:
                self._emit_to_channel(self._buf[:safe_end], screen_out)
                self._buf = self._buf[safe_end:]
            break

        voice_out = self._drain_voice_sentences(final=False)
        return screen_out, voice_out

    def flush(self, *, fallback_from_screen: bool = False) -> tuple[list[str], list[str]]:
        """Flush any buffered tail at end-of-stream and optionally synthesize fallback voice sentences."""
        screen_out: list[str] = []
        if self._buf:
            self._emit_to_channel(self._buf, screen_out)
            self._buf = ""

        voice_out = self._drain_voice_sentences(final=True)
        if fallback_from_screen and not self._saw_voice_tag and not voice_out:
            fallback = sanitize_tts_text(self.screen_text)
            if fallback:
                cursor = 0
                for match in _SENTENCE_BOUNDARY_RE.finditer(fallback):
                    part = fallback[cursor : match.end()].strip()
                    if part:
                        voice_out.append(part)
                        self._voice_sentences_all.append(part)
                    cursor = match.end()
                tail = fallback[cursor:].strip()
                if tail:
                    voice_out.append(tail)
                    self._voice_sentences_all.append(tail)
        return screen_out, voice_out


class MentorUnavailableError(RuntimeError):
    """Raised when live Mentor LLM mode is active without valid credentials."""


class MentorLLMClient:
    """Async OpenAI-compatible client targeting single OmniRoute combo (or deterministic mock mode)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: AsyncOpenAI | None = None
        self.last_call_metadata: dict[str, object] = {}

    def is_configured(self) -> bool:
        if self._settings.MENTOR_MODE == "mock":
            return True
        return bool((self._settings.OMNIROUTE_API_KEY or "").strip())

    def _get_or_create_client(self) -> AsyncOpenAI:
        if self._client is not None:
            return self._client
        api_key = (self._settings.OMNIROUTE_API_KEY or "").strip()
        if not api_key:
            raise MentorUnavailableError(
                "Mentor LLM is not configured (missing OMNIROUTE_API_KEY)."
            )
        host = (urlparse(self._settings.OMNIROUTE_BASE_URL).hostname or "").lower()
        is_local = host in {"localhost", "127.0.0.1", "::1"}
        client_timeout = httpx2.Timeout(
            float(getattr(self._settings, "OMNIROUTE_READ_TIMEOUT_S", 90.0)),
            connect=float(getattr(self._settings, "OMNIROUTE_CONNECT_TIMEOUT_S", 15.0)),
        )
        self._client = AsyncOpenAI(
            base_url=self._settings.OMNIROUTE_BASE_URL,
            api_key=api_key,
            timeout=client_timeout,
            http_client=httpx2.AsyncClient(
                trust_env=not is_local,
                timeout=client_timeout,
            ),
        )
        return self._client

    def _resolve_models(self, mode: MentorMode) -> tuple[str, str | None]:
        """Resolve single OmniRoute combo cleanly without mode-splitting or silent overrides."""
        _ = mode
        omni_default = (self._settings.OMNIROUTE_MODEL or "Basic").strip() or "Basic"
        mentor_model = (self._settings.MENTOR_MODEL or "").strip()
        conv_model = (self._settings.MENTOR_CONVERSATIONAL_MODEL or "").strip()
        if conv_model.lower() == "speech":
            conv_model = omni_default
        primary = mentor_model or omni_default or conv_model
        return primary, None

    def _resolve_max_tokens(self, mode: MentorMode, explicit: int | None = None) -> int:
        if explicit is not None and explicit > 0:
            return int(explicit)
        if mode == "teach":
            return int(self._settings.OMNIROUTE_TEACH_MAX_TOKENS)
        return int(getattr(self._settings, "OMNIROUTE_COACH_MAX_TOKENS", self._settings.OMNIROUTE_MAX_TOKENS))

    def _resolve_temperature(self) -> float:
        return float(getattr(self._settings, "OMNIROUTE_TEMPERATURE", 0.55))

    async def _create_completion(self, *, client: AsyncOpenAI | None = None, **kwargs):
        """Call OmniRoute chat.completions.create cleanly without reasoning_effort overrides."""
        target = client or self._get_or_create_client()
        kwargs.pop("reasoning_effort", None)
        return await target.chat.completions.create(**kwargs)

    @staticmethod
    def _mock_coordinated_beats_json(concept_title: str) -> str:
        payload = {
            "lesson_title": f"{concept_title} — Step by Step",
            "active_subtopic": f"{concept_title}: Core Intuition",
            "subtopics_remaining": ["Worked Edge Cases & Practice"],
            "beats": [
                {
                    "id": "beat_1",
                    "title": "Core Mental Model",
                    "speech": (
                        f"Let's build a clear mental model for {concept_title} first... "
                        "Notice on your screen how breaking state down into small invariants keeps every step predictable."
                    ),
                    "emotion": "encouraging",
                    "pace": "natural",
                    "visual": {
                        "type": "concept_card",
                        "heading": f"Core Mental Model — {concept_title}",
                        "body_markdown": f"Break **{concept_title}** into small invariants before writing syntax.",
                    },
                },
                {
                    "id": "beat_2",
                    "title": "Visual Trace on [5, 2, 8, 1]",
                    "speech": (
                        "Look closely at the array trace on screen starting with 5, 2, 8, 1. "
                        "Each step preserves the exact four numbers while ordering adjacent pairs cleanly."
                    ),
                    "emotion": "curious",
                    "pace": "natural",
                    "visual": {
                        "type": "array_states",
                        "heading": "Worked Trace — [5, 2, 8, 1]",
                        "array_steps": [
                            {"label": "Initial", "groups": [[5, 2, 8, 1]], "highlight_indices": [0, 1]},
                            {"label": "Split", "groups": [[5, 2], [8, 1]], "highlight_indices": [0, 1]},
                            {"label": "Combined", "groups": [[1, 2, 5, 8]], "highlight_indices": []},
                        ],
                    },
                },
                {
                    "id": "beat_3",
                    "title": "Clean C++17 Walkthrough",
                    "speech": (
                        "Now match that exact four-element example to this C++17 function on screen. "
                        "Keeping half-open bounds prevents off-by-one bugs without extra complexity."
                    ),
                    "emotion": "encouraging",
                    "pace": "natural",
                    "visual": {
                        "type": "code_snippet",
                        "heading": "Worked C++17 Example — {5, 2, 8, 1}",
                        "language": "cpp",
                        "code": "#include <vector>\nint main() {\n    std::vector<int> nums = {5, 2, 8, 1};\n    return nums.empty() ? 1 : 0;\n}",
                    },
                },
            ],
            "check_in": {
                "question": f"Want to trace another example for {concept_title} or try a practice problem next?",
                "suggested_replies": ["Trace another example", "Common pitfalls to avoid", "Jump into a practice problem"],
            },
        }
        return f"{_LESSON_BEATS_OPEN}\n{json.dumps(payload)}\n{_LESSON_BEATS_CLOSE}"

    async def stream_chat(
        self,
        system_prompt: str,
        user_message: str,
        strategy: str,
        concept_title: str,
        *,
        mode: MentorMode = "coach",
        history: list[tuple[Literal["user", "assistant"], str]] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncGenerator[str, None]:
        """Yield incremental response chunks from OmniRoute or mock stream."""
        if self._settings.MENTOR_MODE == "mock":
            if 'format="coordinated_lesson_beats"' in system_prompt:
                yield self._mock_coordinated_beats_json(concept_title)
                return
            mock_tag = {
                "visual_trace": "step_trace",
                "analogy": "analogy_first",
                "minimal_counterexample": "socratic_hint",
                "socratic_question": "socratic_hint",
            }.get(strategy, strategy)
            if 'format="speech_first_envelope"' in system_prompt:
                env = {
                    "turn_type": "coach_nudge" if mode == "coach" else "concept_beat",
                    "spoken_text": f"Take a close look at {concept_title} on your screen. What happens on that condition if the input is empty?",
                    "emotion": "curious",
                    "pace": "natural",
                    "visual_needed": True,
                    "await_student_response": False,
                    "referenced_lines": [],
                    "suggested_replies": [],
                }
                yield f"<MENTOR_TURN_JSON>\n{json.dumps(env)}\n</MENTOR_TURN_JSON>\n"
            chunks = (
                f"[mock:{mock_tag}] ",
                f"Let's examine {concept_title}. ",
                "What happens on that line if the input is empty?",
            )
            for chunk in chunks:
                yield chunk
            if SPOKEN_SCRIPT_DELIMITER in system_prompt:
                yield f"\n{SPOKEN_SCRIPT_DELIMITER}\n"
                yield f"Take a close look at {concept_title} on your screen. What happens on that line if the input is empty?"
            return

        self._get_or_create_client()

        resolved_max_tokens = self._resolve_max_tokens(mode, max_tokens)
        resolved_temp = self._resolve_temperature()
        prior_messages = [
            {"role": role, "content": content}
            for role, content in (history or [])[-8:]
        ]
        messages = [
            {"role": "system", "content": system_prompt},
            *prior_messages,
            {"role": "user", "content": user_message},
        ]
        primary_model, fallback_model = self._resolve_models(mode)
        models_to_try = [primary_model] + ([fallback_model] if fallback_model else [])

        last_exc: Exception | None = None
        for idx, target_model in enumerate(models_to_try):
            yielded_any = False
            started_at = time.perf_counter()
            ttft_ms: int | None = None
            upstream_model = target_model
            finish_reason: str | None = None
            prompt_tokens: int | None = None
            completion_tokens: int | None = None
            try:
                stream = await self._create_completion(
                    model=target_model,
                    max_tokens=resolved_max_tokens,
                    temperature=resolved_temp,
                    stream=True,
                    messages=messages,  # type: ignore[arg-type]
                )
                async for event in stream:
                    if getattr(event, "model", None):
                        upstream_model = str(event.model)
                    usage = getattr(event, "usage", None)
                    if usage is not None:
                        prompt_tokens = getattr(usage, "prompt_tokens", prompt_tokens)
                        completion_tokens = getattr(usage, "completion_tokens", completion_tokens)
                    if not event.choices:
                        continue
                    choice = event.choices[0]
                    if getattr(choice, "finish_reason", None):
                        finish_reason = str(choice.finish_reason)
                    delta = choice.delta
                    if delta and delta.content:
                        if ttft_ms is None:
                            ttft_ms = int(round((time.perf_counter() - started_at) * 1000))
                        yielded_any = True
                        yield delta.content
                total_llm_ms = int(round((time.perf_counter() - started_at) * 1000))
                self.last_call_metadata = {
                    "resolved_upstream_model": upstream_model,
                    "finish_reason": finish_reason,
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "ttft_ms": ttft_ms,
                    "total_llm_ms": total_llm_ms,
                }
                logger.info("OmniRoute stream telemetry: %s", self.last_call_metadata)
                if finish_reason == "length":
                    yield "\n\n---\n*(Response reached the token limit. Reply **continue** to finish the check-in question.)*"
                return
            except Exception as exc:
                last_exc = exc
                if yielded_any or idx + 1 >= len(models_to_try):
                    raise
        if last_exc is not None:
            raise last_exc

    async def stream_spoken_teacher(
        self,
        system_prompt: str,
        user_message: str,
        concept_title: str,
        *,
        mode: MentorMode = "coach",
        history: list[tuple[Literal["user", "assistant"], str]] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncGenerator[str, None]:
        """Yield pure conversational spoken chunks from the dedicated spoken teacher call."""
        if self._settings.MENTOR_MODE == "mock":
            if mode == "teach":
                chunks = (
                    f"Alright, let's unpack {concept_title} together... ",
                    "Glance at the example on your screen — notice how each step updates state cleanly. ",
                    "What do you think happens when the input is empty?",
                )
            else:
                chunks = (
                    f"Pause right here on {concept_title}... ",
                    "Take a quick look at the line we highlighted on screen. ",
                    "What value do you expect right before that step runs?",
                )
            for chunk in chunks:
                yield chunk
            if SPOKEN_SCRIPT_DELIMITER in system_prompt:
                yield f"\n{SPOKEN_SCRIPT_DELIMITER}\n"
                if mode == "teach":
                    yield (
                        f"Let's walk through {concept_title} together. "
                        "Look at the worked example on your screen and trace how state changes step by step. "
                        "What happens on that line if the input is empty?"
                    )
                else:
                    yield (
                        f"Take a close look at {concept_title} on your screen. "
                        "What happens on that line if the input is empty?"
                    )
            return

        if self._client is None:
            raise RuntimeError("MentorLLMClient live client is not initialized")

        resolved_max_tokens = max_tokens or (480 if mode == "teach" else 280)
        prior_messages = [
            {"role": role, "content": content}
            for role, content in (history or [])[-6:]
        ]
        messages = [
            {"role": "system", "content": system_prompt},
            *prior_messages,
            {"role": "user", "content": user_message},
        ]
        primary_model, fallback_model = self._resolve_models("teach")
        models_to_try = [primary_model] + ([fallback_model] if fallback_model else [])

        last_exc: Exception | None = None
        for idx, target_model in enumerate(models_to_try):
            yielded_any = False
            try:
                stream = await self._client.chat.completions.create(
                    model=target_model,
                    max_tokens=resolved_max_tokens,
                    temperature=0.55,
                    stream=True,
                    messages=messages,  # type: ignore[arg-type]
                )
                async for event in stream:
                    if not event.choices:
                        continue
                    delta = event.choices[0].delta
                    if delta and delta.content:
                        yielded_any = True
                        yield delta.content
                return
            except Exception as exc:
                last_exc = exc
                if yielded_any or idx + 1 >= len(models_to_try):
                    raise
        if last_exc is not None:
            raise last_exc

    async def stream_dual_channels(
        self,
        *,
        whiteboard_system_prompt: str,
        spoken_system_prompt: str,
        user_message: str,
        strategy: str,
        concept_title: str,
        mode: MentorMode = "coach",
        history: list[tuple[Literal["user", "assistant"], str]] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncGenerator[tuple[Literal["token", "voice_sentence"], str], None]:
        """Run Spoken Teacher (Call 1) and Screen Whiteboard (Call 2) concurrently without cross-leaking."""
        queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

        async def _produce_whiteboard() -> None:
            try:
                async for chunk in self.stream_chat(
                    system_prompt=whiteboard_system_prompt,
                    user_message=user_message,
                    strategy=strategy,
                    concept_title=concept_title,
                    mode=mode,
                    history=history,
                    max_tokens=max_tokens,
                ):
                    await queue.put(("token", chunk))
                await queue.put(("wb_done", None))
            except Exception as exc:
                await queue.put(("wb_error", exc))

        async def _produce_spoken() -> None:
            splitter = SpokenSentenceStreamSplitter()
            try:
                async for chunk in self.stream_spoken_teacher(
                    system_prompt=spoken_system_prompt,
                    user_message=user_message,
                    concept_title=concept_title,
                    mode=mode,
                    history=history,
                ):
                    for sentence in splitter.feed(chunk):
                        await queue.put(("voice_sentence", sentence))
                for sentence in splitter.flush():
                    await queue.put(("voice_sentence", sentence))
            except Exception:
                # Never fall back to feeding whiteboard text into voice_sentence
                pass
            finally:
                await queue.put(("sp_done", None))

        wb_task = asyncio.create_task(_produce_whiteboard())
        sp_task = asyncio.create_task(_produce_spoken())
        wb_done = False
        sp_done = False
        wb_exc: Exception | None = None

        try:
            while not (wb_done and sp_done):
                kind, payload = await queue.get()
                if kind == "token":
                    yield ("token", str(payload))
                elif kind == "voice_sentence":
                    yield ("voice_sentence", str(payload))
                elif kind == "wb_done":
                    wb_done = True
                elif kind == "sp_done":
                    sp_done = True
                elif kind == "wb_error":
                    wb_done = True
                    wb_exc = payload if isinstance(payload, Exception) else RuntimeError(str(payload))
            if wb_exc is not None:
                raise wb_exc
        finally:
            for t in (wb_task, sp_task):
                if not t.done():
                    t.cancel()
            await asyncio.gather(wb_task, sp_task, return_exceptions=True)

    async def complete_chat(
        self,
        system_prompt: str,
        user_message: str,
        strategy: str,
        concept_title: str,
        *,
        mode: MentorMode = "coach",
        history: list[tuple[Literal["user", "assistant"], str]] | None = None,
        max_tokens: int | None = None,
        reference_solution: str | None = None,
        language: str = "cpp",
        error_tag: str | None = None,
        question_title: str | None = None,
    ) -> str:
        """Return a single non-streaming completion from OmniRoute or mock mode."""
        if self._settings.MENTOR_MODE == "mock":
            parts = [
                chunk
                async for chunk in self.stream_chat(
                    system_prompt=system_prompt,
                    user_message=user_message,
                    strategy=strategy,
                    concept_title=concept_title,
                    mode=mode,
                    history=history,
                    max_tokens=max_tokens,
                )
            ]
            raw_text = "".join(parts)
        else:
            self._get_or_create_client()

            prior_messages = [
                {"role": role, "content": content}
                for role, content in (history or [])[-8:]
            ]
            messages = [
                {"role": "system", "content": system_prompt},
                *prior_messages,
                {"role": "user", "content": user_message},
            ]
            primary_model, fallback_model = self._resolve_models(mode)
            models_to_try = [primary_model] + (
                [fallback_model] if fallback_model else []
            )
            raw_text = ""
            last_exc: Exception | None = None
            for idx, target_model in enumerate(models_to_try):
                started_at = time.perf_counter()
                try:
                    response = await self._create_completion(
                        model=target_model,
                        max_tokens=self._resolve_max_tokens(mode, max_tokens),
                        temperature=self._resolve_temperature(),
                        stream=False,
                        messages=messages,  # type: ignore[arg-type]
                    )
                    raw_text = response.choices[0].message.content or ""
                    usage = getattr(response, "usage", None)
                    self.last_call_metadata = {
                        "resolved_upstream_model": str(getattr(response, "model", None) or target_model),
                        "finish_reason": getattr(response.choices[0], "finish_reason", None),
                        "prompt_tokens": getattr(usage, "prompt_tokens", None) if usage else None,
                        "completion_tokens": getattr(usage, "completion_tokens", None) if usage else None,
                        "ttft_ms": int(round((time.perf_counter() - started_at) * 1000)),
                        "total_llm_ms": int(round((time.perf_counter() - started_at) * 1000)),
                    }
                    logger.info("OmniRoute complete telemetry: %s", self.last_call_metadata)
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    if idx + 1 >= len(models_to_try):
                        raise
            if last_exc is not None:
                raise last_exc

        if mode == "coach" and reference_solution:
            from app.services.solution_guard import inspect_coach_response

            verdict = inspect_coach_response(
                raw_text,
                reference_solution,
                language,
                error_tag=error_tag,
                question_title=question_title,
            )
            return verdict.sanitized_text
        return raw_text

    async def complete_spoken_script(
        self,
        *,
        system_prompt: str,
        user_message: str,
        concept_title: str,
        mode: MentorMode = "teach",
        max_tokens: int = 1200,
    ) -> str:
        """Generate an ephemeral pure-speech teaching script via MENTOR_CONVERSATIONAL_MODEL with fallback."""
        if self._settings.MENTOR_MODE == "mock":
            if mode == "teach":
                return (
                    f"Alright, let's unpack {concept_title} together... "
                    "Glance at the example on your screen — notice how each step updates state cleanly. "
                    "What do you think happens when the input is empty?"
                )
            return (
                f"Wait—pause right here on {concept_title}... "
                "Take a quick look at your editor code on screen. "
                "What value do you expect right before that step runs?"
            )

        client = self._get_or_create_client()

        primary_model, fallback_model = self._resolve_models("teach")
        models_to_try = [primary_model] + ([fallback_model] if fallback_model else [])
        speech_client = (
            client.with_options(max_retries=0, timeout=15.0)
            if hasattr(client, "with_options")
            else client
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        last_exc: Exception | None = None
        for idx, target_model in enumerate(models_to_try):
            try:
                response = await self._create_completion(
                    client=speech_client,
                    model=target_model,
                    max_tokens=max_tokens,
                    temperature=0.55,
                    stream=False,
                    timeout=15.0,
                    messages=messages,  # type: ignore[arg-type]
                )
                return response.choices[0].message.content or ""
            except Exception as exc:
                last_exc = exc
                if idx + 1 >= len(models_to_try):
                    raise
        if last_exc is not None:
            raise last_exc
        return ""

    async def complete_json(
        self,
        system_prompt: str,
        user_message: str,
        *,
        max_tokens: int = 180,
        timeout: float = 4.0,
        temperature: float = 0.0,
        response_format: dict[str, object] | None = None,
        model: str | None = None,
    ) -> str | None:
        """Run a lightweight JSON completion with timeout, response_format fallback, and logging."""
        if self._settings.MENTOR_MODE != "live" or not self.is_configured():
            return None
        client = self._get_or_create_client()
        base_model, _ = self._resolve_models("coach")
        target_model = (model or "").strip() or base_model
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]
        try:
            kwargs: dict[str, object] = {
                "model": target_model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "stream": False,
                "timeout": timeout,
                "messages": messages,
            }
            if response_format is not None:
                kwargs["response_format"] = response_format
            try:
                response = await client.chat.completions.create(**kwargs)  # type: ignore[arg-type]
            except Exception as rf_exc:
                if response_format is None:
                    raise
                logger.warning(
                    "OmniRoute complete_json rejected response_format (%r); retrying without response_format",
                    rf_exc,
                )
                kwargs.pop("response_format", None)
                response = await client.chat.completions.create(**kwargs)  # type: ignore[arg-type]

            content = response.choices[0].message.content or None
            self.last_call_metadata = {
                "resolved_upstream_model": str(
                    getattr(response, "model", None) or target_model
                ),
                "finish_reason": getattr(response.choices[0], "finish_reason", None),
            }
            return content
        except Exception as exc:
            logger.warning(
                "OmniRoute complete_json failed (model=%s, timeout=%s): %r",
                target_model,
                timeout,
                exc,
            )
            self.last_call_metadata = {
                "resolved_upstream_model": target_model,
                "error": repr(exc),
            }
            return None

    async def close(self) -> None:
        """Close the underlying AsyncOpenAI HTTP client if initialized."""
        if self._client is not None:
            await self._client.close()
            self._client = None
