"""Escalas configurables y comparaciones fechadas, sin PDF ni servicios externos."""

from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest
import yaml

from oversaight_agent import ratings
from oversaight_agent.alerts import AlertConfig, rating_alerts
from oversaight_agent.baselines.deterministic import extract_deterministic
from oversaight_agent.parsing import ParsedDocument
from oversaight_agent.ratings import (
    ESCALA_NO_CONFIGURADA,
    ESCALA_NO_VERIFICADA,
    ESCALAS_NO_COMPARABLES,
    FECHA_FUERA_DE_VIGENCIA,
    SIMBOLO_FUERA_DE_ESCALA,
    comparar,
    indice,
    load_escalas,
    normalize_rating,
    notch_change,
    parse_rating,
    version_vigente,
)
from oversaight_agent.schema import RatingObservation
from oversaight_agent.validation import validate_ratings

ML = "MOODYS_LOCAL_AR"
FECHA = "2023-06-01"


@pytest.fixture
def escalas():
    return load_escalas()


@pytest.fixture
def configurar(monkeypatch, escalas):
    """Inyecta configuración real modificable sin escribir archivos compartidos."""
    monkeypatch.setattr(ratings, "load_escalas", lambda: escalas)
    return escalas


def test_upgrade_y_downgrade_social(escalas):
    assert comparar("BBB.ar", "BBB+.ar", ML, FECHA, FECHA, escalas) == ("upgrade", 1, [])
    assert notch_change("BBB.ar", "BBB+.ar", FECHA, FECHA) == ("upgrade", 1)
    assert comparar("BS2+", "BS2", "UNTREF_ACR_UP_BS", FECHA, FECHA, escalas) == (
        "downgrade", -1, [])


def test_sin_cambio_y_simbolo_fuera_de_escala(escalas):
    assert comparar("AA-.ar", "AA-.ar", ML, FECHA, FECHA, escalas) == ("sin_cambio", 0, [])
    assert comparar("BBB.ar", "ZZZ.ar", ML, FECHA, FECHA, escalas) == (
        "no_determinable", None, [SIMBOLO_FUERA_DE_ESCALA])
    motivos = []
    assert notch_change("BBB.ar", "ZZZ.ar", FECHA, FECHA, advertencias=motivos) is None
    assert motivos == [SIMBOLO_FUERA_DE_ESCALA]


def test_escala_ausente(configurar):
    assert comparar("A", "B", "NO_EXISTE", FECHA, FECHA) == (
        "no_determinable", None, [ESCALA_NO_CONFIGURADA])
    del configurar[ML]
    motivos = []
    assert notch_change("BBB.ar", "BBB+.ar", FECHA, FECHA, advertencias=motivos) is None
    assert motivos == [ESCALA_NO_CONFIGURADA]


def test_fecha_fuera_de_vigencia(configurar):
    configurar[ML]["versiones"][0]["vigencia"]["desde"] = "2022-11-01"
    assert comparar("BBB.ar", "A.ar", ML, "2021-01-01", FECHA) == (
        "no_determinable", None, [FECHA_FUERA_DE_VIGENCIA])
    assert version_vigente(ML, "2021-01-01") is None
    assert indice("BBB.ar", ML, "2021-01-01") is None
    motivos = []
    assert notch_change("BBB.ar", "A.ar", "2021-01-01", FECHA, advertencias=motivos) is None
    assert motivos == [FECHA_FUERA_DE_VIGENCIA]


def test_limites_inclusivos_y_version_por_cada_fecha(configurar):
    anterior = configurar[ML]["versiones"][0]
    anterior["vigencia"] = {"desde": None, "hasta": "2022-12-31"}
    nuevo = deepcopy(anterior)
    nuevo["vigencia"] = {"desde": date(2023, 1, 1), "hasta": None}
    nuevo["orden"].insert(0, "NUEVA.ar")
    configurar[ML]["versiones"].append(nuevo)
    assert version_vigente(ML, "2022-12-31") is anterior
    assert version_vigente(ML, date(2023, 1, 1)) is nuevo
    assert comparar("BBB.ar", "BBB+.ar", ML, "2022-12-31", "2023-01-01") == (
        "sin_cambio", 0, [])
    assert comparar("BBB.ar", "BBB+.ar", ML, "2023-01-01", "2023-01-01") == (
        "upgrade", 1, [])


def test_version_no_verificada_advierte_sin_bloquear(configurar):
    configurar[ML]["versiones"][0]["verificado"] = False
    assert comparar("BBB.ar", "BBB+.ar", ML, FECHA, FECHA) == (
        "upgrade", 1, [ESCALA_NO_VERIFICADA])


@pytest.mark.parametrize("anterior,nuevo,escala", [
    ("A2 (arg)", "A1(arg)", "fix_st"),
    ("ML A-2.ar", "ml a-1.AR", "moodys_st"),
])
def test_corto_plazo_desde_yaml(anterior, nuevo, escala):
    assert parse_rating(anterior).scale == escala
    motivos = []
    assert notch_change(anterior, nuevo, FECHA, FECHA, advertencias=motivos) == ("upgrade", 1)
    assert motivos == []


@pytest.mark.parametrize("anterior,nuevo,cambio", [
    ("ML A-3.ar", "ML B.ar", ("downgrade", 1)),
    ("ML B.ar", "ML D.ar", ("downgrade", 2)),
    ("ML D.ar", "ML C.ar", ("upgrade", 1)),
])
def test_moodys_corto_plazo_categorias_inferiores(anterior, nuevo, cambio):
    assert parse_rating(nuevo).scale == "moodys_st"
    motivos = []
    assert notch_change(anterior, nuevo, FECHA, FECHA, advertencias=motivos) == cambio
    assert motivos == []
    assert normalize_rating(" ml b.ar ") == "moodys_st:ML B"


def test_fix_corto_plazo_modificador_oficial():
    assert notch_change("A1(arg)", "A1+(arg)", FECHA, FECHA) == ("upgrade", 1)
    assert parse_rating("A2+(arg)") is None
    assert comparar("A3(arg)", "B(arg)", "FIX_SCR_CP", FECHA, FECHA) == ("downgrade", -1, [])


def test_normalizacion_y_yaml_autoritativo():
    assert normalize_rating(" aa - (arg) ") == "fix_lt:AA-"
    assert normalize_rating("ml a-1.ar") == "moodys_st:ML A-1"
    assert parse_rating("D.ar").index is not None
    assert parse_rating("C.ar") is None
    assert parse_rating("Ba1") is None
    assert parse_rating("Categoría 1").scale == "equity"
    motivos = []
    assert notch_change("AA-(arg)", "AA-.ar", advertencias=motivos) is None
    assert motivos == [ESCALAS_NO_COMPARABLES]


def test_fechas_opcionales(configurar, monkeypatch):
    class FechaFija(date):
        @classmethod
        def today(cls):
            return cls(2023, 6, 1)

    monkeypatch.setattr(ratings, "date", FechaFija)
    configurar[ML]["versiones"][0]["vigencia"] = {"desde": FECHA, "hasta": FECHA}
    assert notch_change("BBB.ar", "BBB+.ar") == ("upgrade", 1)
    assert notch_change("BBB.ar", "BBB+.ar", FECHA) == ("upgrade", 1)
    assert notch_change("BBB.ar", "BBB+.ar", fecha_nuevo=FECHA) == ("upgrade", 1)
    assert notch_change("BBB.ar", "BBB+.ar", "2022-01-01") is None


def test_carga_desde_rutas_config(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert ML in load_escalas()
    config = tmp_path / "configuracion"
    config.mkdir()
    (config / "escalas.yaml").write_text(yaml.safe_dump({"PRUEBA": {}}), encoding="utf-8")
    monkeypatch.setattr(ratings.rutas, "CONFIG", config)
    assert load_escalas() == {"PRUEBA": {}}


def _observacion(simbolo, **cambios):
    return {
        "instrument": "Emisor", "instrument_type": "issuer_long_term", "currency_scope": "local",
        "rating": simbolo, "status": "approved", "action": "upgraded", "outlook": None,
        "evidence": [], **cambios,
    }


def test_alertas_usan_fechas_y_preservan_severidad(configurar):
    configurar[ML]["versiones"][0]["vigencia"]["desde"] = "2023-01-01"
    actual = [_observacion("BBB+.ar")]
    anterior = [_observacion("BBB.ar")]
    assert rating_alerts(actual, anterior, FECHA, "2022-01-01", AlertConfig()) == []
    alertas = rating_alerts(actual, anterior, FECHA, "2023-02-01", AlertConfig())
    assert len(alertas) == 1
    assert (alertas[0].type, alertas[0].severity) == ("rating_change", "medium")
    assert alertas[0].details["direction"] == "upgrade"
    assert alertas[0].details["notches"] == 1


def test_nota_anterior_declarada_usa_fecha_del_informe(configurar):
    configurar[ML]["versiones"][0]["vigencia"] = {"desde": FECHA, "hasta": FECHA}
    actual = [_observacion("BBB+.ar", previous_rating="BBB.ar")]
    assert len(rating_alerts(actual, [], FECHA, None, AlertConfig())) == 1
    assert rating_alerts(actual, [], "2022-01-01", None, AlertConfig()) == []


@pytest.mark.parametrize("anterior,nuevo", [("BS2+", "BS2"), ("BV2+", "BV2")])
def test_sostenibilidad_no_genera_alerta_crediticia(anterior, nuevo):
    assert rating_alerts([_observacion(nuevo)], [_observacion(anterior)],
                         FECHA, FECHA, AlertConfig()) == []


def test_validacion_no_infiere_confirmacion_si_fecha_no_vigente(configurar):
    configurar[ML]["versiones"][0]["vigencia"]["desde"] = "2023-01-01"
    doc = ParsedDocument(Path("sintetico.pdf"), "hash", ["Emisor BBB+.ar"], "pdftotext")
    obs = RatingObservation(instrument="Emisor", instrument_type="issuer_long_term",
                            rating="BBB+.ar", previous_rating="BBB.ar", action="upgraded",
                            evidence=[{"page": 1, "quote": "Emisor BBB+.ar"}])
    assert not any(i.code == "action_inconsistent"
                   for i in validate_ratings(doc, "Moody's Local AR", [obs], "2022-01-01"))
    obs.action = "affirmed"
    assert any(i.code == "action_inconsistent"
               for i in validate_ratings(doc, "Moody's Local AR", [obs], FECHA))


def test_baseline_usa_fecha_extraida(configurar):
    configurar[ML]["versiones"][0]["vigencia"] = {"desde": FECHA, "hasta": FECHA}
    texto = ("Moody's Local Argentina\nEmisor S.A.\n1 de junio de 2023\n"
             "Información Complementaria\nEmisor de largo plazo    BBB+.ar    Estable    BBB.ar\n")
    doc = ParsedDocument(Path("sintetico.pdf"), "hash", [texto], "pdftotext")
    extraccion = extract_deterministic(doc)
    assert extraccion.report.report_date == FECHA
    assert extraccion.ratings[0].action == "upgraded"
    configurar[ML]["versiones"][0]["vigencia"]["desde"] = "2024-01-01"
    assert extract_deterministic(doc).ratings[0].action == "not_stated"
