"""El buscador único: un campo que encuentra emisores (por nombre o CUIT) e informes (por `doc_id`), con las
sugerencias debajo. Lo elegido queda en `st.session_state[f"{key}_elegido"]`."""
import streamlit as st
from componentes import tarjetas
from componentes.estado import leer_buscar


def etiqueta(r: dict) -> str:
    """«Nombre · CUIT» de un emisor, o el `doc_id` de un informe."""
    if r["tipo"] == "informe":
        return f"Informe {r['doc_id']}"
    return f"{r['nombre'] or 'Sin nombre'} · {r['cuit']}"


def buscador(ruta_str: str, key: str, placeholder: str) -> dict | None:
    """Dibuja el campo y sus sugerencias; devuelve lo elegido (`tipo`, `cuit`, `doc_id` si es un informe)."""
    elegido_key = f"{key}_elegido"
    # Escribir otra búsqueda suelta lo elegido: vuelven las sugerencias.
    texto = st.text_input("Buscar", key=f"{key}_q", placeholder=placeholder, label_visibility="collapsed",
                          on_change=lambda: st.session_state.pop(elegido_key, None), live=True)
    elegido = st.session_state.get(elegido_key)
    if elegido:
        fila = st.container(horizontal=True, vertical_alignment="center")
        with fila:
            tarjetas.mostrar(tarjetas.pastillas([(etiqueta(elegido), "indigo")]))
        if fila.button("Quitar", key=f"{key}_quitar", type="tertiary", icon=":material/close:"):
            st.session_state.pop(elegido_key)
            st.rerun()
    elif texto.strip():
        sugerencias = leer_buscar(ruta_str, texto)
        if not sugerencias:
            st.caption("Sin coincidencias.")
        for i, r in enumerate(sugerencias):
            if st.button(etiqueta(r), key=f"{key}_sug_{i}", type="tertiary"):
                st.session_state[elegido_key] = r
                st.rerun()
    return elegido
