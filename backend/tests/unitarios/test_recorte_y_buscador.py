"""Criterios 3, 4 y 8 de D06b: el recorte del PDF con el renglón de la cita resaltado, el buscador de emisores
e informes y el PDF de un informe página por página, sobre una base SQLite temporal."""
import json
import uuid

import pymupdf
import pytest
from base_falsa import CUIT, HOLDOUT_CUIT, OTRO_CUIT, fila_catalogo, sembrar
from base_falsa import doc_id as _doc_id
from documentos_falsos import fix_con_tabla, pdf_vacio

from oversaight.base import escribir
from oversaight.documento import Documento
from oversaight.revision import buscar, pagina_pdf, recorte
from oversaight.revision.recorte import MARGEN, ZOOM, ZOOM_PAGINA
from oversaight.schema import Evidence, MetricObservation, ReportExtraction, ReportInfo

DOC = _doc_id("2023-03-15")
# La tabla de `fix_con_tabla` en la página 2 (600 × 800): de x 50 a 550 y, desde arriba, de 80 a 160.
TABLA = (50, 80, 550, 160)
CELDA = (400.0, 700.0, 450.0, 690.0)  # origen abajo a la izquierda, como la guarda la ingesta: y 100 a 110
PARRAFO = (60.0, 500.0, 300.0, 460.0)  # y 300 a 340


def _cargar(conexion, doc_id: str, *evidencias: Evidence) -> None:
    """Extrae el informe con una métrica por evidencia."""
    metricas = [MetricObservation(
        metric=f"ventas_{n}" if n else "ventas", label_original="Ventas", value_raw="100", kind="currency",
        currency="ARS", scale="millones", period_raw="2023", metodo_extraccion="regla", evidence=[ev])
        for n, ev in enumerate(evidencias)]
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date=doc_id[-8:-4] + "-03-15",
                      evidence=[Evidence(page=1, quote="Portada", bloque_ref="#/texts/0")])
    doc = Documento(doc_id.ljust(64, "0"), "c0nf1g", (), (), ())
    escribir.guardar(conexion, str(uuid.uuid4()), doc_id, escribir.Paquete(
        ReportExtraction(report=info, metrics=metricas), doc, None))


def _informe_en_disco(repo, doc_id: str) -> None:
    """El PDF del informe y lo que dejó su ingesta: `fix_con_tabla`, con la tabla en la página 2."""
    pdf = repo / "data/corpus/pdf" / f"{doc_id}.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(pdf_vacio(doc_id))
    carpeta = repo / "artifacts/ingesta" / doc_id / "c0nf1g"
    carpeta.mkdir(parents=True)
    fix_con_tabla([["", "2023"], ["Ventas", "100"]]).save_as_json(carpeta / "docling.json")
    (carpeta / "manifest.json").write_text(json.dumps(
        {"sha256": "0" * 64, "config_hash": "c0nf1g", "paginas_ocr": [], "tablas": [["#/tables/0"]]}),
        encoding="utf-8")


def _metrica_id(conexion, doc_id: str, concepto: str = "ventas") -> str:
    return conexion.execute("SELECT metrica_id FROM v_metrica_vigente WHERE doc_id = ? AND concepto = ?",
                            (doc_id, concepto)).fetchone()[0]


def _blanco(imagen: pymupdf.Pixmap, x: float, y: float) -> bool:
    return imagen.pixel(int(x), int(y))[:3] == (255, 255, 255)


# --- Criterio 3: el recorte ---

@pytest.mark.parametrize(("ref", "caja", "bloque", "renglon"), [
    ("#/tables/0", CELDA, TABLA, (100, 110)),     # la tabla entera, con la fila de la celda resaltada
    ("#/texts/5", PARRAFO, (60, 300, 300, 340), (300, 340)),  # el párrafo, resaltado entero
])
def test_criterio_3_el_recorte_es_el_bloque_de_la_cita_con_su_renglon_resaltado(
        repo, conexion, ref, caja, bloque, renglon):
    _informe_en_disco(repo, DOC)
    _cargar(conexion, DOC, Evidence(page=2, quote="Ventas 100", bloque_ref=ref, bbox=caja))

    imagen = pymupdf.Pixmap(recorte(conexion, "metrica", _metrica_id(conexion, DOC)))

    x0, y0, x1, y1 = bloque
    assert (imagen.width, imagen.height) == (round((x1 - x0 + 2 * MARGEN) * ZOOM),
                                             round((y1 - y0 + 2 * MARGEN) * ZOOM))
    # en la página: el borde izquierdo del bloque, a la altura del renglón y fuera de él
    a_la_imagen = lambda x, y: ((x - x0 + MARGEN) * ZOOM, (y - y0 + MARGEN) * ZOOM)  # noqa: E731
    assert not _blanco(imagen, *a_la_imagen(x0 + 2, (renglon[0] + renglon[1]) / 2))
    assert _blanco(imagen, *a_la_imagen(x0 + 2, y0 - MARGEN / 2))


def test_criterio_3_sin_caja_la_pagina_entera_y_el_holdout_no_se_lee(repo, conexion):
    _informe_en_disco(repo, DOC)
    _cargar(conexion, DOC, Evidence(page=2, quote="Ventas 100"))
    imagen = pymupdf.Pixmap(recorte(conexion, "metrica", _metrica_id(conexion, DOC)))
    assert (imagen.width, imagen.height) == (round(600 * ZOOM_PAGINA), round(800 * ZOOM_PAGINA))

    oculto = _doc_id("2024-03-15", HOLDOUT_CUIT)
    sembrar(fila_catalogo(oculto, cuit=HOLDOUT_CUIT, split="holdout"))
    _informe_en_disco(repo, oculto)
    _cargar(conexion, oculto, Evidence(page=2, quote="Ventas 100", bloque_ref="#/tables/0", bbox=CELDA))
    with pytest.raises(ValueError, match="holdout"):
        recorte(conexion, "metrica", _metrica_id(conexion, oculto))


# --- Criterio 4: el buscador ---

@pytest.mark.parametrize(("texto", "esperado"), [
    ("cresud", [("emisor", CUIT)]),
    ("COOPERATIVAS", [("emisor", OTRO_CUIT)]),
    ("asociacion", [("emisor", OTRO_CUIT)]),         # sin tildes
    ("30-50000000-3", [("emisor", CUIT)]),           # CUIT con guiones
    ("30500000003", [("emisor", CUIT)]),             # y sin guiones
    (DOC.lower(), [("informe", DOC)]),               # un informe por su doc_id
    ("chocolate", []),
])
def test_criterio_4_el_buscador_encuentra_por_nombre_cuit_y_doc_id(conexion, texto, esperado):
    _cargar(conexion, DOC, Evidence(page=1, quote="Ventas 100"))
    _cargar(conexion, _doc_id("2023-03-15", OTRO_CUIT), Evidence(page=1, quote="Ventas 100"))
    conexion.executemany("UPDATE emisor SET nombre = ? WHERE cuit = ?", [
        ("Cresud S.A.C.I.F. y A.", CUIT), ("Asociación de Cooperativas Argentinas", OTRO_CUIT)])
    encontrados = [(r["tipo"], r["cuit"] if r["tipo"] == "emisor" else r["doc_id"])
                   for r in buscar(conexion, texto)]
    assert encontrados == esperado


def test_criterio_4_el_buscador_no_devuelve_el_holdout_fuera_de_produccion(repo, conexion, monkeypatch):
    oculto = _doc_id("2024-03-15", HOLDOUT_CUIT)
    sembrar(fila_catalogo(oculto, cuit=HOLDOUT_CUIT, split="holdout"))
    _cargar(conexion, DOC, Evidence(page=1, quote="Ventas 100"))
    _cargar(conexion, oculto, Evidence(page=1, quote="Ventas 100"))
    assert buscar(conexion, HOLDOUT_CUIT) == [] and buscar(conexion, oculto) == []
    monkeypatch.setenv("OVERSAIGHT_ENTORNO", "produccion")
    assert [r["cuit"] for r in buscar(conexion, HOLDOUT_CUIT)] == [HOLDOUT_CUIT]
    assert [r["doc_id"] for r in buscar(conexion, oculto)] == [oculto]


# --- Criterio 8: el PDF de un informe, página por página ---

def test_criterio_8_el_pdf_de_un_informe_se_ve_por_pagina_sin_el_holdout(repo, conexion):
    _informe_en_disco(repo, DOC)
    png, total = pagina_pdf(conexion, DOC, 2)
    imagen = pymupdf.Pixmap(png)
    assert total == 6
    assert (imagen.width, imagen.height) == (round(600 * ZOOM_PAGINA), round(800 * ZOOM_PAGINA))
    assert pagina_pdf(conexion, DOC, 7) is None  # fuera del PDF

    oculto = _doc_id("2024-03-15", HOLDOUT_CUIT)
    sembrar(fila_catalogo(oculto, cuit=HOLDOUT_CUIT, split="holdout"))
    _informe_en_disco(repo, oculto)
    with pytest.raises(ValueError, match="holdout"):
        pagina_pdf(conexion, oculto, 1)
