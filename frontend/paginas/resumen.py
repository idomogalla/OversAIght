"""Vista general del corpus: métricas agregadas, señales pendientes y tabla de informes."""
import altair as alt
import pandas as pd
import streamlit as st
from componentes.estado import leer_informes, leer_opciones, leer_resumen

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
    st.altair_chart(chart, use_container_width=True)


def render(ruta_str: str) -> None:
    """Dibuja la vista general del corpus."""
    st.title("Estado del corpus")
    res = leer_resumen(ruta_str)
    inf = res["informes"]

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Informes totales", inf["total"])
    c2.metric("Aprobados", inf["aprobados"])
    c3.metric("Resueltos HITL", inf["confirmados"] + inf["corregidos"])
    c4.metric("Informes pendientes", inf["pendientes"])
    c5.metric("Excluidos", inf["excluidos"])

    d1, d2, d3, d4, d5 = st.columns(5)
    d1.metric("Emisores", res["emisores"])
    d2.metric("Hechos vigentes", res["hechos_vigentes"])
    d3.metric("Notas vigentes", res["notas_vigentes"])
    d4.metric("Datos pendientes", res["datos_pendientes"])
    d5.metric("Conflictos reproceso", inf["conflictos"] + res["conflictos_datos"])

    st.divider()
    g1, g2, g3 = st.columns(3)
    with g1:
        _barras(res["senales_informes"], "Informes pendientes por señal", "Señal")
    with g2:
        _barras(res["senales_datos"], "Datos pendientes por señal", "Señal")
    with g3:
        _barras(res["metodos_pendientes"], "Staging por método de extracción", "Método")

    st.divider()
    st.subheader("Explorador de informes")
    ops = leer_opciones(ruta_str)
    f1, f2, f3, f4, f5 = st.columns([1.2, 1.3, 1.8, 1.3, 0.9])
    estado = f1.selectbox(
        "Estado", ["Todos", "aprobado", "pendiente", "confirmado", "corregido", "excluido"],
    )
    cal = f2.selectbox("Calificadora", ["Todas", *ops["calificadoras"]])
    emisor_opts = ["Todos", *(_etiqueta_emisor(e) for e in ops["emisores"])]
    emisor_sel = f3.selectbox("Emisor", emisor_opts)
    senal = f4.selectbox("Señal informe", ["Todas", *ops["senales_informe"]])
    solo_conf = f5.checkbox("Conflictos", value=False)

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
        solo_conf,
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
            "Emisor": r["nombre_efectivo"],
            "CUIT": r["cuit_efectivo"],
            "Calificadora": r["calificadora"],
            "Fecha": r["fecha_efectiva"],
            "Estado": r["estado_efectivo"],
            "Datos pend.": r["datos_pendientes"],
            "Revisión (min)": round((r.get("duracion_total_seg") or 0) / 60, 1),
            "Señales": ", ".join(r["senales"]),
            "Conflicto": bool(r["conflicto"]),
        }
        for r in filas
    ])
    st.dataframe(tabla, use_container_width=True, hide_index=True)

    a1, a2, a3 = st.columns([2.5, 1, 1])
    doc_elegido = a1.selectbox("Ir al informe", [r["doc_id"] for r in filas], key="res_doc_jump")
    if a2.button("Abrir en Bandeja HITL", use_container_width=True):
        st.session_state["hitl_doc_filtro"] = doc_elegido
        st.switch_page(st.session_state["paginas_nav"]["bandeja"])
    cuit_doc = next((r["cuit_efectivo"] for r in filas if r["doc_id"] == doc_elegido), None)
    if a3.button("Ver Ficha de Emisor", disabled=not cuit_doc, use_container_width=True):
        st.session_state["emisor_cuit_sel"] = cuit_doc
        st.switch_page(st.session_state["paginas_nav"]["emisor"])
