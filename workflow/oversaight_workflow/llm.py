"""Small OpenAI JSON client used by the two independent zero-shot workflows."""

from __future__ import annotations

import os
import threading
import time
from typing import Protocol

from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    OpenAI,
    RateLimitError,
)


class JsonModel(Protocol):
    def complete_json(self, *, system_prompt: str, user_prompt: str) -> str:
        """Return a JSON string for the supplied instruction and document."""


class MissingOpenAIKeyError(RuntimeError):
    """Raised when the CLI is run without a configured OpenAI API key."""


class _RequestRateLimiter:
    """Space request starts while still allowing the two workflows to overlap."""

    def __init__(self, minimum_interval_seconds: float = 0.5) -> None:
        self._interval = minimum_interval_seconds
        self._lock = threading.Lock()
        self._next_start = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = max(0.0, self._next_start - now)
            self._next_start = max(now, self._next_start) + self._interval
        if delay:
            time.sleep(delay)


class OpenAIJsonModel:
    """OpenAI chat-completions client with JSON mode and bounded retries."""

    def __init__(
        self,
        *,
        model: str | None = None,
        api_key: str | None = None,
        max_retries: int = 3,
        minimum_interval_seconds: float = 0.5,
    ) -> None:
        key = api_key or os.getenv("OPENAI_API_KEY")
        if not key:
            raise MissingOpenAIKeyError(
                "Falta OPENAI_API_KEY. Guardala en Secrets del proyecto."
            )

        self.model = model or os.getenv("OPENAI_MODEL", "gpt-5-mini")
        self.max_retries = max_retries
        self.client = OpenAI(api_key=key, timeout=120)
        self.rate_limiter = _RequestRateLimiter(minimum_interval_seconds)

    def complete_json(self, *, system_prompt: str, user_prompt: str) -> str:
        retryable_errors = (
            APIConnectionError,
            APITimeoutError,
            InternalServerError,
            RateLimitError,
        )

        for attempt in range(self.max_retries):
            self.rate_limiter.wait()
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    max_completion_tokens=8192,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                content = response.choices[0].message.content
                if not content:
                    raise RuntimeError("El modelo devolvió una respuesta JSON vacía.")
                return content
            except retryable_errors:
                if attempt + 1 == self.max_retries:
                    raise
                time.sleep(2**attempt)

        raise RuntimeError("No se pudo completar la llamada al modelo.")


def default_model() -> OpenAIJsonModel:
    """Create the default model client from project environment variables."""

    return OpenAIJsonModel()
