"""El JSON de cada ejecución: `runs/<run_id>/alertas/<doc_id>.json`, haya alerta o no.

Siempre trae el motivo de la detección, cuándo empezó la ejecución (`ejecutado_en`), su duración, el id del
run de MLflow, el informe nuevo (con su CUIT) y los previos, cada uno con sus notas vigentes de emisor de
largo plazo (las del nuevo, con sus notches contra el anterior), y la configuración entera del agente con su
endpoint. Con downgrade suma las causas aceptadas y las descartadas
con su error, el resumen (`origen`: `llm`, o `plantilla` si el del analista no pasó el control de cifras), el
modelo que respondió y el uso del modelo. El detalle de cada llamada está en `eventos.jsonl`. Si `causas` está
vacía, `rondas_de_control` dice por qué: 0 es que el analista no entregó; más, que el control rechazó todo.
"""
import json
from decimal import Decimal
from pathlib import Path

from langchain_core.messages import AIMessage

from oversaight import llm
from oversaight.llm import ConfigAgente
from oversaight.monitoreo.deteccion import Deteccion
from oversaight.monitoreo.grafo import Analisis

_NOTA = ("tipo_instrumento", "alcance_moneda", "instrumento", "nota", "perspectiva")


def _informe(informe: dict, notas: list[dict], notches: dict[str, int | None] | None = None) -> dict:
    """Un informe con sus notas; con `notches` (por alcance), cada nota lleva los suyos."""
    filas = [{c: n[c] for c in _NOTA} for n in notas]
    if notches is not None:
        filas = [fila | {"notches": notches.get(fila["alcance_moneda"])} for fila in filas]
    datos = {c: informe[c] for c in ("doc_id", "calificadora", "fecha_publicacion", "estado")}
    return datos | {"notas": filas}


def plantilla(deteccion: Deteccion) -> str:
    """El resumen determinístico del downgrade: notas, fechas y notches."""
    anterior = deteccion.previos[0]
    partes = [f"{c['anterior']['nota']} → {c['nueva']['nota']} ({c['notches']} notch(es), alcance "
              f"{c['alcance_moneda']})" for c in deteccion.comparaciones if (c["notches"] or 0) > 0]
    return (f"Baja de la calificación de emisor de largo plazo de {deteccion.nuevo['calificadora']} entre el "
            f"informe del {anterior['fecha_publicacion']} y el del {deteccion.nuevo['fecha_publicacion']}: "
            + "; ".join(partes) + ".")


def _total(valores: list):
    return None if None in valores else sum(valores)


def uso(mensajes: list, duraciones: list[float], config: ConfigAgente) -> dict:
    """Llamadas, tokens, costo y segundos del analista; cada total es `None` si a alguna llamada le falta ese
    dato."""
    respuestas = [m for m in mensajes if isinstance(m, AIMessage)]
    costos = [llm.costo(config.modelo, m) for m in respuestas]
    tokens = [llm.uso(m) for m in respuestas]
    totales = {campo: _total([t[campo] for t in tokens]) for campo in llm.USO}
    return {"llamadas": len(respuestas)} | totales | {
        "costo_usd": None if None in costos else str(sum(costos, Decimal(0))),
        "duracion_llm_s": round(sum(duraciones), 3)}


def _analisis(deteccion: Deteccion, analisis: Analisis, config: ConfigAgente) -> dict:
    con_llm = analisis.resumen is not None and not analisis.errores_resumen
    resumen = {"texto": analisis.resumen if con_llm else plantilla(deteccion),
               "origen": "llm" if con_llm else "plantilla",
               "descartado": None if con_llm else analisis.resumen,
               "cifras_sin_fuente": analisis.errores_resumen}
    return {"causas": analisis.aceptadas, "causas_descartadas": analisis.descartadas,
            "causas_propuestas": analisis.propuestas, "rondas_de_control": analisis.rondas,
            "resumen": resumen, "uso": uso(analisis.mensajes, analisis.duraciones, config)}


def _modelo(config: ConfigAgente, analisis: Analisis | None) -> dict:
    """La configuración entera del agente y su endpoint; con análisis, los modelos que respondieron."""
    datos = config.model_dump(mode="json") | {"endpoint": llm.endpoint(config)}
    if analisis is None:
        return datos
    respuestas = [llm.respondio(m) for m in analisis.mensajes if isinstance(m, AIMessage)]
    return datos | {"respondio": sorted({r for r in respuestas if r is not None})}


def armar(deteccion: Deteccion, analisis: Analisis | None, config: ConfigAgente, versiones: dict,
          ejecucion: dict) -> dict:
    """El contenido del JSON; `ejecucion` trae `ejecutado_en`, `mlflow_run_id` y `duracion_s`."""
    notches = {c["alcance_moneda"]: c["notches"] for c in deteccion.comparaciones}
    notas = deteccion.notas
    nuevo = {"cuit": deteccion.nuevo["cuit"]} | _informe(
        deteccion.nuevo, notas.get(deteccion.nuevo["doc_id"], []), notches)
    datos = {"doc_id": deteccion.nuevo["doc_id"], "extraccion_id": deteccion.nuevo.get("extraccion_id"),
             "alerta": deteccion.alerta, "motivo": deteccion.motivo,
             "ejecutado_en": ejecucion["ejecutado_en"], "mlflow_run_id": ejecucion["mlflow_run_id"],
             "duracion_s": round(ejecucion["duracion_s"], 3),
             "nuevo": nuevo,
             "previos": [_informe(p, notas.get(p["doc_id"], [])) for p in deteccion.previos],
             "modelo": _modelo(config, analisis), "versiones": versiones}
    return datos | (_analisis(deteccion, analisis, config) if analisis else {})


def escribir(carpeta_corrida: Path, datos: dict) -> Path:
    """Escribe el JSON en `alertas/<doc_id>.json` de la corrida y devuelve la ruta."""
    ruta = carpeta_corrida / "alertas" / f"{datos['doc_id']}.json"
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return ruta
