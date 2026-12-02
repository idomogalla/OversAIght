"""El registro del último deploy del servidor (`rutas.despliegue()`), que escribe `deploy/desplegar.sh`."""
import json

from oversaight import rutas


def leer_despliegue() -> dict | None:
    """Rama, commit, título y fechas del último deploy; `None` si no hay registro (en local). Un registro
    del formato anterior trae además `commit_base` y `reextraccion`, que ya no se usan."""
    ruta = rutas.despliegue()
    if not ruta.is_file():
        return None
    return json.loads(ruta.read_text(encoding="utf-8"))
