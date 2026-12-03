"""Fixtures comunes. Pytest suma esta carpeta al path: así los tests importan `documentos_falsos`."""
import pytest
from base_falsa import base_migrada
from documentos_falsos import pdf_vacio

from oversaight import rutas


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Un repo vacío en `tmp_path`: `rutas.RAIZ` apunta ahí y las variables de carpetas no cuentan."""
    monkeypatch.setattr(rutas, "RAIZ", tmp_path)
    monkeypatch.setenv("OVERSAIGHT_PROCESOS", "1")  # los casos de paralelismo eligen su cantidad
    monkeypatch.delenv("OVERSAIGHT_DATA_DIR", raising=False)
    monkeypatch.delenv("OVERSAIGHT_RUNS_DIR", raising=False)
    monkeypatch.delenv("OVERSAIGHT_BASE", raising=False)
    monkeypatch.delenv("OVERSAIGHT_BASE_PRUEBAS", raising=False)
    monkeypatch.delenv("OVERSAIGHT_RESPALDOS", raising=False)
    monkeypatch.delenv("OVERSAIGHT_ENTORNO", raising=False)
    return tmp_path


@pytest.fixture
def conexion(repo):
    """Base migrada en el repo de prueba, con catálogo (`base_falsa.base_migrada`)."""
    abierta = base_migrada(repo)
    yield abierta
    abierta.close()


@pytest.fixture
def pdf(repo):
    """Un PDF sin texto dentro de `data/`: el convertidor falso no lo lee (importa su hash)."""
    ruta = repo / "data/corpus/pdf/informe.pdf"
    ruta.parent.mkdir(parents=True)
    ruta.write_bytes(pdf_vacio("informe falso"))
    return ruta
