"""El registro del último deploy del servidor (`rutas.despliegue()`), que escribe `deploy/desplegar.sh`."""
import json

from oversaight import rutas


def leer_despliegue() -> dict | None:
    """Rama, commit, título, fechas, `commit_base` y `reextraccion` del último deploy; `None` si no hay
    registro (en local)."""
    ruta = rutas.despliegue()
    if not ruta.is_file():
        return None
    return json.loads(ruta.read_text(encoding="utf-8"))
