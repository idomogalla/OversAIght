"""Estado del sistema, como una lista de ajustes (el nombre a la izquierda, el valor a la derecha): la base,
sus totales y el último deploy; debajo, bajar una copia de la base y volver a leerla."""
from contextlib import closing
from datetime import datetime
from html import escape
from pathlib import Path

import streamlit as st
from componentes import tarjetas
from componentes.estado import copia_de_la_base, hace, leer_despliegue_cache, leer_resumen

from oversaight import base

AVISO_HOLDOUT = ("La copia incluye los 39 informes del holdout: al abrirla en desarrollo, la interfaz los "
                 "oculta; en producción son visibles.")


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _despliegue(registro: dict | None) -> str:
    if registro is None:
        return "Local, sin despliegue"
    desplegado = registro["desplegado_en"]
    return (f"{escape(registro['rama'])} · <code>{escape(registro['commit'][:7])}</code> · "
            f"{escape(registro['titulo'])} · Desplegado {hace(desplegado)} "
            f"({datetime.fromisoformat(desplegado):%d/%m/%Y %H:%M})")


def render(ruta_str: str) -> None:
    """Dibuja la lista y las dos acciones."""
    with closing(base.lectura(Path(ruta_str))) as conexion:
        version = base.version(conexion)
    res = leer_resumen(ruta_str)
    registro = leer_despliegue_cache()
    tarjetas.mostrar(tarjetas.ajustes([
        ("Base de datos", tarjetas.pastilla(f"versión {version}", "ok")),
        ("Ubicación", f"<code>{escape(ruta_str)}</code>"),
        ("Informes", f"{_miles(res['informes'])} · "
                     + tarjetas.pastilla(f"{res['informes_pendientes']} pendientes", "aviso")),
        ("Datos en la bandeja", tarjetas.pastilla(_miles(res["datos_pendientes"]), "aviso")),
        ("Revisiones", tarjetas.pastilla(_miles(res["revisiones"]), "indigo")),
        ("Despliegue", _despliegue(registro)),
    ]))
    commit = registro["commit"][:7] if registro else "local"
    acciones = st.container(horizontal=True)
    acciones.download_button("Descargar la base", data=copia_de_la_base, icon=":material/download:",
                       width="content", file_name=f"oversaight-{commit}-{datetime.now():%Y%m%d-%H%M}.sqlite",
                       mime="application/vnd.sqlite3", on_click="ignore")
    if acciones.button("Recargar la base", icon=":material/refresh:", width="content",
                 help="Vuelve a leer todo: por ejemplo, después de una corrida que escribió en la base."):
        st.cache_resource.clear()
        st.cache_data.clear()
        st.rerun()
    st.caption(AVISO_HOLDOUT)
