"""Evaluación del extractor del sistema contra el ground truth de los informes anotados a mano.

Lee una corrida de `extraer` (`runs/<run_id>/predictions/` y `eventos.jsonl`) y deja en
`runs/<run_id>/evaluacion/` `reporte.md` y `resultado.json` (este, con los costos por informe y los errores).
La referencia es siempre el ground truth: la salida del sistema solo se compara con él.
"""
import json
from pathlib import Path

from oversaight.evaluacion import dataset, matching, score


def _extraccion(corrida: Path, doc_id: str) -> tuple[dict | None, bool]:
    """La extracción del informe y si la corrida tiene su predicción."""
    ruta = corrida / "predictions" / f"{doc_id}.json"
    if not ruta.is_file():
        return None, False
    return json.loads(ruta.read_text(encoding="utf-8")).get("extraction"), True


def evaluar(corrida: Path, split: str) -> Path:
    """Puntúa la corrida contra el ground truth y escribe el reporte; devuelve su carpeta."""
    datos, sin_prediccion, informes = [], [], dataset.cargar()
    for informe in informes:
        extraccion, existe = _extraccion(corrida, informe.doc_id)
        if not existe:
            sin_prediccion.append(informe.doc_id)
        datos += matching.informe(informe, extraccion)
    particion = {informe.doc_id: informe.split for informe in informes}
    resultado = score.resumen(datos, particion, split, sin_prediccion, score.costos(corrida))
    salida = corrida / "evaluacion"
    salida.mkdir(exist_ok=True)
    texto = json.dumps(resultado, ensure_ascii=False, indent=2)
    (salida / "resultado.json").write_text(texto, encoding="utf-8")
    (salida / "reporte.md").write_text(score.markdown(corrida.name, resultado), encoding="utf-8")
    return salida
