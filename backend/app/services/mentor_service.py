from collections.abc import AsyncGenerator
import asyncio
import re
from typing import Literal
from urllib.parse import urlparse

import httpx as httpx2
from openai import AsyncOpenAI

from app.core.config import Settings
from app.services.domain_types import MentorMode
from app.services.tts_service import normalize_code_for_speech, sanitize_tts_text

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


def extract_or_synthesize_spoken_script(
    raw_output: str,
    visual_markdown: str,
    persona: str,
) -> tuple[str, str]:
    """Return (spoken_script, speech_source) using delimiter output first, else deterministic visual fallback."""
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
            if cleaned:
                return cleaned, "delimiter"

    source_md = (visual_markdown or "").strip()
    if not source_md:
        return "", "fallback_extracted"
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
    if not picked:
        fallback_clean = normalize_code_for_speech(source_md)
        words = fallback_clean.split()[:75]
        return " ".join(words).strip(), "fallback_extracted"
    return " ".join(picked).strip(), "fallback_extracted"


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


class MentorLLMClient:
    """Async OpenAI-compatible client targeting OmniRoute (or deterministic mock mode)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: AsyncOpenAI | None = None
        if settings.MENTOR_MODE == "live":
            host = (urlparse(settings.OMNIROUTE_BASE_URL).hostname or "").lower()
            is_local = host in {"localhost", "127.0.0.1", "::1"}
            self._client = AsyncOpenAI(
                base_url=settings.OMNIROUTE_BASE_URL,
                api_key=settings.OMNIROUTE_API_KEY,
                timeout=30.0,
                http_client=httpx2.AsyncClient(
                    trust_env=not is_local,
                    timeout=30.0,
                ),
            )

    def _resolve_models(self, mode: MentorMode) -> tuple[str, str | None]:
        """Return (primary_model, fallback_model_or_None) for the given mentor mode."""
        base_model = (
            (self._settings.MENTOR_MODEL or "").strip()
            or self._settings.OMNIROUTE_MODEL
        )
        conv_model = (self._settings.MENTOR_CONVERSATIONAL_MODEL or "").strip()
        if conv_model == "speech":
            conv_model = "Basic"
        if mode == "teach" and conv_model:
            fallback = base_model if conv_model != base_model else None
            return conv_model, fallback
        return base_model, None

    async def _create_completion(self, *, client: AsyncOpenAI | None = None, **kwargs):
        """Call OmniRoute chat.completions.create with reasoning_effort='low', retrying without if unsupported."""
        target = client or self._client
        assert target is not None
        try:
            return await target.chat.completions.create(
                reasoning_effort="low",
                **kwargs,
            )
        except Exception as exc:
            msg = str(exc).lower()
            if isinstance(exc, TypeError) or (
                "reasoning_effort" in msg and ("unknown" in msg or "unsupported" in msg or "invalid" in msg or "400" in msg)
            ):
                return await target.chat.completions.create(**kwargs)
            raise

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
            mock_tag = {
                "visual_trace": "step_trace",
                "analogy": "analogy_first",
                "minimal_counterexample": "socratic_hint",
                "socratic_question": "socratic_hint",
            }.get(strategy, strategy)
            if mode == "teach":
                chunks = (
                    f"[mock:teach:{mock_tag}]\n\n",
                    f"### 1. Core Mental Model — {concept_title}\n",
                    "Think of this as a clear step-by-step trace of state.\n\n",
                    "### 2. State Table\n",
                    "| Step | Variable | Value |\n| --- | --- | --- |\n| 1 | state | init |\n\n",
                    "### 3. Worked Example\n",
                    "```python\nexample = 1\nprint(example)\n```\n\n",
                    "### 4. Pitfall Watch\n",
                    "| Pitfall | Fix |\n| --- | --- |\n| Off-by-one | Check bounds |\n\n",
                    "### 5. Check-In Question\n",
                    "What happens on that line if the input is empty?",
                )
            else:
                chunks = (
                    f"[mock:{mock_tag}] ",
                    f"Let's examine {concept_title}. ",
                    "What happens on that line if the input is empty?",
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

        resolved_max_tokens = max_tokens or (
            max(3500, self._settings.OMNIROUTE_TEACH_MAX_TOKENS)
            if mode == "teach"
            else (
                max(1600, self._settings.OMNIROUTE_MAX_TOKENS)
                if SPOKEN_SCRIPT_DELIMITER in system_prompt
                else self._settings.OMNIROUTE_MAX_TOKENS
            )
        )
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
            try:
                stream = await self._create_completion(
                    model=target_model,
                    max_tokens=resolved_max_tokens,
                    temperature=0.3,
                    stream=True,
                    messages=messages,  # type: ignore[arg-type]
                )
                finish_reason: str | None = None
                async for event in stream:
                    if not event.choices:
                        continue
                    choice = event.choices[0]
                    if getattr(choice, "finish_reason", None):
                        finish_reason = choice.finish_reason
                    delta = choice.delta
                    if delta and delta.content:
                        yielded_any = True
                        yield delta.content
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
        language: str = "python",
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
            if self._client is None:
                raise RuntimeError("MentorLLMClient live client is not initialized")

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
                try:
                    response = await self._create_completion(
                        model=target_model,
                        max_tokens=max_tokens
                        or (
                            max(3500, self._settings.OMNIROUTE_TEACH_MAX_TOKENS)
                            if mode == "teach"
                            else (
                                max(1600, self._settings.OMNIROUTE_MAX_TOKENS)
                                if SPOKEN_SCRIPT_DELIMITER in system_prompt
                                else self._settings.OMNIROUTE_MAX_TOKENS
                            )
                        ),
                        temperature=0.3,
                        stream=False,
                        messages=messages,  # type: ignore[arg-type]
                    )
                    raw_text = response.choices[0].message.content or ""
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

        if self._client is None:
            raise RuntimeError("MentorLLMClient live client is not initialized")

        primary_model, fallback_model = self._resolve_models("teach")
        models_to_try = [primary_model] + ([fallback_model] if fallback_model else [])
        speech_client = (
            self._client.with_options(max_retries=0, timeout=15.0)
            if hasattr(self._client, "with_options")
            else self._client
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
        model: str | None = None,
    ) -> str | None:
        """Run a lightweight low-temperature JSON completion with strict timeout."""
        if self._settings.MENTOR_MODE != "live" or self._client is None:
            return None
        base_model, _ = self._resolve_models("coach")
        target_model = (model or "").strip() or base_model
        try:
            response = await self._client.chat.completions.create(
                model=target_model,
                max_tokens=max_tokens,
                temperature=0.0,
                stream=False,
                timeout=timeout,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],  # type: ignore[arg-type]
            )
            return response.choices[0].message.content or None
        except Exception:
            return None

    async def close(self) -> None:
        """Close the underlying AsyncOpenAI HTTP client if initialized."""
        if self._client is not None:
            await self._client.close()
            self._client = None
