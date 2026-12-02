"""El registro del último deploy del servidor (`rutas.despliegue()`), que escribe `deploy/desplegar.sh`."""
import json
from datetime import datetime

from oversaight import rutas


def leer_despliegue() -> dict | None:
    """Rama, commit, título y fechas del último deploy; `None` si no hay registro (en local). Un registro
    del formato anterior trae además `commit_base` y `reextraccion`, que ya no se usan."""
    ruta = rutas.despliegue()
    if not ruta.is_file():
        return None
    registro = json.loads(ruta.read_text(encoding="utf-8"))
    campos = ("rama", "commit", "titulo", "desplegado_en")
    if not isinstance(registro, dict) or not all(isinstance(registro.get(c), str) for c in campos):
        raise ValueError("faltan campos del registro o tienen un formato inválido")
    if datetime.fromisoformat(registro["desplegado_en"]).tzinfo is None:
        raise ValueError("falta la zona horaria de desplegado_en")
    return registro
