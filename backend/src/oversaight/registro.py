"""Log de corrida: `runs/<run_id>/eventos.jsonl`, una línea por evento, y `resumen.json` al cerrar.

Cada evento trae `ts`, `run_id`, `doc_id`, `etapa`, `evento` (inicio, fin, reintento, error, saltado) y
`duracion_ms`, más los datos que pase la etapa. Quien llama nunca pasa el texto del informe ni una clave:
solo metadatos.
"""
import json
import logging
import secrets
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from oversaight import rutas

log = logging.getLogger(__name__)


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
        log.log(nivel, "%s %s: %s %s", self.run_id, doc_id, etapa, evento)

    @contextmanager
    def etapa(self, doc_id: str, nombre: str, **datos) -> Iterator[None]:
        """Registra inicio y fin de la etapa con su duración; si algo lanza, registra el error y relanza."""
        self.evento(doc_id, nombre, "inicio", **datos)
        inicio = time.perf_counter()
        try:
            yield
        except Exception as error:
            self.evento(doc_id, nombre, "error", _ms(inicio), tipo=type(error).__name__, mensaje=str(error),
                        traceback=traceback.format_exc())
            raise
        self.evento(doc_id, nombre, "fin", _ms(inicio))


def _ms(inicio: float) -> int:
    return round((time.perf_counter() - inicio) * 1000)
