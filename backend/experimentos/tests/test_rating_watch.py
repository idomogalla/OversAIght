"""Watch separado de perspectiva: contrato, evaluación e historial compatible."""

import sqlite3

import pytest
from pydantic import ValidationError

from oversaight_experimentos.evaluation.matching import match_ratings
from oversaight_experimentos.schema import RatingObservation, ReportExtraction, llm_json_schema
from oversaight_experimentos.store import SCHEMA_SQL, Store


def calificacion(**campos):
    return RatingObservation(
        instrument="Emisor de Largo Plazo", instrument_type="issuer_long_term", rating="A(arg)",
        evidence=[{"page": 1, "quote": "Emisor de Largo Plazo A(arg)"}], **campos,
    )


@pytest.mark.parametrize("watch", [None, "positiva", "negativa", "en_desarrollo"])
def test_contrato_watch_opcional_y_serializacion(watch):
    rating = calificacion(rating_watch=watch, outlook="estable")
    assert rating.outlook == "estable"
    assert RatingObservation.model_validate_json(rating.model_dump_json()).rating_watch == watch
    assert "rating_watch" in llm_json_schema()["$defs"]["RatingObservation"]["properties"]
    assert calificacion().rating_watch is None


def test_watch_desconocido_rechazado():
    with pytest.raises(ValidationError, match="rating_watch"):
        calificacion(rating_watch="estable")


def test_evaluacion_no_confunde_watch_y_perspectiva():
    esperada = calificacion(rating_watch="negativa")
    predicha = calificacion(outlook="negativa")
    conteos = match_ratings([predicha], [esperada])
    assert conteos.tp == 1
    assert conteos.field_hits["rating_watch"] == [0, 1]
    assert conteos.field_hits["outlook"] == [0, 1]
    assert match_ratings([esperada], [esperada]).field_hits["rating_watch"] == [1, 1]


@pytest.mark.parametrize("base_anterior", [False, True])
def test_persistencia_migracion_idempotente_e_historial(tmp_path, base_anterior):
    ruta = tmp_path / "historial.db"
    if base_anterior:
        with sqlite3.connect(ruta) as conexion:
            conexion.executescript(SCHEMA_SQL.replace("rating_watch TEXT, ", ""))
            conexion.execute("INSERT INTO rating_obs (rating, outlook) VALUES ('A(arg)', 'estable')")
    store = Store(ruta)
    if base_anterior:
        anterior = store.conn.execute("SELECT * FROM rating_obs").fetchone()
        assert anterior["rating"] == "A(arg)"
        assert anterior["rating_watch"] is None
    ficha = ReportExtraction(
        report={"issuer_name": "Emisor", "agency": "FIX SCR", "report_date": "2025-01-01",
                "evidence": [{"page": 1, "quote": "Emisor"}]},
        ratings=[calificacion(rating_watch="negativa")],
    )
    informe, _ = store.save(
        sha256="b" * 64, file_name="informe.pdf", extraction=ficha,
        statuses={"ratings": ["approved"]}, issues_by_item={"ratings": [[]]},
        system="prueba", model="ninguno", prompt_version="prueba", usage=None, run_issues=[],
    )
    assert store.ratings(informe)[0]["rating_watch"] == "negativa"
    resumen = store.history_summary("name:emisor", before="2026-01-01")
    assert resumen["previous_reports"][0]["ratings"][0]["rating_watch"] == "negativa"
    store.conn.close()
    reabierto = Store(ruta)
    assert reabierto.ratings(informe)[0]["rating_watch"] == "negativa"
    reabierto.conn.close()
