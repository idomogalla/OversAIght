"""Solo se puntúa lo que el ground truth anota en cada informe (`alcance_*` de gt_informes.csv)."""

import dataclasses
import json

from test_dataset_csv import escribir

from oversaight_experimentos.evaluation import score
from oversaight_experimentos.evaluation.dataset import load_ground_truth
from oversaight_experimentos.evaluation.matching import match_metrics, match_ratings
from oversaight_experimentos.parsing import ParsedDocument

CATALOGO = ("doc_id,file_name,sha256,issuer,agency,report_date,split\n"
            "ejemplo,ejemplo.pdf,x,Emisor,FIX,2025-01-01,test\n")


def _registro(tmp_path):
    return load_ground_truth(escribir(tmp_path))["ejemplo"]


def test_metrica_fuera_del_alcance_no_es_tp_ni_fp_y_periodo_no_anotado_es_fp(tmp_path):
    ventas, margen = _registro(tmp_path).extraction.metrics
    otro_periodo = ventas.model_copy(update={"period_end": "2023-12"})
    conteo = match_metrics([ventas, margen, otro_periodo], [ventas], alcance=frozenset({"ventas"}))
    assert (conteo.tp, conteo.fp, conteo.no_evaluadas) == (1, 1, 1)
    assert conteo.errors == {"celda_inexistente": 1}


def test_nota_fuera_del_alcance_suma_no_evaluadas_y_la_sobrante_de_adentro_es_fp(tmp_path):
    local = _registro(tmp_path).extraction.ratings[0]  # EMISOR_LP en moneda local
    extranjera = local.model_copy(update={"currency_scope": "foreign", "rating": "B(arg)"})
    bono = local.model_copy(update={"instrument_type": "debt_instrument", "instrument": "ON Clase 1"})
    otra_local = local.model_copy(update={"instrument": "Otra nota", "rating": "C(arg)"})
    alcance = frozenset({("issuer_long_term", "local")})
    conteo = match_ratings([local, extranjera, bono, otra_local], [local], alcance=alcance)
    assert (conteo.tp, conteo.fp, conteo.no_evaluadas) == (1, 1, 2)
    assert conteo.errors == {"instrumento_sobrante": 1}


def test_informe_sin_alcance_de_factores_no_suma_en_factores(tmp_path, monkeypatch):
    (tmp_path / "gt").mkdir()
    registro = dataclasses.replace(_registro(tmp_path / "gt"), alcance_factores=False)
    (tmp_path / "manifest.csv").write_text(CATALOGO, encoding="utf-8")
    corrida = tmp_path / "corrida"
    (corrida / "predictions").mkdir(parents=True)
    (corrida / "meta.json").write_text(json.dumps({"system": "agent"}), encoding="utf-8")
    prediccion = {"extraction": registro.extraction.model_dump(mode="json")}
    (corrida / "predictions" / "ejemplo.json").write_text(json.dumps(prediccion), encoding="utf-8")
    monkeypatch.setattr(score, "parse_pdf", lambda path, backend=None: ParsedDocument(
        path=path, sha256="x", pages=["texto"], backend=backend))

    doc = score.score_run(corrida, {"ejemplo": registro}, tmp_path / "manifest.csv", tmp_path, "test", {})
    factores = doc["docs"][0].counts["factors"]
    assert (factores.tp, factores.fp, factores.fn, factores.no_evaluadas) == (0, 0, 0, 1)
    assert score._aggregate(doc["docs"], "factors")["informes_puntuados"] == 0
