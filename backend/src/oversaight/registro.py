"""Log de corrida: `runs/<run_id>/eventos.jsonl`, una línea por evento, y `resumen.json` al cerrar.

Cada evento trae `ts`, `run_id`, `doc_id`, `etapa`, `evento` (inicio, fin, reintento, error, saltado) y
`duracion_ms`, más los datos que pase la etapa. Al empezar cada documento, la etapa `documento` trae su
`posicion` y el `total` de la corrida. Quien llama nunca pasa el texto del informe ni una clave:
solo metadatos.
"""
import json
import logging
import secrets
import subprocess
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from oversaight import rutas

log = logging.getLogger(__name__)


def commit() -> str | None:
    """El commit del código que corre (`git rev-parse HEAD`); `None` sin git (la imagen del servidor)."""
    try:
        salida = subprocess.run(["git", "rev-parse", "HEAD"],  # noqa: S607
                                cwd=rutas.RAIZ, capture_output=True, text=True, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return salida.stdout.strip() or None


class Corrida:
    """Una corrida con su `run_id`. Se usa como context manager: al salir escribe `resumen.json`."""

    def __init__(self, nombre: str) -> None:
        self.run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{nombre}-{secrets.token_hex(3)}"
        self.carpeta = rutas.carpeta_corridas() / self.run_id
        self.carpeta.mkdir(parents=True)
        self.ultima: dict[str, dict] = {}

    def __enter__(self) -> "Corrida":
        return self

    def __exit__(self, *_) -> None:
        texto = json.dumps(self.ultima, ensure_ascii=False, indent=2)
        (self.carpeta / "resumen.json").write_text(texto, encoding="utf-8")

    def evento(self, doc_id: str, etapa: str, evento: str, duracion_ms: int | None = None, **datos) -> None:
        """Agrega una línea a `eventos.jsonl` y la muestra en el log con el mismo `run_id` y `doc_id`."""
        linea = {"ts": datetime.now().isoformat(), "run_id": self.run_id, "doc_id": doc_id, "etapa": etapa,
                 "evento": evento, "duracion_ms": duracion_ms, **datos}
        with (self.carpeta / "eventos.jsonl").open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps(linea, ensure_ascii=False, default=str) + "\n")
        self.ultima[doc_id] = {"etapa": etapa, "evento": evento}
        nivel = logging.ERROR if evento == "error" else logging.INFO
        if etapa == "documento":
            log.log(nivel, "%s %s: (%d/%d)", self.run_id, doc_id, datos["posicion"], datos["total"])
        else:
            log.log(nivel, "%s %s: %s %s", self.run_id, doc_id, etapa, evento)

    def documento(self, doc_id: str, posicion: int, total: int) -> None:
        """Anuncia el documento `posicion` de `total`: en el log sale `(posicion/total)`."""
        self.evento(doc_id, "documento", "inicio", posicion=posicion, total=total)

    @contextmanager
    def etapa(self, doc_id: str, nombre: str, **datos) -> Iterator[dict]:
        """Registra inicio y fin de la etapa con su duración; si algo lanza, registra el error y relanza.

        Devuelve un diccionario: lo que la etapa le agregue va en el evento de fin (conteos, nunca texto).
        """
        self.evento(doc_id, nombre, "inicio", **datos)
        inicio, fin = time.perf_counter(), {}
        try:
            yield fin
        except Exception as error:
            self.fallo(doc_id, nombre, inicio, error)
            raise
        self.fin(doc_id, nombre, inicio, **fin)

    def fin(self, doc_id: str, nombre: str, inicio: float, **datos) -> None:
        """El fin de una etapa que empezó en `inicio` (`time.perf_counter()`), cuando no cabe en `etapa`: en
        el completado, los informes se solapan."""
        self.evento(doc_id, nombre, "fin", _ms(inicio), **datos)

    def fallo(self, doc_id: str, nombre: str, inicio: float, error: BaseException) -> None:
        """El error de una etapa que empezó en `inicio`, con su traceback."""
        self.evento(doc_id, nombre, "error", _ms(inicio), tipo=type(error).__name__, mensaje=str(error),
                    traceback="".join(traceback.format_exception(error)))


def _ms(inicio: float) -> int:
    return round((time.perf_counter() - inicio) * 1000)
