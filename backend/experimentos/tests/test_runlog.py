"""Registro de corridas aislado de los resultados reales."""

import json
import logging
from datetime import datetime

import pytest

from oversaight_experimentos.runlog import log_de_corrida, registrar


@pytest.fixture(autouse=True)
def carpeta_temporal(tmp_path, monkeypatch):
    monkeypatch.setenv("OVERSAIGHT_RUNS_DIR", str(tmp_path / "corridas"))
    return tmp_path / "corridas"


def test_dos_llamadas_dos_lineas(carpeta_temporal):
    a = registrar("prueba", inicio=datetime(2026, 1, 1), fin="2026-01-01T00:00:01.5", modelo="x")
    b = registrar("prueba", error="falló")
    assert a != b
    lineas = [json.loads(linea) for linea in
              (carpeta_temporal / "runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [linea["run_id"] for linea in lineas] == [a, b]
    assert (lineas[0]["latencia_s"], lineas[0]["extra"], lineas[0]["error"]) == (1.5, {"modelo": "x"}, None)
    assert lineas[1]["error"] == "falló"


def test_log_de_corrida_captura_y_restaura(carpeta_temporal):
    raiz = logging.getLogger()
    handlers_previos, nivel_previo = list(raiz.handlers), raiz.level
    with pytest.raises(ValueError, match="prueba"):
        with log_de_corrida("prueba") as path:
            logging.getLogger("docling.pipeline").info("mensaje de docling")
            raise ValueError("prueba")
    assert path.parent == carpeta_temporal
    assert "INFO docling.pipeline: mensaje de docling" in path.read_text(encoding="utf-8")
    assert raiz.handlers == handlers_previos and raiz.level == nivel_previo
