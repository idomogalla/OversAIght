"""Panel lateral reutilizable de evidencia literal, búsqueda FTS5 en vivo y CSV opcional."""
import streamlit as st
from componentes.estado import BaseWeb, leer_tablas_locales, leer_texto_informe

from oversaight import secciones


def _render_evidencia(evidencia: dict | None) -> None:
    if not evidencia:
        return
    pag = evidencia.get("page") or evidencia.get("pagina")
    cita = evidencia.get("quote") or evidencia.get("cita")
    tabla = evidencia.get("table")
    fila = evidencia.get("row")
    col = evidencia.get("column")
    ref = evidencia.get("bloque_ref")
    partes = [f"Página **{pag}**" if pag else "Sin página"]
    if tabla:
        partes.append(f"Tabla: `{tabla}`")
    if fila:
        partes.append(f"Fila: `{fila}`")
    if col:
        partes.append(f"Columna: `{col}`")
    if ref:
        partes.append(f"Ref: `{ref}`")
    st.info(" · ".join(partes))
    if cita:
        st.caption("Cita literal extraída:")
        st.code(cita, language=None)


def _render_fragmentos(ruta_str: BaseWeb | str, doc_id: str, pag_default: int | None, key_pref: str) -> None:
    cats = ["Todas", *sorted(secciones.cargar().categorias)]
    texto = st.text_input(
        "Buscar en este informe (FTS5)",
        placeholder="Ej: EBITDA, deuda, millones, perspectiva, CUIT…",
        key=f"{key_pref}_fts_{doc_id}",
    )
    c1, c2 = st.columns(2)
    cat_sel = c1.selectbox("Categoría de sección", cats, key=f"{key_pref}_cat_{doc_id}")
    incluir_fijo = c2.checkbox(
        "Incluir texto fijo (portada/glosario)", value=True, key=f"{key_pref}_fijo_{doc_id}",
    )
    pag_key = f"{key_pref}_pag_{doc_id}"
    if pag_key not in st.session_state:
        st.session_state[pag_key] = pag_default or 0
    b1, b2, b3 = st.columns(3)
    if pag_default and b1.button(f"Ir a pág. {pag_default}", key=f"{key_pref}_go_ev_{doc_id}"):
        st.session_state[pag_key] = pag_default
    if b2.button("Portada (p. 1)", key=f"{key_pref}_go_p1_{doc_id}"):
        st.session_state[pag_key] = 1
    if b3.button("Todas las págs.", key=f"{key_pref}_go_all_{doc_id}"):
        st.session_state[pag_key] = 0

    pagina_num = st.number_input("Filtrar por página (0 = todas)", min_value=0, step=1, key=pag_key)
    pagina = int(pagina_num) if pagina_num and int(pagina_num) > 0 else None
    categoria = None if cat_sel == "Todas" else cat_sel
    fragmentos = leer_texto_informe(ruta_str, doc_id, texto, pagina, categoria, incluir_fijo, 30)
    st.caption(f"{len(fragmentos)} fragmento(s) mostrado(s)")
    for idx, frag in enumerate(fragmentos):
        titulo = (
            f"{frag['seccion_padre']} › {frag['seccion']}"
            if frag["seccion_padre"] and frag["seccion"]
            else (frag["seccion"] or "(Texto inicial sin título)")
        )
        rango = f"p. {frag['pagina_desde']}"
        if frag["pagina_hasta"] and frag["pagina_hasta"] != frag["pagina_desde"]:
            rango = f"pp. {frag['pagina_desde']}–{frag['pagina_hasta']}"
        encabezado = f"[{frag['categoria']}] {titulo} · {rango}"
        with st.expander(encabezado, expanded=idx < 3):
            if frag["rotulo"]:
                st.caption(f"Rótulo: **{frag['rotulo']}**")
            if frag["extracto"]:
                st.markdown(f"**Extracto:** {frag['extracto']}")
            st.text(frag["texto"])


def render_visor_informe(
    ruta_str: BaseWeb | str,
    doc_id: str,
    config_hash: str | None,
    evidencia_default: dict | None = None,
    key_pref: str = "visor",
) -> None:
    """Panel lateral de verificación documental con evidencia, FTS5 en vivo y CSV opcional."""
    st.subheader("Verificación en el informe")
    st.caption(f"`{doc_id}`")
    _render_evidencia(evidencia_default)
    pag_ev = (evidencia_default or {}).get("page") or (evidencia_default or {}).get("pagina")
    tab_txt, tab_csv = st.tabs(["Texto y buscador FTS5", "Tablas CSV locales (opcional)"])
    with tab_txt:
        _render_fragmentos(ruta_str, doc_id, pag_ev, key_pref)
    with tab_csv:
        tablas = leer_tablas_locales(ruta_str, doc_id, config_hash)
        if not tablas:
            st.info(
                "No hay tablas CSV locales en `artifacts/ingesta/` para este documento. "
                "La revisión funciona al 100 % desde SQLite (`fragmento` y `evidencia`)."
            )
        for t in tablas:
            st.caption(t["archivo"])
            st.dataframe(t["filas"], width='stretch')
