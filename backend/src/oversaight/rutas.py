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


def despliegue() -> Path:
    """Registro del último deploy del servidor, que escribe `deploy/desplegar.sh` (en local no existe)."""
    return carpeta_corridas() / "despliegue.json"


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


def config_agente(nombre: str) -> Path:
    """Parámetros de un agente (modelo, temperatura, seed y topes): `config/sistema/agentes/<nombre>.yaml`."""
    return RAIZ / f"config/sistema/agentes/{nombre}.yaml"


def config_precios() -> Path:
    """Precios por modelo, USD por millón de tokens (experimentos lee `config/experimentos/precios.yaml`)."""
    return RAIZ / "config/sistema/precios.yaml"


def config_confianza() -> Path:
    """Pesos de partida de las señales de confianza para ordenar la cola de revisión."""
    return RAIZ / "config/sistema/confianza.yaml"


def config_autonomia() -> Path:
    """Configuración del router y autonomía por grupo (`config/sistema/autonomia.yaml`)."""
    return RAIZ / "config/sistema/autonomia.yaml"


def carpeta_mlflow() -> Path:
    """Trazas y runs de MLflow: `artifacts/mlflow/` (fuera de git: las trazas traen texto de los informes)."""
    return RAIZ / "artifacts/mlflow"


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


def _fila(doc_id: str) -> dict:
    """La fila del `doc_id` en el catálogo, o `{}` si no figura."""
    with (RAIZ / "data/corpus/manifest.csv").open(encoding="utf-8", newline="") as archivo:
        return next((fila for fila in csv.DictReader(archivo) if fila["doc_id"] == doc_id), {})


def cuit(doc_id: str) -> str | None:
    """CUIT del `doc_id` en el catálogo; `None` si no figura o si el catálogo no trae la columna `cuit`."""
    return _fila(doc_id).get("cuit") or None


def particion(doc_id: str) -> str | None:
    """`split` del `doc_id` en el catálogo (`dev`, `test` o `holdout`); `None` si no figura."""
    return _fila(doc_id).get("split") or None


def particiones() -> dict[str, str | None]:
    """`split` de cada `doc_id` del catálogo; sin catálogo, `FileNotFoundError`."""
    with (RAIZ / "data/corpus/manifest.csv").open(encoding="utf-8", newline="") as archivo:
        return {fila["doc_id"]: fila.get("split") or None for fila in csv.DictReader(archivo)}
