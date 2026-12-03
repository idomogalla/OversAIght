"""El análisis del downgrade como grafo de LangGraph: un analista ReAct con tools y un control en código.

    analista ──tool calls──▶ herramientas ──entregó──▶ controlar ──errores y queda reintento──▶ analista
       │                          └──otra tool──▶ analista            └──ok o sin reintentos──▶ fin
       └──sin tool calls──▶ recordar ──▶ analista

Al grafo se llega solo si la detección (código) encontró un downgrade: el LLM no decide si hay alerta. El
analista elige qué informes leer y qué skills cargar, y termina con `entregar_analisis`. `controlar` acepta
las causas cuya cita está literal en su página y descarta las demás; los errores concretos vuelven al analista
`reintentos_control` veces. Al llegar a `max_pasos` llamadas al LLM, el grafo termina con lo que haya.
"""
import operator
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from oversaight.llm import ConfigAgente
from oversaight.monitoreo import control
from oversaight.monitoreo.herramientas import ENTREGAR, Contexto, armar

PEDIDO = "Analizá las causas del downgrade y terminá llamando a entregar_analisis."
RECORDATORIO = "Para terminar tenés que llamar a entregar_analisis con las causas y el resumen."


class Estado(TypedDict):
    """Estado del grafo: la conversación y lo que dejó el control (causas de todas las rondas)."""

    messages: Annotated[list[AnyMessage], add_messages]
    rondas: int
    propuestas: int
    claves_propuestas: Annotated[list[tuple], operator.add]
    aceptadas: Annotated[list[dict], operator.add]
    descartadas: list[dict]
    errores_ronda: list[str]
    resumen: str | None
    errores_resumen: list[str]
    duraciones: Annotated[list[float], operator.add]  # segundos de cada llamada al LLM, en orden


@dataclass(frozen=True)
class Analisis:
    """Lo que deja el grafo para la salida."""

    aceptadas: list[dict]
    descartadas: list[dict]
    propuestas: int
    resumen: str | None
    errores_resumen: list[str]
    rondas: int
    mensajes: list[AnyMessage]
    duraciones: list[float]


def _pasos(estado: Estado) -> int:
    return sum(isinstance(m, AIMessage) for m in estado["messages"])


def _ultimo(estado: Estado) -> AIMessage:
    return next(m for m in reversed(estado["messages"]) if isinstance(m, AIMessage))


def _entrega(estado: Estado) -> dict | None:
    """Los argumentos de la última entrega válida del último mensaje del analista, o `None`."""
    validas = {m.tool_call_id for m in estado["messages"]
               if isinstance(m, ToolMessage) and m.name == ENTREGAR and m.status != "error"}
    entregas = [c for c in _ultimo(estado).tool_calls if c["name"] == ENTREGAR and c["id"] in validas]
    return entregas[-1]["args"] if entregas else None


def _clave(causa: dict) -> tuple:
    return causa["doc_id"], causa["pagina"], control.normalizar(causa["cita"])


def _misma_causa(causa: dict) -> tuple:
    """Una causa corregida en otra ronda puede cambiar página y cita, pero no su enunciado ni su informe."""
    return causa["doc_id"], control.normalizar(causa["enunciado"])


def _controlar(estado: Estado, documentos: dict, datos: list[str]) -> dict:
    """Controla la última entrega: causas aceptadas (sin repetir) o descartadas, y cifras del resumen.

    `propuestas` suma las causas distintas de la entrega que no se habían propuesto en otra ronda (aceptadas
    o descartadas). Cada rechazo es una entrada, con `id` «ronda-posición» (único en el JSON y el mismo en dos
    corridas iguales); una descartada que después se acepta corregida sale de `descartadas`."""
    entrega = control.AnalisisDowngrade.model_validate(_entrega(estado))
    ronda, vistas = estado["rondas"] + 1, {_clave(a) for a in estado["aceptadas"]}
    nuevas = {_clave(c.model_dump()) for c in entrega.causas} - set(estado["claves_propuestas"])
    aceptadas, descartadas = [], []
    for posicion, causa in enumerate(entrega.causas, start=1):
        error = control.error_de_causa(causa, documentos)
        if error:
            descartadas.append(causa.model_dump() | {"id": f"{ronda}-{posicion}", "error": error,
                                                     "ronda": ronda})
        elif _clave(causa.model_dump()) not in vistas:
            vistas.add(_clave(causa.model_dump()))
            aceptadas.append(causa.model_dump())
    citas = [a["cita"] for a in [*estado["aceptadas"], *aceptadas]]
    sin_fuente = control.cifras_sin_fuente(entrega.resumen, [*citas, *datos])
    errores = [f"- causa «{d['enunciado']}»: {d['error']}" for d in descartadas]
    errores += [f"- el resumen trae {n}, que no está en ninguna cita aceptada ni en los datos"
                for n in sin_fuente]
    corregidas = {_misma_causa(a) for a in [*estado["aceptadas"], *aceptadas]}
    historial = [d for d in [*estado["descartadas"], *descartadas] if _misma_causa(d) not in corregidas]
    return {"rondas": ronda, "propuestas": estado["propuestas"] + len(nuevas),
            "claves_propuestas": sorted(nuevas),
            "aceptadas": aceptadas, "descartadas": historial, "errores_ronda": errores,
            "resumen": entrega.resumen, "errores_resumen": sin_fuente}


def _corregir(estado: Estado) -> dict:
    return {"messages": [HumanMessage("El control rechazó lo siguiente. Corregilo y volvé a llamar a "
                                      "entregar_analisis (las causas ya aceptadas se conservan):\n"
                                      + "\n".join(estado["errores_ronda"]))]}


def _herramientas(tools: list) -> Callable[[Estado], dict]:
    """Corre las tool calls válidas y responde con un error cada una con JSON inválido: ninguna queda sin
    respuesta, que el proveedor rechazaría la conversación. Una inválida sin `id` no admite `ToolMessage`:
    el error le llega al analista como mensaje de la persona."""
    nodo = ToolNode(tools)

    def correr(estado: Estado) -> dict:
        """Las respuestas a todas las tool calls del último mensaje."""
        ultimo = estado["messages"][-1]
        respuestas = nodo.invoke(estado)["messages"] if ultimo.tool_calls else []
        for c in ultimo.invalid_tool_calls:
            texto = (f"Error: argumentos que no son JSON válido para {c.get('name')}; volvé a llamarla con "
                     "JSON válido.")
            nombre, con_id = c.get("name") or "", c.get("id")
            respuestas.append(ToolMessage(texto, tool_call_id=con_id, name=nombre, status="error")
                              if con_id else HumanMessage(texto))
        return {"messages": respuestas}

    return correr


def _rutas(config: ConfigAgente) -> dict:
    """Las decisiones de las aristas condicionales: a qué nodo sigue cada uno."""
    def quedan(estado: Estado) -> bool:
        """Si quedan llamadas al LLM antes del tope."""
        return _pasos(estado) < config.max_pasos

    def tras_analista(estado: Estado) -> str:
        """Tools si las pidió; si no, recordarle que entregue (o terminar en el tope)."""
        ultimo = estado["messages"][-1]
        pidio = ultimo.tool_calls or ultimo.invalid_tool_calls
        return "herramientas" if pidio else "recordar" if quedan(estado) else END

    def tras_herramientas(estado: Estado) -> str:
        """Al control si entregó; si no, de vuelta al analista (o terminar en el tope)."""
        return "controlar" if _entrega(estado) else "analista" if quedan(estado) else END

    def tras_controlar(estado: Estado) -> str:
        """Vuelve al analista con los errores si quedan reintentos y llamadas; si no, termina."""
        reintento = estado["errores_ronda"] and estado["rondas"] <= config.reintentos_control
        return "corregir" if reintento and quedan(estado) else END

    return {"analista": tras_analista, "herramientas": tras_herramientas, "controlar": tras_controlar}


def armar_grafo(contexto: Contexto, modelo: BaseChatModel, sistema: str, config: ConfigAgente,
                datos: list[str]):
    """El grafo compilado de una ejecución; `datos`: textos de los datos aprobados (fuente de cifras)."""
    tools = armar(contexto)
    con_tools = modelo.bind_tools(tools)
    documentos = {i["doc_id"]: control.paginas(contexto.texto(i["doc_id"]) or "") for i in contexto.informes}

    def analista(estado: Estado) -> dict:
        """Una llamada al LLM con el prompt de sistema y la conversación."""
        contexto.antes_de_llamar()
        inicio = time.perf_counter()
        respuesta = con_tools.invoke([SystemMessage(sistema), *estado["messages"]])
        segundos = time.perf_counter() - inicio
        contexto.al_responder(respuesta, segundos)
        return {"messages": [respuesta], "duraciones": [segundos]}

    grafo = StateGraph(Estado)
    grafo.add_node("analista", analista)
    grafo.add_node("herramientas", _herramientas(tools))
    grafo.add_node("recordar", lambda e: {"messages": [HumanMessage(RECORDATORIO)]})
    grafo.add_node("controlar", lambda e: _controlar(e, documentos, datos))
    grafo.add_node("corregir", _corregir)
    grafo.add_edge(START, "analista")
    for nodo, ruta in _rutas(config).items():
        grafo.add_conditional_edges(nodo, ruta)
    grafo.add_edge("recordar", "analista")
    grafo.add_edge("corregir", "analista")
    return grafo.compile()


def analizar(contexto: Contexto, modelo: BaseChatModel, sistema: str, config: ConfigAgente,
             datos: list[str]) -> Analisis:
    """Corre el grafo hasta que el analista entrega y pasa el control, agota reintentos o llega al tope."""
    grafo = armar_grafo(contexto, modelo, sistema, config, datos)
    inicial = {"messages": [HumanMessage(PEDIDO)], "rondas": 0, "propuestas": 0, "claves_propuestas": [],
               "aceptadas": [], "descartadas": [], "errores_ronda": [], "resumen": None,
               "errores_resumen": [], "duraciones": []}
    final = grafo.invoke(inicial, {"recursion_limit": 4 * config.max_pasos + 10})
    return Analisis(final["aceptadas"], final["descartadas"], final["propuestas"], final["resumen"],
                    final["errores_resumen"], final["rondas"], final["messages"], final["duraciones"])
