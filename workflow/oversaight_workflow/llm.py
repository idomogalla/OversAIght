"""Small OpenAI-compatible JSON client used by the two workflows."""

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

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENAI_MODEL = "gpt-5-mini"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-5-mini"


class JsonModel(Protocol):
    def complete_json(self, *, system_prompt: str, user_prompt: str) -> str:
        """Return a JSON string for the supplied instruction and document."""


class MissingOpenAIKeyError(RuntimeError):
    """Raised when the CLI is run without an OpenAI or OpenRouter API key."""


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


def _env(name: str) -> str | None:
    value = os.getenv(name)
    if value is None or not value.strip():
        return None
    return value.strip()


def _is_openrouter(base_url: str | None) -> bool:
    return base_url is not None and "openrouter.ai" in base_url


def resolve_client_config(
    *,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
) -> tuple[str, str | None, str]:
    """Return ``(api_key, base_url, model)`` for an OpenAI-compatible endpoint.

    ``base_url`` is ``None`` when the official OpenAI endpoint should be used.
    ``OPENAI_API_KEY`` keeps that default. ``OPENROUTER_API_KEY`` is used when
    it is the only key, or when the base URL points at OpenRouter.
    """

    explicit_base = base_url or _env("OPENAI_BASE_URL")
    openai_key = _env("OPENAI_API_KEY")
    openrouter_key = _env("OPENROUTER_API_KEY")
    openrouter = _is_openrouter(explicit_base)

    if api_key:
        key = api_key
        use_openrouter = openrouter
    elif openrouter:
        key = openrouter_key or openai_key
        use_openrouter = True
    elif openai_key:
        key = openai_key
        use_openrouter = False
    else:
        key = openrouter_key
        use_openrouter = key is not None

    if not key:
        raise MissingOpenAIKeyError(
            "Falta la API key. Definí OPENAI_API_KEY, o OPENROUTER_API_KEY "
            "para usar OpenRouter. Guardala en Secrets del proyecto."
        )

    resolved_base = explicit_base or (OPENROUTER_BASE_URL if use_openrouter else None)
    configured_model = _env("OPENAI_MODEL")
    if model:
        resolved_model = model
    elif configured_model:
        resolved_model = configured_model
    elif _is_openrouter(resolved_base):
        resolved_model = DEFAULT_OPENROUTER_MODEL
    else:
        resolved_model = DEFAULT_OPENAI_MODEL

    return key, resolved_base, resolved_model


class OpenAIJsonModel:
    """OpenAI-compatible chat client with JSON mode and bounded retries."""

    def __init__(
        self,
        *,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        max_retries: int = 3,
        minimum_interval_seconds: float = 0.5,
    ) -> None:
        key, resolved_base, resolved_model = resolve_client_config(
            model=model,
            api_key=api_key,
            base_url=base_url,
        )
        self.model = resolved_model
        self.base_url = resolved_base
        self.max_retries = max_retries
        if resolved_base:
            self.client = OpenAI(api_key=key, base_url=resolved_base, timeout=120)
        else:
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
