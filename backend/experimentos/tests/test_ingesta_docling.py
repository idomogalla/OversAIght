"""Tests lentos: Docling real sobre dos PDF del corpus.

Con GPU: uv run --all-packages --extra cuda pytest -q -m slow backend/experimentos/tests
Uno solo: uv run --all-packages --extra cpu pytest -q -m slow backend/experimentos/tests -k ARCOR-ML-20260428
"""
import pytest

from oversaight_experimentos import ingesta, rutas
from oversaight_experimentos.numbers import normalize_text

pytestmark = [pytest.mark.slow, pytest.mark.corpus]

# doc_id -> textos que tienen que aparecer en document.md
DOCUMENTOS = {
    # diseño 2022–23 con nota de anualización
    "HOLCIM-ML-20220923": ["Indicadores anualizados"],
    # diseño 2026
    "ARCOR-ML-20260428": ["RESUMEN", "afirma las calificaciones de largo plazo en moneda local"],
}


@pytest.mark.parametrize("doc_id", DOCUMENTOS)
def test_textos_en_document_md(doc_id, manifest, tmp_path):
    fila = next((r for r in manifest if r.doc_id == doc_id), None)
    if fila is None or not (rutas.carpeta_pdf() / fila.file_name).exists():
        pytest.skip(f"falta el PDF de {doc_id} en {rutas.carpeta_pdf()}")
    carpeta = ingesta.ingestar(doc_id, fila.file_name, carpeta_artefactos=tmp_path)
    resultado = ingesta.leer_manifest(carpeta)
    assert resultado["estado"] == ingesta.OK, resultado["errores"]
    assert resultado["paginas"] > 0 and resultado["tokens_estimados_md"] > 0
    markdown = normalize_text((carpeta / "document.md").read_text(encoding="utf-8"))
    for texto in DOCUMENTOS[doc_id]:
        assert normalize_text(texto) in markdown, texto
