"""Tests rápidos de la ingesta: sin Docling real, con los DoclingDocument de fixtures/docling_manual.py."""
import json
from collections import Counter
from importlib.metadata import PackageNotFoundError

import pytest
from fixtures.docling_manual import (
    construir_fix,
    construir_fix_partida,
    construir_fix_planilla,
    construir_moodys,
)

from oversaight_experimentos import ingesta


@pytest.fixture(autouse=True)
def sin_docling(monkeypatch):
    """Sin red ni los extras `cpu`/`cuda`: tiktoken descarga su vocabulario y `version` busca docling."""
    monkeypatch.setattr(ingesta, "estimar_tokens", lambda texto: len(texto.split()))
    monkeypatch.setattr(ingesta, "dispositivo", lambda config: "cpu")
    monkeypatch.setattr(ingesta, "version", lambda paquete: "0.0.0")


def _items(carpeta):
    lineas = (carpeta / "items.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(linea) for linea in lineas]


@pytest.mark.parametrize("construir, esperado", [
    (construir_moodys, {("page_header", 1): 1, ("page_header", 2): 1, ("page_header", 3): 1,
                        ("page_footer", 1): 1, ("page_footer", 2): 1, ("page_footer", 3): 1,
                        ("table", 1): 1, ("section_header", 1): 1, ("text", 1): 2,
                        ("section_header", 2): 1, ("table", 2): 1, ("footnote", 2): 1,
                        ("section_header", 3): 1, ("text", 3): 1}),
    (construir_fix, {("picture", 1): 1, ("section_header", 1): 3, ("text", 1): 6,
                     ("section_header", 2): 1, ("table", 2): 1,
                     ("section_header", 3): 1, ("table", 3): 1,
                     ("page_footer", 1): 1, ("page_footer", 2): 1, ("page_footer", 3): 1}),
])
def test_items_con_pagina_correcta(tmp_path, construir, esperado):
    ingesta.escribir_artefactos(construir(), tmp_path)
    items = _items(tmp_path)
    assert Counter((i["label"], i["pagina"]) for i in items) == esperado
    assert all(i["paginas"] == [i["pagina"]] for i in items)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """PDF falso, la configuración del repo y una conversión simulada que cuenta llamadas."""
    (tmp_path / "pdfs").mkdir()
    (tmp_path / "pdfs" / "informe.pdf").write_bytes(b"%PDF-1.4 falso")
    llamadas = []

    def convertir(pdf, config):
        llamadas.append(pdf)
        return ingesta.Conversion(construir_moodys(), False, [], [], 0)

    monkeypatch.setattr(ingesta, "convertir", convertir)
    kwargs = {"carpeta_pdfs": tmp_path / "pdfs", "carpeta_artefactos": tmp_path / "artifacts"}
    return kwargs, llamadas, tmp_path


def test_reutilizacion_por_hash(entorno, monkeypatch):
    kwargs, llamadas, tmp_path = entorno
    carpeta = ingesta.ingestar("DOC-1", "informe.pdf", **kwargs)
    assert ingesta.leer_manifest(carpeta)["estado"] == ingesta.OK and len(llamadas) == 1

    ingesta.ingestar("DOC-1", "informe.pdf", **kwargs)
    assert len(llamadas) == 1, "mismo sha256, config_hash y versión: no reconvierte"

    (tmp_path / "pdfs" / "informe.pdf").write_bytes(b"%PDF-1.4 otro contenido")
    ingesta.ingestar("DOC-1", "informe.pdf", **kwargs)
    assert len(llamadas) == 2, "cambió el PDF"

    monkeypatch.setattr(ingesta, "VERSION_INGESTA", ingesta.VERSION_INGESTA + 1)
    ingesta.ingestar("DOC-1", "informe.pdf", **kwargs)
    assert len(llamadas) == 3, "cambió la versión de la ingesta"


def test_corte_deja_interrumpido(entorno, monkeypatch):
    """Un corte que no es Exception (Ctrl+C, crash nativo que mata el proceso) deja la marca."""
    kwargs, _, tmp_path = entorno

    def corte(pdf, config):
        raise KeyboardInterrupt

    monkeypatch.setattr(ingesta, "convertir", corte)
    with pytest.raises(KeyboardInterrupt):
        ingesta.ingestar("DOC-1", "informe.pdf", **kwargs)
    (tmp_path / "artifacts" / "SIN-MANIFEST").mkdir()
    assert ingesta.leer_manifest(tmp_path / "artifacts" / "DOC-1")["estado"] == ingesta.INTERRUMPIDO
    assert ingesta.interrumpidos(["DOC-1", "SIN-MANIFEST", "NUNCA-INGESTADO"],
                                 tmp_path / "artifacts") == ["DOC-1", "SIN-MANIFEST"]


def test_error_queda_en_manifest(entorno, monkeypatch):
    kwargs, _, _ = entorno

    def falla(pdf, config):
        raise RuntimeError("docling falló")

    monkeypatch.setattr(ingesta, "convertir", falla)
    manifest = ingesta.leer_manifest(ingesta.ingestar("DOC-1", "informe.pdf", **kwargs))
    assert manifest["estado"] == ingesta.ERROR
    assert "RuntimeError: docling falló" in manifest["errores"][0]


def test_sin_docling_instalado_queda_error(entorno, monkeypatch):
    kwargs, _, _ = entorno

    def sin_paquete(paquete):
        raise PackageNotFoundError(paquete)

    monkeypatch.setattr(ingesta, "version", sin_paquete)
    manifest = ingesta.leer_manifest(ingesta.ingestar("DOC-1", "informe.pdf", **kwargs))
    assert manifest["estado"] == ingesta.ERROR
    assert "PackageNotFoundError" in manifest["errores"][0]


def test_planilla_de_una_pagina_no_dispara_ocr(monkeypatch):
    """Casi todo su texto está en las celdas: contándolas, supera el umbral real sin OCR."""
    llamadas = []

    def convertir_una_vez(pdf, config, con_ocr):
        llamadas.append(con_ocr)
        return construir_fix_planilla(), [], 0

    monkeypatch.setattr(ingesta, "_convertir_una_vez", convertir_una_vez)
    conversion = ingesta.convertir("planilla.pdf", ingesta.cargar_config())
    assert llamadas == [False]
    assert conversion.ocr_aplicado is False
    assert ingesta.SIN_CAPA_DE_TEXTO not in conversion.advertencias


# --- Tablas partidas entre páginas -----------------------------------------------------------

def _indice_tablas(carpeta):
    return json.loads((carpeta / "tables_index.json").read_text(encoding="utf-8"))


def test_tabla_partida_queda_unida(entorno, monkeypatch):
    kwargs, _, _ = entorno
    monkeypatch.setattr(ingesta, "convertir",
                        lambda pdf, config: ingesta.Conversion(construir_fix_partida(), False, [], [], 0))
    carpeta = ingesta.ingestar("DOC-1", "informe.pdf", **kwargs)
    unida = _indice_tablas(carpeta)[0]
    assert (unida["paginas"], unida["fragmentos"], unida["filas"]) == ([2, 3], 2, 5)
    assert ingesta.leer_manifest(carpeta)["tablas_unidas"] == 1
    assert "Flujo de Fondos Libre" in (carpeta / "tables" / "t01.csv").read_text(encoding="utf-8")


def test_distinto_ancho_no_se_une(tmp_path):
    ingesta.escribir_artefactos(construir_fix_partida(), tmp_path)
    angosta = _indice_tablas(tmp_path)[1]
    assert (angosta["paginas"], angosta["fragmentos"], angosta["columnas"]) == ([4], 1, 3)


def test_paginas_md_no_cambian_con_la_union(tmp_path):
    doc = construir_fix_partida()
    ingesta.escribir_artefactos(doc, tmp_path)
    for n in (2, 3):
        escrita = (tmp_path / "pages" / f"p{n:02d}.md").read_text(encoding="utf-8")
        assert escrita == doc.export_to_markdown(page_no=n)


def test_union_fallida_no_tira_la_conversion(entorno, monkeypatch):
    kwargs, _, _ = entorno

    def falla(doc):
        raise RuntimeError("la unión falló")

    monkeypatch.setattr(ingesta, "convertir",
                        lambda pdf, config: ingesta.Conversion(construir_fix_partida(), False, [], [], 0))
    monkeypatch.setattr(ingesta, "unir_tablas_partidas", falla)
    carpeta = ingesta.ingestar("DOC-1", "informe.pdf", **kwargs)
    manifest = ingesta.leer_manifest(carpeta)
    assert manifest["estado"] == ingesta.OK
    assert ingesta.UNION_FALLIDA in manifest["advertencias"]
    assert "RuntimeError: la unión falló" in manifest["errores"][-1]
    assert (manifest["tablas"], manifest["tablas_unidas"]) == (3, 0)
    assert [t["fragmentos"] for t in _indice_tablas(carpeta)] == [1, 1, 1]
