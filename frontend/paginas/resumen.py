"""Vista general del corpus: lo vigente, la bandeja por motivo, señal y método, y la tabla de informes."""
import altair as alt
import pandas as pd
import streamlit as st
from componentes.estado import BaseWeb, leer_informes, leer_opciones, leer_resumen

TAM_PAGINA = 50


def _etiqueta_emisor(e: dict) -> str:
    nombre = (e.get("nombre") or "").strip()
    cuit = e["cuit"]
    return f"{cuit} · {nombre}" if nombre and nombre != cuit else cuit


def _barras(datos: list[tuple[str, int]], titulo: str, col_nombre: str) -> None:
    st.markdown(f"**{titulo}**")
    if not datos:
        st.caption("Sin registros pendientes.")
        return
    df = pd.DataFrame(datos, columns=[col_nombre, "Cantidad"])
    chart = (
        alt.Chart(df)
        .mark_bar()
        .encode(
            x=alt.X("Cantidad:Q", title="Cantidad"),
            y=alt.Y(
                f"{col_nombre}:N",
                sort="-x",
                title=None,
                axis=alt.Axis(labelOverlap=False, labelLimit=320),
            ),
            tooltip=[col_nombre, "Cantidad"],
        )
        .properties(height=max(160, 28 * len(df)))
    )
    st.altair_chart(chart, width='stretch')


def render(ruta_str: BaseWeb | str) -> None:
    """Dibuja la vista general del corpus."""
    st.title("Estado del corpus")
    res = leer_resumen(ruta_str)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Informes extraídos", res["informes"])
    c2.metric("Informes pendientes", res["informes_pendientes"])
    c3.metric("Emisores", res["emisores"])
    c4.metric("Revisiones", f"{res['revisiones']} ({round(res['duracion_revision_seg'] / 60, 1)} min)")

    d1, d2, d3 = st.columns(3)
    d1.metric("Métricas vigentes", res["metricas_vigentes"])
    d2.metric("Notas vigentes", res["notas_vigentes"])
    d3.metric("Datos en la bandeja", res["datos_pendientes"])

    st.divider()
    g1, g2, g3 = st.columns(3)
    with g1:
        _barras(res["por_motivo"], "Bandeja por motivo", "Motivo")
    with g2:
        _barras(res["senales_datos"], "Bandeja por señal", "Señal")
    with g3:
        _barras(res["metodos_pendientes"], "Bandeja por método de extracción", "Método")

    st.divider()
    st.subheader("Explorador de informes")
    ops = leer_opciones(ruta_str)
    f1, f2, f3, f4 = st.columns([1.2, 1.3, 1.8, 1.3])
    estado = f1.selectbox("Estado", ["Todos", "aprobado", "pendiente"])
    cal = f2.selectbox("Calificadora", ["Todas", *ops["calificadoras"]])
    emisor_opts = ["Todos", *(_etiqueta_emisor(e) for e in ops["emisores"])]
    emisor_sel = f3.selectbox("Emisor", emisor_opts)
    senal = f4.selectbox("Señal informe", ["Todas", *ops["senales_informe"]])

    if "resumen_pag" not in st.session_state:
        st.session_state["resumen_pag"] = 0
    pag = st.session_state["resumen_pag"]
    cuit_val = None if emisor_sel == "Todos" else emisor_sel.split(" · ", 1)[0]
    filas = leer_informes(
        ruta_str,
        None if estado == "Todos" else estado,
        None if cal == "Todas" else cal,
        cuit_val,
        None if senal == "Todas" else senal,
        TAM_PAGINA,
        pag * TAM_PAGINA,
    )

    p1, p2, p3 = st.columns([1, 3, 1])
    if p1.button("Anterior", disabled=pag == 0, key="res_prev"):
        st.session_state["resumen_pag"] = max(0, pag - 1)
        st.rerun()
    p2.caption(f"Página {pag + 1} · {len(filas)} informe(s) mostrado(s) (hasta {TAM_PAGINA} por página)")
    if p3.button("Siguiente", disabled=len(filas) < TAM_PAGINA, key="res_next"):
        st.session_state["resumen_pag"] = pag + 1
        st.rerun()

    if not filas:
        st.info("No hay informes que coincidan con los filtros seleccionados.")
        return

    tabla = pd.DataFrame([
        {
            "doc_id": r["doc_id"],
            "Emisor": r["nombre"] or r["razon_social"],
            "CUIT": r["cuit"],
            "Calificadora": r["calificadora"],
            "Fecha": r["fecha_publicacion"],
            "Estado": r["estado"],
            "En la bandeja": r["datos_pendientes"],
            "Señales": ", ".join(r["senales"]),
        }
        for r in filas
    ])
    st.dataframe(tabla, width='stretch', hide_index=True)

    a1, a2, a3 = st.columns([2.5, 1, 1])
    doc_elegido = a1.selectbox("Ir al informe", [r["doc_id"] for r in filas], key="res_doc_jump")
    if a2.button("Abrir en Bandeja HITL", width='stretch'):
        st.session_state["hitl_informe_abierto"] = doc_elegido
        st.session_state["panel_revision"] = "Informes pendientes"
        st.session_state["hitl_doc_filtro"] = doc_elegido
        st.session_state["hd_pag"] = 0
        st.switch_page(st.session_state["paginas_nav"]["bandeja"])
    cuit_doc = next((r["cuit"] for r in filas if r["doc_id"] == doc_elegido), None)
    if a3.button("Ver Ficha de Emisor", disabled=not cuit_doc, width='stretch'):
        st.session_state["emisor_cuit_sel"] = cuit_doc
        st.switch_page(st.session_state["paginas_nav"]["emisor"])
