"""Una lectura de un grupo de pedidos: el pedido al LLM, la verificación y, si algo no verifica, un solo
reintento con el error concreto en la conversación (la escalera). Sin cascada a otro modelo.

Una llamada que falla por límite o conexión hasta su tope (`llm.LLMError`) o una respuesta que no cumple el
esquema después del reintento dejan la lectura fallida: nunca un valor de relleno. Una respuesta cortada (por
largo o por filtro) cuenta como una que no cumple el esquema: se pagó y va a la escalera. Si el reintento no
trae una respuesta legible, queda lo de la primera y el fallo se anota aparte: los pedidos que la primera ya
contestó no se vuelven agotados. Cada llamada deja sus
métricas (modelo que respondió, tokens, costo y duración) para el registro, sin el texto del informe.
"""
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from string import Template

import yaml
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import ValidationError

from oversaight import llm
from oversaight.completado import esquema
from oversaight.completado.pedidos import Pedido
from oversaight.completado.verificar import Item, items, sueltas

PROMPT = Path(__file__).parent / "prompt.md"


@dataclass(frozen=True)
class Prompt:
    """El prompt versionado: su versión y sus secciones (`sistema`, una por tipo y `correccion`)."""

    version: str
    secciones: dict[str, str]


def cargar_prompt() -> Prompt:
    """Lee `prompt.md`: frontmatter con `version` y secciones `## nombre`."""
    _, cabecera, cuerpo = PROMPT.read_text(encoding="utf-8").split("---\n", 2)
    partes = re.split(r"^## (\w+)\n", cuerpo, flags=re.MULTILINE)[1:]
    return Prompt(str(yaml.safe_load(cabecera)["version"]),
                  {nombre: texto.strip() for nombre, texto in zip(partes[::2], partes[1::2], strict=True)})


@dataclass
class Lectura:
    """Lo que dejó una lectura: los ítems de su última respuesta, si falló y las llamadas que hizo."""

    indice: int
    items: list[Item] = field(default_factory=list)
    fallo: str | None = None
    sin_respuesta: bool = False  # la llamada falló: el modelo no respondió
    fallo_reintento: str | None = None  # el reintento no trajo una respuesta legible
    sueltas: list[dict] = field(default_factory=list)  # respuestas de ningún pedido, con su intento
    reintento: bool = False
    llamadas: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class Contexto:
    """Con qué se lee: la configuración, el prompt y cómo se arma el modelo de cada lectura."""

    config: llm.ConfigCompletado
    prompt: Prompt
    fabricar: Callable[[int], BaseChatModel]


def _campo(numero: int, pedido: Pedido) -> str:
    detalle = [f"período «{pedido.periodo}»"] if pedido.periodo else []
    detalle += [f"calificación: {pedido.descripcion}"] if pedido.descripcion else []
    return f"- [{numero}] {pedido.campo}" + (f" ({'; '.join(detalle)})" if detalle else "")


def mensajes(grupo: list[Pedido], prompt: Prompt) -> list:
    """El pedido: las reglas, qué se pide (campo y período, nunca el valor de las reglas) y el fragmento."""
    primero = grupo[0]
    numerados = [_campo(numero, pedido) for numero, pedido in enumerate(grupo, 1)]
    pedido = "\n".join([prompt.secciones[primero.tipo], "", "Se pide:", *numerados, "",
                        f"Fragmento (página {primero.pagina}):", "<<<", primero.fragmento, ">>>"])
    return [SystemMessage(prompt.secciones["sistema"]), HumanMessage(pedido)]


def _parsear(tipo: str, respuesta: AIMessage):
    """La respuesta en su esquema, o el error."""
    if respuesta.additional_kwargs.get("refusal"):
        return None, "el modelo rechazó el pedido"
    try:
        return esquema.ESQUEMAS[tipo].model_validate_json(respuesta.text), None
    except ValidationError as error:
        return None, f"la respuesta no cumple el esquema ({error.error_count()} error(es))"


def _llamada(contexto: Contexto, respuesta: AIMessage, indice: int, duracion_ms: int,
             reintentos: dict[str, int]) -> dict:
    costo = llm.costo(contexto.config.modelo, respuesta)
    return {"lectura": indice, "duracion_ms": duracion_ms, "modelo_respondio": llm.respondio(respuesta),
            **llm.uso(respuesta), "costo_usd": None if costo is None else float(costo),
            "reintentos_limite": reintentos["limite"], "reintentos_conexion": reintentos["conexion"]}


def _sin_repetir(antes: list[Item], nuevos: list[Item]) -> list[Item]:
    """Lo verificado en la primera respuesta de un pedido que la corrección no volvió a verificar: el
    reintento no borra lo que ya estaba bien."""
    cubiertos = {item.pedido.clave for item in nuevos if item.dato is not None}
    return [item for item in antes if item.dato is not None and item.pedido.clave not in cubiertos]


def _responder(modelo, conversacion: list,
               contexto: Contexto) -> tuple[AIMessage | None, int | None, str | None, dict[str, int]]:
    """La respuesta, su duración, si no sirve (cortada) el motivo, y los reintentos por límite y por
    conexión; `(None, None, motivo, reintentos)` si el proveedor no respondió."""
    try:
        respuesta, duracion_ms, reintentos = llm.invocar(modelo, conversacion, contexto.config)
    except llm.LLMError as error:
        return error.respuesta, error.duracion_ms, str(error), error.reintentos
    return respuesta, duracion_ms, None, reintentos


def _cerrar(lectura: Lectura, fallo: str | None, intento: int) -> Lectura:
    """La lectura sin respuesta legible en este intento: en el reintento, queda lo de la primera."""
    if intento:
        lectura.fallo_reintento = fallo
    else:
        lectura.fallo = fallo
    return lectura


def leer(grupo: list[Pedido], indice: int, contexto: Contexto) -> Lectura:
    """La lectura `indice` (desde 0) del grupo, con a lo sumo un reintento."""
    formato = llm.formato(grupo[0].tipo, esquema.json_schema(grupo[0].tipo))
    modelo = contexto.fabricar(indice).bind(response_format=formato)
    conversacion, lectura = mensajes(grupo, contexto.prompt), Lectura(indice)
    for intento in range(2):
        respuesta, duracion_ms, cortada, reintentos = _responder(modelo, conversacion, contexto)
        if respuesta is None:
            lectura.sin_respuesta = True
            return _cerrar(lectura, cortada, intento)
        lectura.llamadas.append(_llamada(contexto, respuesta, indice, duracion_ms, reintentos))
        parseada, fallo = (None, cortada) if cortada else _parsear(grupo[0].tipo, respuesta)
        if parseada is None and intento:
            return _cerrar(lectura, fallo, intento)
        lectura.fallo = fallo
        nuevos = items(grupo, parseada) if parseada is not None else []
        if parseada is not None:
            lectura.sueltas += [{"intento": intento, "respuesta": r} for r in sueltas(grupo, parseada)]
        lectura.items = nuevos + _sin_repetir(lectura.items, nuevos) if intento else nuevos
        errores = [item.motivo for item in lectura.items if item.motivo]
        errores += [lectura.fallo] if lectura.fallo else []
        if not errores or intento:
            return lectura
        lectura.reintento = True
        correccion = Template(contexto.prompt.secciones["correccion"]).substitute(
            errores="\n".join(f"- {error}" for error in errores))
        conversacion = [*conversacion, respuesta, HumanMessage(correccion)]
    return lectura
