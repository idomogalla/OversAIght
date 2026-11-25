"""`score` verifica las citas con el parser de cada corrida."""

import json

from oversaight_experimentos.evaluation import score
from oversaight_experimentos.evaluation.dataset import GTRecord
from oversaight_experimentos.parsing import ParsedDocument
from oversaight_experimentos.schema import ReportExtraction

CATALOGO = ("doc_id,file_name,sha256,issuer,agency,report_date,split\n"
            "DOC-1,informe.pdf,x,Emisor,FIX,2026-01-01,test\n")
VACIA = {"report": {"issuer_name": "-", "agency": "Otra", "evidence": [{"page": 1, "quote": "texto"}]}}


def test_score_parsea_cada_documento_con_el_parser_de_su_corrida(tmp_path, monkeypatch):
    (tmp_path / "manifest.csv").write_text(CATALOGO, encoding="utf-8")
    llamadas = []

    def parse_pdf(path, backend=None):
        llamadas.append((backend, path.name))
        return ParsedDocument(path=path, sha256="x", pages=["texto"], backend=backend)

    monkeypatch.setattr(score, "parse_pdf", parse_pdf)
    extraccion = ReportExtraction.model_validate(VACIA)
    gt = {"DOC-1": GTRecord("DOC-1", "informe.pdf", "x", "reviewed", extraccion, [])}
    cache = {}
    for parser in ("docling", "pdftotext", "docling"):
        corrida = tmp_path / parser
        (corrida / "predictions").mkdir(parents=True, exist_ok=True)
        meta = {"system": "zero_shot", "parser": parser}
        (corrida / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
        score.score_run(corrida, gt, tmp_path / "manifest.csv", tmp_path, "test", cache)

    assert llamadas == [("docling", "informe.pdf"), ("pdftotext", "informe.pdf")]


def test_el_reporte_muestra_no_evaluados_e_informes_con_factores(tmp_path, monkeypatch):
    from test_dataset_csv import FILAS, escribir

    gt = tmp_path / "gt"
    gt.mkdir()
    registro = score.load_ground_truth(escribir(gt))["ejemplo"]
    escribir(gt, {"gt_informes.csv": {"alcance_metricas": "ventas", "alcance_factores": ""}},
             {"gt_observaciones.csv": FILAS["gt_observaciones.csv"][:1], "gt_factores.csv": []})
    (tmp_path / "manifest.csv").write_text(CATALOGO.replace("DOC-1", "ejemplo"), encoding="utf-8")
    monkeypatch.setattr(score, "parse_pdf", lambda path, backend=None: ParsedDocument(
        path=path, sha256="x", pages=["texto"], backend=backend))
    corrida = tmp_path / "corrida"
    (corrida / "predictions").mkdir(parents=True)
    (corrida / "meta.json").write_text(json.dumps({"system": "agent"}), encoding="utf-8")
    prediccion = {"extraction": registro.extraction.model_dump(mode="json")}
    (corrida / "predictions" / "ejemplo.json").write_text(json.dumps(prediccion), encoding="utf-8")

    resumen = score.summarize_runs([corrida], gt_dir=gt, manifest_path=tmp_path / "manifest.csv",
                                   corpus_dir=tmp_path, split="test")
    salida = tmp_path / "reporte.md"
    score.write_report(resumen, salida)

    grupos = json.loads(salida.with_suffix(".json").read_text(encoding="utf-8"))["systems"][0]["groups"]
    assert (grupos["metrics"]["no_evaluadas"], grupos["factors"]["no_evaluadas"]) == (1, 1)
    assert grupos["factors"]["informes_puntuados"] == 0
    texto = salida.read_text(encoding="utf-8")
    assert "| No evaluados (fuera del alcance del ground truth) | 1 |" in texto
    assert "| Informes con factores anotados | 0 |" in texto
