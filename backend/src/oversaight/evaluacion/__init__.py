"""Evaluación del extractor del sistema contra el ground truth de los informes anotados a mano.

Lee una corrida de `extraer` o de `completar` (`runs/<run_id>/predictions/`, `eventos.jsonl` y, de
`completar`, `completado/`) y deja en `runs/<run_id>/evaluacion/` `reporte.md` y `resultado.json` (este, con
los costos por informe y los errores de `dev`).
La referencia es siempre el ground truth: la salida del sistema solo se compara con él.
"""
import json
from pathlib import Path

from oversaight.evaluacion import dataset, derivados, factores, matching, metodos, notas, score


def _extraccion(corrida: Path, doc_id: str) -> tuple[dict | None, bool]:
    """La extracción del informe y si la corrida tiene su predicción."""
    ruta = corrida / "predictions" / f"{doc_id}.json"
    if not ruta.is_file():
        return None, False
    return json.loads(ruta.read_text(encoding="utf-8")).get("extraction"), True


def puntuar(anotado: dataset.Informe, extraccion: dict | None) -> list[matching.Dato]:
    """Todos los datos puntuados de un informe; sin extracción, todo lo anotado es faltante."""
    extraccion = extraccion or {}
    return (matching.metricas(anotado, extraccion.get("metrics", []))
            + notas.puntuar(anotado, extraccion.get("ratings", []))
            + matching.datos_informe(anotado, extraccion.get("report"))
            + factores.puntuar(anotado, extraccion.get("factors", [])))


def evaluar(corrida: Path, split: str, agencias: set[str]) -> Path:
    """Puntúa la corrida contra el ground truth y escribe el reporte; devuelve su carpeta. `agencias` son las
    calificadoras con perfil: los informes de las demás no entran y se cuentan, en la partición elegida."""
    datos, aplicados, sin_prediccion, calificadoras, salidas, derivados_doc = [], [], [], {}, {}, {}
    informes, sin_perfil = dataset.cargar(agencias)
    for informe in informes:
        extraccion, existe = _extraccion(corrida, informe.doc_id)
        if not existe:
            sin_prediccion.append(informe.doc_id)
        salidas[informe.doc_id] = metodos.completado(corrida, informe.doc_id)
        calificadoras[informe.doc_id] = ((extraccion or {}).get("report") or {}).get("agency")
        con_origen = metodos.con_origen(extraccion, salidas[informe.doc_id])
        con_conf = metodos.con_confianza(con_origen, metodos.confianza(corrida, informe.doc_id))
        datos += puntuar(informe, con_conf)
        derivados_doc[informe.doc_id] = derivados.evaluar_informe(informe, con_origen)
        supuesta = metodos.con_atributos(con_origen, salidas[informe.doc_id]) or con_origen or {}
        aplicados += notas.puntuar(informe, supuesta.get("ratings", []))  # los atributos sin aplicar, puestos
    particion = {informe.doc_id: informe.split for informe in informes}
    evaluados = {doc for doc, parte in particion.items() if split in {"all", parte}}
    resultado = score.resumen(datos, particion, split, sin_prediccion, score.costos(corrida, evaluados))
    resultado["sin_perfil"] = sum(n for parte, n in sin_perfil.items() if split in {"all", parte})
    marcas = metodos.contar_marcas([s for doc, s in salidas.items() if s and doc in evaluados])
    elegidos = [d for d in datos if d.doc_id in evaluados]
    resultado["metodos"] = metodos.resumen(elegidos, calificadoras, marcas,
                                           [d for d in aplicados if d.doc_id in evaluados])
    resultado["derivados"] = derivados.resumen(derivados_doc, evaluados)
    resultado["confianza"] = score.resumen_confianza(elegidos, particion, calificadoras)
    salida = corrida / "evaluacion"
    salida.mkdir(exist_ok=True)
    score.escribir_etiquetas(salida / "etiquetas.jsonl", elegidos, particion, calificadoras)
    texto = json.dumps(resultado, ensure_ascii=False, indent=2)
    (salida / "resultado.json").write_text(texto, encoding="utf-8")
    reporte = "\n".join([score.markdown(corrida.name, resultado), *metodos.markdown(resultado["metodos"]),
                         *derivados.markdown(resultado["derivados"]),
                         *score.markdown_confianza(resultado["confianza"])])
    (salida / "reporte.md").write_text(reporte, encoding="utf-8")
    return salida
