"""Criterio 11 de D0e: `ingestar`, `extraer` y `evaluar` de punta a punta sobre las fixtures, sin red.

El ground truth se anota a mano leyendo lo que imprimen las fixtures (`documentos_falsos.py`), no la salida
del sistema: FIX va en `dev` y Moody's en `test`.
"""
import csv
import hashlib
import json
import shutil

from documentos_falsos import fix_integral, moodys_portada, pdf_vacio
from typer.testing import CliRunner

from oversaight import cli, rutas
from oversaight.ingesta.conversion import Conversion

CONFIG_REAL = rutas.RAIZ / "config/sistema"
FIX, MOODYS = "30000000001-INTEGRAL-FIX-20240315", "30000000002-EJEMPLO-ML-20240410"
DOCS = {FIX: fix_integral, MOODYS: moodys_portada}
INFORMES = [
    {"doc_id": "INTEGRAL-FIX-20240315", "emisor": "Emisora Integral S.A.", "calificadora": "FIX SCR",
     "fecha_informe": "2024-03-15", "tipo_informe": "", "alcance_metricas": "*", "alcance_ratings": "*",
     "alcance_factores": ""},
    {"doc_id": "EJEMPLO-ML-20240410", "emisor": "Emisora Ejemplo S.A.", "calificadora": "Moody's Local AR",
     "fecha_informe": "2024-04-10", "tipo_informe": "", "alcance_metricas": "*", "alcance_ratings": "*",
     "alcance_factores": ""},
]
DIC23, DIC22, DIC21, JUN23 = ("2023-12", 12, "ANUAL"), ("2022-12", 12, "ANUAL"), ("2021-12", 12, "ANUAL"), \
    ("2023-06", 6, "PARCIAL")
CELDAS = {
    "INTEGRAL-FIX-20240315": [
        ("ebitda", "41.208.112", "miles", DIC23), ("ebitda", "30.115.903", "miles", DIC22),
        ("ebitda", "25.880.410", "miles", DIC21), ("margen_ebitda", "14,2", "", DIC23),
        ("margen_ebitda", "13,1", "", DIC22), ("margen_ebitda", "12,8", "", DIC21)],
    "EJEMPLO-ML-20240410": [
        (indicador, valor, escala, periodo)
        for indicador, escala, valores in (("ventas", "millones", ("84.512", "61.207", "39.884")),
                                           ("ebitda", "millones", ("16.023", "10.716", "7.540")),
                                           ("margen_ebitda", "", ("19,0%", "17,5%", "18,9%")),
                                           ("deuda_total_ebitda", "", ("0,8x", "1,2x", "0,9x")))
        for valor, periodo in zip(valores, (DIC23, DIC22, JUN23), strict=True)],
}
NOTAS = [("INTEGRAL-FIX-20240315", "Emisor de Largo Plazo", "EMISOR_LP", "no_declarado", "AAA(arg)"),
         ("EJEMPLO-ML-20240410", "Emisor en moneda local", "EMISOR_LP", "local", "AA+.ar")]


def _csv(ruta, filas: list[dict], columnas: list[str] | None = None) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=columnas or list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)


def _corpus_y_ground_truth(repo, monkeypatch) -> None:
    """Catálogo con `sha256` y `split`, PDF, configuración, ingesta hecha y el ground truth anotado."""
    pdfs = {doc_id: pdf_vacio(doc_id) for doc_id in DOCS}
    hashes = {doc_id: hashlib.sha256(contenido).hexdigest() for doc_id, contenido in pdfs.items()}
    for doc_id, contenido in pdfs.items():
        (repo / f"data/corpus/pdf/{doc_id}.pdf").parent.mkdir(parents=True, exist_ok=True)
        (repo / f"data/corpus/pdf/{doc_id}.pdf").write_bytes(contenido)
    _csv(repo / "data/corpus/manifest.csv", [
        {"doc_id": doc_id, "file_name": f"{doc_id}.pdf", "sha256": hashes[doc_id], "split": split}
        for doc_id, split in ((FIX, "dev"), (MOODYS, "test"))])
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    for nombre in ("escalas.yaml", "secciones.yaml"):
        shutil.copy(CONFIG_REAL / nombre, repo / f"config/sistema/{nombre}")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    monkeypatch.setattr(cli, "convertir",
                        lambda pdf, config: Conversion(DOCS[pdf.stem](), (), "cpu", "falso", ()))
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0

    gt = repo / "data/sistema/ground_truth"
    _csv(gt / "gt_informes.csv", [{**informe, "sha256": hashes[doc_id]}
                                  for informe, doc_id in zip(INFORMES, (FIX, MOODYS), strict=True)])
    _csv(gt / "gt_observaciones.csv", [
        {"doc_id": doc, "indicador": i, "valor_literal": v, "valor": "", "moneda": "ARS", "escala": e,
         "fecha_cierre": p[0], "meses": p[1], "tipo_periodo": p[2], "anualizado": ""}
        for doc, celdas in CELDAS.items() for i, v, e, p in celdas])
    atributos = ("perspectiva", "rating_watch", "accion", "rating_anterior", "perspectiva_anterior")
    vacios = dict.fromkeys(atributos, "")
    _csv(gt / "gt_ratings.csv", [{"doc_id": d, "instrumento": i, "objeto": o, "ambito_moneda": a, "rating": r,
                                  **vacios} for d, i, o, a, r in NOTAS])
    _csv(gt / "gt_factores.csv", [],
         ["doc_id", "clase", "categoria", "polaridad", "pagina", "cita", "region"])


def test_extraer_y_evaluar_dejan_el_reporte_sin_red(repo, monkeypatch):
    _corpus_y_ground_truth(repo, monkeypatch)
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0
    corrida = max(repo.glob("runs/*-extraccion-*"))

    resultado = CliRunner().invoke(cli.app, ["evaluar", "--run", corrida.name])

    assert resultado.exit_code == 0, resultado.output
    reporte = (corrida / "evaluacion/reporte.md").read_text(encoding="utf-8")
    assert "## Por variable" in reporte and "`ebitda`" in reporte and "Ratios en veces · test" in reporte
    datos = json.loads((corrida / "evaluacion/resultado.json").read_text(encoding="utf-8"))
    assert (datos["informes"], datos["sin_prediccion"]) == (2, [])
    anotados = {g: c["anotados"] for g, c in datos["por_grupo"]["todos"].items()}
    assert anotados == {"montos": 9, "ratios_pct": 6, "ratios_veces": 3, "atributo_celda": 0, "notas": 2,
                        "atributos_nota": 0, "datos_informe": 6, "factores": 0, "atributos_factor": 0}
    notas = datos["por_variable"]["notas"]
    assert (notas["anotados"], notas["aciertos"]) == (2, 2)
    assert datos["costos"]["corrida"]["duracion_ms"] is not None
    assert datos["costos"]["corrida"]["costo_usd"] is None
