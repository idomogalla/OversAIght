"""Registro acumulativo en runs.jsonl y log de texto por corrida o etapa."""

import hashlib
import json
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .rutas import carpeta_corridas

FORMATO_LOG = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def _no_es_oversaight(registro: logging.LogRecord) -> bool:
    """Los mensajes propios ya se muestran en consola: no se repiten."""
    return not registro.name.startswith("oversaight")


@contextmanager
def log_de_corrida(etapa: str, carpeta: Path | str | None = None) -> Iterator[Path]:
    """Captura logging desde INFO en <etapa>_<AAAAMMDD-HHMMSS>.log.

    Si no hay handlers, agrega una consola que muestra solo WARNING o más de terceros.
    Al salir, restaura los handlers y el nivel previos, incluso ante errores.
    """
    carpeta = Path(carpeta) if carpeta is not None else carpeta_corridas()
    carpeta.mkdir(parents=True, exist_ok=True)
    path = carpeta / f"{etapa}_{datetime.now():%Y%m%d-%H%M%S}.log"
    archivo = logging.FileHandler(path, encoding="utf-8")
    archivo.setFormatter(logging.Formatter(FORMATO_LOG))
    consola = logging.StreamHandler()
    consola.setLevel(logging.WARNING)
    consola.addFilter(_no_es_oversaight)

    raiz = logging.getLogger()
    nivel_previo = raiz.level
    agregados = [archivo] + ([] if raiz.handlers else [consola])
    for handler in agregados:
        raiz.addHandler(handler)
    raiz.setLevel(logging.INFO)
    try:
        yield path
    finally:
        for handler in agregados:
            raiz.removeHandler(handler)
        archivo.close()
        raiz.setLevel(nivel_previo)


def _dt(valor: datetime | str | None, defecto: datetime) -> datetime:
    if valor is None:
        return defecto
    return valor if isinstance(valor, datetime) else datetime.fromisoformat(valor)


def registrar(
    etapa: str, *, inicio: datetime | str | None = None,
    fin: datetime | str | None = None, error: str | None = None,
    extra: dict | None = None, path: Path | str | None = None, **campos,
) -> str:
    """Agrega una línea a runs.jsonl y devuelve su run_id. Los campos libres van a extra."""
    ahora = datetime.now()
    t_inicio, t_fin = _dt(inicio, ahora), _dt(fin, ahora)
    semilla = f"{etapa}{t_inicio.isoformat()}{uuid.uuid4()}".encode()
    run_id = f"{t_inicio:%Y%m%d-%H%M%S}-{etapa}-{hashlib.sha256(semilla).hexdigest()[:6]}"
    linea = {
        "run_id": run_id,
        "etapa": etapa,
        "inicio": t_inicio.isoformat(),
        "fin": t_fin.isoformat(),
        "latencia_s": round((t_fin - t_inicio).total_seconds(), 3),
        "error": error,
        "extra": {**(extra or {}), **campos},
    }
    path = Path(path) if path is not None else carpeta_corridas() / "runs.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as archivo:
        archivo.write(json.dumps(linea, ensure_ascii=False, default=str) + "\n")
    return run_id
