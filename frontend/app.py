"""Aplicación Streamlit para revisión HITL y exploración de la base SQLite de OversAIght."""
import sys
from pathlib import Path

import streamlit as st

RAIZ_UI = Path(__file__).resolve().parent
if str(RAIZ_UI) not in sys.path:
    sys.path.insert(0, str(RAIZ_UI))

from componentes.estado import (  # noqa: E402
    inicializar_base,
    leer_resumen,
    mostrar_aviso_sin_base,
    ruta_base_actual,
)
from paginas import alertas, bandeja_hitl, ficha_emisor, resumen  # noqa: E402

st.set_page_config(page_title="OversAIght · Revisión HITL", layout="wide")


def _barra_lateral() -> tuple[str, bool]:
    with st.sidebar:
        st.title("OversAIght")
        st.caption("Prototipo HITL sobre SQLite")
        ruta_default = str(ruta_base_actual())
        ruta_in = st.text_input("Base SQLite (`OVERSAIGHT_BASE`)", value=ruta_default, key="base_ruta_input")
        st.session_state["base_ruta"] = ruta_in.strip() or ruta_default
        st.text_input(
            "Revisor (obligatorio para guardar)",
            key="revisor",
            placeholder="Ej: f.sanmartino",
        )
        if st.button("Recargar base / limpiar caché", use_container_width=True):
            st.cache_resource.clear()
            st.cache_data.clear()
            st.rerun()

        ruta_str = st.session_state["base_ruta"]
        ok = inicializar_base(ruta_str)
        if ok:
            res = leer_resumen(ruta_str)
            inf = res["informes"]
            st.success("Base conectada (lecturas RO + esquema HITL listo)")
            st.caption(
                f"Informes: {inf['total']} ({inf['pendientes']} pend.) · "
                f"Datos pend.: {res['datos_pendientes']}"
            )
        else:
            st.error("Base SQLite no encontrada")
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
