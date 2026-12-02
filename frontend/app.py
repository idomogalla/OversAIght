"""La web de OversAIght sobre la base SQLite: al entrar, quién revisa; después, las páginas En vivo, Bandeja,
Emisores, Alertas y Estado. La barra lateral tiene el perfil del revisor y las novedades (cómo terminaron las
corridas)."""
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

RAIZ_UI = Path(__file__).resolve().parent
if str(RAIZ_UI) not in sys.path:
    sys.path.insert(0, str(RAIZ_UI))

from componentes import tarjetas  # noqa: E402
from componentes.estado import (  # noqa: E402
    contar_pendientes_ui,
    inicializar_base,
    leer_actividad,
    leer_corridas,
    mostrar_aviso_sin_base,
)
from paginas import alertas, bandeja_hitl, en_vivo, ficha_emisor, sistema  # noqa: E402

from oversaight import base, rutas  # noqa: E402

st.set_page_config(page_title="OversAIght", page_icon=":material/fact_check:", layout="wide")
st.html(RAIZ_UI / "estilo.css")  # espacios y tamaños que el tema no alcanza


def _hora(fecha_iso: str | None) -> str:
    return datetime.fromisoformat(fecha_iso).strftime("%H:%M") if fecha_iso else "?"


def _novedad(corrida: dict) -> tuple[str, str, str]:
    """Una corrida como un aviso `(tono, título, detalle)` del color de cómo terminó."""
    detalle = (f"{corrida['comando']} {corrida['inicio']:%d/%m %H:%M} · "
               f"{corrida['procesados']}/{corrida['total']} informe(s)")
    if corrida["estado"] == "cortada":
        return "error", f"Cortada ({corrida['motivo']})", detalle
    if corrida["estado"] == "sin_registro":
        return "gris", "Terminada, sin registro de cierre (corrida anterior)", detalle
    if corrida["estado"] == "sin_cerrar":
        ultimo = _hora(corrida["ultimo_evento"])
        return "aviso", f"Sin cerrar, último evento {ultimo}: en curso o detenida a la fuerza", detalle
    if corrida["errores"]:
        return "aviso", f"Completa, {corrida['errores']} con error", detalle
    return "ok", "Completa", detalle


def _ingreso() -> None:
    """Quién revisa (sin contraseña): su nombre firma cada revisión."""
    _, centro, _ = st.columns([1, 1, 1])
    with centro.container(border=True):
        st.markdown("#### :violet[:material/fact_check:] OversAIght")
        st.caption("Notas, indicadores y factores de los informes de calificación, con su página y su cita.")
        with st.form("ingreso", border=False):
            nombre = st.text_input("¿Quién revisa?", placeholder="Tu nombre o usuario")
            if st.form_submit_button("Entrar", type="primary", width="stretch") and nombre.strip():
                st.session_state["revisor"] = nombre.strip()
                st.session_state["desde"] = datetime.now().isoformat(timespec="seconds")
                st.rerun()


def _actividad(ruta_str: str, revisor: str, desde: str) -> None:
    hecho = leer_actividad(ruta_str, revisor, desde)
    tarjetas.mostrar(tarjetas.avisos([("indigo", f"{hecho['desde']} revisada(s) en esta sesión",
                                       "Desde que entraste")] + [
        ("ok" if r["decision"] != "no_esta" else "gris", f"{r['decision']} · {r['tipo_dato']}",
         f"{r['creado_en'][11:16]} · {r['doc_id']}") for r in hecho["ultimas"]]))


def _barra_lateral(ruta_str: str) -> None:
    """La tarjeta del revisor y dos pestañas: las novedades (las corridas) y lo que revisó."""
    revisor = st.session_state["revisor"]
    desde = st.session_state.setdefault("desde", datetime.now().isoformat(timespec="seconds"))
    with st.sidebar:
        tarjetas.mostrar(tarjetas.perfil(revisor, f"Revisando desde las {desde[11:16]}"))
        novedades, mia = st.tabs(["Novedades", "Mi actividad"])
        with novedades:
            corridas = leer_corridas()
            if corridas:
                tarjetas.mostrar(tarjetas.avisos([_novedad(c) for c in corridas]))
            else:
                st.caption("Sin corridas en runs/")
        with mia:
            _actividad(ruta_str, revisor, desde)
        if st.button("Salir", key="salir", type="tertiary", icon=":material/logout:"):
            st.session_state.pop("revisor")
            st.rerun()


def main() -> None:
    """La base, el ingreso y las páginas, con la bandeja (y su total) por defecto."""
    ruta_str = str(rutas.base())
    try:
        ok = inicializar_base(ruta_str)
    except base.CatalogoError as error:
        st.error(str(error))
        return
    if not ok:
        mostrar_aviso_sin_base(Path(ruta_str))
        return
    if not st.session_state.get("revisor"):
        _ingreso()
        return
    _barra_lateral(ruta_str)
    total = contar_pendientes_ui(ruta_str, None, None)
    paginas = [
        st.Page(lambda: en_vivo.render(ruta_str), title="En vivo", url_path="en-vivo",
                icon=":material/bolt:"),
        st.Page(lambda: bandeja_hitl.render(ruta_str), title=f"Bandeja ({total})", url_path="bandeja",
                icon=":material/inbox:", default=True),
        st.Page(lambda: ficha_emisor.render(ruta_str), title="Emisores", url_path="emisores",
                icon=":material/apartment:"),
        st.Page(lambda: alertas.render(ruta_str), title="Alertas", url_path="alertas",
                icon=":material/notifications:"),
        st.Page(lambda: sistema.render(ruta_str), title="Estado", url_path="estado", icon=":material/info:"),
    ]
    st.navigation(paginas, position="top").run()


if __name__ == "__main__":
    main()
# La página Estado muestra el último deploy (deploy/desplegar.sh).
