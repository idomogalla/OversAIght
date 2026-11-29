"""Una ejecución del monitoreo de punta a punta: detección, análisis (solo con downgrade), JSON y trazas.

El modelo se crea con `crear_modelo` recién cuando hay downgrade: sin downgrade no se llama al LLM ni hace
falta la clave. Cada etapa deja su evento en `runs/<run_id>/eventos.jsonl` (sin texto del informe), y cada
llamada al LLM, un evento `llm` con su duración, el modelo pedido y el que respondió, tokens, costo y versión
del prompt, con los mismos campos numéricos (`tokens_entrada`, `tokens_salida`, `costo_usd`) que suma
`evaluacion.score`. La duración de la ejecución (con la apertura del run de MLflow) va al JSON y a MLflow
(`latencia_s`).
"""
import json
import time
from collections.abc import Callable

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage

from oversaight import escalas, llm, perfiles
from oversaight.llm import ConfigAgente
from oversaight.monitoreo import grafo, herramientas, salida, skills, trazas
from oversaight.monitoreo.deteccion import Deteccion, detectar
from oversaight.registro import Corrida


def _valores_prompt(deteccion: Deteccion) -> dict[str, str]:
    """Lo que el prompt de sistema muestra de la detección y de los informes permitidos."""
    roles = ["nuevo", "anterior"] + ["previo"] * (len(deteccion.previos) - 1)
    informes = [f"- `{i['doc_id']}` ({rol}, publicado el {i['fecha_publicacion']}, datos {i['estado']})"
                for i, rol in zip((deteccion.nuevo, *deteccion.previos), roles, strict=True)]
    resumen = {"calificadora": deteccion.nuevo["calificadora"], "comparaciones": deteccion.comparaciones}
    return {"deteccion": "```json\n" + json.dumps(resumen, ensure_ascii=False, indent=2) + "\n```",
            "informes": "\n".join(informes)}


def fuentes_de_cifras(deteccion: Deteccion, historial: list[dict]) -> list[str]:
    """Los datos aprobados en los que un número del resumen puede tener fuente: notas, notches, valores,
    períodos y el año de cada publicación. Nunca el CUIT, el `doc_id` ni la fecha entera."""
    notas = [c[lado]["nota"] for c in deteccion.comparaciones for lado in ("nueva", "anterior")]
    notches = [str(c["notches"]) for c in deteccion.comparaciones if c["notches"] is not None]
    anios = [i["fecha_publicacion"][:4] for i in historial]
    valores = [str(h[c]) for i in historial for h in i["metricas"]
               for c in ("valor_literal", "periodo_original", "fecha_cierre", "meses") if h[c] is not None]
    return notas + notches + anios + valores + [n["nota"] for i in historial for n in i["notas"]]


def _analizar(corrida: Corrida, conexion, deteccion: Deteccion, config: ConfigAgente,
              crear_modelo: Callable[[], BaseChatModel]) -> tuple[grafo.Analisis, dict]:
    """El grafo del analista sobre el downgrade, con sus eventos y las versiones usadas."""
    doc_id, disponibles = deteccion.nuevo["doc_id"], skills.cargar()
    historial = herramientas.historial(conexion, deteccion)
    sistema, version = skills.prompt(disponibles, **_valores_prompt(deteccion))

    def al_responder(mensaje: AIMessage, segundos: float) -> None:
        """Cada llamada al LLM deja su evento al llegar: si el grafo se cae, el gasto ya quedó."""
        costo = llm.costo(config.modelo, mensaje)
        corrida.evento(doc_id, "llm", "fin", round(segundos * 1000), modelo=config.modelo,
                       modelo_respondio=llm.respondio(mensaje), prompt=version, **llm.uso(mensaje),
                       costo_usd=None if costo is None else float(costo))

    contexto = herramientas.Contexto([deteccion.nuevo, *deteccion.previos], historial, disponibles,
                                     al_responder=al_responder)
    with corrida.etapa(doc_id, "analisis", modelo=config.modelo, prompt=version,
                       sin_texto=contexto.sin_texto()) as fin:
        analisis = grafo.analizar(contexto, crear_modelo(), sistema, config,
                                  fuentes_de_cifras(deteccion, historial))
        fin.update(propuestas=analisis.propuestas, aceptadas=len(analisis.aceptadas),
                   descartadas=len(analisis.descartadas), rondas=analisis.rondas, skills=contexto.usadas)
    usadas = {nombre: disponibles[nombre].version for nombre in dict.fromkeys(contexto.usadas)}
    return analisis, {"prompt": version, "skills": usadas}


def _parametros(doc_id: str, config: ConfigAgente) -> dict:
    """Parámetros del run de MLflow: el informe, el modelo fijo y las versiones del prompt y las skills."""
    disponibles = skills.cargar()
    _, version = skills.prompt(disponibles, deteccion="", informes="")
    return {"doc_id": doc_id, **config.model_dump(), "prompt": version,
            **{f"skill_{nombre}": s.version for nombre, s in disponibles.items()}}


def ejecutar(corrida: Corrida, conexion, doc_id: str, config: ConfigAgente,
             crear_modelo: Callable[[], BaseChatModel]) -> dict:
    """Monitorea el informe `doc_id`, que tiene que estar en la base, y devuelve el contenido del JSON."""
    inicio = time.perf_counter()
    with trazas.run(doc_id, _parametros(doc_id, config)):
        with corrida.etapa(doc_id, "deteccion") as fin:
            deteccion = detectar(conexion, doc_id, config.previos, perfiles.cargar(), escalas.cargar())
            fin.update(alerta=deteccion.alerta, motivo=deteccion.motivo)
        analisis, versiones = None, {}
        if deteccion.alerta:
            analisis, versiones = _analizar(corrida, conexion, deteccion, config, crear_modelo)
        with corrida.etapa(doc_id, "salida") as fin:
            datos = salida.armar(deteccion, analisis, config, versiones, time.perf_counter() - inicio)
            ruta = salida.escribir(corrida.carpeta, datos)
            trazas.registrar(datos, ruta)
            fin.update(archivo=str(ruta.relative_to(corrida.carpeta)))
    return datos
