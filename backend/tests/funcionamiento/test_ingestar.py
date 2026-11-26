"""`oversaight ingestar` con un convertidor falso en vez de Docling."""
import hashlib
import json

import pytest
from documentos_falsos import ConvertidorFalso, moodys_portada
from typer.testing import CliRunner

from oversaight import cli

DOCS = {"DOC-A": "a.pdf", "DOC-B": "b.pdf", "DOC-C": "c.pdf"}


@pytest.fixture
def corpus(repo):
    """Catálogo con tres PDF, la config del sistema y, como señuelo, lo que usa experimentos."""
    carpeta = repo / "data/corpus/pdf"
    carpeta.mkdir(parents=True)
    for nombre in DOCS.values():
        (carpeta / nombre).write_bytes(f"%PDF-1.7 {nombre}".encode())
    filas = ["doc_id,file_name"] + [f"{doc_id},{nombre}" for doc_id, nombre in DOCS.items()]
    (repo / "data/corpus/manifest.csv").write_text("\n".join(filas) + "\n", encoding="utf-8")
    (repo / "config/sistema").mkdir(parents=True)
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")
    (repo / "config/experimentos").mkdir()
    (repo / "config/experimentos/docling.yaml").write_text("do_ocr: auto\n", encoding="utf-8")
    senuelo = repo / "artifacts/experimentos/ingesta/DOC-A"
    senuelo.mkdir(parents=True)
    (senuelo / "manifest.json").write_text('{"estado": "OK"}', encoding="utf-8")
    return repo


def _ingestar(monkeypatch, convertir, *argumentos):
    monkeypatch.setattr(cli, "convertir", convertir)
    return CliRunner().invoke(cli.app, ["ingestar", *argumentos])


def _corrida(repo):
    """Eventos y resumen de la última corrida."""
    carpeta = max((repo / "runs").iterdir(), key=lambda c: c.stat().st_mtime_ns)
    lineas = (carpeta / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    eventos = [json.loads(linea) for linea in lineas]
    return carpeta, eventos, json.loads((carpeta / "resumen.json").read_text(encoding="utf-8"))


def _huellas(*carpetas):
    return {ruta: hashlib.sha256(ruta.read_bytes()).hexdigest()
            for carpeta in carpetas for ruta in sorted(carpeta.rglob("*")) if ruta.is_file()}


def test_no_toca_lo_que_usa_experimentos(corpus, monkeypatch):
    experimentos = [corpus / "artifacts/experimentos", corpus / "config/experimentos"]
    antes = _huellas(*experimentos)

    resultado = _ingestar(monkeypatch, ConvertidorFalso(moodys_portada), "--all")

    assert resultado.exit_code == 0, resultado.output
    assert _huellas(*experimentos) == antes
    manifests = (corpus / "artifacts/ingesta").glob("*/*/manifest.json")
    assert sorted(manifest.parent.parent.name for manifest in manifests) == sorted(DOCS)


def test_un_documento_que_falla_no_frena_a_los_demas(corpus, monkeypatch):
    convertir = ConvertidorFalso(moodys_portada, fallan=("b.pdf",))

    resultado = _ingestar(monkeypatch, convertir, "--all")

    assert resultado.exit_code == 1
    _, eventos, resumen = _corrida(corpus)
    error = next(e for e in eventos if e["evento"] == "error")
    assert (error["doc_id"], error["etapa"], error["tipo"], error["mensaje"]) == (
        "DOC-B", "conversion", "RuntimeError", "PDF ilegible")
    assert "Traceback" in error["traceback"]
    assert convertir.llamadas == 2
    assert resumen["DOC-B"] == {"etapa": "conversion", "evento": "error"}
    assert resumen["DOC-C"] == {"etapa": "escritura", "evento": "fin"}


def test_los_eventos_no_tienen_texto_del_informe(corpus, monkeypatch):
    doc = moodys_portada()
    textos = [t.text for t in doc.texts] + [c.text for t in doc.tables for c in t.data.table_cells]

    _ingestar(monkeypatch, ConvertidorFalso(moodys_portada), "--doc", "DOC-A")

    carpeta, _, _ = _corrida(corpus)
    crudo = (carpeta / "eventos.jsonl").read_text(encoding="utf-8")
    assert [t for t in textos if len(t) > 3 and t in crudo] == []


def test_artefactos_eventos_y_resumen_coherentes(corpus, monkeypatch):
    convertir = ConvertidorFalso(moodys_portada)
    _ingestar(monkeypatch, convertir, "--all")
    carpeta, eventos, resumen = _corrida(corpus)

    assert {e["run_id"] for e in eventos} == {carpeta.name}
    escritos = {e["doc_id"]: e["carpeta"] for e in eventos
                if (e["etapa"], e["evento"]) == ("escritura", "inicio")}
    assert set(escritos) == set(resumen) == set(DOCS)
    for doc_id, artefacto in escritos.items():
        manifest = json.loads((corpus / artefacto / "manifest.json").read_text(encoding="utf-8"))
        pdf = corpus / "data/corpus/pdf" / DOCS[doc_id]
        assert manifest["sha256"] == hashlib.sha256(pdf.read_bytes()).hexdigest()
        assert resumen[doc_id] == {"etapa": "escritura", "evento": "fin"}

    _ingestar(monkeypatch, convertir, "--all")
    _, eventos, resumen = _corrida(corpus)
    assert convertir.llamadas == 3
    assert all(r == {"etapa": "conversion", "evento": "saltado"} for r in resumen.values())


def test_cada_documento_anuncia_su_posicion_en_la_corrida(corpus, monkeypatch, caplog):
    caplog.set_level("INFO", logger="oversaight.registro")

    _ingestar(monkeypatch, ConvertidorFalso(moodys_portada), "--all")

    _, eventos, _ = _corrida(corpus)
    anuncios = [(e["doc_id"], e["posicion"], e["total"]) for e in eventos if e["etapa"] == "documento"]
    assert anuncios == [("DOC-A", 1, 3), ("DOC-B", 2, 3), ("DOC-C", 3, 3)]
    assert "DOC-B: (2/3)" in caplog.text
