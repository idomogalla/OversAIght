"""Catálogo B06: sentidos, alias por agencia y extracción determinística."""

from dataclasses import replace
from pathlib import Path

import pytest
from conftest import CORPUS

from oversaight_agent.baselines import deterministic
from oversaight_agent.baselines.deterministic import extract_table
from oversaight_agent.catalog import BY_ID, FIX, METRIC_IDS, METRICS, MOODYS, MetricDef, catalog_for_prompt
from oversaight_agent.numbers import fold
from oversaight_agent.parsing import ParsedDocument, parse_pdf
from oversaight_agent.schema import Evidence, MetricObservation

# Alias previos a B06: referencia independiente de los alias nuevos, sin copiar
# texto de fixtures ni consultar sus rótulos para ajustar el catálogo.
ALIAS_ANTERIORES = (
    ("ventas", "Ventas Netas", "Ventas netas"),
    ("ebitda", "EBITDA Operativo", "EBITDA"),
    ("margen_ebitda", "Margen de EBITDA", "EBITDA / Ventas netas"),
    ("resultado_neto", "Resultado Neto", "Resultado neto"),
    ("flujo_caja_operativo", "Flujo de Caja Operativo (FCO)", "CFO"),
    ("flujo_fondos_libre", "Flujo de Fondos Libre (FFL)", "FCF"),
    ("caja_inversiones", "Caja e Inversiones Corrientes", "Caja y equivalentes"),
    ("deuda_total", "Deuda Total", "Deuda total"),
    ("total_activos", "Total Activos", "Total activos"),
    ("patrimonio", "Total Patrimonio", "Patrimonio neto"),
    ("deuda_total_ebitda", "Deuda Total con Deuda Asimilable al Patrimonio / EBITDA",
     "Deuda ajustada / EBITDA"),
    ("deuda_neta_ebitda", "Deuda Neta Total con Deuda Asimilable al Patrimonio / EBITDA",
     "Deuda neta ajustada / EBITDA"),
    ("ebitda_intereses", "EBITDA / Intereses Financieros Brutos", "EBITDA / Gastos financieros"),
)

SENTIDOS = {
    "ventas": "NEUTRO",
    "ebitda": "MAYOR_ES_MEJOR",
    "margen_ebitda": "MAYOR_ES_MEJOR",
    "resultado_neto": "NEUTRO",
    "flujo_caja_operativo": "MAYOR_ES_MEJOR",
    "flujo_fondos_libre": "NEUTRO",
    "caja_inversiones": "NEUTRO",
    "deuda_total": "NEUTRO",
    "total_activos": "NEUTRO",
    "patrimonio": "NEUTRO",
    "deuda_total_ebitda": "MENOR_ES_MEJOR",
    "deuda_neta_ebitda": "MENOR_ES_MEJOR",
    "ebitda_intereses": "MAYOR_ES_MEJOR",
    "cfo_deuda": "MAYOR_ES_MEJOR",
}


def test_ids_y_sentidos():
    assert len(METRIC_IDS) == len(set(METRIC_IDS)) == 14
    assert {m.id: m.sentido for m in METRICS} == SENTIDOS
    for metrica, fix, moodys in ALIAS_ANTERIORES:
        assert fix in BY_ID[metrica].aliases[FIX]
        assert moodys in BY_ID[metrica].aliases[MOODYS]
    # El campo nuevo no desplaza los argumentos posicionales existentes.
    metrica = MetricDef("ejemplo", "Ejemplo", "currency", "Descripción", {}, False)
    assert metrica.agency_specific is False
    assert metrica.sentido == "NEUTRO"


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


@pytest.mark.corpus
def test_b2_conserva_salida_anterior_salvo_nueva_metrica(gt, manifest, monkeypatch):
    anteriores = tuple(
        replace(BY_ID[metrica], aliases={FIX: (fix,), MOODYS: (moodys,)})
        for metrica, fix, moodys in ALIAS_ANTERIORES
    )
    # La regresión anterior a B06 corresponde a EXP-001 (lote grupo).
    # Los rótulos nuevos de Local son justamente una ampliación del catálogo.
    for fila in (f for f in manifest if f.lote == "grupo"):
        rec = gt[fila.doc_id]
        doc = parse_pdf(CORPUS / rec.file_name)
        actual = deterministic.extract_deterministic(doc)
        with monkeypatch.context() as contexto:
            contexto.setattr(deterministic, "METRICS", anteriores)
            anterior = deterministic.extract_deterministic(doc)
        sin_nueva = actual.model_copy(update={
            "metrics": [obs for obs in actual.metrics if obs.metric != "cfo_deuda"],
        })
        assert sin_nueva == anterior
