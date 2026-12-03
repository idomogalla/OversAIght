"""Prepara el catálogo del servidor antes del arranque de la web: lo carga la primera vez y aplica las
migraciones pendientes, con la copia previa que hace `base.migrar`."""
from contextlib import closing

from oversaight import base
from oversaight.cli import app


def preparar() -> None:
    with closing(base.escritura()) as conexion:
        if (base.version(conexion) >= base.VERSION_CATALOGO - 1
                and conexion.execute("SELECT 1 FROM catalogo LIMIT 1").fetchone()):
            base.migrar(conexion)
            return
    if codigo := app(["cargar", "--catalogo"], standalone_mode=False):
        raise SystemExit(codigo)


if __name__ == "__main__":
    preparar()
