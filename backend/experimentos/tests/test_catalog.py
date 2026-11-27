"""Catálogo: sentidos, alias por agencia y extracción determinística."""

from pathlib import Path

import pytest

from oversaight_experimentos.baselines.deterministic import extract_table
from oversaight_experimentos.catalog import BY_ID, FIX, METRIC_IDS, METRICS, MOODYS, catalog_for_prompt
from oversaight_experimentos.numbers import fold
from oversaight_experimentos.parsing import ParsedDocument
from oversaight_experimentos.schema import Evidence, MetricObservation


def test_ids_unicos_y_sentidos_validos():
    assert len(METRIC_IDS) == len(set(METRIC_IDS)) == 14
    assert {m.sentido for m in METRICS} <= {"MAYOR_ES_MEJOR", "MENOR_ES_MEJOR", "NEUTRO"}
    assert BY_ID["deuda_total_ebitda"].sentido == "MENOR_ES_MEJOR"


@pytest.mark.parametrize("agencia", [FIX, MOODYS])
def test_alias_sin_colisiones_ni_duplicados(agencia):
    encontrados = {}
    for metrica in METRICS:
        for alias in metrica.aliases.get(agencia, ()):
            clave = fold(alias)
            assert clave not in encontrados, (agencia, alias, encontrados.get(clave), metrica.id)
            encontrados[clave] = metrica.id


def documento_tabla(agencia, rotulo):
    titulo = (
        "Resumen Financiero - Ejemplo (Millones de ARS)"
        if agencia == FIX else
        "Anexo I: Información contable\nEn millones de ARS"
    )
    encabezado = f"{'Período':<80}{'dic-24':>18}{'dic-23':>18}{'dic-22':>18}"
    fila = f"{rotulo:<80}{'12,5':>18}{'10,0':>18}{'8,0':>18}"
    return ParsedDocument(Path("sintetico.pdf"), "0", [f"{titulo}\n{encabezado}\n{fila}"], "sintetico")


@pytest.mark.parametrize("metrica,agencia,alias", [
    (m.id, agencia, alias)
    for m in METRICS for agencia, aliases in m.aliases.items() for alias in aliases
])
def test_b2_reconoce_alias_y_conserva_celdas(metrica, agencia, alias):
    doc = documento_tabla(agencia, alias)
    observaciones, meta = extract_table(doc, agencia)
    assert len(observaciones) == 3
    for obs, cierre, literal in zip(
        observaciones, ("2024-12", "2023-12", "2022-12"),
        ("12,5", "10,0", "8,0"), strict=True,
    ):
        assert obs.metric == metrica
        assert obs.kind == BY_ID[metrica].kind
        assert obs.label_original == alias
        assert obs.value_raw == literal
        assert (obs.period_end, obs.period_months, obs.period_type) == (cierre, 12, "fiscal_year")
        assert obs.currency == "ARS"
        assert obs.scale == ("millones" if obs.kind == "currency" else None)
        assert obs.evidence == [Evidence(
            page=1, quote=alias, table=meta["title"], row=alias, column=f"dic-{cierre[2:4]} {literal}",
        )]


@pytest.mark.parametrize("agencia,rotulo", [
    (FIX, "CFO / Deuda"),
    (MOODYS, "EBITDA(%)"),
    (FIX, "Deuda Total Ajustada / EBITDAR Operativo"),
])
def test_b2_no_cruza_agencias_ni_confunde_ebitdar(agencia, rotulo):
    assert extract_table(documento_tabla(agencia, rotulo), agencia)[0] == []


def test_cfo_deuda_en_contrato_y_prompt():
    obs = MetricObservation(
        metric="cfo_deuda", label_original="CFO / Deuda", value_raw="12,5%", kind="percent",
        period_end="2024-12", period_months=12, period_type="fiscal_year", origin="extracted",
        evidence=[Evidence(page=1, quote="CFO / Deuda")],
    )
    assert MetricObservation.model_validate_json(obs.model_dump_json()) == obs
    assert obs.value_raw == "12,5%"
    assert "- cfo_deuda [percent]:" in catalog_for_prompt(MOODYS)
    assert "«CFO / Deuda»" in catalog_for_prompt(MOODYS)
