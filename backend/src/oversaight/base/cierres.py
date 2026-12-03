"""Fin de las ejecuciones que debe conservarse aun con otro escritor bloqueando la base."""
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing, contextmanager, suppress
from datetime import datetime
from pathlib import Path

_ACTUALIZAR = "UPDATE ejecucion SET fin = ? WHERE ejecucion_id = ? AND fin IS NULL"


def _carpeta(ruta: Path) -> Path:
    ruta = ruta.resolve()
    return ruta.with_name(f"{ruta.name}.cierres")


@contextmanager
def apartar(ruta: Path):
    """Aísla las marcas de la Testing anterior y las vuelve a habilitar si la copia falla."""
    carpeta = _carpeta(ruta)
    if not carpeta.exists() or not any(carpeta.iterdir()):
        yield
        return
    archivo = Path(tempfile.mkdtemp(prefix=f"{carpeta.name}.anterior-", dir=carpeta.parent))
    apartada = archivo / carpeta.name
    carpeta.rename(apartada)
    try:
        yield
    except BaseException:
        if not carpeta.exists():
            apartada.rename(carpeta)
        else:
            for marca in apartada.glob("*.fin"):
                with suppress(FileExistsError):
                    _sin_pisar(marca, carpeta / marca.name)
        raise
    finally:  # con éxito, las marcas eran de la Testing reemplazada; con fallo, ya volvieron o estaban
        shutil.rmtree(archivo, ignore_errors=True)


def _sin_pisar(parcial: Path, marca: Path) -> None:
    """Mueve la marca a su nombre sin reemplazar una anterior (`FileExistsError` si ya estaba)."""
    if os.name == "nt":
        parcial.rename(marca)  # en Windows rename es exclusivo
        return
    try:
        os.link(parcial, marca)  # en POSIX rename reemplazaría la primera marca
    except FileExistsError:
        raise
    except OSError:  # un sistema de archivos sin enlaces duros: rename si todavía no está
        if marca.exists():
            raise FileExistsError(marca) from None
        parcial.replace(marca)


def _publicar(marca: Path, ejecucion_id: str, fin: str) -> None:
    """Publica el ISO ya sincronizado. Un reintento conserva la primera hora en su zona original."""
    marca.parent.mkdir(exist_ok=True)
    descriptor, nombre = tempfile.mkstemp(dir=marca.parent, suffix=".tmp")
    parcial = Path(nombre)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump({"ejecucion_id": ejecucion_id, "fin": fin}, archivo)
            archivo.flush()
            os.fsync(archivo.fileno())
        with suppress(FileExistsError):
            _sin_pisar(parcial, marca)
    finally:
        parcial.unlink(missing_ok=True)
    if os.name == "posix":
        # Persistir también las entradas de directorio antes de intentar el UPDATE, incluso en la primera
        # corrida de esta base, que crea la carpeta de cierres.
        for carpeta in (marca.parent, marca.parent.parent):
            descriptor = os.open(carpeta, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)


def _aplicar(conexion: sqlite3.Connection, marca: Path) -> None:
    # Leer la marca bajo el mismo bloqueo que el UPDATE. Un recuperador que espera mientras se
    # regenera Testing debe volver a buscarla una vez que SQLite le concede la escritura.
    propia = not conexion.in_transaction
    if propia:
        conexion.execute("BEGIN IMMEDIATE")
    try:
        with suppress(FileNotFoundError):
            cierre = json.loads(marca.read_text(encoding="utf-8"))
            conexion.execute(_ACTUALIZAR, (cierre["fin"], cierre["ejecucion_id"]))
        if propia:
            conexion.execute("COMMIT")
    except BaseException:
        if propia and conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    if propia:
        try:
            marca.unlink(missing_ok=True)
        except PermissionError as error:
            if getattr(error, "winerror", None) != 32:
                raise
            # Windows: otro recuperador está leyendo el archivo y lo retirará al confirmar el fin.


def ocupada(error: sqlite3.OperationalError) -> bool:
    """Si el error es de otro escritor que tiene tomada la base."""
    return (getattr(error, "sqlite_errorcode", 0) & 0xFF) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def cerrar_ejecucion(conexion: sqlite3.Connection, ejecucion_id: str) -> str | None:
    """`fin_ejecucion` sin dejar escapar el fallo, que taparía el resultado de la corrida: devuelve el aviso
    para la consola, o `None` si el fin quedó en la base."""
    try:
        fin_ejecucion(conexion, ejecucion_id)
    except sqlite3.OperationalError as error:
        if ocupada(error):
            return (f"La base está ocupada. Se conservó la hora de fin de {ejecucion_id}. "
                    "La próxima escritura aplicará los cierres pendientes.")
        return f"Error al registrar el fin de {ejecucion_id} en la base: {error}"
    except OSError as error:
        return f"No se pudo guardar la hora de fin de {ejecucion_id}: {error}"
    return None


def fin_ejecucion(conexion: sqlite3.Connection, ejecucion_id: str) -> None:
    """Publica el fin antes de actualizar SQLite. Si falla la escritura, queda pendiente en esa base."""
    fin = datetime.now().isoformat(timespec="seconds")
    ruta = conexion.execute("PRAGMA database_list").fetchone()[2]
    if not ruta:  # una base en memoria tiene la vida de la conexión
        conexion.execute(_ACTUALIZAR, (fin, ejecucion_id))
        return
    # El nombre tiene longitud fija y distingue mayúsculas aun en Windows. El ID íntegro va en el JSON.
    huella = hashlib.sha256(ejecucion_id.encode("utf-8")).hexdigest()
    ruta = Path(ruta)
    marca = _carpeta(ruta) / f"{huella}.fin"
    _publicar(marca, ejecucion_id, fin)
    recuperar(conexion, ruta)


def recuperar(conexion: sqlite3.Connection, ruta: Path) -> None:
    """Solo las marcas pendientes de esta base. El primer UPDATE confirmado conserva su hora."""
    try:
        marcas = list(_carpeta(ruta).iterdir())
    except FileNotFoundError:
        return
    for marca in marcas:
        if marca.suffix == ".fin":
            _aplicar(conexion, marca)


def copiar_fines(copia: sqlite3.Connection, origen: Path) -> None:
    """Completa en una copia de `origen` los fines que no alcanzó a ver: las marcas pendientes y las filas
    cerradas después. Se leen en ese orden: una marca aplicada entre ambas lecturas aparece en la segunda."""
    fines = []
    for marca in _carpeta(origen).glob("*.fin"):
        with suppress(FileNotFoundError):
            cierre = json.loads(marca.read_text(encoding="utf-8"))
            fines.append((cierre["fin"], cierre["ejecucion_id"]))
    with closing(sqlite3.connect(f"{origen.resolve().as_uri()}?mode=ro", uri=True)) as fuente:
        fines += fuente.execute("SELECT fin, ejecucion_id FROM ejecucion WHERE fin IS NOT NULL").fetchall()
    copia.execute("BEGIN")
    copia.executemany(_ACTUALIZAR, fines)
    copia.execute("COMMIT")
