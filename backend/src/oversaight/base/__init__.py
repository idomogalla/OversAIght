"""Base SQLite del sistema: un archivo con tres grupos de tablas (registro final, staging y texto).

El esquema vive en `migraciones/NNNN_nombre.sql`. Cada archivo termina con `PRAGMA user_version = N`, y
`migrar` aplica, en orden, los que tengan número mayor que la versión de la base. Hay dos conexiones: la de
escritura (WAL y claves foráneas) y la de lectura, que no puede escribir (`mode=ro` + `query_only`). Todo
SQL lleva parámetros; los decimales van en `TEXT` y se leen como `Decimal`.
"""
import sqlite3
from contextlib import closing
from pathlib import Path

from oversaight import rutas

MIGRACIONES = Path(__file__).parent / "migraciones"


def escritura(ruta: Path | None = None) -> sqlite3.Connection:
    """Conexión de escritura (crea la carpeta si falta), en modo de transacciones explícitas."""
    ruta = ruta or rutas.base()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(ruta, autocommit=True)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA journal_mode = WAL")
    conexion.execute("PRAGMA foreign_keys = ON")
    conexion.execute("PRAGMA busy_timeout = 5000")
    return conexion


def lectura(ruta: Path | None = None) -> sqlite3.Connection:
    """Conexión de solo lectura: un `INSERT`, `UPDATE` o `DELETE` por acá falla."""
    uri = f"{(ruta or rutas.base()).resolve().as_uri()}?mode=ro"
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


def migrar(conexion: sqlite3.Connection) -> int:
    """Aplica las migraciones pendientes, cada una en su transacción, y devuelve la versión final. La versión
    se vuelve a leer con el lock tomado: si otro proceso aplicó la migración en el medio (la web y `extraer`
    en el deploy), no se repite. Pide la conexión de `escritura` (`autocommit=True`: `executescript` no
    confirma antes de correr)."""
    for archivo in sorted(MIGRACIONES.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        numero = int(archivo.name[:4])
        if numero > version(conexion):
            script = archivo.read_text(encoding="utf-8")
            conexion.execute("BEGIN IMMEDIATE")
            try:
                if version(conexion) >= numero:
                    conexion.execute("ROLLBACK")
                    continue
                conexion.executescript(f"{script}\nCOMMIT;")
            except sqlite3.Error:
                if conexion.in_transaction:
                    conexion.execute("ROLLBACK")
                raise
    return version(conexion)
