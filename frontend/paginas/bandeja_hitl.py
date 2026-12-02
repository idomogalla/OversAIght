"""Bandeja HITL: resolución de informes pendientes, datos con señales, duplicados y conflictos."""
import time

import streamlit as st
from componentes.estado import (
    contar_pendientes_ui,
    contar_reauditoria_ui,
    exigir_revisor,
    guardar_revision,
    leer_historial,
    leer_informes,
    leer_opciones,
    leer_pendientes,
    leer_reauditoria,
)
from componentes.formularios import campos_factor, campos_metrica, campos_nota, elegir_candidato
from componentes.visor_texto import render_visor_informe

from oversaight.confianza import formatear_bandeja
from oversaight.revision import ResolucionInforme, SolicitudRevision

TAM_PAGINA = 25


def _duracion(key_inicio: str) -> int:
    ahora = time.monotonic()
    inicio = st.session_state.setdefault(key_inicio, ahora)
    return max(0, round(ahora - inicio))


def _texto(valor: str | None) -> str:
    return (valor or "").strip()


def _guardar(ruta_str: str, solicitud: SolicitudRevision, key_inicio: str) -> None:
    try:
        guardar_revision(ruta_str, solicitud)
        st.session_state.pop(key_inicio, None)
        st.session_state["hi_seq"] = st.session_state.get("hi_seq", 0) + 1
        st.session_state["hd_seq"] = st.session_state.get("hd_seq", 0) + 1
        st.session_state["ra_seq"] = st.session_state.get("ra_seq", 0) + 1
        st.success(f"Revisión guardada ({solicitud.accion}) para `{solicitud.clave}`.")
        st.rerun()
    except Exception as error:
        st.error(f"No se pudo guardar: {error}")


def _form_informe(ruta_str: str, inf: dict) -> None:
    doc_id = inf["doc_id"]
    key_t = f"t_inf_{doc_id}"
    _duracion(key_t)
    mins = round((inf.get("duracion_total_seg") or 0) / 60, 1)
    st.markdown(f"**Estado:** `{inf['estado_efectivo']}` · **Conflicto:** `{bool(inf['conflicto'])}` · "
                f"**Revisión:** {mins} min")
    st.markdown(f"**Señales:** {', '.join(f'`{s}`' for s in inf['senales']) or 'Ninguna'}")
    st.caption(f"Calificadora: {inf['calificadora'] or '—'} · Fecha impresa: {inf['fecha_impresa'] or '—'} · "
               f"Fecha efectiva: {inf['fecha_efectiva'] or '—'}")

    cuit_i, fec_i = inf["cuit_efectivo"] or "", inf["fecha_efectiva"] or ""
    nom_i, tipo_i = inf["nombre_efectivo"] or "", inf.get("tipo_efectivo") or inf.get("tipo") or ""
    c1, c2 = st.columns(2)
    cuit_v = c1.text_input("CUIT (11 dígitos)", value=cuit_i, key=f"inf_cuit_{doc_id}")
    fecha_v = c2.text_input("Fecha publicación (YYYY-MM-DD)", value=fec_i, key=f"inf_fec_{doc_id}")
    d1, d2 = st.columns(2)
    nom_v = d1.text_input("Razón social / emisor", value=nom_i, key=f"inf_nom_{doc_id}")
    tipo_v = d2.text_input("Tipo de informe", value=tipo_i, key=f"inf_tipo_{doc_id}")
    notas = _texto(st.text_area("Notas de revisión", key=f"inf_notas_{doc_id}", height=68)) or None

    revisor = exigir_revisor()
    if not revisor:
        st.warning("Ingresá tu nombre en «Revisor» en la barra lateral para guardar decisiones.")

    cambios = {k: v for k, v, o in (
        ("cuit", _texto(cuit_v) or None, _texto(cuit_i) or None),
        ("fecha_publicacion", _texto(fecha_v) or None, _texto(fec_i) or None),
        ("nombre_impreso", _texto(nom_v) or None, _texto(nom_i) or None),
        ("tipo_informe", _texto(tipo_v) or None, _texto(tipo_i) or None),
    ) if v is not None and v != o}
    b1, b2, b3 = st.columns(3)
    if b1.button("Confirmar informe", disabled=not revisor, key=f"inf_ok_{doc_id}", use_container_width=True):
        _guardar(ruta_str, SolicitudRevision(
            doc_id=doc_id, clave="informe", tipo_dato="informe", accion="confirmar",
            revisor=revisor, duracion_seg=_duracion(key_t), notas=notas,
        ), key_t)
    if b2.button("Guardar corrección", disabled=not revisor or not cambios, key=f"inf_fix_{doc_id}",
                 use_container_width=True):
        try:
            _guardar(ruta_str, SolicitudRevision(
                doc_id=doc_id, clave="informe", tipo_dato="informe", accion="corregir", revisor=revisor,
                correccion=ResolucionInforme(**cambios), duracion_seg=_duracion(key_t), notas=notas,
            ), key_t)
        except Exception as error:
            st.error(str(error))
    if b3.button("Marcar no aplica", disabled=not revisor, key=f"inf_no_{doc_id}", use_container_width=True):
        _guardar(ruta_str, SolicitudRevision(
            doc_id=doc_id, clave="informe", tipo_dato="informe", accion="no_esta",
            revisor=revisor, duracion_seg=_duracion(key_t), notas=notas,
        ), key_t)


def _paginar(key: str, etiqueta: str, hay_mas: bool) -> int:
    pag = st.session_state.setdefault(key, 0)
    p1, p2, p3 = st.columns([1, 3, 1])
    if p1.button("Anterior", disabled=pag == 0, key=f"{key}_prev"):
        st.session_state[key] = max(0, pag - 1)
        st.rerun()
    p2.caption(etiqueta)
    if p3.button("Siguiente", disabled=not hay_mas, key=f"{key}_next"):
        st.session_state[key] = pag + 1
        st.rerun()
    return pag


def _tab_informes(ruta_str: str, ops: dict) -> None:
    f1, f2, f3, f4 = st.columns([1.4, 1.4, 1.2, 1])
    estado = f1.selectbox("Estado", ["pendiente", "Todos", "confirmado", "corregido", "excluido"],
                          key="hi_est")
    senal = f2.selectbox("Señal", ["Todas", *ops["senales_informe"]], key="hi_sen")
    cal = f3.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="hi_cal")
    solo_conf = f4.checkbox("Solo conflictos", value=False, key="hi_conf")

    pag = st.session_state.setdefault("hi_pag", 0)
    informes = leer_informes(
        ruta_str, None if estado == "Todos" else estado, None if cal == "Todas" else cal,
        None, None if senal == "Todas" else senal, solo_conf, TAM_PAGINA, pag * TAM_PAGINA,
    )
    _paginar("hi_pag", f"Página {pag + 1} · {len(informes)} informe(s)", len(informes) >= TAM_PAGINA)
    if not informes:
        st.info("No hay informes pendientes con esos filtros.")
        return

    sel = st.selectbox(
        "Seleccionar informe", range(len(informes)),
        format_func=lambda i: f"{informes[i]['doc_id']} · {', '.join(informes[i]['senales']) or 'ok'}",
        key=f"hi_sel_{st.session_state.get('hi_seq', 0)}",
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
        render_visor_informe(ruta_str, inf["doc_id"], inf["config_hash"], {"page": 1}, key_pref="vis_inf")


def _botones_dato(
    ruta_str: str, item: dict, corr, notas: str | None, key_t: str,
    ronda: int = 1, key_pref: str = "",
) -> None:
    doc_id, clave, tipo_dato = item["doc_id"], item["clave"], item["tipo_dato"]
    key_base = f"frm_{key_pref}{doc_id}_{clave}"
    revisor = exigir_revisor()
    if not revisor:
        st.warning("Ingresá tu nombre en «Revisor» en la barra lateral para guardar decisiones.")
    dur = _duracion(key_t)
    if item["es_repetida"]:
        b1, b2 = st.columns(2)
        if b1.button("Resolver duplicado", disabled=not revisor or corr is None, key=f"{key_base}_dup",
                     use_container_width=True):
            _guardar(ruta_str, SolicitudRevision(
                doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="resolver_duplicado",
                revisor=revisor, ronda=ronda, correccion=corr, duracion_seg=dur, notas=notas,
            ), key_t)
        if b2.button("No está en el informe", disabled=not revisor, key=f"{key_base}_no",
                     use_container_width=True):
            _guardar(ruta_str, SolicitudRevision(
                doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="no_esta",
                revisor=revisor, ronda=ronda, duracion_seg=dur, notas=notas,
            ), key_t)
        return
    b1, b2, b3 = st.columns(3)
    # Un `null` no tiene valor que confirmar: se corrige con página y cita o se marca «No está».
    if b1.button("Confirmar", disabled=not revisor or item["es_null"], key=f"{key_base}_ok",
                 use_container_width=True):
        _guardar(ruta_str, SolicitudRevision(
            doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="confirmar",
            revisor=revisor, ronda=ronda, duracion_seg=dur, notas=notas,
        ), key_t)
    if b2.button("Guardar corrección", disabled=not revisor or corr is None, key=f"{key_base}_fix",
                 use_container_width=True):
        _guardar(ruta_str, SolicitudRevision(
            doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="corregir",
            revisor=revisor, ronda=ronda, correccion=corr, duracion_seg=dur, notas=notas,
        ), key_t)
    if b3.button("No está", disabled=not revisor, key=f"{key_base}_no", use_container_width=True):
        _guardar(ruta_str, SolicitudRevision(
            doc_id=doc_id, clave=clave, tipo_dato=tipo_dato, accion="no_esta",
            revisor=revisor, ronda=ronda, duracion_seg=dur, notas=notas,
        ), key_t)


def _form_dato(ruta_str: str, item: dict, ronda: int = 1, key_pref: str = "") -> None:
    doc_id, clave, tipo_dato = item["doc_id"], item["clave"], item["tipo_dato"]
    key_t = f"t_dat_{key_pref}{doc_id}_{clave}"
    _duracion(key_t)
    senales = ", ".join(f"`{s}`" for s in item["senales"]) or "Ninguna"
    st.markdown(f"**Clave:** `{clave}` · **Señales:** {senales} · **Conflicto:** `{bool(item['conflicto'])}`")
    renglon_conf, no_cand = formatear_bandeja(item.get("confianza") or {}, item.get("cerrado_candidato"))
    st.markdown(f"**Señales de confianza:** {renglon_conf}")
    if no_cand:
        st.markdown(f"**No se cierra solo:** {no_cand}")
    dato = item["dato"]
    if item["es_null"]:
        st.caption(f"Sin dato en el informe para **{dato.get('campo')}**: si figura, corregilo con página "
                   "y cita.")
    elif tipo_dato == "metrica":
        st.caption(f"Rótulo: **{dato.get('label_original')}** · Literal: `{dato.get('value_raw')}` · "
                   f"Período: `{dato.get('period_raw')}`")
        if item.get("revisor") == "calculadora" and item.get("campos_corregidos"):
            recalculado = item["campos_corregidos"].get("valor_literal")
            st.warning(f"Valor recalculado: **{recalculado}** (cambió un dato del que sale). Confirmar "
                       "aprueba el recalculado.")
    elif tipo_dato == "nota":
        st.caption(f"Instrumento: **{dato.get('instrument') or '—'}** · Nota: `{dato.get('rating')}`")

    key_base = f"frm_{key_pref}{doc_id}_{clave}"
    prefill = elegir_candidato(item, key_base)
    corr = {"metrica": campos_metrica, "nota": campos_nota, "factor": campos_factor}[tipo_dato](
        item, prefill, key_base,
    )
    notas = _texto(st.text_area("Notas", key=f"{key_base}_notas", height=68)) or None
    _botones_dato(ruta_str, item, corr, notas, key_t, ronda=ronda, key_pref=key_pref)


def _tab_datos(ruta_str: str, ops: dict) -> None:
    f1, f2, f3, f4 = st.columns([1.2, 1.4, 1.3, 1.5])
    tipo = f1.selectbox("Tipo de dato", ["Todos", "metrica", "nota", "factor"], key="hd_tipo")
    senal = f2.selectbox("Señal", ["Todas", *ops["senales_datos"]], key="hd_sen")
    cal = f3.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="hd_cal")
    doc_txt = f4.text_input("Filtrar por doc_id exacto", value=st.session_state.get("hitl_doc_filtro", ""),
                            key="hd_doc")
    st.session_state["hitl_doc_filtro"] = doc_txt
    c1, c2, _ = st.columns([1.2, 1.2, 2])
    solo_sr = c1.checkbox("Solo sin resolver", value=True, key="hd_sr")
    solo_conf = c2.checkbox("Solo conflictos", value=False, key="hd_conf")

    doc_f, tipo_f = _texto(doc_txt) or None, None if tipo == "Todos" else tipo
    senal_f, cal_f = None if senal == "Todas" else senal, None if cal == "Todas" else cal
    total = contar_pendientes_ui(ruta_str, doc_f, tipo_f, senal_f, cal_f, None, solo_sr, solo_conf)
    max_pag = max(0, (total - 1) // TAM_PAGINA)
    pag = st.session_state.get("hd_pag", 0)
    if pag > max_pag:
        pag = st.session_state["hd_pag"] = 0
    _paginar("hd_pag", f"Total en cola: **{total}** · Página {pag + 1} de {max_pag + 1}", pag < max_pag)

    items = leer_pendientes(ruta_str, doc_f, tipo_f, senal_f, cal_f, None, solo_sr, solo_conf,
                            TAM_PAGINA, pag * TAM_PAGINA)
    if not items:
        st.info("No hay datos pendientes con los filtros actuales.")
        return

    sel = st.selectbox(
        "Seleccionar ítem", range(len(items)),
        format_func=lambda i: (f"{items[i]['doc_id']} · {items[i]['tipo_dato']} · "
                               f"{items[i]['dato'].get('metric') or items[i]['clave']} "
                               f"({', '.join(items[i]['senales']) or 'informe pend.'})"),
        key=f"hd_sel_{st.session_state.get('hd_seq', 0)}",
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
        render_visor_informe(ruta_str, item["doc_id"], item.get("config_hash"), ev0, key_pref="vis_dat")


def _tab_reauditoria(ruta_str: str, ops: dict) -> None:
    f1, f2, f3 = st.columns([1.2, 1.3, 1.8])
    tipo = f1.selectbox("Tipo de dato", ["Todos", "metrica", "nota", "factor"], key="ra_tipo")
    cal = f2.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="ra_cal")
    doc_txt = f3.text_input("Filtrar por doc_id exacto", key="ra_doc")

    doc_f, tipo_f = _texto(doc_txt) or None, None if tipo == "Todos" else tipo
    cal_f = None if cal == "Todas" else cal
    total = contar_reauditoria_ui(ruta_str, doc_f, tipo_f, cal_f)
    max_pag = max(0, (total - 1) // TAM_PAGINA)
    pag = st.session_state.get("ra_pag", 0)
    if pag > max_pag:
        pag = st.session_state["ra_pag"] = 0
    _paginar(
        "ra_pag",
        f"Total para re-auditar: **{total}** · Página {pag + 1} de {max_pag + 1}",
        pag < max_pag,
    )

    items = leer_reauditoria(ruta_str, doc_f, tipo_f, cal_f, exigir_revisor(), TAM_PAGINA, pag * TAM_PAGINA)
    if not items:
        st.info("No hay datos sorteados para re-auditoría con esos filtros.")
        return

    sel = st.selectbox(
        "Seleccionar ítem a re-auditar", range(len(items)),
        format_func=lambda i: (f"{items[i]['doc_id']} · {items[i]['tipo_dato']} · "
                               f"{items[i]['dato'].get('metric') or items[i]['clave']}"),
        key=f"ra_sel_{st.session_state.get('ra_seq', 0)}",
    )
    item = items[sel]
    ev_list = item["dato"].get("evidence") or []
    ev0 = ev_list[0] if ev_list else {"page": item["pagina"], "bloque_ref": item["bloque_ref"]}
    col_izq, col_der = st.columns([1.15, 1])
    with col_izq:
        if item.get("mismo_revisor"):
            st.warning(
                "Este dato ya fue revisado con el mismo nombre de revisor en primera ronda; "
                "podés guardarlo igual (medirá consistencia intra-revisor)."
            )
        _form_dato(ruta_str, item, ronda=2, key_pref="ra_")
    with col_der:
        render_visor_informe(ruta_str, item["doc_id"], item.get("config_hash"), ev0, key_pref="vis_ra")


def render(ruta_str: str) -> None:
    """Dibuja la Bandeja HITL."""
    st.title("Bandeja de revisión humana (HITL)")
    ops = leer_opciones(ruta_str)
    tab_inf, tab_dat, tab_ra = st.tabs([
        "Informes pendientes / conflictos",
        "Datos pendientes / duplicados",
        "Re-auditoría a ciegas",
    ])
    with tab_inf:
        _tab_informes(ruta_str, ops)
    with tab_dat:
        _tab_datos(ruta_str, ops)
    with tab_ra:
        _tab_reauditoria(ruta_str, ops)
