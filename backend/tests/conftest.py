"""Fixtures comunes. Pytest suma esta carpeta al path: así los tests importan `documentos_falsos`."""
import pytest
from documentos_falsos import pdf_vacio

from oversaight import rutas


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Un repo vacío en `tmp_path`: `rutas.RAIZ` apunta ahí y las variables de carpetas no cuentan."""
    monkeypatch.setattr(rutas, "RAIZ", tmp_path)
    monkeypatch.delenv("OVERSAIGHT_DATA_DIR", raising=False)
    monkeypatch.delenv("OVERSAIGHT_RUNS_DIR", raising=False)
    monkeypatch.delenv("OVERSAIGHT_BASE", raising=False)
    return tmp_path


@pytest.fixture
def pdf(repo):
    """Un PDF sin texto dentro de `data/`: el convertidor falso no lo lee (importa su hash)."""
    ruta = repo / "data/corpus/pdf/informe.pdf"
    ruta.parent.mkdir(parents=True)
    ruta.write_bytes(pdf_vacio("informe falso"))
    return ruta
