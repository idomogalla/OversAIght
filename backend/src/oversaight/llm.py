"""El único módulo que conoce al proveedor del LLM: arma el modelo de chat de un agente y calcula su costo.

Los parámetros de cada agente están en `config/sistema/agentes/<nombre>.yaml` y quedan fijos para que dos
corridas sean comparables. El modelo es un `ChatOpenAI` de LangChain (endpoint compatible con OpenAI), que es
lo que esperan LangGraph y `mlflow.langchain.autolog()`. La clave se lee solo del entorno y nunca se registra.
El costo de una llamada es el que informa el proveedor (OpenRouter: `usage.cost`) o, si no, el de
`config/sistema/precios.yaml`; un modelo sin precio da `None`: no se inventa.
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


def modelo(config: ConfigAgente) -> BaseChatModel:
    """El modelo de chat del agente; `FaltaClaveError` si el proveedor pide una clave que no está."""
    endpoint, variable = PROVEEDORES[config.proveedor]
    clave = os.getenv(variable) if variable else "local"
    if not clave:
        raise FaltaClaveError(f"Falta {variable} en el entorno para el proveedor {config.proveedor}.")
    return ChatOpenAI(model=config.modelo, temperature=config.temperatura, seed=config.seed,
                      base_url=endpoint, api_key=SecretStr(clave))


def _precios() -> dict:
    return yaml.safe_load(rutas.config_precios().read_text(encoding="utf-8"))


def uso(mensaje: AIMessage) -> dict:
    """Tokens de entrada, de caché y de salida de una respuesta del modelo."""
    datos = mensaje.usage_metadata or {}
    return {"entrada": datos.get("input_tokens", 0), "salida": datos.get("output_tokens", 0),
            "cache": (datos.get("input_token_details") or {}).get("cache_read", 0),
            "cache_escrita": (datos.get("input_token_details") or {}).get("cache_creation", 0)}


def costo(nombre_modelo: str, mensaje: AIMessage) -> Decimal | None:
    """USD de una respuesta: el que informa el proveedor o, si no, el de los precios; `None` sin precio."""
    informado = (mensaje.response_metadata.get("token_usage") or {}).get("cost")
    if informado is not None:
        return Decimal(str(informado))
    precio = _precios().get(nombre_modelo)
    if precio is None:
        return None
    tokens = uso(mensaje)
    entrada = Decimal(str(precio["input"]))
    leida = Decimal(str(precio.get("cached_input", precio["input"])))
    escrita = Decimal(str(precio.get("cache_write", precio["input"])))
    normal = tokens["entrada"] - tokens["cache"] - tokens["cache_escrita"]
    return (normal * entrada + tokens["cache"] * leida + tokens["cache_escrita"] * escrita
            + tokens["salida"] * Decimal(str(precio["output"]))) / MILLON
