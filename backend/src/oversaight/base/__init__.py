"""Base SQLite del sistema: un archivo con el catálogo, los datos versionados, el texto, el monitoreo y las
propuestas del LLM (grupos de tablas en `base/README.md`).

El esquema vive en `migraciones/NNNN_nombre.sql`. Cada archivo termina con `PRAGMA user_version = N`, y
`migrar` aplica, en orden, los que tengan número mayor que la versión de la base. Hay dos conexiones: la de
escritura (WAL y claves foráneas) y la de lectura, que no puede escribir (`mode=ro` + `query_only`). Todo
SQL lleva parámetros; los decimales van en `TEXT` y se leen como `Decimal`.
"""
import os
import sqlite3
import tempfile
import time
from contextlib import closing, contextmanager, suppress
from datetime import UTC, datetime
from multiprocessing import parent_process
from pathlib import Path

from oversaight import rutas
from oversaight.base import cierres

MIGRACIONES = Path(__file__).parent / "migraciones"


class CatalogoError(ValueError):
    """El catálogo no está disponible o el respaldo no se puede restaurar."""


class Conexion(sqlite3.Connection):
    """En la web la visibilidad es propia de cada conexión. La CLI toma su entorno habitual."""

    produccion: bool


class MigracionError(RuntimeError):
    """Una migración no se puede aplicar sobre lo que tiene la base."""


FALTA_CATALOGO = "falta el catálogo: ejecutá oversaight cargar --catalogo"
VERSION_CATALOGO = 16  # la migración que ata `informe` al catálogo: se aplica solo con el catálogo cargado
VERSION_METRICAS = 17  # borra el registro y el staging: solo sin decisiones humanas ni propuestas del LLM
_CON_DATOS_HUMANOS = "SELECT (SELECT COUNT(*) FROM decision), (SELECT COUNT(*) FROM propuesta_llm)"


def escritura(ruta: Path | None = None) -> Conexion:
    """Conexión de escritura (crea la carpeta si falta), en modo de transacciones explícitas."""
    if parent_process() is not None:
        raise RuntimeError("Solo el proceso principal puede abrir la base para escritura")
    ruta = ruta or rutas.base()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    conexion = sqlite3.connect(ruta, autocommit=True, factory=Conexion)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA journal_mode = WAL")
    conexion.execute("PRAGMA synchronous = FULL")
    conexion.execute("PRAGMA foreign_keys = ON")
    conexion.execute("PRAGMA busy_timeout = 5000")
    try:
        if version(conexion) >= VERSION_METRICAS:
            cierres.recuperar(conexion, ruta)
    except sqlite3.OperationalError as error:
        if not cierres.ocupada(error):  # con otro escritor, los cierres quedan para la próxima apertura
            conexion.close()
            raise
    except BaseException:
        conexion.close()
        raise
    return conexion


def finalizar(conexion: sqlite3.Connection) -> None:
    """Actualiza estadísticas antes de truncar el WAL, ya sin trabajos ni transacciones en curso."""
    conexion.execute("PRAGMA optimize")
    conexion.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()


def lectura(ruta: Path | None = None) -> Conexion:
    """Conexión de solo lectura: un `INSERT`, `UPDATE` o `DELETE` por acá falla."""
    archivo = ruta or rutas.base()
    if not archivo.is_file():
        raise CatalogoError(FALTA_CATALOGO)
    uri = f"{archivo.resolve().as_uri()}?mode=ro"
    conexion = sqlite3.connect(uri, uri=True, autocommit=True, factory=Conexion)
    conexion.row_factory = sqlite3.Row
    conexion.execute("PRAGMA query_only = ON")
    return conexion


def copiar(destino: Path, ruta: Path | None = None) -> None:
    """Copia la base entera a `destino` con la API de backup de SQLite, en un solo paso desde la conexión de
    lectura: sale consistente aunque otra conexión esté escribiendo (no copia lo que esa no confirmó)."""
    with closing(lectura(ruta)) as origen, closing(sqlite3.connect(destino)) as copia:
        limite = time.monotonic() + 5

        def comprobar_bloqueo(estado, restantes, total):
            if estado in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() >= limite:
                raise sqlite3.OperationalError(f"Base ocupada al copiar a {destino}")

        origen.backup(copia, progress=comprobar_bloqueo)


def version(conexion: sqlite3.Connection) -> int:
    """Versión del esquema de la base (0 si está vacía)."""
    return conexion.execute("PRAGMA user_version").fetchone()[0]


def _comprobar(conexion: sqlite3.Connection, numero: int) -> None:
    """Lo que una migración necesita encontrar en la base antes de aplicarse."""
    if numero == VERSION_CATALOGO and not conexion.execute("SELECT 1 FROM catalogo LIMIT 1").fetchone():
        raise CatalogoError(FALTA_CATALOGO)
    if numero == VERSION_METRICAS:
        decisiones, propuestas = conexion.execute(_CON_DATOS_HUMANOS).fetchone()
        if decisiones or propuestas:
            raise MigracionError(
                f"la migración {VERSION_METRICAS} borra el registro y el staging sin convertirlos, y la base "
                f"tiene {decisiones} decisión(es) humana(s) y {propuestas} propuesta(s) del LLM: "
                "no se aplica")


def _aplicar(conexion: sqlite3.Connection, archivos: list[Path]) -> None:
    for archivo in archivos:
        numero = int(archivo.name[:4])
        _comprobar(conexion, numero)
        conexion.executescript(archivo.read_text(encoding="utf-8"))
        if numero == VERSION_CATALOGO and (huerfanas := conexion.execute(
                """SELECT i.doc_id, c.parent FROM pragma_foreign_key_check('informe') c
                   JOIN informe i ON i.rowid = c.rowid ORDER BY i.doc_id LIMIT 5""").fetchall()):
            detalle = ", ".join(f"{doc} → {tabla}" for doc, tabla in huerfanas)
            raise CatalogoError(f"hay referencias huérfanas al migrar informe al catálogo: {detalle}")


@contextmanager
def migracion(conexion: sqlite3.Connection, *archivos: Path):
    """Toma el bloqueo, permite preparar el respaldo o cargar el catálogo, y aplica las pendientes juntas."""
    catalogo = any(int(archivo.name[:4]) == VERSION_CATALOGO for archivo in archivos)
    if catalogo:
        conexion.execute("PRAGMA foreign_keys = OFF")
    try:
        conexion.execute("BEGIN IMMEDIATE")
        actual = version(conexion)
        pendientes = [archivo for archivo in archivos if int(archivo.name[:4]) > actual]
        yield pendientes
        # En una base anterior a v15, la tabla catálogo recién creada queda vacía. Debe quedar disponible
        # para que cargar --catalogo la complete antes de atar informe al catálogo en v16.
        falta_catalogo = catalogo and actual < VERSION_CATALOGO - 1
        if falta_catalogo:
            pendientes = [archivo for archivo in pendientes if int(archivo.name[:4]) < VERSION_CATALOGO]
        _aplicar(conexion, pendientes)
        if catalogo and pendientes and (falla := conexion.execute("PRAGMA foreign_key_check").fetchone()):
            raise MigracionError(f"referencia huérfana en {falla[0]} hacia {falla[2]}")
        conexion.execute("COMMIT")
        if falta_catalogo:
            raise CatalogoError(FALTA_CATALOGO)
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    finally:
        if catalogo:
            conexion.execute("PRAGMA foreign_keys = ON")


def _respaldar(conexion: sqlite3.Connection, version_actual: int) -> None:
    """Copia la base a `<base>.antes-v<N>` y borra la copia anterior, después de que la nueva quedó completa.
    Se escribe primero a un temporal único: si la copia falla, se borra y el error sale. La copia corre con el
    lock de escritura tomado, así que ningún otro proceso migra en el medio; pide la versión ya releída."""
    archivo = conexion.execute("PRAGMA database_list").fetchone()[2]
    if not archivo:  # base en memoria
        return
    ruta = Path(archivo)
    destino = ruta.with_name(f"{ruta.name}.antes-v{version_actual}")
    with copia_temporal(ruta, destino.parent) as parcial:
        parcial.replace(destino)
    for vieja in ruta.parent.glob(f"{ruta.name}.antes-v*"):
        if vieja != destino:
            vieja.unlink()


@contextmanager
def copia_temporal(ruta: Path, carpeta: Path):
    """Copia completa en el mismo sistema de archivos donde se va a publicar."""
    descriptor, temporal = tempfile.mkstemp(prefix=f"{ruta.name}.copia-", dir=carpeta)
    parcial = Path(temporal)
    try:
        os.close(descriptor)
        copiar(parcial, ruta)
        yield parcial
    finally:
        parcial.unlink(missing_ok=True)


def _comprobar_antes(conexion: sqlite3.Connection, pendientes: list[Path]) -> None:
    """Los controles de `_comprobar` de las migraciones pendientes cuyas tablas ya existen."""
    tablas = {fila[0] for fila in conexion.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    numeros = {int(archivo.name[:4]) for archivo in pendientes}
    if VERSION_CATALOGO in numeros and "catalogo" in tablas:
        _comprobar(conexion, VERSION_CATALOGO)
    if VERSION_METRICAS in numeros and {"decision", "propuesta_llm"} <= tablas:
        _comprobar(conexion, VERSION_METRICAS)


def _pendientes(conexion: sqlite3.Connection, hasta: int | None) -> list[Path]:
    """Los archivos de migración con número mayor que la versión de la base y, con `hasta`, hasta ese."""
    actual = version(conexion)
    return [archivo for archivo in sorted(MIGRACIONES.glob("[0-9][0-9][0-9][0-9]_*.sql"))
            if actual < int(archivo.name[:4]) and (hasta is None or int(archivo.name[:4]) <= hasta)]


def migrar(conexion: sqlite3.Connection, hasta: int | None = None) -> int:
    """Aplica en una transacción las migraciones pendientes y devuelve la versión final. Mantiene el bloqueo
    de escritura desde la comprobación de la versión y la copia hasta el fin de la última migración."""
    if archivos := _pendientes(conexion, hasta):
        with migracion(conexion, *archivos) as pendientes:
            if pendientes and (actual := version(conexion)) > 0:
                _comprobar_antes(conexion, pendientes)
                _respaldar(conexion, actual)
    return version(conexion)


def _completar_fines(copia: sqlite3.Connection, origen: Path) -> None:
    if version(copia) >= VERSION_METRICAS:
        cierres.copiar_fines(copia, origen)


def _publicar_respaldo(origen: Path, destino: Path) -> None:
    """Publica la copia completa sin sobrescribir archivos. Un respaldo cerrado es autocontenido."""
    with copia_temporal(origen, destino.parent) as temporal:
        with closing(sqlite3.connect(temporal, autocommit=True)) as con:
            _completar_fines(con, origen)
            con.execute("PRAGMA journal_mode = DELETE")
        os.link(temporal, destino)


def _rota(error: sqlite3.DatabaseError) -> bool:
    return (getattr(error, "sqlite_errorcode", 0) & 0xFF) in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def regenerar_pruebas(origen: Path | None = None) -> Path:
    """Reemplaza Testing por una copia de `origen` (producción si falta) sin bloquear producción. Sobre una
    Testing sana restaura con la API de backup, que respeta a sus lectores; una Testing ilegible se borra
    junto con sus `-wal`, `-shm` y `-journal` y se publica la copia nueva."""
    pruebas = rutas.base_pruebas()
    if pruebas is None:
        raise ValueError("Definí OVERSAIGHT_BASE_PRUEBAS para regenerar Testing")
    origen = (origen or rutas.base()).resolve()
    if not origen.is_file():
        raise ValueError(f"Falta la base de producción en {origen}")
    pruebas.parent.mkdir(parents=True, exist_ok=True)
    with cierres.apartar(pruebas), copia_temporal(origen, pruebas.parent) as temporal:
        with closing(sqlite3.connect(temporal, autocommit=True)) as con:
            _completar_fines(con, origen)
            con.execute("PRAGMA journal_mode = DELETE")
        if pruebas.exists():
            try:
                copiar(pruebas, temporal)
                return pruebas
            except sqlite3.DatabaseError as error:
                if not _rota(error):
                    raise
                pruebas.unlink()
        for sufijo in ("-wal", "-shm", "-journal"):
            Path(f"{pruebas}{sufijo}").unlink(missing_ok=True)
        with closing(sqlite3.connect(temporal)) as con:
            con.execute("PRAGMA journal_mode = WAL")
        os.link(temporal, pruebas)
    return pruebas


def respaldar(*, inicial: bool, pruebas: bool) -> Path:
    """Copia sin migrar ni bloquear producción: la API de backup lee una vista consistente y las revisiones
    siguen guardándose mientras tanto. Los nombres con fecha y microsegundos no se pisan entre ejecuciones."""
    origen, carpeta = rutas.base().resolve(), rutas.respaldos().resolve()
    rutas.exigir_fuera_de_respaldos(origen)
    if pruebas and rutas.base_pruebas() is None:
        raise ValueError("Definí OVERSAIGHT_BASE_PRUEBAS para regenerar Testing")
    if not origen.is_file():
        raise ValueError(f"Falta la base de producción en {origen}")
    carpeta.mkdir(parents=True, exist_ok=True)
    primera = carpeta / "oversaight-inicial.sqlite"
    if inicial and not primera.exists():
        with suppress(FileExistsError):  # otra ejecución la publicó primero
            _publicar_respaldo(origen, primera)
    if inicial and not pruebas:
        return primera
    destino = carpeta / f"oversaight-{datetime.now(UTC):%Y%m%d-%H%M%S-%f}.sqlite"
    _publicar_respaldo(origen, destino)
    for vieja in rutas.diarios(carpeta)[:-7]:
        vieja.unlink(missing_ok=True)
    if pruebas:
        regenerar_pruebas(destino)
    return destino
