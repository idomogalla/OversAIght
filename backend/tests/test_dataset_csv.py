"""Contrato tabular: integridad, conservación y aislamiento respecto de JSON."""

import copy
import csv
import importlib.util
import json
from pathlib import Path

import pytest

from oversaight_agent.evaluation.dataset import (
    TABLAS,
    GTRecord,
    escribir_documentos,
    leer_documentos,
    load_ground_truth,
)
from oversaight_agent.schema import ReportExtraction


@pytest.fixture
def documento_csv():
    evidencia = {"page": 2, "quote": 'Cita literal, con "comillas"\ny tildes: situación.',
                 "table": "Tabla", "row": "Fila", "column": "2024", "bloque_ref": "#/texts/1",
                 "bbox": [0.0, 1.5, 20.0, 30.0]}
    revision = {"estado": "corregido", "senales": ["ambiguo", "revisado"], "revisor": "Persona",
                "revisado_en": "2026-11-17T12:30:00Z"}
    metrica = {"metric": "ventas", "label_original": "Ventas", "value_raw": "2.4885", "value": "24885",
               "kind": "currency", "scale": "millones", "currency": "ARS", "currency_basis": "constante",
               "period_end": "2024-12", "period_months": 8, "period_type": "fiscal_year",
               "anualizado": False, "revision": revision, "evidence": [evidencia, evidencia]}
    extraction = ReportExtraction.model_validate({
        "report": {"issuer_name": "Emisor", "agency": "FIX SCR", "report_date": "2025-01-01",
                   "report_type": "Informe", "evidence": [evidencia]},
        "ratings": [{"instrument": "Emisor LP", "instrument_type": "issuer_long_term",
                     "rating": "A(arg)", "rating_watch": "negativa", "revision": revision,
                     "metodo_extraccion": "humano", "evidence": [evidencia]}],
        "metrics": [metrica, metrica | {"value_raw": "0", "value": "0", "anualizado": None,
                                        "revision": None},
                    metrica | {"value_raw": "n.a.", "value": None, "revision": None}],
        "factors": [{"kind": "rating_driver", "category": "endeudamiento_liquidez", "polarity": "mixed",
                     "statement": "Liquidez suficiente", "revision": revision,
                     "evidence": [evidencia]}],
        "comparability_notes": ["Nota 1", "Nota 2"],
    }).model_dump(mode="json")
    return {"doc_id": "ejemplo", "file_name": "ejemplo.pdf", "sha256": "a" * 64,
            "annotation": {"status": "reviewed", "guide_version": "0.1", "annotators": ["A", "B"],
                           "notes": ["Primera\nnota", "Segunda"], "reviewed_at": None},
            "scope": {"ratings": "vigentes", "metrics": "tabla", "factors": "todos"},
            "extraction": extraction, "factor_regions": ["Región completa\ncon detalle"],
            "key_events": [{"type": "rating_change", "instrument_type": "issuer_long_term",
                            "direction": "upgrade", "notches": 1}],
            "identificadores": {"metrics": ["O1", "O2", "O3"]},
            "datos_locales": {"metrics": [{"periodo_original": "Dic-2024",
                                           "fecha_cierre_original": "2024-12-31",
                                           "notas_locales": "cierre irregular"}, {}, {}]}}


def editar_csv(directorio, nombre, cambiar):
    ruta = directorio / nombre
    with ruta.open(encoding="utf-8", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    cambiar(filas)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=TABLAS[nombre], lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(filas)


def test_conserva_contrato_y_todos_los_metadatos(documento_csv, tmp_path):
    escribir_documentos({"ejemplo": documento_csv}, tmp_path)
    leido = leer_documentos(tmp_path)["ejemplo"]
    for campo in ("extraction", "annotation", "scope", "factor_regions", "key_events"):
        assert leido[campo] == documento_csv[campo]
    assert leido["identificadores"]["metrics"] == ["O1", "O2", "O3"]
    assert leido["datos_locales"]["metrics"][0] == documento_csv["datos_locales"]["metrics"][0]
    gt = load_ground_truth(tmp_path)["ejemplo"]
    assert str(gt.extraction.metrics[0].value) == "24885"
    assert gt.extraction.metrics[0].value_raw == "2.4885"
    assert gt.extraction.metrics[1].value == 0
    assert gt.extraction.metrics[2].value is None
    assert gt.extraction.ratings[0].outlook is None
    assert gt.extraction.ratings[0].rating_watch == "negativa"


def test_determinismo_check_y_archivos_ajenos(documento_csv, tmp_path):
    destino = tmp_path / "nuevo"
    escribir_documentos({"ejemplo": documento_csv}, destino, check=True)
    assert not destino.exists()
    escribir_documentos({"ejemplo": documento_csv}, destino)
    respaldo = destino / "original.json"
    respaldo.write_text("{", encoding="utf-8")
    originales = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in destino.iterdir()}
    escribir_documentos(leer_documentos(destino), destino)
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in destino.iterdir()} == originales
    assert load_ground_truth(destino)


def test_ordenar_planilla_no_altera_listas(documento_csv, tmp_path):
    escribir_documentos({"ejemplo": documento_csv}, tmp_path)
    antes = leer_documentos(tmp_path)
    for nombre in TABLAS:
        editar_csv(tmp_path, nombre, lambda filas: filas.reverse())
    assert leer_documentos(tmp_path) == antes


def test_colisiones_no_escriben_y_conserva_otros_documentos(documento_csv, tmp_path):
    escribir_documentos({"ejemplo": documento_csv}, tmp_path)
    otro = copy.deepcopy(documento_csv)
    otro["doc_id"] = "otro"
    escribir_documentos({"otro": otro}, tmp_path)
    assert set(load_ground_truth(tmp_path)) == {"ejemplo", "otro"}
    antes = {p: p.read_bytes() for p in tmp_path.iterdir()}
    diferente = copy.deepcopy(documento_csv)
    diferente["extraction"]["metrics"][0]["value"] = "24886"
    with pytest.raises(ValueError, match="conflicto"):
        escribir_documentos({"ejemplo": diferente}, tmp_path)
    assert antes == {p: p.read_bytes() for p in tmp_path.iterdir()}


@pytest.mark.parametrize("nombre,cambiar,mensaje", [
    ("gt_informes.csv", lambda filas: filas.append(filas[0]), "duplicado"),
    ("gt_ratings.csv", lambda filas: filas.append(filas[0]), "duplicado"),
    ("gt_evidencias.csv", lambda filas: filas[0].update(dato_id="inexistente"), "referencia"),
    ("gt_evidencias.csv", lambda filas: filas[0].update(bbox_x0="nan"), "bbox"),
    ("gt_evidencias.csv", lambda filas: filas[0].update(pagina="no_numero"), "invalid literal"),
    ("gt_textos.csv", lambda filas: filas[0].update(campo="desconocido"), "campo"),
    ("gt_textos.csv", lambda filas: filas[0].update(orden="2"), "orden"),
    ("gt_observaciones.csv", lambda filas: filas[0].update(anualizado="SI"), "anualizado"),
    ("gt_observaciones.csv", lambda filas: filas[0].update(tipo_periodo="OTRO"), "tipo_periodo"),
    ("gt_observaciones.csv", lambda filas: filas[0].update(doc_id="ajeno"), "doc_id"),
    ("gt_observaciones.csv", lambda filas: filas[0].update(valor="NaN"), "finite"),
    ("gt_factores.csv", lambda filas: filas[0].update(tiene_revision="false"), "revisión"),
])
def test_errores_contextuales(documento_csv, tmp_path, nombre, cambiar, mensaje):
    escribir_documentos({"ejemplo": documento_csv}, tmp_path)
    editar_csv(tmp_path, nombre, cambiar)
    with pytest.raises(ValueError, match=mensaje):
        leer_documentos(tmp_path)


def test_formato_incompleto_y_encabezado_invalido(documento_csv, tmp_path):
    escribir_documentos({"ejemplo": documento_csv}, tmp_path)
    ruta = tmp_path / "gt_eventos.csv"
    ruta.unlink()
    with pytest.raises(FileNotFoundError):
        leer_documentos(tmp_path)
    ruta.write_text("otra_columna\n", encoding="utf-8")
    with pytest.raises(ValueError, match="gt_eventos.csv.*encabezado"):
        leer_documentos(tmp_path)


def test_migrador_detecta_campos_desconocidos_y_no_toca_originales(documento_csv, tmp_path):
    ruta_script = Path(__file__).resolve().parents[1] / "scripts/migrar_gt_csv.py"
    spec = importlib.util.spec_from_file_location("migracion", ruta_script)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    origen = tmp_path / "respaldo"
    origen.mkdir()
    ruta = origen / "ejemplo.json"
    ruta.write_text(json.dumps(documento_csv, ensure_ascii=False), encoding="utf-8")
    original = ruta.read_bytes()
    documentos = modulo.leer_respaldo(origen)
    escribir_documentos(documentos, tmp_path / "csv")
    assert ruta.read_bytes() == original
    documentos["ejemplo"]["dato_futuro"] = "no descartar"
    with pytest.raises(ValueError, match="campos desconocidos"):
        escribir_documentos(documentos, tmp_path / "otro")
    assert not (tmp_path / "otro").exists()


def test_evaluacion_identica_con_predicciones_fijas(documento_csv, tmp_path, monkeypatch):
    from oversaight_agent.evaluation import score
    from oversaight_agent.parsing import ParsedDocument

    documento_csv["extraction"]["metrics"] = documento_csv["extraction"]["metrics"][:1]
    documento_csv["identificadores"]["metrics"] = ["O1"]
    documento_csv["datos_locales"]["metrics"] = documento_csv["datos_locales"]["metrics"][:1]
    destino = tmp_path / "gt"
    escribir_documentos({"ejemplo": documento_csv}, destino)
    registro = GTRecord(
        "ejemplo", documento_csv["file_name"], documento_csv["sha256"], "reviewed",
        ReportExtraction.model_validate(documento_csv["extraction"]),
        documento_csv["factor_regions"], documento_csv["key_events"],
    )
    manifiesto = tmp_path / "manifest.csv"
    manifiesto.write_text(
        "doc_id,file_name,sha256,issuer,agency,report_date,split\n"
        + f"ejemplo,ejemplo.pdf,{'a' * 64},Emisor,FIX SCR,2025-01-01,dev\n", encoding="utf-8")
    corrida = tmp_path / "oracle"
    (corrida / "predictions").mkdir(parents=True)
    (corrida / "meta.json").write_text(json.dumps({"system": "deterministic"}), encoding="utf-8")
    (corrida / "predictions/ejemplo.json").write_text(json.dumps({
        "extraction": documento_csv["extraction"], "latency_s": 1,
    }), encoding="utf-8")
    cita = documento_csv["extraction"]["report"]["evidence"][0]["quote"]
    monkeypatch.setattr(score, "parse_pdf", lambda path: ParsedDocument(
        path, "a" * 64, ["Portada", cita], "sintetico"))
    opciones = dict(gt_dir=destino, manifest_path=manifiesto, corpus_dir=tmp_path, split="all")
    con_csv = score.summarize_runs([corrida], **opciones)
    monkeypatch.setattr(score, "load_ground_truth", lambda _: {"ejemplo": registro})
    anterior = score.summarize_runs([corrida], **opciones)
    assert con_csv == anterior
    assert con_csv["systems"][0]["groups"]["metrics"]["f1"] == 1


def test_comparacion_manual_usa_valor_revisado(documento_csv):
    from decimal import Decimal

    ruta = Path(__file__).resolve().parents[1] / "scripts/compare_manual_annotation.py"
    spec = importlib.util.spec_from_file_location("comparacion", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    fila = {"kind": "metric", "metric": "ventas", "period_end": "2024-12",
            "period_type": "fiscal_year", "value": Decimal("24885"), "tol": Decimal("0")}
    assert modulo.check(fila, documento_csv["extraction"]) == "ok"
