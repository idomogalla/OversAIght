"""El JSON de cada ejecución: `runs/<run_id>/alertas/<doc_id>.json`, haya alerta o no.

Sin downgrade trae `alerta: false`, el motivo fijo de la detección y su detalle, para auditar. Con downgrade
trae las comparaciones de notas (con página y cita), las causas aceptadas y las descartadas con su error, el
resumen y de dónde salió (`llm`, o `plantilla` si el del analista no pasó el control de cifras), y el uso del
modelo. Si ninguna causa pasó el control, `motivo_sin_causas` dice por qué (`control_fallido` o
`sin_entrega`).
"""
import json
from decimal import Decimal
from pathlib import Path

from langchain_core.messages import AIMessage

from oversaight import llm
from oversaight.llm import ConfigAgente
from oversaight.monitoreo.deteccion import Deteccion
from oversaight.monitoreo.grafo import Analisis


def _informe(informe: dict) -> dict:
    return {c: informe[c] for c in ("doc_id", "calificadora", "fecha_publicacion", "estado")}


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


def uso(mensajes: list, config: ConfigAgente) -> dict:
    """Llamadas, tokens y costo del analista; cada total es `None` si a alguna llamada le falta ese dato."""
    respuestas = [m for m in mensajes if isinstance(m, AIMessage)]
    costos = [llm.costo(config.modelo, m) for m in respuestas]
    tokens = [llm.uso(m) for m in respuestas]
    return {"llamadas": len(respuestas), "tokens_entrada": _total([t["tokens_entrada"] for t in tokens]),
            "tokens_salida": _total([t["tokens_salida"] for t in tokens]),
            "costo_usd": None if None in costos else str(sum(costos, Decimal(0)))}


def _analisis(deteccion: Deteccion, analisis: Analisis, config: ConfigAgente) -> dict:
    con_llm = analisis.resumen is not None and not analisis.errores_resumen
    sin_causas = None if analisis.aceptadas else ("control_fallido" if analisis.rondas else "sin_entrega")
    return {"causas_propuestas": analisis.propuestas, "causas": analisis.aceptadas,
            "causas_descartadas": analisis.descartadas,
            "motivo_sin_causas": sin_causas,
            "resumen": analisis.resumen if con_llm else plantilla(deteccion),
            "resumen_origen": "llm" if con_llm else "plantilla",
            "resumen_descartado": None if con_llm else analisis.resumen,
            "cifras_sin_fuente": analisis.errores_resumen, "rondas_de_control": analisis.rondas,
            "uso": uso(analisis.mensajes, config)}


def armar(deteccion: Deteccion, analisis: Analisis | None, config: ConfigAgente, versiones: dict) -> dict:
    """El contenido del JSON."""
    datos = {"doc_id": deteccion.nuevo["doc_id"], "alerta": deteccion.alerta, "motivo": deteccion.motivo,
             "detalle": deteccion.detalle, "nuevo": _informe(deteccion.nuevo),
             "previos": [_informe(p) for p in deteccion.previos],
             "comparaciones": list(deteccion.comparaciones),
             "modelo": {"proveedor": config.proveedor, "modelo": config.modelo,
                        "temperatura": config.temperatura, "seed": config.seed},
             "versiones": versiones}
    return datos | (_analisis(deteccion, analisis, config) if analisis else {})


def escribir(carpeta_corrida: Path, datos: dict) -> Path:
    """Escribe el JSON en `alertas/<doc_id>.json` de la corrida y devuelve la ruta."""
    ruta = carpeta_corrida / "alertas" / f"{datos['doc_id']}.json"
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return ruta
