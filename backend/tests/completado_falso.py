"""Apoyo de los tests del completado con LLM (D01b): configuración, respuestas y un contexto con `LLMFalso`.

`respuesta(datos)` es lo que devolvería el modelo con salida estructurada: el JSON como texto, con uso de
tokens, costo informado y el modelo que respondió. `contexto(respuestas)` da el `Contexto` y el falso, que
guarda los mensajes y los parámetros de cada llamada. `LLMSegunPedido` responde según el tipo de pedido (el
nombre de su `response_format`), para corridas de varios informes en las que el orden de las llamadas no es
fijo. Los valores y los textos son inventados.
"""
import json
from collections.abc import Callable

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from oversaight import llm
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt

MODELO_RESPONDIO = "openai/gpt-6-luna-20261101"


def config(**cambios) -> llm.ConfigCompletado:
    """La configuración del sistema sin esperas entre reintentos (o con `cambios`)."""
    base = llm.cargar_config("completado", llm.ConfigCompletado).model_dump()
    return llm.ConfigCompletado.model_validate({**base, "espera_s": 0, **cambios})


def respuesta(datos: dict, costo: float = 0.001) -> AIMessage:
    """La respuesta estructurada del modelo, con uso de tokens y costo informado por OpenRouter."""
    return AIMessage(json.dumps(datos, ensure_ascii=False),
                     usage_metadata={"input_tokens": 1000, "output_tokens": 50, "total_tokens": 1050},
                     response_metadata={"model_name": MODELO_RESPONDIO, "token_usage": {"cost": costo}})


def metricas(*valores: dict, costo: float = 0.001) -> AIMessage:
    """Una respuesta de métricas con `valores`."""
    return respuesta({"valores": list(valores)}, costo)


def factores(*lista: dict, costo: float = 0.001) -> AIMessage:
    """Una respuesta de factores con `lista`."""
    return respuesta({"factores": list(lista)}, costo)


def contexto(respuestas: list, **cambios) -> tuple[Contexto, llm.LLMFalso]:
    """El contexto de las lecturas con un `LLMFalso` que responde `respuestas` en orden."""
    falso = llm.LLMFalso(respuestas=respuestas)
    return Contexto(config(**cambios), cargar_prompt(), lambda lectura: falso,
                    cargar_prompt(PROMPT_FACTORES)), falso


def fragmento(pedido: str) -> str:
    """El fragmento de un mensaje de pedido (entre `<<<` y `>>>`)."""
    return pedido.split("<<<\n", 1)[1].rsplit("\n>>>", 1)[0]


class LLMSegunPedido(BaseChatModel):
    """Modelo falso que responde con `respuestas[tipo](texto del pedido)` y guarda cada llamada."""

    respuestas: dict[str, Callable[[str], dict]]
    costo: float = 0.001
    llamadas: list[dict] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "falso_segun_pedido"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        tipo = kwargs["response_format"]["json_schema"]["name"]
        self.llamadas.append({"tipo": tipo, "mensajes": list(messages), "parametros": kwargs})
        datos = self.respuestas[tipo](messages[1].content)
        return ChatResult(generations=[ChatGeneration(message=respuesta(datos, self.costo))])
