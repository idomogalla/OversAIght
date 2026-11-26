"""Carpetas del repo que usa el sistema, el catálogo de informes y la verificación de rutas de entrada.

Las carpetas se calculan en cada llamada desde `RAIZ` y el entorno: un test puede mover `RAIZ` a una
carpeta temporal.
"""
import csv
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]


def carpeta_pdf() -> Path:
    """Carpeta de los PDF: `OVERSAIGHT_DATA_DIR` o `data/corpus/pdf/`."""
    return Path(os.getenv("OVERSAIGHT_DATA_DIR") or RAIZ / "data/corpus/pdf")


def carpeta_corridas() -> Path:
    """Carpeta de las corridas: `OVERSAIGHT_RUNS_DIR` o `runs/`."""
    return Path(os.getenv("OVERSAIGHT_RUNS_DIR") or RAIZ / "runs")


def carpeta_ingesta() -> Path:
    """Artefactos de la ingesta del sistema (los de experimentos están en `artifacts/experimentos/`)."""
    return RAIZ / "artifacts/ingesta"


def base() -> Path:
    """Archivo SQLite del sistema: `OVERSAIGHT_BASE` o `artifacts/base/oversaight.sqlite`."""
    return Path(os.getenv("OVERSAIGHT_BASE") or RAIZ / "artifacts/base/oversaight.sqlite")


def config_docling() -> Path:
    """Configuración de Docling del sistema (experimentos lee la suya, `config/experimentos/docling.yaml`)."""
    return RAIZ / "config/sistema/docling.yaml"


def config_perfiles() -> Path:
    """Perfiles de calificadora del sistema (experimentos lee `config/experimentos/perfiles/`)."""
    return RAIZ / "config/sistema/perfiles"


def config_secciones() -> Path:
    """Categorías de sección de los fragmentos de texto y sus reglas por calificadora."""
    return RAIZ / "config/sistema/secciones.yaml"


def config_escalas() -> Path:
    """Escalas de calificación del sistema (experimentos lee `config/experimentos/escalas.yaml`)."""
    return RAIZ / "config/sistema/escalas.yaml"


def ruta_de_entrada(ruta: Path | str) -> Path:
    """Resuelve `ruta` y la devuelve si queda en data/, artifacts/, runs/ o las carpetas del entorno."""
    resuelta = Path(ruta).resolve()
    permitidas = [RAIZ / "data", RAIZ / "artifacts", carpeta_pdf(), carpeta_corridas(), base().parent]
    if not any(resuelta.is_relative_to(carpeta.resolve()) for carpeta in permitidas):
        nombres = ", ".join(str(carpeta) for carpeta in permitidas)
        raise ValueError(f"{resuelta} queda fuera de las carpetas permitidas ({nombres})")
    return resuelta


def catalogo() -> dict[str, Path]:
    """PDF de cada `doc_id` del catálogo `data/corpus/manifest.csv` (sin verificar: lo hace quien lo abre)."""
    with (RAIZ / "data/corpus/manifest.csv").open(encoding="utf-8", newline="") as archivo:
        return {fila["doc_id"]: carpeta_pdf() / fila["file_name"] for fila in csv.DictReader(archivo)}


def cuit(doc_id: str) -> str | None:
    """CUIT del `doc_id` en el catálogo; `None` si no figura o si el catálogo no trae la columna `cuit`."""
    with (RAIZ / "data/corpus/manifest.csv").open(encoding="utf-8", newline="") as archivo:
        fila = next((fila for fila in csv.DictReader(archivo) if fila["doc_id"] == doc_id), {})
    return fila.get("cuit") or None
