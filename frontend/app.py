"""Aplicación Streamlit para revisión HITL y exploración de la base SQLite de OversAIght."""
import sys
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


def _estado_base(reextraccion: dict) -> None:
    estado, inicio, fin = reextraccion["estado"], reextraccion.get("inicio"), reextraccion.get("fin")
    if estado == "no_hace_falta":
        st.success("Base: al día")
    elif estado == "ok":
        st.success(f"Base: al día (reextraída {_hora(fin)})")
    elif estado == "en_curso":
        st.warning(f"Base: reextrayendo desde {_hora(inicio)}")
    elif estado == "fallida":
        st.error(f"Base: reextracción fallida ({_hora(fin)}). En el servidor: "
                 "`deploy/desplegar.sh reextraer`")
    else:
        st.warning("Base: falta ingestar. En el servidor: `oversaight ingestar --all` y después "
                   "`deploy/desplegar.sh reextraer`")


def _despliegue() -> None:
    st.subheader("Despliegue")
    registro = leer_despliegue_cache()
    if registro is None:
        st.caption("Local, sin despliegue")
    else:
        desplegado = registro["desplegado_en"]
        st.markdown(f"{registro['rama']} · `{registro['commit'][:7]}` · {registro['titulo']}")
        st.caption(f"Desplegado {hace(desplegado)} ({datetime.fromisoformat(desplegado):%d/%m/%Y %H:%M})")
        _estado_base(registro["reextraccion"])
    if rutas.base().is_file():
        commit = registro["commit"][:7] if registro else "local"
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
        elif corrida["estado"] == "sin_cerrar":
            st.warning(f"{texto} · sin cerrar, último evento {_hora(corrida['ultimo_evento'])}: "
                       "en curso o detenida a la fuerza")
        elif corrida["errores"]:
            st.warning(f"{texto} · completa, {corrida['errores']} con error")
        else:
            st.success(f"{texto} · completa")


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
        except base.CatalogoError as error:
            st.error(str(error))
            st.stop()
        if ok:
            inf = res["informes"]
            st.success("Base conectada (lecturas RO)")
            st.caption(
                f"Informes: {inf['total']} ({inf['pendientes']} pend.) · "
                f"Datos pend.: {res['datos_pendientes']}"
            )
        else:
            st.error("Base SQLite no encontrada")
        _despliegue()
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
    st.navigation([p_res, p_hitl, p_emi, p_ale]).run()


if __name__ == "__main__":
    main()
# La barra lateral muestra el estado del deploy (deploy/desplegar.sh).
