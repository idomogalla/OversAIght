"""Una ejecución del monitoreo de punta a punta: detección, análisis (solo con downgrade), JSON y trazas.

El modelo se crea recién cuando hay downgrade: sin downgrade no se llama al LLM ni hace
falta la clave. Cada etapa deja su evento en `runs/<run_id>/eventos.jsonl` (sin texto del informe), y cada
llamada al LLM, un evento `llm` con su duración, el modelo pedido y el que respondió, tokens, costo y versión
del prompt, con los mismos campos numéricos (`tokens_entrada`, `tokens_salida`, `costo_usd`) que suma
`evaluacion.score`. La duración de la ejecución (con la apertura del run de MLflow) va al JSON y a MLflow
(`latencia_s`). Después del JSON, `guardar` escribe la ejecución en la base; si falla, el JSON alcanza para
recuperarla con `oversaight cargar --run`.
"""
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from langchain_core.messages import AIMessage

from oversaight import escalas, llm, perfiles
from oversaight.base import ejecuciones
from oversaight.llm import ConfigAgente
from oversaight.monitoreo import grafo, herramientas, salida, skills, trazas
from oversaight.monitoreo.deteccion import Deteccion, detectar
from oversaight.registro import Corrida


class TopeAlcanzadoError(Exception):
    """El análisis necesita otra llamada y el presupuesto de la corrida ya se agotó."""


@dataclass
class Presupuesto:
    """Gasto de todas las llamadas de la corrida, incluso si el informe falla después."""

    tope: Decimal | None
    gastado: Decimal | None = Decimal(0)

    def comprobar(self) -> None:
        """Antes de cada llamada: sin costo conocido tampoco se puede garantizar otro llamado con tope."""
        if self.tope is not None and (self.gastado is None or self.gastado >= self.tope):
            raise TopeAlcanzadoError

    def pagar(self, costo: Decimal | None) -> None:
        """Con una llamada sin costo conocido, el total es desconocido."""
        self.gastado = None if self.gastado is None or costo is None else self.gastado + costo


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
              presupuesto: Presupuesto) -> tuple[grafo.Analisis | None, dict]:
    """El grafo del analista sobre el downgrade, con sus eventos y las versiones usadas."""
    doc_id, disponibles = deteccion.nuevo["doc_id"], skills.cargar()
    historial = herramientas.historial(conexion, deteccion)
    sistema, version = skills.prompt(disponibles, **_valores_prompt(deteccion))

    def al_responder(mensaje: AIMessage, segundos: float) -> None:
        """Cada llamada al LLM deja su evento al llegar: si el grafo se cae, el gasto ya quedó."""
        costo = llm.costo(config.modelo, mensaje)
        presupuesto.pagar(costo)
        corrida.evento(doc_id, "llm", "fin", round(segundos * 1000), modelo=config.modelo,
                       modelo_respondio=llm.respondio(mensaje), prompt=version, **llm.uso(mensaje),
                       costo_usd=None if costo is None else float(costo))

    contexto = herramientas.Contexto([deteccion.nuevo, *deteccion.previos], historial, disponibles,
                                     al_responder=al_responder, antes_de_llamar=presupuesto.comprobar)
    with corrida.etapa(doc_id, "analisis", modelo=config.modelo, prompt=version,
                       sin_texto=contexto.sin_texto()) as fin:
        try:
            presupuesto.comprobar()
            analisis = grafo.analizar(contexto, llm.modelo(config), sistema, config,
                                      fuentes_de_cifras(deteccion, historial))
        except TopeAlcanzadoError:
            fin["pendiente_por_tope"] = True
            return None, {}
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
             presupuesto: Presupuesto | None = None) -> dict | None:
    """Devuelve el contenido del JSON, o None cuando el análisis quedó pendiente por presupuesto."""
    inicio, ejecutado_en = time.perf_counter(), datetime.now(UTC).isoformat(timespec="seconds")
    with trazas.run(doc_id, _parametros(doc_id, config)) as mlflow_run_id:
        with corrida.etapa(doc_id, "deteccion") as fin:
            deteccion = detectar(conexion, doc_id, config.previos, perfiles.cargar(), escalas.cargar())
            fin.update(alerta=deteccion.alerta, motivo=deteccion.motivo)
        analisis, versiones = None, {}
        if deteccion.alerta:
            analisis, versiones = _analizar(corrida, conexion, deteccion, config,
                                            presupuesto or Presupuesto(config.tope_usd))
            if analisis is None:
                return None
        with corrida.etapa(doc_id, "salida") as fin:
            ejecucion = {"ejecutado_en": ejecutado_en, "mlflow_run_id": mlflow_run_id,
                         "duracion_s": time.perf_counter() - inicio}
            datos = salida.armar(deteccion, analisis, config, versiones, ejecucion)
            ruta = salida.escribir(corrida.carpeta, datos)
            trazas.registrar(datos, ruta)
            fin.update(archivo=str(ruta.relative_to(corrida.carpeta)))
    return datos


def guardar(corrida: Corrida, conexion, datos: dict) -> bool:
    """Escribe la ejecución en la base (conexión de escritura); `False` si falló, sin filas a medias."""
    try:
        with corrida.etapa(datos["doc_id"], "base") as fin:
            fin.update(ejecuciones.escribir(conexion, corrida.run_id, datos))
    except Exception:  # el error ya quedó en eventos.jsonl
        return False
    return True
