"""Registro de corridas aislado de los resultados reales."""

import json
import logging
import re
from contextlib import nullcontext
from datetime import datetime

import pytest

from oversaight_agent.runlog import log_de_corrida, registrar


@pytest.fixture(autouse=True)
def carpeta_temporal(tmp_path, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_RUNS_DIR", str(tmp_path / "corridas"))
    return tmp_path / "corridas"


def test_dos_llamadas_dos_lineas(carpeta_temporal):
    a = registrar("prueba", modelo="x")
    path = carpeta_temporal / "runs.jsonl"
    primera = path.read_bytes()
    b = registrar("prueba", error="falló")
    assert a != b
    for run_id in (a, b):
        assert re.fullmatch(r"\d{8}-\d{6}-prueba-[0-9a-f]{6}", run_id)

    assert path.read_bytes().startswith(primera)
    lineas = [json.loads(linea) for linea in path.read_text(encoding="utf-8").splitlines()]
    assert len(lineas) == 2
    assert [linea["run_id"] for linea in lineas] == [a, b]
    assert set(lineas[0]) == {"run_id", "etapa", "inicio", "fin", "latencia_s", "error", "extra"}
    assert lineas[0]["etapa"] == "prueba"
    assert lineas[0]["extra"] == {"modelo": "x"}
    assert lineas[0]["error"] is None
    assert lineas[0]["latencia_s"] == 0
    assert lineas[1]["error"] == "falló"


def test_registrar_tiempos_y_campos(carpeta_temporal):
    registrar(
        "prueba", inicio=datetime(2026, 1, 1), fin="2026-01-01T00:00:01.234567",
        extra={"modelo": "anterior", "costo": 0.02}, modelo="nuevo", detalle="calificación",
    )
    linea = json.loads((carpeta_temporal / "runs.jsonl").read_text(encoding="utf-8"))
    assert linea["inicio"] == "2026-01-01T00:00:00"
    assert linea["fin"] == "2026-01-01T00:00:01.234567"
    assert linea["latencia_s"] == 1.235
    assert linea["extra"] == {"modelo": "nuevo", "costo": 0.02, "detalle": "calificación"}


def test_carpeta_se_resuelve_en_cada_llamada(tmp_path, monkeypatch, carpeta_temporal):
    registrar("primera")
    nueva = tmp_path / "nueva"
    monkeypatch.setenv("OVERSAIGHT_RUNS_DIR", str(nueva))
    registrar("segunda")
    with log_de_corrida("segunda") as path:
        assert path.parent == nueva
    for carpeta, etapa in [(carpeta_temporal, "primera"), (nueva, "segunda")]:
        linea = json.loads((carpeta / "runs.jsonl").read_text(encoding="utf-8"))
        assert linea["etapa"] == etapa


@pytest.mark.parametrize("falla", [False, True])
def test_log_de_corrida_captura_logging_y_restaura(carpeta_temporal, falla):
    raiz = logging.getLogger()
    handlers_previos, nivel_previo = list(raiz.handlers), raiz.level
    with pytest.raises(ValueError, match="prueba") if falla else nullcontext():
        with log_de_corrida("prueba") as path:
            archivo = next(handler for handler in raiz.handlers if handler not in handlers_previos)
            logging.getLogger("oversaight_agent.cli").info("avance propio")
            logging.getLogger("docling.pipeline").info("mensaje de docling")
            logging.getLogger("oversaight_agent.cli").debug("no entra (DEBUG)")
            if falla:
                raise ValueError("prueba")
    assert path.parent == carpeta_temporal
    assert re.fullmatch(r"prueba_\d{8}-\d{6}\.log", path.name)
    texto = path.read_text(encoding="utf-8")
    assert "INFO oversaight_agent.cli: avance propio" in texto
    assert "INFO docling.pipeline: mensaje de docling" in texto
    assert "no entra" not in texto
    assert raiz.handlers == handlers_previos and raiz.level == nivel_previo
    assert archivo.stream is None


def test_rutas_explicitas(tmp_path):
    path = tmp_path / "otra" / "registro.jsonl"
    registrar("prueba", path=str(path))
    assert path.is_file()
    with log_de_corrida("prueba", carpeta=str(tmp_path / "logs")) as log:
        assert log.parent == tmp_path / "logs"
