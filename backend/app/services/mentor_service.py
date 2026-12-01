from collections.abc import AsyncGenerator

from openai import AsyncOpenAI

from app.core.config import Settings
from app.services.domain_types import MentorMode, PedagogyStrategy


class MentorLLMClient:
    """Async OpenAI-compatible client targeting OmniRoute (or deterministic mock mode)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: AsyncOpenAI | None = None
        if settings.MENTOR_MODE == "live":
            self._client = AsyncOpenAI(
                base_url=settings.OMNIROUTE_BASE_URL,
                api_key=settings.OMNIROUTE_API_KEY,
                timeout=30.0,
            )

    async def stream_chat(
        self,
        system_prompt: str,
        user_message: str,
        strategy: PedagogyStrategy,
        concept_title: str,
        *,
        mode: MentorMode = "coach",
        max_tokens: int | None = None,
    ) -> AsyncGenerator[str, None]:
        """Yield incremental response chunks from OmniRoute or mock stream."""
        if self._settings.MENTOR_MODE == "mock":
            prefix = (
                f"[mock:teach:{strategy}] "
                if mode == "teach"
                else f"[mock:{strategy}] "
            )
            chunks = (
                prefix,
                f"Let's examine {concept_title}. ",
                "What happens on that line if the input is empty?",
            )
            for chunk in chunks:
                yield chunk
            return

        if self._client is None:
            raise RuntimeError("MentorLLMClient live client is not initialized")

        stream = await self._client.chat.completions.create(
            model=self._settings.OMNIROUTE_MODEL,
            max_tokens=max_tokens or self._settings.OMNIROUTE_MAX_TOKENS,
            temperature=0.3,
            stream=True,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        )
        async for event in stream:
            if not event.choices:
                continue
            delta = event.choices[0].delta
            if delta and delta.content:
                yield delta.content

    async def complete_chat(
        self,
        system_prompt: str,
        user_message: str,
        strategy: PedagogyStrategy,
        concept_title: str,
        *,
        mode: MentorMode = "coach",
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
                    max_tokens=max_tokens,
                )
            ]
            return "".join(parts)

        if self._client is None:
            raise RuntimeError("MentorLLMClient live client is not initialized")

        response = await self._client.chat.completions.create(
            model=self._settings.OMNIROUTE_MODEL,
            max_tokens=max_tokens or self._settings.OMNIROUTE_MAX_TOKENS,
            temperature=0.3,
            stream=False,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        )
        return response.choices[0].message.content or ""

    async def close(self) -> None:
        """Close the underlying AsyncOpenAI HTTP client if initialized."""
        if self._client is not None:
            await self._client.close()
            self._client = None
