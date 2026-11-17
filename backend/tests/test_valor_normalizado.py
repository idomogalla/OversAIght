"""Un contrato de literal y número compartido por extracción, revisión y salida."""

from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from oversaight_agent.alerts import AlertConfig, metric_alerts
from oversaight_agent.evaluation.matching import match_metrics
from oversaight_agent.parsing import ParsedDocument
from oversaight_agent.router import route_extraction
from oversaight_agent.schema import MetricObservation, RatingObservation, ReportExtraction
from oversaight_agent.store import Store
from oversaight_agent.validation import validate_extraction


def metrica(**cambios):
    return MetricObservation.model_validate({
        "metric": "deuda_total_ebitda", "label_original": "Deuda Total/EBITDA", "value_raw": "2,5x",
        "kind": "times", "period_end": "2024-12", "period_months": 12, "period_type": "fiscal_year",
        "evidence": [{"page": 1, "quote": "Deuda Total/EBITDA"}], **cambios,
    })


@pytest.mark.parametrize("literal,valor", [("2,5x", "2.5"), ("1.002", "1002"), ("(0,8)", "-0.8")])
def test_python_normaliza_y_conserva_literal(literal, valor):
    dato = metrica(value_raw=literal)
    assert dato.value == Decimal(valor)
    assert dato.value_raw == literal
    assert MetricObservation.model_validate_json(dato.model_dump_json()) == dato


def test_literal_atipico_requiere_revision_para_asignar_numero():
    assert metrica(value_raw="2.4885").value is None
    with pytest.raises(ValidationError, match="requiere revisión"):
        metrica(value_raw="2.4885", value="24885")
    dato = metrica(value_raw="2.4885", value="24885", revision={"estado": "confirmado", "revisor": "Persona"})
    assert dato.value == Decimal("24885")
    assert dato.value_raw == "2.4885"
    assert MetricObservation.model_validate_json(dato.model_dump_json()) == dato


@pytest.mark.parametrize("valor", ["NaN", "Infinity", "-Infinity"])
def test_valor_no_finito_rechazado(valor):
    with pytest.raises(ValidationError):
        metrica(value=valor, revision={"estado": "corregido"})


def test_ausencia_no_se_convierte_en_numero():
    assert metrica(value_raw="NA").value is None
    with pytest.raises(ValidationError, match="ausente"):
        metrica(value_raw="NA", value="0", revision={"estado": "confirmado"})


def test_evaluacion_separa_transcripcion_y_numero():
    gt = metrica(value_raw="2.4885", value="24885", revision={"estado": "corregido"})
    solo_literal = metrica(value_raw="2.4885")
    resultado = match_metrics([solo_literal], [gt])
    assert resultado.field_hits["value_raw"] == [1, 1]
    assert resultado.field_hits["value"] == [0, 1]
    numero_correcto = metrica(value_raw="24.885")
    resultado = match_metrics([numero_correcto], [gt])
    assert resultado.field_hits["value_raw"] == [0, 1]
    assert resultado.field_hits["value"] == [1, 1]
    assert match_metrics([gt], [gt]).tp == 1


def test_sqlite_y_alertas_consumen_el_numero_revisado():
    dato = metrica(value_raw="2.4885", value="24885", revision={"estado": "confirmado"})
    ficha = ReportExtraction(report={"issuer_name": "Emisor", "agency": "FIX SCR",
                                    "evidence": [{"page": 1, "quote": "Emisor"}]}, metrics=[dato])
    store = Store()
    informe, _ = store.save(
        sha256="c" * 64, file_name="informe.pdf", extraction=ficha,
        statuses={"metrics": ["approved"]}, issues_by_item={"metrics": [[]]},
        system="prueba", model="ninguno", prompt_version="prueba", usage=None, run_issues=[],
    )
    persistido = store.metrics(informe)[0]
    assert persistido["value_raw"] == "2.4885"
    assert persistido["value"] == persistido["value_units"] == "24885"
    anterior = persistido | {"value": "2.5"}
    alertas = metric_alerts([persistido], [anterior], "2025-01-01", "2024-01-01", AlertConfig())
    assert alertas
    assert all(a.details["current"] == "24885" for a in alertas)
    store.conn.close()


def test_sin_texto_no_inventa_verificacion_y_router_pide_revision():
    doc = ParsedDocument(Path("imagen.pdf"), "0", ["» »"], "sintetico")
    ficha = ReportExtraction(
        report={"issuer_name": "Emisor", "agency": "FIX SCR", "evidence": [{"page": 1, "quote": "Emisor"}]},
        ratings=[RatingObservation(instrument="Emisor", instrument_type="issuer_long_term", rating="A(arg)",
                                   evidence=[{"page": 1, "quote": "Emisor A(arg)"}])],
        metrics=[metrica(value_raw="2.4885")],
    )
    incidencias = validate_extraction(doc, ficha)
    assert not any(i.level == "error" for i in incidencias)
    assert any(i.code == "evidence_unverifiable" for i in incidencias)
    assert any(i.code == "value_ambiguous" for i in incidencias)
    for modo in ("supervised", "autonomous"):
        estados, _ = route_extraction(ficha, incidencias, modo)
        assert estados["ratings"] == estados["metrics"] == ["pending_review"]


def test_escala_social_y_verde_salen_del_yaml():
    from oversaight_agent.ratings import notch_change, parse_rating

    for simbolo, escala in (("BS2+", "untref_bs"), ("BV2+", "untref_bv")):
        assert parse_rating(simbolo).scale == escala
        assert parse_rating(simbolo).index is None
    assert notch_change("BS2+", "BS2") is None


def test_simbolos_en_evidencia_toleran_espacios_sin_aceptar_otra_nota():
    from oversaight_agent.ratings import simbolo_en_texto

    assert simbolo_en_texto("A-(arg)", "Se confirma en categoría A- (arg).")
    assert simbolo_en_texto("AA.ar", "Emisor AA . ar / EST")
    assert not simbolo_en_texto("A.ar", "Emisor AA.ar")
    assert not simbolo_en_texto("A(arg)", "Emisor A+(arg)")
