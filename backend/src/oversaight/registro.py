"""Log de corrida: `runs/<run_id>/eventos.jsonl`, una línea por evento, y `resumen.json` al cerrar.

Cada evento trae `ts`, `run_id`, `doc_id`, `etapa`, `evento` (inicio, fin, reintento, error, saltado) y
`duracion_ms`, más los datos que pase la etapa. Al empezar cada documento, la etapa `documento` trae su
`posicion` y el `total` de la corrida. Al salir, la etapa `corrida` (documento `_corrida`, evento `cierre`)
dice si terminó `completa` o `cortada`, con el motivo; una corrida que el sistema mata a la fuerza no llega a
escribirlo y `corridas` la da `sin_cerrar`. Una corrida anterior a ese evento, que dejó su `resumen.json` al
salir, es `sin_registro`: terminó, pero no se sabe si completa o cortada. Quien llama nunca pasa el texto
del informe ni una clave: solo metadatos.
"""
import json
import logging
import os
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
    """El commit de la imagen o del clon local; sin ambas fuentes se desconoce."""
    if desplegado := os.getenv("OVERSAIGHT_COMMIT", "").strip():
        return desplegado
    imagen = rutas.RAIZ / "COMMIT_IMAGEN"
    if imagen.is_file():
        return imagen.read_text(encoding="utf-8").strip()
    try:
        salida = subprocess.run(["git", "rev-parse", "HEAD"],  # noqa: S607
                                cwd=rutas.RAIZ, capture_output=True, text=True, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return salida.stdout.strip() or None


class Corrida:
    """Una corrida con su `run_id`. Como context manager, al salir escribe `resumen.json` y el cierre."""

    def __init__(self, nombre: str) -> None:
        self.run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{nombre}-{secrets.token_hex(3)}"
        self.carpeta = rutas.carpeta_corridas() / self.run_id
        self.carpeta.mkdir(parents=True)
        self.ultima: dict[str, dict] = {}

    def __enter__(self) -> "Corrida":
        return self

    def __exit__(self, _tipo, error: BaseException | None, _traza) -> None:
        texto = json.dumps(self.ultima, ensure_ascii=False, indent=2)
        (self.carpeta / "resumen.json").write_text(texto, encoding="utf-8")
        if error is None:
            self.evento("_corrida", "corrida", "cierre", estado="completa")
        else:
            motivo = "Ctrl+C" if isinstance(error, KeyboardInterrupt) else f"{type(error).__name__}: {error}"
            self.evento("_corrida", "corrida", "cierre", estado="cortada", motivo=motivo)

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


@contextmanager
def candado_flujo() -> Iterator[bool]:
    """`True` si este proceso tomó el candado de `runs/flujo.lock`; `False` si lo tiene otro flujo. Es un
    candado del sistema operativo: se libera al salir o si el proceso muere."""
    ruta = rutas.carpeta_corridas() / "flujo.lock"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("a+b") as archivo:
        try:
            _bloquear(archivo, tomar=True)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:  # en Windows, cerrar el archivo no garantiza soltarlo en el momento
            _bloquear(archivo, tomar=False)


def _bloquear(archivo, tomar: bool) -> None:
    if os.name == "nt":
        import msvcrt
        archivo.seek(0)  # `locking` toma el byte de la posición actual: siempre el primero
        msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK if tomar else msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(archivo.fileno(), (fcntl.LOCK_EX | fcntl.LOCK_NB) if tomar else fcntl.LOCK_UN)


def corridas(cantidad: int = 5) -> list[dict]:
    """Las últimas corridas de `runs/`, de la más nueva a la más vieja: cómo terminaron y cuántos informes
    procesaron (con fin, error o saltado) sobre el total anunciado."""
    eventos = sorted(rutas.carpeta_corridas().glob("*/eventos.jsonl"), key=lambda r: r.parent.name)
    return [_estado(ruta) for ruta in reversed(eventos[-cantidad:])]


def _estado(ruta) -> dict:
    ultimos, errores, total, cierre, ultimo = {}, set(), 0, {}, None
    with ruta.open(encoding="utf-8") as archivo:
        for linea in archivo:
            if not linea.endswith("\n"):  # la última línea de una corrida matada puede quedar a medias
                break
            evento = json.loads(linea)
            ultimo = evento["ts"]
            doc_id = evento["doc_id"]
            if evento["etapa"] == "corrida":
                cierre = evento
            elif not doc_id.startswith("_") and evento["etapa"] != "llm" and evento["evento"] != "reintento":
                total = max(total, evento.get("total") or 0)
                ultimos[doc_id] = evento["evento"]
                if evento["evento"] == "error":
                    errores.add(doc_id)
    run_id = ruta.parent.name
    sin_cierre = "sin_registro" if (ruta.parent / "resumen.json").is_file() else "sin_cerrar"
    return {"run_id": run_id, "comando": run_id.split("-")[2],
            "inicio": datetime.strptime(run_id[:15], "%Y%m%d-%H%M%S"), "ultimo_evento": ultimo,
            "estado": cierre.get("estado", sin_cierre), "motivo": cierre.get("motivo"), "total": total,
            "procesados": sum(e in {"fin", "error", "saltado"} for e in ultimos.values()),
            "errores": len(errores)}


def _ms(inicio: float) -> int:
    return round((time.perf_counter() - inicio) * 1000)
