"""Bandeja HITL: resolución de informes pendientes, datos con señales, duplicados y conflictos."""
import time
from decimal import Decimal

import pandas as pd
import streamlit as st
from componentes.estado import (
    contar_pendientes_ui,
    exigir_revisor,
    guardar_revision,
    leer_historial,
    leer_informes,
    leer_opciones,
    leer_pendientes,
)
from componentes.visor_texto import render_visor_informe

from oversaight import catalog, escalas
from oversaight.revision import (
    CorreccionFactor,
    CorreccionMetrica,
    CorreccionNota,
    ResolucionInforme,
    SolicitudRevision,
)

TAM_PAGINA = 25


def _duracion(key_inicio: str) -> int:
    ahora = time.monotonic()
    inicio = st.session_state.get(key_inicio)
    if inicio is None:
        st.session_state[key_inicio] = ahora
        return 0
    return max(0, round(ahora - inicio))


def _texto(valor: str | None) -> str:
    return (valor or "").strip()


def _guardar_con_feedback(ruta_str: str, solicitud: SolicitudRevision, key_inicio: str) -> None:
    try:
        guardar_revision(ruta_str, solicitud)
        st.session_state.pop(key_inicio, None)
        st.session_state["hi_seq"] = st.session_state.get("hi_seq", 0) + 1
        st.session_state["hd_seq"] = st.session_state.get("hd_seq", 0) + 1
        st.success(f"Revisión guardada ({solicitud.accion}) para `{solicitud.clave}`.")
        st.rerun()
    except Exception as error:
        st.error(f"No se pudo guardar: {error}")


def _form_informe(ruta_str: str, inf: dict) -> None:
    doc_id = inf["doc_id"]
    key_t = f"t_inf_{doc_id}"
    _duracion(key_t)
    senales_txt = ", ".join(f"`{s}`" for s in inf["senales"]) or "Ninguna"
    st.markdown(f"**Estado:** `{inf['estado_efectivo']}` · **Conflicto:** `{bool(inf['conflicto'])}`")
    st.markdown(f"**Señales:** {senales_txt}")
    st.caption(
        f"Calificadora: {inf['calificadora'] or '—'} · Fecha impresa: {inf['fecha_impresa'] or '—'} · "
        f"Fecha efectiva: {inf['fecha_efectiva'] or '—'}"
    )

    cuit_val = st.text_input("CUIT (11 dígitos)", value=inf["cuit_efectivo"] or "", key=f"inf_cuit_{doc_id}")
    fecha_val = st.text_input(
        "Fecha publicación (YYYY-MM-DD)", value=inf["fecha_efectiva"] or "", key=f"inf_fec_{doc_id}",
    )
    nom_val = st.text_input(
        "Razón social / nombre impreso", value=inf["nombre_efectivo"] or "", key=f"inf_nom_{doc_id}",
    )
    notas = st.text_area("Notas de revisión", key=f"inf_notas_{doc_id}", height=68)

    revisor = exigir_revisor()
    if not revisor:
        st.warning("Ingresá tu nombre en «Revisor» en la barra lateral para guardar decisiones.")

    b1, b2, b3 = st.columns(3)
    notas_limpias = _texto(notas) or None
    if b1.button("Confirmar informe", disabled=not revisor, key=f"inf_ok_{doc_id}", use_container_width=True):
        _guardar_con_feedback(
            ruta_str,
            SolicitudRevision(
                doc_id=doc_id, clave="informe", tipo_dato="informe", accion="confirmar",
                revisor=revisor, duracion_seg=_duracion(key_t), notas=notas_limpias,
            ),
            key_t,
        )
    if b2.button("Guardar corrección", disabled=not revisor, key=f"inf_fix_{doc_id}",
                 use_container_width=True):
        try:
            corr = ResolucionInforme(
                cuit=_texto(cuit_val) or None,
                fecha_publicacion=_texto(fecha_val) or None,
                nombre_impreso=_texto(nom_val) or None,
            )
            _guardar_con_feedback(
                ruta_str,
                SolicitudRevision(
                    doc_id=doc_id, clave="informe", tipo_dato="informe", accion="corregir",
                    revisor=revisor, correccion=corr, duracion_seg=_duracion(key_t),
                    notas=notas_limpias,
                ),
                key_t,
            )
        except Exception as error:
            st.error(str(error))
    if b3.button("Marcar no aplica", disabled=not revisor, key=f"inf_no_{doc_id}", use_container_width=True):
        _guardar_con_feedback(
            ruta_str,
            SolicitudRevision(
                doc_id=doc_id, clave="informe", tipo_dato="informe", accion="no_esta",
                revisor=revisor, duracion_seg=_duracion(key_t), notas=notas_limpias,
            ),
            key_t,
        )


def _tab_informes(ruta_str: str, ops: dict) -> None:
    f1, f2, f3, f4 = st.columns([1.4, 1.4, 1.2, 1])
    estados_inf = ["pendiente", "Todos", "confirmado", "corregido", "excluido"]
    estado = f1.selectbox("Estado", estados_inf, key="hi_est")
    senal = f2.selectbox("Señal", ["Todas", *ops["senales_informe"]], key="hi_sen")
    cal = f3.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="hi_cal")
    solo_conf = f4.checkbox("Solo conflictos", value=False, key="hi_conf")

    pag_key = "hi_pag"
    if pag_key not in st.session_state:
        st.session_state[pag_key] = 0
    pag = st.session_state[pag_key]
    informes = leer_informes(
        ruta_str, None if estado == "Todos" else estado, None if cal == "Todas" else cal,
        None, None if senal == "Todas" else senal, solo_conf, TAM_PAGINA, pag * TAM_PAGINA,
    )
    p1, p2, p3 = st.columns([1, 3, 1])
    if p1.button("Anterior", disabled=pag == 0, key="hi_prev"):
        st.session_state[pag_key] = max(0, pag - 1)
        st.rerun()
    p2.caption(f"Página {pag + 1} · {len(informes)} informe(s)")
    if p3.button("Siguiente", disabled=len(informes) < TAM_PAGINA, key="hi_next"):
        st.session_state[pag_key] = pag + 1
        st.rerun()

    if not informes:
        st.info("No hay informes pendientes con esos filtros.")
        return

    seq_inf = st.session_state.get("hi_seq", 0)
    sel = st.selectbox(
        "Seleccionar informe",
        range(len(informes)),
        format_func=lambda i: f"{informes[i]['doc_id']} · {', '.join(informes[i]['senales']) or 'ok'}",
        key=f"hi_sel_{seq_inf}",
    )
    inf = informes[sel]
    col_izq, col_der = st.columns([1.15, 1])
    with col_izq:
        _form_informe(ruta_str, inf)
        hist = leer_historial(ruta_str, inf["doc_id"], "informe")
        if hist:
            with st.expander("Historial de decisiones sobre el informe"):
                st.dataframe(hist, use_container_width=True, hide_index=True)
    with col_der:
        render_visor_informe(
            ruta_str, inf["doc_id"], inf["config_hash"], {"page": 1}, key_pref="vis_inf",
        )


def _campos_metrica(item: dict, prefill: dict | None, key_base: str) -> CorreccionMetrica | None:
    dato = item["dato"]
    corr_prev = item.get("campos_corregidos") or {}
    tipo = dato.get("kind", "currency")
    src = prefill or {}
    val_i = src.get("value") if prefill else (corr_prev.get("valor") or dato.get("value"))
    esc_i = src.get("scale") if prefill else (corr_prev.get("escala") or dato.get("scale"))
    mon_i = src.get("currency") if prefill else (corr_prev.get("moneda") or dato.get("currency"))
    cie_i = src.get("period_end") if prefill else (corr_prev.get("fecha_cierre") or dato.get("period_end"))
    mes_i = src.get("period_months") if prefill else (corr_prev.get("meses") or dato.get("period_months"))
    tp_i = src.get("period_type") if prefill else (corr_prev.get("tipo_periodo") or dato.get("period_type"))

    c1, c2, c3 = st.columns(3)
    val_txt = c1.text_input("Valor", value="" if val_i is None else str(val_i), key=f"{key_base}_v")
    escalas_opt = ["(sin escala)", "unidades", "miles", "millones", "miles_de_millones"]
    esc_idx = escalas_opt.index(esc_i) if esc_i in escalas_opt else 0
    escala_sel = c2.selectbox(
        "Escala", escalas_opt, index=esc_idx, disabled=tipo != "currency", key=f"{key_base}_esc",
    )
    mon_opt = ["(sin moneda)", "ARS", "USD"]
    mon_sel = c3.selectbox(
        "Moneda", mon_opt, index=mon_opt.index(mon_i) if mon_i in mon_opt else 0, key=f"{key_base}_mon",
    )

    p1, p2, p3 = st.columns(3)
    cierre_txt = p1.text_input("Cierre (YYYY-MM)", value=cie_i or "", key=f"{key_base}_cie")
    meses_num = p2.number_input(
        "Meses (0 = vacío)", min_value=0, max_value=12, value=int(mes_i or 0), key=f"{key_base}_mes",
    )
    tp_opt = ["(sin tipo)", "fiscal_year", "interim", "ltm"]
    tp_sel = p3.selectbox(
        "Tipo período", tp_opt, index=tp_opt.index(tp_i) if tp_i in tp_opt else 0, key=f"{key_base}_tp",
    )
    try:
        kwargs = {}
        val_limpio = _texto(val_txt)
        if val_limpio:
            kwargs["valor"] = Decimal(val_limpio.replace(",", "."))
        if tipo == "currency" and escala_sel != "(sin escala)":
            kwargs["escala"] = escala_sel
        if mon_sel != "(sin moneda)":
            kwargs["moneda"] = mon_sel
        cierre_limpio = _texto(cierre_txt)
        if cierre_limpio:
            kwargs["fecha_cierre"] = cierre_limpio
        if int(meses_num) > 0:
            kwargs["meses"] = int(meses_num)
        if tp_sel != "(sin tipo)":
            kwargs["tipo_periodo"] = tp_sel
        return CorreccionMetrica(**kwargs) if kwargs else None
    except Exception as error:
        st.caption(f"Validación pendiente: {error}")
        return None


def _campos_nota(item: dict, prefill: dict | None, key_base: str) -> CorreccionNota | None:
    dato = item["dato"]
    corr_prev = item.get("campos_corregidos") or {}
    src = prefill or {}
    nota_i = (src.get("rating") or "") if prefill else (corr_prev.get("nota") or dato.get("rating") or "")
    inst_i = (
        (src.get("instrument") or "")
        if prefill
        else (corr_prev.get("instrumento") or dato.get("instrument") or "")
    )
    persp_i = src.get("outlook") if prefill else (corr_prev.get("perspectiva") or dato.get("outlook"))
    acc_i = src.get("action") if prefill else (corr_prev.get("accion") or dato.get("action"))
    ti_i = (
        src.get("instrument_type") if prefill
        else (corr_prev.get("tipo_instrumento") or dato.get("instrument_type"))
    )
    am_i = (
        src.get("currency_scope") if prefill
        else (corr_prev.get("alcance_moneda") or dato.get("currency_scope"))
    )

    c1, c2 = st.columns(2)
    nota_txt = c1.text_input("Nota", value=nota_i or "", key=f"{key_base}_n")
    inst_txt = c2.text_input("Instrumento", value=inst_i or "", key=f"{key_base}_inst")
    p1, p2 = st.columns(2)
    persp_opt = ["(ninguna)", "estable", "positiva", "negativa", "en_desarrollo"]
    persp_idx = persp_opt.index(persp_i) if persp_i in persp_opt else 0
    persp_sel = p1.selectbox("Perspectiva", persp_opt, index=persp_idx, key=f"{key_base}_pe")
    acc_opt = ["not_stated", "assigned", "affirmed", "upgraded", "downgraded", "withdrawn"]
    acc_idx = acc_opt.index(acc_i) if acc_i in acc_opt else 0
    acc_sel = p2.selectbox("Acción", acc_opt, index=acc_idx, key=f"{key_base}_ac")
    t1, t2 = st.columns(2)
    ti_opt = ["(sin tipo)", "issuer_long_term", "issuer_short_term", "debt_instrument", "equity", "other"]
    ti_idx = ti_opt.index(ti_i) if ti_i in ti_opt else 0
    ti_sel = t1.selectbox("Tipo instrumento", ti_opt, index=ti_idx, key=f"{key_base}_ti")
    am_opt = ["unspecified", "local", "foreign"]
    am_idx = am_opt.index(am_i) if am_i in am_opt else 0
    am_sel = t2.selectbox("Alcance moneda", am_opt, index=am_idx, key=f"{key_base}_am")

    nota_limpia = _texto(nota_txt)
    inst_limpio = _texto(inst_txt)
    if nota_limpia:
        tab_esc = escalas.cargar()
        escala_ok = any(
            escalas.normalizar(nota_limpia) in {escalas.normalizar(s) for s in v.orden}
            for e in tab_esc.values() for v in e.versiones
        )
        if not escala_ok:
            st.caption("Aviso: esta nota no figura tal cual en `config/sistema/escalas.yaml`.")
    try:
        kwargs = {"accion": acc_sel, "alcance_moneda": am_sel}
        if nota_limpia:
            kwargs["nota"] = nota_limpia
        if inst_limpio:
            kwargs["instrumento"] = inst_limpio
        if persp_sel != "(ninguna)":
            kwargs["perspectiva"] = persp_sel
        if ti_sel != "(sin tipo)":
            kwargs["tipo_instrumento"] = ti_sel
        return CorreccionNota(**kwargs)
    except Exception as error:
        st.caption(f"Validación pendiente: {error}")
        return None


def _campos_factor(item: dict, key_base: str) -> CorreccionFactor | None:
    dato = item["dato"]
    corr_prev = item.get("campos_corregidos") or {}
    c1, c2, c3 = st.columns(3)
    tipos = ["rating_driver", "upgrade_trigger", "downgrade_trigger"]
    cats = list(catalog.FACTOR_CATEGORIES)
    pols = ["positive", "negative", "mixed"]
    t_i = corr_prev.get("tipo") or dato.get("kind")
    c_i = corr_prev.get("categoria") or dato.get("category")
    p_i = corr_prev.get("polaridad") or dato.get("polarity")
    tipo_sel = c1.selectbox(
        "Tipo", tipos, index=tipos.index(t_i) if t_i in tipos else 0, key=f"{key_base}_ft",
    )
    cat_sel = c2.selectbox(
        "Categoría", cats, index=cats.index(c_i) if c_i in cats else 0, key=f"{key_base}_fc",
    )
    pol_sel = c3.selectbox(
        "Polaridad", pols, index=pols.index(p_i) if p_i in pols else 0, key=f"{key_base}_fp",
    )
    enun = st.text_area(
        "Enunciado", value=corr_prev.get("enunciado") or dato.get("statement") or "", key=f"{key_base}_fe",
    )
    try:
        return CorreccionFactor(
            tipo=tipo_sel, categoria=cat_sel, polaridad=pol_sel, enunciado=_texto(enun),
        )
    except Exception as error:
        st.caption(f"Validación pendiente: {error}")
        return None


def _form_dato(ruta_str: str, item: dict) -> None:
    doc_id, clave, tipo_dato = item["doc_id"], item["clave"], item["tipo_dato"]
    key_t = f"t_dat_{doc_id}_{clave}"
    _duracion(key_t)
    senales_txt = ", ".join(f"`{s}`" for s in item["senales"]) or "Ninguna"
    st.markdown(f"**Clave:** `{clave}`")
    st.markdown(f"**Señales:** {senales_txt} · **Conflicto:** `{bool(item['conflicto'])}`")
    dato = item["dato"]
    if tipo_dato == "metrica":
        st.caption(
            f"Rótulo: **{dato.get('label_original')}** · Literal: `{dato.get('value_raw')}` · "
            f"Período: `{dato.get('period_raw')}`"
        )
    elif tipo_dato == "nota":
        st.caption(f"Instrumento: **{dato.get('instrument') or '—'}** · Nota: `{dato.get('rating')}`")

    prefill = None
    if item["es_repetida"]:
        st.markdown("**Candidatos en conflicto (`clave_repetida`):**")
        cands = item["candidatos"]
        filas_cand = [
            {
                "N°": i + 1, "Ruta": c["ruta"], "Pág.": c["pagina"], "Método": c["metodo_extraccion"],
                "Valor/Nota": c["dato"].get("value") if tipo_dato == "metrica" else c["dato"].get("rating"),
                "Literal": c["dato"].get("value_raw") or c["dato"].get("outlook"),
                "Escala/Inst.": c["dato"].get("scale") or c["dato"].get("instrument"),
            }
            for i, c in enumerate(cands)
        ]
        st.dataframe(pd.DataFrame(filas_cand), use_container_width=True, hide_index=True)
        idx_cand = st.radio(
            "Elegir candidato base",
            range(len(cands)),
            format_func=lambda i: f"Candidato {i + 1} ({cands[i]['ruta']}, p. {cands[i]['pagina']})",
            horizontal=True,
            key=f"cand_{doc_id}_{clave}",
        )
        prefill = cands[idx_cand]["dato"]

    key_base = f"frm_{doc_id}_{clave}"
    if tipo_dato == "metrica":
        corr = _campos_metrica(item, prefill, key_base)
    elif tipo_dato == "nota":
        corr = _campos_nota(item, prefill, key_base)
    else:
        corr = _campos_factor(item, key_base)

    notas = st.text_area("Notas", key=f"{key_base}_notas", height=68)
    revisor = exigir_revisor()
    if not revisor:
        st.warning("Ingresá tu nombre en «Revisor» en la barra lateral para guardar decisiones.")

    notas_limpias = _texto(notas) or None
    dur = _duracion(key_t)
    if item["es_repetida"]:
        b1, b2 = st.columns(2)
        if b1.button("Resolver duplicado", disabled=not revisor or corr is None,
                     key=f"{key_base}_dup", use_container_width=True):
            _guardar_con_feedback(
                ruta_str,
                SolicitudRevision(
                    doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="resolver_duplicado",
                    revisor=revisor, correccion=corr, duracion_seg=dur, notas=notas_limpias,
                ),
                key_t,
            )
        if b2.button("No está en el informe", disabled=not revisor,
                     key=f"{key_base}_no", use_container_width=True):
            _guardar_con_feedback(
                ruta_str,
                SolicitudRevision(
                    doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="no_esta",
                    revisor=revisor, duracion_seg=dur, notas=notas_limpias,
                ),
                key_t,
            )
        return

    b1, b2, b3 = st.columns(3)
    if b1.button("Confirmar", disabled=not revisor, key=f"{key_base}_ok", use_container_width=True):
        _guardar_con_feedback(
            ruta_str,
            SolicitudRevision(
                doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="confirmar",
                revisor=revisor, duracion_seg=dur, notas=notas_limpias,
            ),
            key_t,
        )
    if b2.button("Guardar corrección", disabled=not revisor or corr is None,
                 key=f"{key_base}_fix", use_container_width=True):
        _guardar_con_feedback(
            ruta_str,
            SolicitudRevision(
                doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="corregir",
                revisor=revisor, correccion=corr, duracion_seg=dur, notas=notas_limpias,
            ),
            key_t,
        )
    if b3.button("No está", disabled=not revisor, key=f"{key_base}_no", use_container_width=True):
        _guardar_con_feedback(
            ruta_str,
            SolicitudRevision(
                doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="no_esta",
                revisor=revisor, duracion_seg=dur, notas=notas_limpias,
            ),
            key_t,
        )


def _tab_datos(ruta_str: str, ops: dict) -> None:
    f1, f2, f3, f4 = st.columns([1.2, 1.4, 1.3, 1.5])
    tipo = f1.selectbox("Tipo de dato", ["Todos", "metrica", "nota", "factor"], key="hd_tipo")
    senal = f2.selectbox("Señal", ["Todas", *ops["senales_datos"]], key="hd_sen")
    cal = f3.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="hd_cal")
    doc_pref = st.session_state.get("hitl_doc_filtro", "")
    doc_txt = f4.text_input("Filtrar por doc_id exacto", value=doc_pref, key="hd_doc")
    st.session_state["hitl_doc_filtro"] = doc_txt

    c1, c2, _ = st.columns([1.2, 1.2, 2])
    solo_sr = c1.checkbox("Solo sin resolver", value=True, key="hd_sr")
    solo_conf = c2.checkbox("Solo conflictos", value=False, key="hd_conf")

    doc_f = _texto(doc_txt) or None
    tipo_f = None if tipo == "Todos" else tipo
    senal_f = None if senal == "Todas" else senal
    cal_f = None if cal == "Todas" else cal

    total = contar_pendientes_ui(ruta_str, doc_f, tipo_f, senal_f, cal_f, None, solo_sr, solo_conf)
    if "hd_pag" not in st.session_state:
        st.session_state["hd_pag"] = 0
    max_pag = max(0, (total - 1) // TAM_PAGINA)
    if st.session_state["hd_pag"] > max_pag:
        st.session_state["hd_pag"] = 0
    pag = st.session_state["hd_pag"]

    p1, p2, p3 = st.columns([1, 3, 1])
    if p1.button("Anterior", disabled=pag == 0, key="hd_prev"):
        st.session_state["hd_pag"] = max(0, pag - 1)
        st.rerun()
    p2.caption(f"Total en cola: **{total}** · Página {pag + 1} de {max_pag + 1}")
    if p3.button("Siguiente", disabled=pag >= max_pag, key="hd_next"):
        st.session_state["hd_pag"] = pag + 1
        st.rerun()

    items = leer_pendientes(
        ruta_str, doc_f, tipo_f, senal_f, cal_f, None, solo_sr, solo_conf, TAM_PAGINA, pag * TAM_PAGINA,
    )
    if not items:
        st.info("No hay datos pendientes con los filtros actuales.")
        return

    seq_dat = st.session_state.get("hd_seq", 0)
    sel = st.selectbox(
        "Seleccionar ítem",
        range(len(items)),
        format_func=lambda i: (
            f"{items[i]['doc_id']} · {items[i]['tipo_dato']} · "
            f"{items[i]['dato'].get('metric') or items[i]['dato'].get('rating') or items[i]['clave']} "
            f"({', '.join(items[i]['senales']) or 'informe pend.'})"
        ),
        key=f"hd_sel_{seq_dat}",
    )
    item = items[sel]
    ev_list = item["dato"].get("evidence") or []
    ev0 = ev_list[0] if ev_list else {"page": item["pagina"], "bloque_ref": item["bloque_ref"]}

    col_izq, col_der = st.columns([1.15, 1])
    with col_izq:
        _form_dato(ruta_str, item)
        hist = leer_historial(ruta_str, item["doc_id"], item["clave"])
        if hist:
            with st.expander("Historial de decisiones sobre este dato"):
                st.dataframe(hist, use_container_width=True, hide_index=True)
    with col_der:
        render_visor_informe(
            ruta_str, item["doc_id"], item.get("config_hash"), ev0, key_pref="vis_dat",
        )


def render(ruta_str: str) -> None:
    """Dibuja la Bandeja HITL."""
    st.title("Bandeja de revisión humana (HITL)")
    ops = leer_opciones(ruta_str)
    tab_inf, tab_dat = st.tabs(["Informes pendientes / conflictos", "Datos pendientes / duplicados"])
    with tab_inf:
        _tab_informes(ruta_str, ops)
    with tab_dat:
        _tab_datos(ruta_str, ops)
