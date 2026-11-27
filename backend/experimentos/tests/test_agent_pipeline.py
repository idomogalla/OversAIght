import json

import pytest

from oversaight_experimentos.agent import ExtractionAgent
from oversaight_experimentos.baselines.deterministic import extract_deterministic
from oversaight_experimentos.baselines.zero_shot import salvage_extraction
from oversaight_experimentos.parsing import parse_pdf
from oversaight_experimentos.pipeline import ingest
from oversaight_experimentos.store import Store
from oversaight_experimentos.validation import validate_extraction

from conftest import CORPUS, oracle_model

pytestmark = pytest.mark.corpus

OCT = "camuzzi_fix_2025-10-13"
JUL = "camuzzi_fix_2025-07-28"


@pytest.mark.slow
def test_ground_truth_passes_validation(gt):
    for doc_id, rec in gt.items():
        doc = parse_pdf(CORPUS / rec.file_name)
        errors = [i for i in validate_extraction(doc, rec.extraction) if i.level == "error"]
        assert not errors, (doc_id, errors[:3])


def test_agent_retries_after_validation_error(gt):
    rec = gt[OCT]
    model = oracle_model(rec.extraction, inject_error=True)
    doc = parse_pdf(CORPUS / rec.file_name)
    result = ExtractionAgent(model, Store()).run(doc)

    assert result.finished and result.error is None
    tool_msgs = [m for m in model.calls[-1] if m["role"] == "tool"]
    bad_feedback = json.loads(tool_msgs[2]["content"])  # tras el primer submit_ratings
    assert bad_feedback["ok"] is False and "rating_not_in_evidence" in bad_feedback["validation"]
    assert len(result.extraction.metrics) == len(rec.extraction.metrics)
    assert not [i for i in result.issues if i.level == "error"]


def test_pipeline_history_alerts_and_idempotence(gt, tmp_path):
    store = Store(tmp_path / "h.sqlite")
    for doc_id in (JUL, OCT):
        rec = gt[doc_id]
        res = ingest(CORPUS / rec.file_name, model=oracle_model(rec.extraction), store=store,
                     narrative=False, output_dir=tmp_path / "out")
        assert res.report_id and not res.duplicate
    titles = [a["title"] for a in res.alerts]
    assert any("Suba de calificación: Emisor de Largo Plazo A+(arg) → AA-(arg)" in t for t in titles)
    assert any(a["type"] == "outlook_change" for a in res.alerts)
    assert (tmp_path / "out" / rec.file_name.removesuffix(".pdf") / "extraction.json").is_file()

    again = ingest(CORPUS / rec.file_name, model=oracle_model(rec.extraction), store=store)
    assert again.duplicate and again.report_id == res.report_id


def test_run_json_registra_el_parser_y_el_config_hash(gt, tmp_path, monkeypatch):
    import dataclasses

    from oversaight_experimentos import pipeline

    rec = gt[JUL]
    monkeypatch.setattr(pipeline, "parse_pdf", lambda path, backend=None: dataclasses.replace(
        parse_pdf(path), backend="docling", config_hash="abc"))
    ingest(CORPUS / rec.file_name, model=oracle_model(rec.extraction), store=Store(), narrative=False,
           output_dir=tmp_path, parser="docling")

    carpeta = tmp_path / rec.file_name.removesuffix(".pdf")
    run_json = json.loads((carpeta / "run.json").read_text(encoding="utf-8"))
    assert (run_json["parser"], run_json["config_hash"]) == ("docling", "abc")


def test_history_tool_has_no_future_leakage(gt, tmp_path):
    store = Store()
    for doc_id in (OCT, JUL):  # se ingesta primero el informe más nuevo
        rec = gt[doc_id]
        ingest(CORPUS / rec.file_name, model=oracle_model(rec.extraction), store=store, narrative=False)
    jul = store.previous_reports("cuit:30657864281", before="2025-07-28")
    assert all(r.report_date < "2025-07-28" for r in jul)


def test_deterministic_baseline_runs(gt):
    rec = gt["mercadopago_moodys_2026-02-13"]
    ex = extract_deterministic(parse_pdf(CORPUS / rec.file_name))
    assert ex.report.agency == "Moody's Local AR"
    # B2 extrae CFO/deuda; el GT de estos fixtures no lo anota.
    assert {m.metric for m in ex.metrics} == {m.metric for m in rec.extraction.metrics} | {"cfo_deuda"}


def test_zero_shot_salvage_keeps_valid_items(gt):
    ex = gt[OCT].extraction.model_dump(mode="json")
    ex["metrics"][0]["period_end"] = "junio 2025"  # ítem inválido
    ex["factors"].append({"kind": "nope"})
    salvaged, stats = salvage_extraction(json.dumps(ex))
    assert not stats["whole_valid"]
    assert stats["dropped"] == {"metrics": 1, "factors": 1}
    assert len(salvaged.metrics) == len(gt[OCT].extraction.metrics) - 1
