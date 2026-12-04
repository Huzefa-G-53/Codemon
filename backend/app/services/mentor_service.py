from collections.abc import AsyncGenerator
from typing import Literal
from urllib.parse import urlparse

import httpx2
from openai import AsyncOpenAI

from app.core.config import Settings
from app.services.domain_types import MentorMode, PedagogyStrategy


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

    async def stream_chat(
        self,
        system_prompt: str,
        user_message: str,
        strategy: PedagogyStrategy,
        concept_title: str,
        *,
        mode: MentorMode = "coach",
        history: list[tuple[Literal["user", "assistant"], str]] | None = None,
        max_tokens: int | None = None,
    ) -> AsyncGenerator[str, None]:
        """Yield incremental response chunks from OmniRoute or mock stream."""
        if self._settings.MENTOR_MODE == "mock":
            if mode == "teach":
                chunks = (
                    f"[mock:teach:{strategy}]\n\n",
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
                    f"[mock:{strategy}] ",
                    f"Let's examine {concept_title}. ",
                    "What happens on that line if the input is empty?",
                )
            for chunk in chunks:
                yield chunk
            return

        if self._client is None:
            raise RuntimeError("MentorLLMClient live client is not initialized")

        resolved_max_tokens = max_tokens or (
            self._settings.OMNIROUTE_TEACH_MAX_TOKENS
            if mode == "teach"
            else self._settings.OMNIROUTE_MAX_TOKENS
        )
        prior_messages = [
            {"role": role, "content": content}
            for role, content in (history or [])[-8:]
        ]
        stream = await self._client.chat.completions.create(
            model=self._settings.OMNIROUTE_MODEL,
            max_tokens=resolved_max_tokens,
            temperature=0.3,
            stream=True,
            messages=[
                {"role": "system", "content": system_prompt},
                *prior_messages,
                {"role": "user", "content": user_message},
            ],  # type: ignore[arg-type]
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
                yield delta.content
        if finish_reason == "length":
            yield "\n\n---\n*(Response reached the token limit. Reply **continue** to finish the check-in question.)*"

    async def complete_chat(
        self,
        system_prompt: str,
        user_message: str,
        strategy: PedagogyStrategy,
        concept_title: str,
        *,
        mode: MentorMode = "coach",
        history: list[tuple[Literal["user", "assistant"], str]] | None = None,
        max_tokens: int | None = None,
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
            return "".join(parts)

        if self._client is None:
            raise RuntimeError("MentorLLMClient live client is not initialized")

        prior_messages = [
            {"role": role, "content": content}
            for role, content in (history or [])[-8:]
        ]
        response = await self._client.chat.completions.create(
            model=self._settings.OMNIROUTE_MODEL,
            max_tokens=max_tokens or self._settings.OMNIROUTE_MAX_TOKENS,
            temperature=0.3,
            stream=False,
            messages=[
                {"role": "system", "content": system_prompt},
                *prior_messages,
                {"role": "user", "content": user_message},
            ],  # type: ignore[arg-type]
        )
        return response.choices[0].message.content or ""

    async def close(self) -> None:
        """Close the underlying AsyncOpenAI HTTP client if initialized."""
        if self._client is not None:
            await self._client.close()
            self._client = None
