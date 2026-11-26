from __future__ import annotations

import os
from pathlib import Path

import pytest

from oversaight_experimentos.evaluation.dataset import load_ground_truth, load_manifest
from oversaight_experimentos.llm import ScriptedChatModel, text_response, tool_response
from oversaight_experimentos.schema import ReportExtraction

ROOT = Path(__file__).resolve().parents[3]
CORPUS = ROOT / "data/experimentos/corpus/pdf"
GT_DIR = ROOT / "data/experimentos/ground_truth"
MANIFEST = ROOT / "data/experimentos/corpus/manifest.csv"


def pytest_collection_modifyitems(config, items):
    motivo = None
    if os.environ.get("CI", "").lower() == "true":
        motivo = "tests corpus deshabilitados en CI; data/ es local"
    elif not CORPUS.is_dir() or not any(CORPUS.glob("*.pdf")):
        motivo = "corpus PDF no disponible en data/experimentos/corpus/pdf"
    if motivo:
        skip = pytest.mark.skip(reason=motivo)
        for item in items:
            if "corpus" in item.keywords:
                item.add_marker(skip)


@pytest.fixture(scope="session")
def gt():
    if not GT_DIR.is_dir() or not any(GT_DIR.glob("gt_*.csv")):
        pytest.skip("Ground truth local no disponible en data/experimentos/ground_truth")
    return load_ground_truth(GT_DIR)


@pytest.fixture(scope="session")
def manifest():
    if not MANIFEST.is_file():
        pytest.skip("Manifiesto local no disponible en data/experimentos/corpus/manifest.csv")
    return load_manifest(MANIFEST)


def tool_args_from_extraction(ex: ReportExtraction) -> dict:
    """Translate a full extraction into the agent's tool arguments."""

    cols: dict[tuple, str] = {}
    for m in ex.metrics:
        key = (m.period_end, m.period_months, m.period_type)
        cols.setdefault(key, f"c{len(cols) + 1}")
    rows: dict[str, dict] = {}
    for m in ex.metrics:
        row = rows.setdefault(m.metric, {"metric": m.metric, "label_original": m.label_original,
                                         "page": m.evidence[0].page, "values": []})
        row["values"].append({"column_id": cols[(m.period_end, m.period_months, m.period_type)],
                              "value_raw": m.value_raw})
    first = ex.metrics[0]
    table = {
        "table_title": "Resumen Financiero",
        "page": first.evidence[0].page,
        "currency": first.currency,
        "scale": first.scale or "millones",
        "currency_basis": first.currency_basis,
        "columns": [{"column_id": cid, "header": f"{e} {mo}m", "period_end": e, "period_months": mo,
                     "period_type": t} for (e, mo, t), cid in cols.items()],
        "rows": list(rows.values()),
    }
    dump = lambda items: [i.model_dump(mode="json") for i in items]  # noqa: E731
    return {
        "report": ex.report.model_dump(mode="json"),
        "ratings": dump(ex.ratings),
        "table": table,
        "factors": dump(ex.factors),
        "notes": ex.comparability_notes,
    }


def oracle_model(ex: ReportExtraction, *, inject_error: bool = False) -> ScriptedChatModel:
    """Scripted LLM that submits the ground truth through the tools.

    With ``inject_error`` the first ratings submission carries a wrong note so
    the test can check that validation feedback reaches the model.
    """

    a = tool_args_from_extraction(ex)
    script = [tool_response(("submit_report_info", a["report"]), ("get_issuer_history", {}))]
    if inject_error:
        bad = [dict(r) for r in a["ratings"]]
        bad[0]["rating"] = "BBB(arg)" if "(arg)" in bad[0]["rating"] else "BBB.ar"
        script.append(tool_response(("submit_ratings", {"ratings": bad})))
    script += [
        tool_response(("submit_ratings", {"ratings": a["ratings"]}),
                      ("submit_financial_table", a["table"]),
                      ("submit_factors", {"factors": a["factors"]})),
        tool_response(("finish", {"comparability_notes": a["notes"]})),
        text_response("listo"),
    ]
    return ScriptedChatModel(script)


@pytest.fixture
def parsear_docling(tmp_path, monkeypatch):
    """Escribe los artefactos de un DoclingDocument armado a mano y lo lee con el parser `docling`."""
    import json

    from oversaight_experimentos import ingesta, rutas
    from oversaight_experimentos.parsing import parse_pdf, sha256_file

    monkeypatch.setattr(ingesta, "estimar_tokens", lambda texto: len(texto.split()))
    monkeypatch.setattr(rutas, "carpeta_artefactos", lambda: tmp_path / "artifacts")

    def parsear(documento):
        pdf = tmp_path / "informe.pdf"
        pdf.write_bytes(b"%PDF-1.4 falso")
        carpeta = tmp_path / "artifacts" / "ingesta" / "DOC-1"
        datos = ingesta.escribir_artefactos(documento, carpeta)
        manifest = {"doc_id": "DOC-1", "sha256": sha256_file(pdf), "estado": ingesta.OK, **datos}
        (carpeta / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return parse_pdf(pdf, backend="docling")

    return parsear
