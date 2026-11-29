"""El único módulo que conoce al proveedor del LLM: arma el modelo de chat de un agente y calcula su costo.

Los parámetros de cada agente están en `config/sistema/agentes/<nombre>.yaml` y quedan fijos para que dos
corridas sean comparables. El modelo es un `ChatOpenAI` de LangChain (endpoint compatible con OpenAI), que es
lo que esperan LangGraph y `mlflow.langchain.autolog()`. La clave se lee solo del entorno y nunca se registra.
El costo de una llamada es el que informa el proveedor (OpenRouter: `usage.cost`) o, si no, el de
`config/sistema/precios.yaml`; un modelo sin precio da `None`: no se inventa. Una respuesta sin datos de uso
da tokens `None`, no cero, y sin costo informado tampoco tiene costo.
"""
import os
from decimal import Decimal
from typing import Literal

import yaml
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI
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


def cargar_config(nombre: str) -> ConfigAgente:
    """Los parámetros del agente `nombre`, validados."""
    datos = yaml.safe_load(rutas.config_agente(nombre).read_text(encoding="utf-8"))
    return ConfigAgente.model_validate(datos)


def endpoint(config: ConfigAgente) -> str | None:
    """El endpoint del proveedor; `None` es el de OpenAI por defecto."""
    return PROVEEDORES[config.proveedor][0]


def modelo(config: ConfigAgente) -> BaseChatModel:
    """El modelo de chat del agente; `FaltaClaveError` si el proveedor pide una clave que no está."""
    variable = PROVEEDORES[config.proveedor][1]
    clave = os.getenv(variable) if variable else "local"
    if not clave:
        raise FaltaClaveError(f"Falta {variable} en el entorno para el proveedor {config.proveedor}.")
    return ChatOpenAI(model=config.modelo, temperature=config.temperatura, seed=config.seed,
                      base_url=endpoint(config), api_key=SecretStr(clave))


def respondio(mensaje: AIMessage) -> str | None:
    """El modelo que informó el proveedor en la respuesta (OpenRouter puede rutear a otro); `None` si no lo
    informa."""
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
    """USD de una respuesta: el que informa el proveedor o, si no, el de los precios; `None` sin precio o sin
    datos de uso."""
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
