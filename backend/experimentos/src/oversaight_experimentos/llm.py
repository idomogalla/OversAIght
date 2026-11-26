"""Cliente de LLM agnóstico del proveedor, con tool calling y registro de uso.

Todos los proveedores se hablan por la API compatible con OpenAI
(chat.completions + tools), así el mismo código corre contra:

| provider    | endpoint                                                   | API key           |
|-------------|------------------------------------------------------------|-------------------|
| openai      | (default de la SDK)                                        | OPENAI_API_KEY    |
| openrouter  | https://openrouter.ai/api/v1                               | OPENROUTER_API_KEY|
| gemini      | https://generativelanguage.googleapis.com/v1beta/openai/   | GEMINI_API_KEY (*)|
| ollama      | http://localhost:11434/v1 (OLLAMA_BASE_URL)                | no requiere       |

(*) o GOOGLE_API_KEY.

Configuración por entorno: OVERSAIGHT_PROVIDER, OVERSAIGHT_MODEL y,
opcionalmente, OVERSAIGHT_BASE_URL. El costo es el que informa la API cuando
lo manda en cada llamada (OpenRouter: `usage.cost`). Si no, se calcula con
`config/experimentos/precios.yaml` (USD por millón de tokens), que el equipo completa con
los precios vigentes del proveedor; si un modelo no tiene precio, se reportan
tokens y el costo queda en null (no se inventa).
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Protocol

import yaml

from oversaight_experimentos import rutas

PROVIDERS: dict[str, dict[str, Any]] = {
    "openai": {"base_url": None, "key_env": "OPENAI_API_KEY", "default_model": "gpt-5-mini",
               "max_tokens_param": "max_completion_tokens"},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "key_env": "OPENROUTER_API_KEY",
                   "default_model": "openai/gpt-5-mini", "max_tokens_param": "max_completion_tokens"},
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
               "key_env": "GEMINI_API_KEY", "default_model": "gemini-2.5-flash",
               "max_tokens_param": "max_tokens"},
    "ollama": {"base_url": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
               "key_env": None, "default_model": "qwen2.5:14b", "max_tokens_param": "max_tokens"},
}  # fmt: skip

PRICING_PATH = rutas.CONFIG / "precios.yaml"


class MissingAPIKeyError(RuntimeError):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str
    parse_error: str | None = None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    tokens_escritura_cache: int = 0  # de la entrada, los que se escribieron en la caché
    tokens_razonamiento: int = 0  # de la salida, los de razonamiento (se cobran como salida)
    costo_api: float = 0.0  # USD que informó la API (OpenRouter: `usage.cost`)
    llamadas_con_costo: int = 0  # llamadas en las que la API informó el costo

    def __iadd__(self, other: "Usage") -> "Usage":
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cached_input_tokens += other.cached_input_tokens
        self.tokens_escritura_cache += other.tokens_escritura_cache
        self.tokens_razonamiento += other.tokens_razonamiento
        self.costo_api += other.costo_api
        self.llamadas_con_costo += other.llamadas_con_costo
        return self


@dataclass
class ChatResponse:
    content: str | None
    tool_calls: list[ToolCall]
    usage: Usage
    latency_s: float
    assistant_message: dict[str, Any]
    finish_reason: str | None = None


class ChatModel(Protocol):
    provider: str
    model: str

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        max_tokens: int = 16000,
    ) -> ChatResponse: ...


# --------------------------------------------------------------------------- usage


@dataclass
class StageStats:
    calls: int = 0
    usage: Usage = field(default_factory=Usage)
    latency_s: float = 0.0


class UsageTracker:
    """Accumulates calls, tokens, latency and cost per pipeline stage."""

    def __init__(self, provider: str, model: str) -> None:
        self.provider, self.model = provider, model
        self.stages: dict[str, StageStats] = {}

    def record(self, stage: str, response: ChatResponse) -> None:
        s = self.stages.setdefault(stage, StageStats())
        s.calls += 1
        s.usage += response.usage
        s.latency_s += response.latency_s

    def add_latency(self, stage: str, seconds: float) -> None:
        self.stages.setdefault(stage, StageStats()).latency_s += seconds

    def total(self) -> StageStats:
        t = StageStats()
        for s in self.stages.values():
            t.calls += s.calls
            t.usage += s.usage
            t.latency_s += s.latency_s
        return t

    def cost_usd(self) -> float | None:
        """Suma de las etapas: cada una con el costo de la API o, si no lo trajo, con los precios."""
        costos = [_costo_etapa(self.model, s) for s in self.stages.values()]
        return None if None in costos else round(sum(costos), 6)

    def as_dict(self) -> dict[str, Any]:
        def one(s: StageStats) -> dict[str, Any]:
            return {
                "calls": s.calls,
                "input_tokens": s.usage.input_tokens,
                "cached_input_tokens": s.usage.cached_input_tokens,
                "cache_write_tokens": s.usage.tokens_escritura_cache,
                "output_tokens": s.usage.output_tokens,
                "reasoning_tokens": s.usage.tokens_razonamiento,
                "latency_s": round(s.latency_s, 3),
                "cost_usd": _costo_etapa(self.model, s),
            }

        return {
            "provider": self.provider,
            "model": self.model,
            "stages": {k: one(v) for k, v in self.stages.items()},
            "total": one(self.total()) | {"cost_usd": self.cost_usd()},
        }


def load_pricing(path: Path = PRICING_PATH) -> dict[str, dict[str, float | None]]:
    """Precios por modelo de `config/experimentos/precios.yaml` (u `OVERSAIGHT_PRICING`); sin el archivo, ninguno."""
    env_path = os.getenv("OVERSAIGHT_PRICING")
    p = Path(env_path) if env_path else path
    if not p.is_file():
        return {}
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {k: v for k, v in data.items() if not k.startswith("_")}


def _costo_etapa(model: str, s: StageStats) -> float | None:
    """El costo que informó la API si vino en todas las llamadas; si no, el calculado con los precios."""
    if s.calls and s.usage.llamadas_con_costo == s.calls:
        return round(s.usage.costo_api, 6)
    return estimate_cost(model, s.usage)


def estimate_cost(model: str, usage: Usage) -> float | None:
    price = load_pricing().get(model)
    if not price or price.get("input") is None or price.get("output") is None:
        return None
    cached_price = price.get("cached_input")
    if cached_price is None:
        cached_price = price["input"]
    write_price = price.get("cache_write")
    if write_price is None:
        write_price = price["input"]
    uncached = usage.input_tokens - usage.cached_input_tokens - usage.tokens_escritura_cache
    cost = (
        uncached * price["input"]
        + usage.cached_input_tokens * cached_price
        + usage.tokens_escritura_cache * write_price
        + usage.output_tokens * price["output"]
    ) / 1_000_000
    return round(cost, 6)


# --------------------------------------------------------------------------- client


SIMPLE_SCHEMA_PROVIDERS = {"gemini", "ollama"}
_DROP_KEYS = {"additionalProperties", "default", "minLength", "maxLength", "minimum", "maximum",
              "minItems", "maxItems", "pattern", "format", "title"}


def sanitize_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reduce tool schemas to the subset accepted by Gemini/Ollama function calling.

    Drops validation keywords (Pydantic re-validates every argument anyway) and
    turns ``anyOf: [X, null]`` into ``X`` with ``nullable: true``.
    """

    def clean(node: Any) -> Any:
        if isinstance(node, list):
            return [clean(n) for n in node]
        if not isinstance(node, dict):
            return node
        if "anyOf" in node:
            options = [o for o in node["anyOf"] if o.get("type") != "null"]
            if len(options) == 1:
                merged = {**{k: v for k, v in node.items() if k != "anyOf"}, **options[0], "nullable": True}
                return clean(merged)
        return {k: clean(v) for k, v in node.items() if k not in _DROP_KEYS}

    return [clean(t) for t in tools]


RATE_LIMIT_RETRIES = 6
NO_SEED_PROVIDERS = {"gemini"}


def is_quota_exhausted(error: Any) -> bool:
    """True when a 429 is a daily/free-tier quota (waiting minutes won't help).

    Gemini names the exceeded quota in the error body, e.g.
    «GenerateRequestsPerDayPerProjectPerModel-FreeTier»."""

    if not error:
        return False
    text = str(getattr(error, "body", None) or error)
    return "PerDay" in text or "per day" in text.lower()


def _retry_delay(exc: Exception, default: float) -> float:
    """Seconds suggested by the provider (Gemini sends «retryDelay: '27s'»), plus a margin."""

    match = re.search(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", str(getattr(exc, "body", "") or exc))
    return float(match.group(1)) + 2 if match else default


def _env(name: str | None) -> str | None:
    if not name:
        return None
    v = os.getenv(name)
    return v.strip() if v and v.strip() else None


class OpenAICompatibleChatModel:
    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        max_retries: int = 4,
        timeout: float = 300,
        temperature: float | None = None,
        seed: int | None = None,
    ) -> None:
        from openai import OpenAI

        self.provider = provider or _env("OVERSAIGHT_PROVIDER") or "openai"
        if self.provider not in PROVIDERS:
            raise ValueError(f"provider desconocido: {self.provider}. Opciones: {list(PROVIDERS)}")
        preset = PROVIDERS[self.provider]
        self.model = model or _env("OVERSAIGHT_MODEL") or preset["default_model"]
        key = api_key or _env(preset["key_env"])
        if self.provider == "gemini":
            key = key or _env("GOOGLE_API_KEY")
        if preset["key_env"] and not key:
            raise MissingAPIKeyError(f"Falta {preset['key_env']} para el proveedor {self.provider}.")
        self.base_url = base_url or _env("OVERSAIGHT_BASE_URL") or preset["base_url"]
        self.max_tokens_param = preset["max_tokens_param"]
        self.max_retries = max_retries
        self.temperature = temperature
        self.seed = seed
        self.client = OpenAI(api_key=key or "not-needed", base_url=self.base_url, timeout=timeout)

    def chat(self, messages, *, tools=None, json_mode=False, max_tokens=16000) -> ChatResponse:
        from openai import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError

        kwargs: dict[str, Any] = {"model": self.model, "messages": messages,
                                  self.max_tokens_param: max_tokens}
        if tools:
            kwargs["tools"] = sanitize_tools(tools) if self.provider in SIMPLE_SCHEMA_PROVIDERS else tools
            kwargs["tool_choice"] = "auto"
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        # Gemini (vía OpenAI-compatible) rechaza `seed`: ahí la semilla solo numera la repetición.
        if self.seed is not None and self.provider not in NO_SEED_PROVIDERS:
            kwargs["seed"] = self.seed

        rate_limited = 0
        attempt = 0
        while True:
            start = time.perf_counter()
            try:
                resp = self.client.chat.completions.create(**kwargs)
                break
            except RateLimitError as exc:
                # Cuota diaria agotada: no tiene sentido esperar; se corta y se retoma otro día.
                # Límite por minuto: se espera a que se libere la ventana.
                if is_quota_exhausted(exc) or rate_limited + 1 >= RATE_LIMIT_RETRIES:
                    raise
                rate_limited += 1
                time.sleep(_retry_delay(exc, default=30.0 * rate_limited))
            except (APIConnectionError, APITimeoutError, InternalServerError):
                attempt += 1
                if attempt == self.max_retries:
                    raise
                time.sleep(2 ** attempt)
        latency = time.perf_counter() - start

        choice = resp.choices[0]
        msg = choice.message
        calls: list[ToolCall] = []
        for tc in msg.tool_calls or []:
            raw = tc.function.arguments or "{}"
            try:
                args, err = json.loads(raw), None
            except json.JSONDecodeError as exc:
                args, err = {}, f"JSON inválido en los argumentos: {exc}"
            calls.append(ToolCall(tc.id, tc.function.name, args, raw, err))

        u = resp.usage
        entrada = getattr(u, "prompt_tokens_details", None) if u is not None else None
        salida = getattr(u, "completion_tokens_details", None) if u is not None else None
        cached = (getattr(entrada, "cached_tokens", 0) or 0) if entrada is not None else 0
        escritura = (getattr(entrada, "cache_write_tokens", 0) or 0) if entrada is not None else 0
        razonamiento = (getattr(salida, "reasoning_tokens", 0) or 0) if salida is not None else 0
        costo = getattr(u, "cost", None) if u is not None else None  # OpenRouter lo suma al uso
        usage = Usage(
            input_tokens=(u.prompt_tokens if u else 0) or 0,
            output_tokens=(u.completion_tokens if u else 0) or 0,
            cached_input_tokens=cached,
            tokens_escritura_cache=escritura,
            tokens_razonamiento=razonamiento,
            costo_api=float(costo) if costo is not None else 0.0,
            llamadas_con_costo=int(costo is not None),
        )
        assistant: dict[str, Any] = {"role": "assistant", "content": msg.content}
        if msg.tool_calls:
            assistant["tool_calls"] = []
            for c, tc in zip(calls, msg.tool_calls, strict=True):
                entry: dict[str, Any] = {"id": c.id, "type": "function",
                                         "function": {"name": c.name, "arguments": c.raw_arguments}}
                # Gemini 3 exige devolver la thought_signature de cada tool call en el turno siguiente.
                extra = getattr(tc, "extra_content", None) or (tc.model_extra or {}).get("extra_content")
                if extra:
                    entry["extra_content"] = extra
                assistant["tool_calls"].append(entry)
        return ChatResponse(msg.content, calls, usage, latency, assistant, choice.finish_reason)


def default_chat_model(**kwargs: Any) -> OpenAICompatibleChatModel:
    return OpenAICompatibleChatModel(**kwargs)


# --------------------------------------------------------------------------- fake


class ScriptedChatModel:
    """Deterministic stand-in for tests and offline demos.

    ``script`` is a list of callables ``(messages, tools) -> ChatResponse`` or
    ready ``ChatResponse`` objects, consumed in order.
    """

    provider = "fake"
    model = "scripted"

    def __init__(self, script: list[ChatResponse | Callable[..., ChatResponse]]) -> None:
        self.script = list(script)
        self.calls: list[list[dict[str, Any]]] = []

    def chat(self, messages, *, tools=None, json_mode=False, max_tokens=16000) -> ChatResponse:
        self.calls.append([dict(m) for m in messages])
        if not self.script:
            raise RuntimeError("ScriptedChatModel sin respuestas restantes.")
        step = self.script.pop(0)
        return step(messages, tools) if callable(step) else step


def tool_response(*calls: tuple[str, dict[str, Any]], content: str | None = None,
                  usage: Usage | None = None) -> ChatResponse:
    """Helper to build a scripted assistant turn that calls tools."""

    tcs = [ToolCall(f"call_{i}", name, args, json.dumps(args, ensure_ascii=False))
           for i, (name, args) in enumerate(calls)]
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if tcs:
        msg["tool_calls"] = [{"id": c.id, "type": "function",
                              "function": {"name": c.name, "arguments": c.raw_arguments}} for c in tcs]
    return ChatResponse(content, tcs, usage or Usage(1000, 200), 0.01, msg, "tool_calls" if tcs else "stop")


def text_response(content: str, usage: Usage | None = None) -> ChatResponse:
    return ChatResponse(content, [], usage or Usage(1000, 200), 0.01,
                        {"role": "assistant", "content": content}, "stop")
