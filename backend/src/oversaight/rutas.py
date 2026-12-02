"""Carpetas del repo que usa el sistema, el entorno y la verificación de rutas de entrada.

Las carpetas se calculan en cada llamada desde `RAIZ` y el entorno: un test puede mover `RAIZ` a una
carpeta temporal.
"""
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]


def procesos(opcion: int | None) -> int:
    """Procesos solicitados por CLI, entorno o CPU lógicas disponibles, reservando una para el principal."""
    if opcion is None and (valor := os.getenv("OVERSAIGHT_PROCESOS")) is not None:
        try:
            opcion = int(valor)
        except ValueError as exc:
            raise ValueError("OVERSAIGHT_PROCESOS debe ser un entero positivo") from exc
    if opcion is None:
        cantidad = max(1, (os.process_cpu_count() or 1) - 1)
        return min(cantidad, 61) if os.name == "nt" else cantidad
    if opcion < 1 or (os.name == "nt" and opcion > 61):
        raise ValueError("La cantidad de procesos debe ser positiva (máximo 61 en Windows)")
    return opcion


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


def produccion() -> bool:
    """La operación del servidor incluye los informes del holdout."""
    return os.getenv("OVERSAIGHT_ENTORNO") == "produccion"
