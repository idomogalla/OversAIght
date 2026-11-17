"""Compatibilidad del catálogo y controles del corpus local unificado."""

import csv
import re
import subprocess
import sys
from collections import Counter
from datetime import date

import pytest

from oversaight_agent.evaluation.dataset import load_manifest


@pytest.mark.parametrize("metadatos", [None, {}, {
    "lote": "grupo", "paginas": "12", "capa_texto": "SI",
}])
def test_load_manifest_compatible(tmp_path, metadatos):
    columnas = ["doc_id", "file_name", "sha256", "issuer", "agency", "report_date", "split"]
    if metadatos is not None:
        columnas += ["lote", "paginas", "capa_texto"]
    archivo = tmp_path / "manifest.csv"
    with archivo.open("w", encoding="utf-8", newline="") as fh:
        escritor = csv.DictWriter(fh, fieldnames=columnas)
        escritor.writeheader()
        for doc_id, fecha in [("segundo", "2026-01-01"), ("primero", "2025-01-01")]:
            escritor.writerow({
                "doc_id": doc_id, "file_name": f"{doc_id}.pdf", "sha256": "a" * 64,
                "issuer": "Emisor sintético", "agency": "Agencia sintética",
                "report_date": fecha, "split": "test" if fecha.startswith("2026") else "dev",
                **(metadatos or {}),
            })
    filas = load_manifest(archivo)
    assert [fila.doc_id for fila in filas] == ["primero", "segundo"]
    for fila in filas:
        assert fila.lote == ("grupo" if metadatos else "")
        assert fila.paginas == (12 if metadatos else None)
        assert fila.capa_texto == ("SI" if metadatos else None)


@pytest.mark.parametrize("comando", [["predict", "--system", "deterministic"], ["score", "corrida"]])
def test_cli_corpus_desde_entorno(monkeypatch, tmp_path, comando):
    carpeta = tmp_path / "pdfs"
    explicita = tmp_path / "otra"
    monkeypatch.setenv("OVERSAIGHT_DATA_DIR", str(carpeta))
    # Proceso nuevo: reproduce el entorno al iniciar la CLI sin recargar módulos compartidos.
    programa = (
        "from oversaight_agent.cli import build_parser; "
        "import sys; print(build_parser().parse_args(sys.argv[1:]).corpus)"
    )
    for argumentos, esperada in [(comando, carpeta), (comando + ["--corpus", str(explicita)], explicita)]:
        salida = subprocess.run(
            [sys.executable, "-c", programa, *argumentos], capture_output=True, text=True, check=True,
        )
        assert salida.stdout.strip() == str(esperada)


def test_manifest_corpus_unificado(manifest):
    assert len(manifest) == 126
    assert len({fila.doc_id for fila in manifest}) == 126
    assert Counter(fila.split for fila in manifest) == {"dev": 107, "test": 19}
    grupo = [fila for fila in manifest if fila.lote == "grupo"]
    assert len(grupo) == 9
    assert {fila.doc_id for fila in grupo if fila.split == "test"} == {
        "mercadopago_moodys_2026-02-13", "camuzzi_fix_2026-03-09",
    }
    assert sum("UNTREF" in fila.agency.upper() for fila in manifest) == 6
    for fila in manifest:
        assert re.fullmatch(r"[0-9a-fA-F]{64}", fila.sha256)
        fecha = date.fromisoformat(fila.report_date)
        assert fecha.isoformat() == fila.report_date
        assert fila.split == ("dev" if fecha.year <= 2025 else "test")
        assert fila.lote
        assert fila.paginas is not None and fila.paginas > 0
        assert fila.capa_texto in {"SI", "NO"}
