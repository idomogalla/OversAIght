"""Evaluación del extractor del sistema contra el ground truth de los informes anotados a mano.

Lee una corrida de `extraer` (`runs/<run_id>/predictions/` y `eventos.jsonl`) y deja en
`runs/<run_id>/evaluacion/` `reporte.md` y `resultado.json` (este, con los costos por informe y los errores
de `dev`).
La referencia es siempre el ground truth: la salida del sistema solo se compara con él.
"""
import json
from pathlib import Path

from oversaight.evaluacion import dataset, factores, matching, notas, score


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
    datos, sin_prediccion = [], []
    informes, sin_perfil = dataset.cargar(agencias)
    for informe in informes:
        extraccion, existe = _extraccion(corrida, informe.doc_id)
        if not existe:
            sin_prediccion.append(informe.doc_id)
        datos += puntuar(informe, extraccion)
    particion = {informe.doc_id: informe.split for informe in informes}
    evaluados = {doc for doc, parte in particion.items() if split in {"all", parte}}
    resultado = score.resumen(datos, particion, split, sin_prediccion, score.costos(corrida, evaluados))
    resultado["sin_perfil"] = sum(n for parte, n in sin_perfil.items() if split in {"all", parte})
    salida = corrida / "evaluacion"
    salida.mkdir(exist_ok=True)
    texto = json.dumps(resultado, ensure_ascii=False, indent=2)
    (salida / "resultado.json").write_text(texto, encoding="utf-8")
    (salida / "reporte.md").write_text(score.markdown(corrida.name, resultado), encoding="utf-8")
    return salida
