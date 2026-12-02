"""Aplicación Streamlit para revisión HITL y exploración de la base SQLite de OversAIght."""
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

import streamlit as st

RAIZ_UI = Path(__file__).resolve().parent
if str(RAIZ_UI) not in sys.path:
    sys.path.insert(0, str(RAIZ_UI))

from componentes.estado import (  # noqa: E402
    copia_de_la_base,
    hace,
    inicializar_base,
    leer_corridas,
    leer_despliegue_cache,
    leer_resumen,
    mostrar_aviso_sin_base,
    ruta_base_actual,
)
from paginas import alertas, bandeja_hitl, ficha_emisor, resumen  # noqa: E402

from oversaight import base, rutas  # noqa: E402

st.set_page_config(page_title="OversAIght · Revisión HITL", layout="wide")

AVISO_HOLDOUT = ("La copia incluye los 39 informes del holdout. Al abrirla en desarrollo, "
                 "la interfaz los oculta. En producción son visibles.")


def _hora(fecha_iso: str | None) -> str:
    return datetime.fromisoformat(fecha_iso).strftime("%H:%M") if fecha_iso else "?"


def _despliegue() -> None:
    st.subheader("Despliegue")
    try:
        registro = leer_despliegue_cache()
    except (ValueError, OSError) as error:
        st.error(f"No se pudo leer despliegue.json: {error}")
        commit = "desconocido"
    else:
        commit = registro["commit"][:7] if registro else "local"
        if registro is None:
            st.caption("Local, sin despliegue")
        else:
            desplegado = registro["desplegado_en"]
            st.markdown(f"{registro['rama']} · `{commit}` · {registro['titulo']}")
            st.caption(f"Desplegado {hace(desplegado)} ({datetime.fromisoformat(desplegado):%d/%m/%Y %H:%M})")
    if rutas.base().is_file():
        with closing(base.lectura(rutas.base())) as conexion:
            st.caption(f"Base: versión {base.version(conexion)}")
        nombre = f"oversaight-{commit}-{datetime.now():%Y%m%d-%H%M}.sqlite"
        st.download_button(
            "Descargar base", data=copia_de_la_base, file_name=nombre,
            mime="application/vnd.sqlite3", on_click="ignore", width="stretch",
        )
        st.caption(AVISO_HOLDOUT)


def _corridas() -> None:
    st.subheader("Corridas")
    filas = leer_corridas()
    if not filas:
        st.caption("Sin corridas en runs/")
    for corrida in filas:
        texto = (f"{corrida['comando']} {corrida['inicio']:%d/%m %H:%M} · "
                 f"{corrida['procesados']}/{corrida['total']} informe(s)")
        if corrida["estado"] == "cortada":
            st.error(f"{texto} · cortada ({corrida['motivo']})")
        elif corrida["estado"] == "sin_registro":
            st.info(f"{texto} · terminada, sin registro de cierre (corrida anterior)")
        elif corrida["estado"] == "sin_cerrar":
            st.warning(f"{texto} · sin cerrar, último evento {_hora(corrida['ultimo_evento'])}: "
                       "en curso o detenida a la fuerza")
        elif corrida["errores"]:
            st.warning(f"{texto} · completa, {corrida['errores']} con error")
        else:
            st.success(f"{texto} · completa")


def _error_sqlite(error: sqlite3.OperationalError) -> None:
    if getattr(error, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        st.error("La base SQLite está bloqueada. Volvé a intentar cuando termine la escritura.")
    else:
        st.error(f"No se pudo acceder a la base SQLite: {error}")


def _barra_lateral() -> tuple[str, bool]:
    with st.sidebar:
        st.title("OversAIght")
        st.caption("Interfaz HITL sobre SQLite")
        ruta_default = str(ruta_base_actual())
        ruta_in = st.text_input("Base SQLite (`OVERSAIGHT_BASE`)", value=ruta_default, key="base_ruta_input")
        st.session_state["base_ruta"] = ruta_in.strip() or ruta_default
        st.text_input(
            "Revisor (obligatorio para guardar)",
            key="revisor",
            placeholder="Ej: f.sanmartino",
        )
        if st.button("Recargar base / limpiar caché", width='stretch'):
            st.cache_resource.clear()
            st.cache_data.clear()
            st.rerun()

        ruta_str = st.session_state["base_ruta"]
        try:
            ok = inicializar_base(ruta_str)
            res = leer_resumen(ruta_str) if ok else None
        except (base.CatalogoError, base.MigracionError) as error:
            st.error(str(error))
            st.stop()
        except sqlite3.OperationalError as error:
            _error_sqlite(error)
            st.stop()
        if ok:
            st.success("Base conectada (lecturas RO)")
            st.caption(
                f"Informes: {res['informes']} ({res['informes_pendientes']} pend.) · "
                f"En la bandeja: {res['datos_pendientes']}"
            )
        else:
            st.error("Base SQLite no encontrada")
        try:
            _despliegue()
        except sqlite3.OperationalError as error:
            _error_sqlite(error)
            if Path(ruta_str).resolve() == rutas.base().resolve():
                st.stop()
        _corridas()
        return ruta_str, ok


def main() -> None:
    """Configura navegación multipágina y valida disponibilidad de la base SQLite."""
    ruta_str, ok = _barra_lateral()
    if not ok:
        mostrar_aviso_sin_base(Path(ruta_str))
        return

    p_res = st.Page(
        lambda: resumen.render(ruta_str), title="Estado del corpus", url_path="resumen", default=True,
    )
    p_hitl = st.Page(lambda: bandeja_hitl.render(ruta_str), title="Bandeja HITL", url_path="bandeja")
    p_emi = st.Page(lambda: ficha_emisor.render(ruta_str), title="Ficha de emisor", url_path="emisor")
    p_ale = st.Page(lambda: alertas.render(ruta_str), title="Alertas", url_path="alertas")
    st.session_state["paginas_nav"] = {
        "resumen": p_res,
        "bandeja": p_hitl,
        "emisor": p_emi,
        "alertas": p_ale,
    }
    pagina = st.navigation([p_res, p_hitl, p_emi, p_ale])
    try:
        pagina.run()
    except sqlite3.OperationalError as error:
        with st.sidebar:
            _error_sqlite(error)


if __name__ == "__main__":
    main()
# La barra lateral muestra el estado del deploy (deploy/desplegar.sh).
