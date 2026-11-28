"""Inicialización idempotente del esquema HITL (`revision_humana` y vistas `v_hitl_*`).

No modifica `base/migraciones/`: agrega la tabla de auditoría y las vistas vigentes HITL usando
`CREATE ... IF NOT EXISTS`, preservando la compatibilidad con la base del sistema (`user_version = 5`).
"""
import sqlite3
from contextlib import closing
from pathlib import Path

from oversaight import base, rutas

ESQUEMA = Path(__file__).with_name("esquema.sql")
OBJETOS_HITL = frozenset({
    "revision_humana",
    "v_ultima_revision_humana",
    "v_hitl_informe",
    "v_hitl_hecho_vigente",
    "v_hitl_nota_vigente",
    "v_hitl_factor_vigente",
    "v_hitl_pendiente_base",
})
_EXISTENTES = "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"


def existe_esquema(conexion: sqlite3.Connection) -> bool:
    """Indica si la tabla y todas las vistas HITL ya existen en la conexión."""
    nombres = {fila["name"] for fila in conexion.execute(_EXISTENTES)}
    return nombres >= OBJETOS_HITL


def asegurar(conexion: sqlite3.Connection) -> None:
    """Crea la tabla `revision_humana` y las vistas `v_hitl_*` si faltan (requiere conexión de escritura)."""
    base.migrar(conexion)
    if existe_esquema(conexion):
        return
    script = ESQUEMA.read_text(encoding="utf-8")
    try:
        conexion.executescript(f"BEGIN IMMEDIATE;\n{script}\nCOMMIT;")
    except sqlite3.Error:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise


def asegurar_ruta(ruta: Path | None = None) -> bool:
    """Inicializa el esquema HITL solo si el archivo SQLite existe y le faltan objetos HITL."""
    objetivo = ruta or rutas.base()
    if not objetivo.is_file():
        return False
    with closing(base.lectura(objetivo)) as lectora:
        if existe_esquema(lectora):
            return True
    with closing(base.escritura(objetivo)) as escritora:
        asegurar(escritora)
    return True
