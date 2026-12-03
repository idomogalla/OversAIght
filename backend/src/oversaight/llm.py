"""El único módulo que conoce al proveedor del LLM: arma el modelo de chat de un agente y calcula su costo.

Los parámetros de cada agente están en `config/sistema/agentes/<nombre>.yaml` y quedan fijos para que dos
corridas sean comparables. El modelo es un `ChatOpenAI` de LangChain (endpoint compatible con OpenAI), que es
lo que esperan LangGraph y `mlflow.langchain.autolog()`. La clave se lee solo del entorno y nunca se registra.
El costo de una llamada es el que informa el proveedor (OpenRouter: `usage.cost`) o el de
`config/sistema/precios.yaml`; sin precio, o sin datos de uso, tokens y costo son `None`: no se inventan.

El completado (`completado.yaml`) pide salida estructurada estricta (`json_schema`), sin `temperature`, con la
semilla de cada lectura y el proveedor de destino fijo (`require_parameters`). Sus reintentos por límite y por
conexión son propios, acotados y registrados; al agotarse, `LLMError`, sin la clave. `LLMFalso` es el modelo
de los tests: respuestas fijas, sin red.
"""
import os
import time
from decimal import Decimal
from typing import Any, Literal

import httpx
import openai
import yaml
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_openai import ChatOpenAI
from openai.types.chat import ChatCompletion
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from oversaight import rutas

# proveedor → (endpoint, variable de entorno de la clave)
PROVEEDORES = {
    "openai": (None, "OPENAI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY"),
    "ollama": (os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1"), None),
}
MILLON = Decimal(1_000_000)


class FaltaClaveError(RuntimeError):
    """El proveedor pide una clave que no está en el entorno."""


class ConfigAgente(BaseModel):
    """Parámetros fijos de un agente."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proveedor: Literal["openai", "openrouter", "gemini", "ollama"]
    modelo: str = Field(min_length=1)
    temperatura: float = Field(ge=0)
    seed: int
    previos: int = Field(ge=1)
    max_pasos: int = Field(ge=1)
    reintentos_control: int = Field(ge=0)
    tope_usd: Decimal | None = Field(default=Decimal(5), gt=0)


class ConfigCompletado(BaseModel):
    """Parámetros fijos del completado con LLM: entran en la versión que se calibra."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proveedor: Literal["openai", "openrouter", "gemini", "ollama"]
    modelo: str = Field(min_length=1)
    proveedor_destino: tuple[str, ...] = Field(min_length=1)
    reasoning_effort: Literal["none", "low", "medium", "high", "xhigh", "max"]
    seed: int
    lecturas: int = Field(ge=1)
    reintentos_limite: int = Field(ge=0)
    reintentos_conexion: int = Field(ge=0)
    espera_s: float = Field(ge=0)
    timeout_s: float = Field(gt=0)
    tope_usd: Decimal | None = Field(gt=0)
    concurrencia: int = Field(ge=1)  # lecturas en vuelo a la vez, entre todos los informes


def cargar_config[C: BaseModel](nombre: str, tipo: type[C] = ConfigAgente) -> C:
    """Los parámetros del agente `nombre`, validados con su modelo."""
    datos = yaml.safe_load(rutas.config_agente(nombre).read_text(encoding="utf-8"))
    return tipo.model_validate(datos)


def endpoint(config: ConfigAgente | ConfigCompletado) -> str | None:
    """El endpoint del proveedor; `None` es el de OpenAI por defecto."""
    return PROVEEDORES[config.proveedor][0]


def _clave(proveedor: str) -> SecretStr:
    variable = PROVEEDORES[proveedor][1]
    clave = os.getenv(variable) if variable else "local"
    if not clave:
        raise FaltaClaveError(f"Falta {variable} en el entorno para el proveedor {proveedor}.")
    return SecretStr(clave)


def modelo(config: ConfigAgente) -> BaseChatModel:
    """El modelo de chat del agente; `FaltaClaveError` si el proveedor pide una clave que no está."""
    return ChatOpenAI(model=config.modelo, temperature=config.temperatura, seed=config.seed,
                      base_url=endpoint(config), api_key=_clave(config.proveedor))


def estructurado(config: ConfigCompletado, lectura: int) -> BaseChatModel:
    """El modelo de la lectura `lectura` (desde 0): semilla `seed + lectura`, sin temperatura ni reintentos
    del cliente, con el proveedor de destino fijo y sin *fallbacks*."""
    destino = {"only": list(config.proveedor_destino), "allow_fallbacks": False, "require_parameters": True}
    return ChatOpenAI(model=config.modelo, seed=config.seed + lectura, base_url=endpoint(config),
                      reasoning_effort=config.reasoning_effort, api_key=_clave(config.proveedor),
                      max_retries=0, timeout=config.timeout_s, extra_body={"provider": destino})


def formato(nombre: str, esquema: dict) -> dict:
    """El `response_format` de salida estructurada estricta con `esquema` (JSON Schema)."""
    return {"type": "json_schema", "json_schema": {"name": nombre, "strict": True, "schema": esquema}}


class LLMError(RuntimeError):
    """La llamada falló (límite o conexión hasta el tope, rechazo o respuesta ilegible), sin la clave ni el
    texto del proveedor. `respuesta`: la cortada por largo o por filtro, que se pagó y no es falla del
    proveedor. `reintentos`: los que hubo por límite y por conexión."""

    def __init__(self, mensaje: str, respuesta: AIMessage | None = None, duracion_ms: int | None = None,
                 reintentos: dict[str, int] | None = None):
        super().__init__(mensaje)
        self.respuesta, self.duracion_ms = respuesta, duracion_ms
        self.reintentos = reintentos or {"limite": 0, "conexion": 0}


def _cortada(completion: Any) -> AIMessage:
    """La respuesta cortada como mensaje vacío, con el uso y el costo que haya informado el proveedor."""
    usage = completion.usage.model_dump() if completion is not None and completion.usage else None
    metadatos = {"token_usage": usage, "model_name": completion and completion.model}
    if not usage:
        return AIMessage(content="", response_metadata=metadatos)
    cache = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    return AIMessage(content="", response_metadata=metadatos, usage_metadata={
        "input_tokens": usage["prompt_tokens"], "output_tokens": usage["completion_tokens"],
        "total_tokens": usage["total_tokens"], "input_token_details": {"cache_read": cache}})


_REINTENTABLES = {openai.RateLimitError: "límite", openai.APIConnectionError: "conexión",
                  openai.InternalServerError: "conexión"}


def _reintento(error: Exception, config: ConfigCompletado, intentos: dict, ms: int) -> str:
    """`limite` o `conexion` si el error se reintenta y le queda tope; si no, `LLMError` sin su texto."""
    nombre = next((n for clase, n in _REINTENTABLES.items() if isinstance(error, clase)), None)
    tipo = nombre and nombre.replace("í", "i").replace("ó", "o")
    if tipo and intentos[tipo] < getattr(config, f"reintentos_{tipo}"):
        return tipo
    cortada = isinstance(error, openai.LengthFinishReasonError | openai.ContentFilterFinishReasonError)
    motivo = (f"error de {nombre} del proveedor tras {intentos[tipo]} reintento(s)" if tipo
              else f"la respuesta quedó cortada ({type(error).__name__})" if cortada
              else f"el proveedor rechazó el pedido (HTTP {error.status_code})"  # 400, 401…: no se reintenta
              if isinstance(error, openai.APIStatusError) else f"la llamada falló ({type(error).__name__})")
    pagada = (_cortada(error.completion), ms) if cortada else (None, None)
    raise LLMError(motivo, *pagada, intentos) from None


def invocar(modelo_: Runnable, mensajes: list, config: ConfigCompletado) -> tuple[AIMessage, int, dict]:
    """La respuesta, sus milisegundos y los reintentos por límite y por conexión. Límite, conexión y 5xx se
    reintentan con espera creciente hasta su tope; después, o ante otro error, `LLMError`."""
    intentos, inicio = {"limite": 0, "conexion": 0}, time.perf_counter()
    while True:
        try:
            return modelo_.invoke(mensajes), round((time.perf_counter() - inicio) * 1000), intentos
        except Exception as error:
            tipo = _reintento(error, config, intentos, round((time.perf_counter() - inicio) * 1000))
        intentos[tipo] += 1
        time.sleep(config.espera_s * 2 ** (intentos[tipo] - 1))


def respondio(mensaje: AIMessage) -> str | None:
    """El modelo que informó el proveedor (OpenRouter puede rutear a otro); `None` si no lo informa."""
    return mensaje.response_metadata.get("model_name")


def _precios() -> dict:
    return yaml.safe_load(rutas.config_precios().read_text(encoding="utf-8"))


USO = ("tokens_entrada", "tokens_salida", "tokens_cache", "tokens_cache_escrita")


def uso(mensaje: AIMessage) -> dict:
    """Tokens de entrada, de salida y de caché de una respuesta; todos `None` si no trae datos de uso."""
    datos = mensaje.usage_metadata
    if not datos:
        return dict.fromkeys(USO)
    detalle = datos.get("input_token_details") or {}
    return {"tokens_entrada": datos.get("input_tokens", 0), "tokens_salida": datos.get("output_tokens", 0),
            "tokens_cache": detalle.get("cache_read", 0),
            "tokens_cache_escrita": detalle.get("cache_creation", 0)}


def costo(nombre_modelo: str, mensaje: AIMessage) -> Decimal | None:
    """USD de una respuesta: el informado o el de los precios; `None` sin precio o sin datos de uso."""
    informado = (mensaje.response_metadata.get("token_usage") or {}).get("cost")
    if informado is not None:
        return Decimal(str(informado))
    precio, tokens = _precios().get(nombre_modelo), uso(mensaje)
    if precio is None or tokens["tokens_entrada"] is None:
        return None
    entrada = Decimal(str(precio["input"]))
    leida = Decimal(str(precio.get("cached_input", precio["input"])))
    escrita = Decimal(str(precio.get("cache_write", precio["input"])))
    normal = tokens["tokens_entrada"] - tokens["tokens_cache"] - tokens["tokens_cache_escrita"]
    return (normal * entrada + tokens["tokens_cache"] * leida + tokens["tokens_cache_escrita"] * escrita
            + tokens["tokens_salida"] * Decimal(str(precio["output"]))) / MILLON


def error_falso(tipo: Literal["limite", "conexion", "rechazo", "filtro", "largo"]) -> Exception:
    """Un error del cliente, para tests sin el SDK; el de `largo` trae la cortada con uso y USD 0,002."""
    pedido = httpx.Request("POST", "https://openrouter.ai/api/v1")
    cortada = ChatCompletion.model_validate({
        "id": "falso", "object": "chat.completion", "created": 0, "model": "openai/gpt-6-luna",
        "choices": [{"index": 0, "finish_reason": "length", "message": {"role": "assistant", "content": ""}}],
        "usage": {"prompt_tokens": 1000, "completion_tokens": 50, "total_tokens": 1050, "cost": 0.002}})
    http = {codigo: httpx.Response(codigo, request=pedido) for codigo in (400, 429)}
    return {"limite": lambda: openai.RateLimitError("límite", response=http[429], body=None),
            "conexion": lambda: openai.APIConnectionError(request=pedido),
            "rechazo": lambda: openai.BadRequestError("no soportado", body=None, response=http[400]),
            "filtro": openai.ContentFilterFinishReasonError,
            "largo": lambda: openai.LengthFinishReasonError(completion=cortada)}[tipo]()


class LLMFalso(BaseChatModel):
    """Modelo de chat con respuestas fijas, para los tests: `recibidos` guarda los mensajes de cada llamada y
    `parametros`, sus argumentos (como `response_format`). Una respuesta que es una excepción se lanza."""

    respuestas: list[Any]  # AIMessage o Exception; `Any` para que pydantic no convierta la excepción
    recibidos: list[list] = Field(default_factory=list)
    parametros: list[dict] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "falso"

    def bind_tools(self, tools, **kwargs) -> "LLMFalso":
        """Las tools no cambian las respuestas fijas."""
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.recibidos.append(list(messages))
        self.parametros.append(kwargs)
        respuesta = self.respuestas[len(self.recibidos) - 1]
        if isinstance(respuesta, Exception):
            raise respuesta
        return ChatResult(generations=[ChatGeneration(message=respuesta)])
