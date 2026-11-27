import csv
import json

import pytest

from oversaight_experimentos.evaluation.matching import match_factors, match_metrics, match_ratings
from oversaight_experimentos.evaluation.score import render_markdown, summarize_runs

from conftest import CORPUS, GT_DIR, MANIFEST

pytestmark = pytest.mark.corpus


def test_gt_scores_perfectly_against_itself(gt):
    for rec in gt.values():
        ex = rec.extraction
        m = match_metrics(ex.metrics, ex.metrics)
        assert m.fp == 0 and m.fn == 0
        r = match_ratings(ex.ratings, ex.ratings)
        assert r.fp == 0 and r.fn == 0
        f = match_factors(ex.factors, ex.factors, rec.factor_regions)
        assert f.fp == 0 and f.fn == 0


def test_wrong_period_type_is_a_miss(gt):
    ex = gt["camuzzi_fix_2025-02-13"].extraction
    altered = [m.model_copy(update={"period_type": "fiscal_year"}) if m.period_type == "ltm" else m
               for m in ex.metrics]
    strict = match_metrics(altered, ex.metrics, strict=True)
    relaxed = match_metrics(altered, ex.metrics, strict=False)
    assert strict.fn > 0 and relaxed.fn == 0


def test_factor_quote_inside_paragraph_matches(gt):
    rec = gt["camuzzi_fix_2025-10-13"]
    f = rec.extraction.factors[1]
    inner = f.model_copy(update={"evidence": [f.evidence[0].model_copy(update={
        "quote": "mantenga en los próximos años niveles de ventas mayores a los USD 550 MM"})]})
    c = match_factors([inner], rec.extraction.factors, rec.factor_regions)
    assert c.tp == 1


@pytest.mark.slow
@pytest.mark.usefixtures("manifest")
def test_score_end_to_end(tmp_path, gt):
    run = tmp_path / "oracle"
    (run / "predictions").mkdir(parents=True)
    (run / "meta.json").write_text(json.dumps({"system": "agent", "model": "oracle"}))
    for doc_id, rec in gt.items():
        (run / "predictions" / f"{doc_id}.json").write_text(json.dumps(
            {"doc_id": doc_id, "extraction": rec.extraction.model_dump(mode="json"), "latency_s": 1.0}))
    summary = summarize_runs([run], gt_dir=GT_DIR, manifest_path=MANIFEST, corpus_dir=CORPUS, split="all")
    s = summary["systems"][0]
    assert s["groups"]["metrics"]["f1"] == 1.0
    assert s["groups"]["factors"]["recall"] == 1.0
    with open(GT_DIR / "gt_eventos.csv", encoding="utf-8", newline="") as fh:
        n_eventos = len(list(csv.DictReader(fh)))
    assert s["alerts"]["key_events_hit"] == s["alerts"]["key_events_total"] == n_eventos
    assert "Agente" in render_markdown(summary)
