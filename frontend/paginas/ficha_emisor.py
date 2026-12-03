"""Ficha de emisor: calificaciones, evolución de ratios, montos intra-informe, historia de un dato y
búsqueda."""
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st
from componentes.estado import (
    BaseWeb,
    leer_avisos_periodo,
    leer_buscar_emisor,
    leer_dato_revisado,
    leer_ficha_emisor,
    leer_historial,
    leer_opciones,
)
from componentes.revision_dato import formulario_dato

from oversaight import catalog, secciones


def _etiqueta_emisor(e: dict) -> str:
    nombre = (e.get("nombre") or "").strip()
    cuit = e["cuit"]
    return f"{nombre} ({cuit})" if nombre and nombre != cuit else cuit


def _serie_graficable(serie: list[dict]) -> list[dict]:
    """Deduplica por `(Cierre, Tipo período, Calificadora)` tomando la publicación más reciente."""
    elegidos: dict[tuple, dict] = {}
    for fila in serie:
        if fila["Valor"] is None or not fila["Cierre_iso"]:
            continue
        clave = (fila["Cierre_iso"], fila["Tipo período"], fila["Calificadora"])
        prev = elegidos.get(clave)
        if prev is None or (fila["Fecha"] or "", fila["doc_id"]) > (prev["Fecha"] or "", prev["doc_id"]):
            elegidos[clave] = fila
    return sorted(elegidos.values(), key=lambda x: (x["Cierre_iso"], x["Calificadora"], x["Tipo período"]))


def render(ruta_str: BaseWeb | str) -> None:
    """Dibuja la ficha de emisor con la regla estricta de comparabilidad de montos en ARS."""
    st.title("Ficha de emisor y evolución temporal")
    ops = leer_opciones(ruta_str)
    emisores = ops["emisores"]
    if not emisores:
        st.info("No hay emisores con CUIT registrado en la base.")
        return

    cuit_pref = st.session_state.get("emisor_cuit_sel")
    idx_pref = next((i for i, e in enumerate(emisores) if e["cuit"] == cuit_pref), None)
    idx_vig = next((i for i, e in enumerate(emisores) if e.get("vigentes", 0) > 0), 0)
    idx_def = idx_pref if idx_pref is not None else idx_vig

    f1, f2 = st.columns([2, 1])
    emisor_sel = f1.selectbox(
        "Emisor",
        emisores,
        index=idx_def,
        format_func=_etiqueta_emisor,
        key="fe_emisor",
    )
    cal = f2.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], index=0, key="fe_cal")
    ficha = leer_ficha_emisor(ruta_str, emisor_sel["cuit"], None if cal == "Todas" else cal)

    if not ficha["informes"]:
        st.info("Este emisor no tiene informes vigentes con el filtro seleccionado.")
        return

    fechas = [i["fecha_publicacion"] for i in ficha["informes"] if i["fecha_publicacion"]]
    rango = f"{min(fechas)} → {max(fechas)}" if fechas else "sin fecha de publicación"
    st.caption(
        f"**CUIT:** `{ficha['cuit']}` · **Informes vigentes:** {len(ficha['informes'])} · "
        f"Rango: {rango}"
    )

    st.subheader("1. Historial de calificaciones vigentes")
    notas = ficha["calificaciones"]
    if notas:
        df_notas = pd.DataFrame([
            {
                "Fecha": n["fecha_publicacion"], "Calificadora": n["calificadora"],
                "Instrumento": n["instrumento"] or "(sin instrumento)",
                "Nota": n["nota"], "Perspectiva": n["perspectiva"], "Watch": n["rating_watch"],
                "Acción": n["accion"], "Nota ant.": n["nota_anterior"],
                "Revisión": n["estado"], "Pág.": n["pagina"], "doc_id": n["doc_id"],
            }
            for n in notas
        ])
        st.dataframe(df_notas, width='stretch', hide_index=True)
    else:
        st.caption("Sin calificaciones vigentes registradas.")

    st.divider()
    st.subheader("2. Evolución de ratios y márgenes (comparables entre informes)")
    for informe in ficha["informes"]:
        for aviso in leer_avisos_periodo(ruta_str, informe["doc_id"]):
            st.warning(f"{informe['doc_id']} · {aviso['mensaje']}")
    ratios = ficha["ratios"]
    if ratios:
        conceptos = sorted({r["concepto"] for r in ratios})
        tipos_p = sorted({r["tipo_periodo"] for r in ratios if r["tipo_periodo"]})
        r1, r2 = st.columns(2)
        con_sel = r1.selectbox(
            "Ratio o margen", conceptos,
            format_func=lambda c: f"{catalog.POR_ID[c].nombre} ({c})" if c in catalog.POR_ID else c,
            key="fe_ratio_sel",
        )
        tp_sel = r2.selectbox("Tipo de período", ["Todos", *tipos_p], key="fe_tp_sel")
        serie = sorted(
            [
                {
                    "Cierre": r["fecha_cierre"] or r["periodo_original"],
                    "Cierre_iso": r["fecha_cierre"],
                    "Fecha": r["fecha_publicacion"],
                    "Valor": float(r["valor"]) if r["valor"] is not None else None,
                    "Calificadora": r["calificadora"],
                    "Tipo período": r["tipo_periodo"] or "—",
                    "Revisión": r["estado"],
                    "Página": r["pagina"],
                    "doc_id": r["doc_id"],
                }
                for r in ratios
                if r["concepto"] == con_sel and (tp_sel == "Todos" or r["tipo_periodo"] == tp_sel)
            ],
            key=lambda x: (x["Cierre_iso"] or "", str(x["Cierre"] or ""), x["Fecha"] or ""),
        )
        graf = _serie_graficable(serie)
        if graf:
            cierres_ord = list(dict.fromkeys(g["Cierre_iso"] for g in graf))
            df_graf = pd.DataFrame(graf)
            chart = (
                alt.Chart(df_graf)
                .mark_line(point=True)
                .encode(
                    x=alt.X(
                        "Cierre_iso:O",
                        sort=cierres_ord,
                        title="Período de cierre (YYYY-MM)",
                        axis=alt.Axis(labelAngle=-45),
                    ),
                    y=alt.Y("Valor:Q", title=con_sel),
                    color="Calificadora:N",
                    strokeDash="Tipo período:N",
                    tooltip=[
                        alt.Tooltip("Cierre_iso:N", title="Cierre"),
                        alt.Tooltip("Fecha:N", title="Publicación"),
                        "Valor", "Calificadora", "Tipo período", "Revisión", "doc_id",
                    ],
                )
                .properties(height=280)
            )
            st.altair_chart(chart, width='stretch')
        tabla_serie = [{k: v for k, v in row.items() if k != "Cierre_iso"} for row in serie]
        st.dataframe(pd.DataFrame(tabla_serie), width='stretch', hide_index=True)
    else:
        st.caption("Sin ratios ni porcentajes vigentes para los filtros elegidos.")

    st.divider()
    st.subheader("3. Montos en moneda (solo intra-informe y control de reexpresiones)")
    st.info(
        "Regla de comparabilidad: los montos en pesos (ARS) **no se comparan ni se grafican en serie entre "
        "informes distintos** debido a la inflación y cambios de moneda homogénea. Acá podés inspeccionar "
        "cada informe por separado o auditar posibles reexpresiones del mismo período."
    )
    montos_por_inf = ficha["montos_por_informe"]
    if montos_por_inf:
        doc_sel = st.selectbox("Elegir informe para ver sus montos", list(montos_por_inf), key="fe_doc_m")
        filas_m = [
            {
                "Concepto": m["concepto"], "Cierre": m["fecha_cierre"] or m["periodo_original"],
                "Meses": m["meses"], "Tipo": m["tipo_periodo"], "Valor": str(m["valor"]),
                "Moneda": m["moneda"], "Escala": m["escala"], "Base": m["base_monetaria"],
                "Revisión": m["estado"], "Pág.": m["pagina"],
            }
            for m in montos_por_inf[doc_sel]
        ]
        st.dataframe(pd.DataFrame(filas_m), width='stretch', hide_index=True)
    if ficha["reexpresiones"]:
        st.markdown("**Posibles reexpresiones o discrepancias del mismo período entre informes:**")
        res_reexp = [
            {
                "Concepto": rx["concepto"], "Cierre": rx["fecha_cierre"], "Meses": rx["meses"],
                "Tipo": rx["tipo_periodo"], "Moneda": rx["moneda"],
                "Valores observados": " | ".join(
                    f"{o['doc_id']}: {o['valor']} {o['escala'] or ''}" for o in rx["observaciones"]
                ),
            }
            for rx in ficha["reexpresiones"]
        ]
        st.dataframe(pd.DataFrame(res_reexp), width='stretch', hide_index=True)

    _historia(ruta_str, ficha)

    st.divider()
    st.subheader("5. Buscador narrativo del emisor (hasta fecha de corte)")
    b1, b2, b3 = st.columns([2, 1, 1])
    q_txt = b1.text_input("Buscar texto en informes vigentes del emisor", key="fe_fts")
    cats = ["(sin texto fijo)", *sorted(secciones.cargar().categorias)]
    cat_b = b2.selectbox("Categoría", cats, key="fe_fts_cat")
    corte_def = (date.today() + timedelta(days=1)).isoformat()
    corte_txt = b3.text_input("Fecha corte (< YYYY-MM-DD)", value=corte_def, key="fe_corte")
    if q_txt.strip():
        res_txt = leer_buscar_emisor(
            ruta_str, q_txt, ficha["cuit"], (corte_txt or "").strip() or corte_def,
            None if cat_b == "(sin texto fijo)" else cat_b,
        )
        st.caption(f"{len(res_txt)} fragmento(s) encontrado(s)")
        for r in res_txt:
            titulo_exp = f"{r['fecha_publicacion']} · {r['doc_id']} · [{r['categoria']}] {r['seccion'] or ''}"
            with st.expander(titulo_exp):
                st.markdown(r["extracto"])
                st.text(r["texto"])


def _historia(ruta_str: BaseWeb | str, ficha: dict) -> None:
    """Cada versión de una nota, métrica o factor, con el motivo y el UUID asociado a cada retiro."""
    st.divider()
    st.subheader("4. Historia de un dato")
    datos = ficha["datos_historia"]
    if not datos:
        st.caption("Sin datos con historia.")
        return
    if guardado := st.session_state.pop("fe_dato_guardado", None):
        vigente = next((d for d in datos if d["dato_id"] == guardado), None)
        if vigente is not None:
            st.session_state["fe_hist"] = vigente
    elegido = st.selectbox("Elegir dato", datos, key="fe_hist",
                           format_func=lambda d: f"{d['etiqueta']} · {d['dato_id']}")
    versiones = leer_historial(ruta_str, elegido["tipo_dato"], elegido["dato_id"])
    st.dataframe(pd.DataFrame(versiones), width="stretch", hide_index=True,
                 column_config={"igual_a": "Igual al dato", "reemplazado_por": "Reemplazado por"})
    if elegido["estado"] not in ("revisado", "descartado"):
        return
    identidad = (ruta_str, elegido["tipo_dato"], elegido["dato_id"])
    if st.button("Revisar de nuevo", key=f"fe_revisar_{elegido['dato_id']}"):
        st.session_state["fe_revision"] = identidad
    if st.session_state.get("fe_revision") == identidad:
        item = leer_dato_revisado(*identidad)
        if item is None:
            st.info("El dato ya no está disponible para volver a revisarlo.")
        elif formulario_dato(ruta_str, item):
            st.session_state["fe_dato_guardado"] = item["dato_id"]
            del st.session_state["fe_revision"]
            st.rerun()
