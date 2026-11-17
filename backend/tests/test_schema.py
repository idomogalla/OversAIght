"""Contrato v0.3: procedencia, revisión y compatibilidad con anotaciones v0.2."""

from copy import deepcopy
from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from oversaight_agent.evaluation.dataset import load_ground_truth
from oversaight_agent.schema import (
    SCHEMA_VERSION,
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
    llm_json_schema,
)


@pytest.fixture
def ficha_v02():
    evidencia = [{"page": 1, "quote": "Texto literal del informe"}]
    return {
        "schema_version": "0.2",
        "report": {"issuer_name": "Emisor de prueba", "agency": "FIX SCR", "evidence": evidencia},
        "ratings": [{"instrument": "Emisor", "instrument_type": "issuer_long_term",
                     "rating": "AA(arg)", "evidence": evidencia}],
        "metrics": [{"metric": "margen_ebitda", "label_original": "Margen EBITDA", "value_raw": "12",
                     "kind": "percent", "period_end": "2025-12", "period_months": 12,
                     "period_type": "fiscal_year", "evidence": evidencia}],
        "factors": [{"kind": "rating_driver", "category": "rentabilidad_flujos", "polarity": "positive",
                     "statement": "Generación de fondos estable", "evidence": evidencia}],
    }


@pytest.mark.parametrize("referencia", [None, "#/texts/0", "#/tables/12"])
def test_referencia_docling(referencia):
    assert Evidence(page=1, quote="Texto", bloque_ref=referencia).bloque_ref == referencia


@pytest.mark.parametrize("referencia", ["", "texts/0", "/texts/0", "#texts/0", " #/texts/0"])
def test_referencia_sin_prefijo_es_rechazada(referencia):
    with pytest.raises(ValidationError, match="bloque_ref"):
        Evidence(page=1, quote="Texto", bloque_ref=referencia)


def test_bbox_y_evidencia_sin_procedencia():
    evidencia = Evidence(page=1, quote="Texto")
    assert evidencia.bloque_ref is None
    assert evidencia.bbox is None
    evidencia = Evidence(page=1, quote="Texto", bbox=[-10, 20.5, 30, 40])
    assert evidencia.bbox == (-10.0, 20.5, 30.0, 40.0)
    assert Evidence.model_validate_json(evidencia.model_dump_json()) == evidencia


@pytest.mark.parametrize("bbox", [[], [1, 2, 3], [1, 2, 3, 4, 5], [1, 2, 3, "texto"]])
def test_bbox_invalido(bbox):
    with pytest.raises(ValidationError, match="bbox"):
        Evidence(page=1, quote="Texto", bbox=bbox)


def test_migracion_y_valores_predeterminados(ficha_v02):
    original = deepcopy(ficha_v02)
    ficha = ReportExtraction.model_validate(ficha_v02)
    assert ficha_v02 == original
    assert ficha.schema_version == SCHEMA_VERSION == "0.3"
    assert ficha.model_dump(mode="json")["schema_version"] == "0.3"
    for dato in [*ficha.ratings, *ficha.metrics, *ficha.factors]:
        assert dato.revision is None
        assert dato.metodo_extraccion is None
    assert ficha.metrics[0].anualizado is None
    assert ReportExtraction.model_validate_json(ficha.model_dump_json()) == ficha


def test_version_nueva_y_version_ausente(ficha_v02):
    ficha_v02["schema_version"] = "0.3"
    assert ReportExtraction.model_validate(ficha_v02).schema_version == "0.3"
    del ficha_v02["schema_version"]
    assert ReportExtraction.model_validate(ficha_v02).schema_version == "0.3"


@pytest.mark.parametrize("version", ["0.1", "0.4", "desconocida", None])
def test_version_desconocida_es_rechazada(ficha_v02, version):
    ficha_v02["schema_version"] = version
    with pytest.raises(ValidationError, match="schema_version"):
        ReportExtraction.model_validate(ficha_v02)


@pytest.mark.parametrize("modelo,seccion", [
    (RatingObservation, "ratings"), (MetricObservation, "metrics"), (QualitativeFactor, "factors"),
])
def test_metodo_y_revision_en_cada_observacion(ficha_v02, modelo, seccion):
    base = ficha_v02[seccion][0]
    for metodo in (None, "regla", "llm", "humano"):
        dato = modelo.model_validate(
            base | {"metodo_extraccion": metodo, "revision": {"estado": "pendiente"}}
        )
        assert dato.metodo_extraccion == metodo
        assert dato.revision.estado == "pendiente"
        assert modelo.model_validate_json(dato.model_dump_json()) == dato
    with pytest.raises(ValidationError, match="metodo_extraccion"):
        modelo.model_validate(base | {"metodo_extraccion": "inventado"})


def test_revision_predeterminados_y_listas_independientes():
    primera, segunda = Revision(), Revision()
    assert primera.estado == "automatico"
    assert primera.revisor is None
    assert primera.revisado_en is None
    primera.senales.append("sin_cita")
    assert segunda.senales == []


@pytest.mark.parametrize("estado", ["automatico", "pendiente", "corregido", "confirmado"])
def test_revision_admite_estados_sin_exigir_revisor_o_fecha(estado):
    assert Revision(estado=estado).estado == estado


def test_revision_fecha_y_revisor():
    revision = Revision(estado="confirmado", senales=["sin_cita"], revisor="Persona de prueba",
                        revisado_en="2026-11-17T12:30:00-03:00")
    assert isinstance(revision.revisado_en, datetime)
    assert revision.model_dump(mode="json")["revisado_en"] == "2026-11-17T12:30:00-03:00"
    assert Revision.model_validate_json(revision.model_dump_json()) == revision
    with pytest.raises(ValidationError, match="revisado_en"):
        Revision(revisado_en="fecha inválida")
    with pytest.raises(ValidationError, match="estado"):
        Revision(estado="desconocido")


@pytest.mark.parametrize("anualizado", [None, True, False])
def test_metrica_anualizada(ficha_v02, anualizado):
    dato = MetricObservation.model_validate(ficha_v02["metrics"][0] | {"anualizado": anualizado})
    assert dato.anualizado is anualizado


def test_agencias(ficha_v02):
    for agencia in ("FIX SCR", "Moody's Local AR", "UNTREF ACR UP", "Otra"):
        assert ReportInfo.model_validate(ficha_v02["report"] | {"agency": agencia}).agency == agencia
    with pytest.raises(ValidationError, match="agency"):
        ReportInfo.model_validate(ficha_v02["report"] | {"agency": "Desconocida"})


def test_esquema_json_publico():
    esquema = ReportExtraction.model_json_schema()
    esquema_llm = llm_json_schema()
    assert "value" not in esquema_llm["$defs"]["MetricObservation"]["properties"]
    esquema_llm["$defs"]["MetricObservation"]["properties"]["value"] = (
        esquema["$defs"]["MetricObservation"]["properties"]["value"]
    )
    assert esquema == esquema_llm
    assert esquema["properties"]["schema_version"]["const"] == "0.3"
    assert "Revision" in esquema["$defs"]
    for nombre in ("RatingObservation", "MetricObservation", "QualitativeFactor"):
        assert {"revision", "metodo_extraccion"} <= esquema["$defs"][nombre]["properties"].keys()


def test_ground_truth_local_carga_sin_editar():
    directorio = Path(__file__).resolve().parents[2] / "data/ground_truth"
    archivos = list(directorio.glob("gt_*.csv"))
    if not archivos:
        pytest.skip("Ground truth local no disponible; data/ no está en CI")
    originales = {archivo: archivo.read_bytes() for archivo in archivos}
    registros = load_ground_truth(directorio)
    assert registros
    assert all(registro.extraction.schema_version == "0.3" for registro in registros.values())
    assert all(archivo.read_bytes() == contenido for archivo, contenido in originales.items())
