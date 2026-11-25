"""Contrato v0.3: procedencia de Docling y compatibilidad con entradas v0.2."""

import pytest
from pydantic import ValidationError

from oversaight_experimentos.schema import Evidence, ReportExtraction, llm_json_schema


@pytest.fixture
def ficha_v02():
    evidencia = [{"page": 1, "quote": "Texto literal del informe"}]
    return {
        "schema_version": "0.2",
        "report": {"issuer_name": "Emisor de prueba", "agency": "FIX SCR", "evidence": evidencia},
        "metrics": [{"metric": "margen_ebitda", "label_original": "Margen EBITDA", "value_raw": "12",
                     "kind": "percent", "period_end": "2025-12", "period_months": 12,
                     "period_type": "fiscal_year", "evidence": evidencia}],
    }


def test_bloque_ref_exige_prefijo_de_docling():
    assert Evidence(page=1, quote="Texto", bloque_ref="#/tables/12").bloque_ref == "#/tables/12"
    with pytest.raises(ValidationError, match="bloque_ref"):
        Evidence(page=1, quote="Texto", bloque_ref="tables/12")


def test_entrada_v02_carga_como_v03(ficha_v02):
    ficha = ReportExtraction.model_validate(ficha_v02)
    assert ficha.schema_version == "0.3"
    assert ficha.metrics[0].revision is None and ficha.metrics[0].anualizado is None
    assert ReportExtraction.model_validate_json(ficha.model_dump_json()) == ficha


def test_version_desconocida_es_rechazada(ficha_v02):
    with pytest.raises(ValidationError, match="schema_version"):
        ReportExtraction.model_validate(ficha_v02 | {"schema_version": "0.1"})


def test_esquema_para_llm_no_pide_el_numero():
    assert "value" in ReportExtraction.model_json_schema()["$defs"]["MetricObservation"]["properties"]
    assert "value" not in llm_json_schema()["$defs"]["MetricObservation"]["properties"]
