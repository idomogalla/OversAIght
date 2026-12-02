"""Base SQLite del sistema: un archivo con tres grupos de tablas (registro final, staging y texto).

El esquema vive en `migraciones/NNNN_nombre.sql`. Cada archivo termina con `PRAGMA user_version = N`, y
`migrar` aplica, en orden, los que tengan número mayor que la versión de la base. Hay dos conexiones: la de
escritura (WAL y claves foráneas) y la de lectura, que no puede escribir (`mode=ro` + `query_only`). Todo
SQL lleva parámetros; los decimales van en `TEXT` y se leen como `Decimal`.
"""
import sqlite3
from contextlib import closing, contextmanager
from multiprocessing import parent_process
from pathlib import Path

from oversaight import rutas

MIGRACIONES = Path(__file__).parent / "migraciones"


class CatalogoError(ValueError):
    """El catálogo no está disponible o el respaldo no se puede restaurar."""


FALTA_CATALOGO = "falta el catálogo: ejecutá oversaight cargar --catalogo"
VERSION_CATALOGO = 16  # la migración que ata `informe` al catálogo: se aplica solo con el catálogo cargado


def escritura(ruta: Path | None = None) -> sqlite3.Connection:
    """Conexión de escritura (crea la carpeta si falta), en modo de transacciones explícitas."""
    if parent_process() is not None:
        raise RuntimeError("Solo el proceso principal puede abrir la base para escritura")
    ruta = ruta or rutas.base()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(ruta, autocommit=True)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA journal_mode = WAL")
    conexion.execute("PRAGMA synchronous = FULL")
    conexion.execute("PRAGMA foreign_keys = ON")
    conexion.execute("PRAGMA busy_timeout = 5000")
    return conexion


def finalizar(conexion: sqlite3.Connection) -> None:
    """Actualiza estadísticas antes de truncar el WAL, ya sin trabajos ni transacciones en curso."""
    conexion.execute("PRAGMA optimize")
    conexion.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()


def lectura(ruta: Path | None = None) -> sqlite3.Connection:
    """Conexión de solo lectura: un `INSERT`, `UPDATE` o `DELETE` por acá falla."""
    archivo = ruta or rutas.base()
    if not archivo.is_file():
        raise CatalogoError(FALTA_CATALOGO)
    uri = f"{archivo.resolve().as_uri()}?mode=ro"
    conexion = sqlite3.connect(uri, uri=True, autocommit=True)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA query_only = ON")
    return conexion


def copiar(destino: Path, ruta: Path | None = None) -> None:
    """Copia la base entera a `destino` con la API de backup de SQLite, en un solo paso desde la conexión de
    lectura: sale consistente aunque otra conexión esté escribiendo (no copia lo que esa no confirmó)."""
    with closing(lectura(ruta)) as origen, closing(sqlite3.connect(destino)) as copia:
        origen.backup(copia)


def version(conexion: sqlite3.Connection) -> int:
    """Versión del esquema de la base (0 si está vacía)."""
    return conexion.execute("PRAGMA user_version").fetchone()[0]


@contextmanager
def migracion(conexion: sqlite3.Connection, archivo: Path):
    """Aplica el SQL y los datos que necesita en una transacción, con el lock desde antes de la carga."""
    catalogo = int(archivo.name[:4]) == VERSION_CATALOGO
    if catalogo:
        conexion.execute("PRAGMA foreign_keys = OFF")
    try:
        conexion.execute("BEGIN IMMEDIATE")
        yield
        if version(conexion) < int(archivo.name[:4]):
            if catalogo and not conexion.execute("SELECT 1 FROM catalogo LIMIT 1").fetchone():
                raise CatalogoError(FALTA_CATALOGO)
            conexion.executescript(archivo.read_text(encoding="utf-8"))
        if catalogo and (huerfanas := conexion.execute(
                """SELECT i.doc_id, c.parent FROM pragma_foreign_key_check('informe') c
                   JOIN informe i ON i.rowid = c.rowid ORDER BY i.doc_id LIMIT 5""").fetchall()):
            detalle = ", ".join(f"{doc} → {tabla}" for doc, tabla in huerfanas)
            raise CatalogoError(f"hay referencias huérfanas al migrar informe al catálogo: {detalle}")
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    finally:
        if catalogo:
            conexion.execute("PRAGMA foreign_keys = ON")


def migrar(conexion: sqlite3.Connection, hasta: int | None = None) -> int:
    """Aplica las migraciones pendientes, cada una en su transacción, y devuelve la versión final. La versión
    se vuelve a leer con el lock tomado: si otro proceso aplicó la migración en el medio (la web y `extraer`
    en el deploy), no se repite. Pide la conexión de `escritura` (`autocommit=True`: `executescript` no
    confirma antes de correr)."""
    for archivo in sorted(MIGRACIONES.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        numero = int(archivo.name[:4])
        if numero > version(conexion) and (hasta is None or numero <= hasta):
            with migracion(conexion, archivo):
                pass
    return version(conexion)
