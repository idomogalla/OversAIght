"""Ubica las carpetas compartidas del repositorio."""

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[4]
CONFIG = RAIZ / "config/experimentos"


def carpeta_corridas() -> Path:
    """Lee la carpeta de corridas del entorno al momento de la llamada."""
    return Path(os.getenv("OVERSAIGHT_RUNS_DIR") or RAIZ / "runs")


def carpeta_pdf() -> Path:
    """Lee la carpeta de PDF del entorno al momento de la llamada."""
    return Path(os.getenv("OVERSAIGHT_DATA_DIR") or RAIZ / "data/experimentos/corpus/pdf")


def carpeta_artefactos() -> Path:
    """Devuelve la carpeta de artefactos del repositorio."""
    return RAIZ / "artifacts/experimentos"
