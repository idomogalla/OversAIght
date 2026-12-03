"""Estado del sistema, como una lista de ajustes (el nombre a la izquierda, el valor a la derecha): el
entorno, la base, sus totales y el último deploy; debajo, bajar una copia de la base, volver a leerla,
reintentar un deploy fallido y, en Testing, regenerarla desde Producción."""
import os
from contextlib import closing
from datetime import datetime
from functools import partial
from html import escape
from pathlib import Path

import streamlit as st
from componentes import tarjetas
from componentes.estado import (
    BaseWeb,
    copia_de_la_base,
    hace,
    leer_despliegue_cache,
    leer_resumen,
    pedir_reintento_cache,
    regenerar_testing,
    reintento_pendiente,
)

from oversaight import base
from oversaight.registro import commit as commit_actual

AVISO_HOLDOUT = ("La copia incluye los informes del holdout: al abrirla en desarrollo, la interfaz los "
                 "oculta; en producción son visibles.")
# Por qué falló un deploy, según el paso (`deploy/desplegar.sh`).
FALLO_DESPLIEGUE = {
    "imagen": "No se pudo construir la imagen nueva. La base no cambió y sigue la versión anterior.",
    "migracion": "No se pudo preparar la base con la versión nueva. La base no cambió y sigue la versión "
                 "anterior.",
    "web": "La base ya quedó migrada a la versión nueva, pero la web no se pudo reemplazar: sigue la "
           "anterior, que puede fallar con el esquema nuevo. Las tareas quedan en pausa hasta reintentar.",
}
_TONO = {"Producción": "ok", "Testing": "aviso", "Local": "gris"}


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _despliegue(registro: dict | None) -> str:
    if registro is None:
        return "Local, sin despliegue"
    desplegado = registro["desplegado_en"]
    fallido = registro.get("estado") == "fallido"
    return (f"{escape(registro['rama'])} · <code>{escape(registro['commit'][:7])}</code> · "
            f"{escape(registro['titulo'])} · "
            + (tarjetas.pastilla("Fallido", "error") + " " if fallido else "Desplegado ")
            + f"{hace(desplegado)} ({datetime.fromisoformat(desplegado):%d/%m/%Y %H:%M})")


def _ubicacion(ruta: Path) -> str:
    """La ruta de la base; en la VM, también el archivo del servidor que el contenedor monta."""
    datos_vm = os.getenv("OVERSAIGHT_DATOS")
    if datos_vm and ruta.is_relative_to("/app/artifacts"):
        return (f"<code>{escape(str(Path(datos_vm) / ruta.relative_to('/app')))}</code> "
                f"(en el contenedor, <code>{escape(str(ruta))}</code>)")
    return f"<code>{escape(str(ruta))}</code>"


def _reintento(registro: dict) -> None:
    """Un deploy fallido: por qué y el botón para reintentarlo (lo toma el timer del servidor)."""
    st.error(FALLO_DESPLIEGUE.get(registro.get("paso"), "Sigue la versión anterior."))
    if pedido := reintento_pendiente():
        st.info(f"Reintento pedido {hace(pedido)}. El servidor lo toma en 5 minutos como máximo.")
    elif st.button("Reintentar el despliegue", icon=":material/refresh:"):
        pedir_reintento_cache()
        st.rerun()


def _regenerar(lugar) -> str | None:
    """Pide confirmación antes de copiar Producción sobre Testing; devuelve el error, para mostrarlo fuera del
    popover (que puede cerrarse)."""
    with lugar.popover("Regenerar Testing", icon=":material/restart_alt:"):
        st.markdown("Reemplaza Testing por una copia de Producción tal como está ahora. Se pierden los "
                    "cambios hechos en Testing; Producción no se toca.")
        if st.button("Confirmar", key="regenerar_testing", type="primary", width="stretch"):
            if error := regenerar_testing():
                return error
            st.rerun()
    return None


def render(ruta_str: BaseWeb, entorno: str) -> None:
    """Dibuja la lista y las acciones."""
    with closing(base.lectura(ruta_str.ruta)) as conexion:
        version = base.version(conexion)
    res = leer_resumen(ruta_str)
    try:
        registro, despliegue = leer_despliegue_cache(), None
    except (ValueError, OSError) as error:
        registro, despliegue = None, escape(f"No se pudo leer despliegue.json: {error}")
    tarjetas.mostrar(tarjetas.ajustes([
        ("Entorno", tarjetas.pastilla(entorno, _TONO[entorno])),
        ("Base de datos", tarjetas.pastilla(f"versión {version}", "ok")),
        ("Ubicación", _ubicacion(ruta_str.ruta)),
        ("Informes", f"{_miles(res['informes'])} · "
                     + tarjetas.pastilla(f"{res['informes_pendientes']} pendientes", "aviso")),
        ("Datos en la bandeja", tarjetas.pastilla(_miles(res["datos_pendientes"]), "aviso")),
        ("Revisiones", tarjetas.pastilla(_miles(res["revisiones"]), "indigo")),
        ("Despliegue", despliegue or _despliegue(registro)),
    ]))
    if registro and registro.get("estado") == "fallido":
        _reintento(registro)
    commit = (commit_actual() or "local")[:7]  # el código que corre, aunque el último deploy fallara
    acciones = st.container(horizontal=True)
    acciones.download_button("Descargar la base", data=partial(copia_de_la_base, ruta_str.ruta),
                       icon=":material/download:",
                       width="content", file_name=f"oversaight-{commit}-{datetime.now():%Y%m%d-%H%M}.sqlite",
                       mime="application/vnd.sqlite3", on_click="ignore")
    if acciones.button("Recargar la base", icon=":material/refresh:", width="content",
                 help="Vuelve a leer todo: por ejemplo, después de una corrida que escribió en la base."):
        st.cache_resource.clear()
        st.cache_data.clear()
        st.rerun()
    if entorno == "Testing" and (error := _regenerar(acciones)):
        st.error(error)
    if not ruta_str.produccion:
        st.caption(AVISO_HOLDOUT)
