"""Backend `docling` de parse_pdf: lee los artefactos que deja la ingesta (sin Docling real)."""
import json

from fixtures.docling_manual import construir_moodys

from oversaight_agent import ingesta, rutas
from oversaight_agent.parsing import parse_pdf, sha256_file
from oversaight_agent.validation import locate_quote


def test_locate_quote_sobre_backend_docling(tmp_path, monkeypatch):
    monkeypatch.setattr(ingesta, "estimar_tokens", lambda texto: len(texto.split()))
    monkeypatch.setattr(rutas, "carpeta_artefactos", lambda: tmp_path / "artifacts")
    pdf = tmp_path / "informe.pdf"
    pdf.write_bytes(b"%PDF-1.4 falso")
    carpeta = tmp_path / "artifacts" / "ingesta" / "DOC-1"
    datos = ingesta.escribir_artefactos(construir_moodys(), carpeta)
    manifest = {"doc_id": "DOC-1", "sha256": sha256_file(pdf), "estado": ingesta.OK, **datos}
    (carpeta / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    doc = parse_pdf(pdf, backend="docling")

    assert doc.backend == "docling" and doc.n_pages == 3
    assert locate_quote(doc, "Esperamos que el endeudamiento se mantenga") == [1]
    indicadores = next(t for t in doc.tablas if t.pagina == 2)
    assert indicadores.celdas[0][1].encabezado_columna and indicadores.celdas[1][0].encabezado_fila
    assert doc.items and all(i.bloque_ref.startswith("#/") for i in doc.items)
