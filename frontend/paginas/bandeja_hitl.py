"""Bandeja HITL: informes pendientes y datos que el router mandó a revisión. Cada revisión es una versión
nueva del dato."""
import time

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
from componentes.formularios import campos_factor, campos_metrica, campos_nota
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
        st.success(f"Revisión guardada ({solicitud.accion}).")
        st.rerun()
    except Exception as error:
        st.error(f"No se pudo guardar: {error}")


def _avisar_sin_revisor(revisor: str | None) -> None:
    if not revisor:
        st.warning("Ingresá tu nombre en «Revisor» en la barra lateral para guardar decisiones.")


def _form_informe(ruta_str: str, inf: dict) -> None:
    doc_id = inf["doc_id"]
    key_t = f"t_inf_{doc_id}"
    _duracion(key_t)
    st.markdown(f"**Señales:** {', '.join(f'`{s}`' for s in inf['senales']) or 'Ninguna'} · "
                f"**Datos que esperan:** {inf['datos_pendientes']}")
    st.caption(f"Calificadora: {inf['calificadora'] or '—'} · Fecha impresa: {inf['fecha_impresa'] or '—'} · "
               f"Fecha del catálogo: {inf['fecha_publicacion'] or '—'}")
    cuit_i, fec_i = inf["cuit"] or "", inf["fecha_publicacion"] or ""
    nom_i = inf["nombre"] or inf["razon_social"] or ""
    c1, c2, c3 = st.columns(3)
    cuit_v = c1.text_input("CUIT (11 dígitos)", value=cuit_i, key=f"inf_cuit_{doc_id}")
    fecha_v = c2.text_input("Fecha de publicación (YYYY-MM-DD)", value=fec_i, key=f"inf_fec_{doc_id}")
    nom_v = c3.text_input("Razón social / emisor", value=nom_i, key=f"inf_nom_{doc_id}")
    notas = _texto(st.text_area("Notas de revisión", key=f"inf_notas_{doc_id}", height=68)) or None
    revisor = exigir_revisor()
    _avisar_sin_revisor(revisor)
    cambios = {k: v for k, v, o in (
        ("cuit", _texto(cuit_v) or None, _texto(cuit_i) or None),
        ("fecha_publicacion", _texto(fecha_v) or None, _texto(fec_i) or None),
        ("nombre_impreso", _texto(nom_v) or None, _texto(nom_i) or None),
    ) if v is not None and v != o}
    comun = {"doc_id": doc_id, "tipo_dato": "informe", "revisor": revisor, "notas": notas}
    b1, b2 = st.columns(2)
    if b1.button("Confirmar el catálogo", disabled=not revisor, key=f"inf_ok_{doc_id}", width="stretch"):
        solicitud = SolicitudRevision(**comun, accion="confirmar", duracion_seg=_duracion(key_t))
        _guardar(ruta_str, solicitud, key_t)
    if b2.button("Guardar corrección", disabled=not revisor or not cambios, key=f"inf_fix_{doc_id}",
                 width="stretch"):
        try:
            solicitud = SolicitudRevision(**comun, accion="corregir", correccion=ResolucionInforme(**cambios),
                                          duracion_seg=_duracion(key_t))
            _guardar(ruta_str, solicitud, key_t)
        except Exception as error:
            st.error(str(error))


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
    f1, f2 = st.columns(2)
    senal = f1.selectbox("Señal", ["Todas", *ops["senales_informe"]], key="hi_sen")
    cal = f2.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="hi_cal")
    pag = st.session_state.setdefault("hi_pag", 0)
    informes = leer_informes(ruta_str, "pendiente", None if cal == "Todas" else cal, None,
                             None if senal == "Todas" else senal, TAM_PAGINA, pag * TAM_PAGINA)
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
    with col_der:
        render_visor_informe(ruta_str, inf["doc_id"], inf["config_hash"], {"page": 1}, key_pref="vis_inf")


def _botones_dato(ruta_str: str, item: dict, corr, notas: str | None, key_t: str) -> None:
    revisor = exigir_revisor()
    _avisar_sin_revisor(revisor)
    comun = {"doc_id": item["doc_id"], "tipo_dato": item["tipo_dato"], "dato_id": item["dato_id"],
             "revisor": revisor, "duracion_seg": _duracion(key_t), "notas": notas}
    key_base = f"frm_{item['dato_id']}"
    b1, b2, b3 = st.columns(3)
    # Un `null` no tiene valor que confirmar: se corrige con página y cita o se marca «No está».
    if b1.button("Confirmar", disabled=not revisor or item["es_null"], key=f"{key_base}_ok", width="stretch"):
        _guardar(ruta_str, SolicitudRevision(**comun, accion="confirmar"), key_t)
    if b2.button("Guardar corrección", disabled=not revisor or corr is None, key=f"{key_base}_fix",
                 width="stretch"):
        _guardar(ruta_str, SolicitudRevision(**comun, accion="corregir", correccion=corr), key_t)
    if b3.button("No está", disabled=not revisor, key=f"{key_base}_no", width="stretch"):
        _guardar(ruta_str, SolicitudRevision(**comun, accion="no_esta"), key_t)


def _form_dato(ruta_str: str, item: dict) -> None:
    tipo_dato, dato = item["tipo_dato"], item["dato"]
    key_t = f"t_dat_{item['dato_id']}"
    _duracion(key_t)
    senales = ", ".join(f"`{s}`" for s in item["senales"]) or "Ninguna"
    st.markdown(f"**Motivo:** `{item['motivo']}` · **Señales:** {senales}")
    renglon_conf, no_cand = formatear_bandeja(item.get("confianza") or {}, item.get("cerrado_candidato"))
    st.markdown(f"**Señales de confianza:** {renglon_conf}")
    if no_cand:
        st.markdown(f"**No se cierra solo:** {no_cand}")
    if item["motivo"] == "duplicado":
        st.caption("La misma cifra se leyó dos veces con valores distintos: confirmá la correcta y marcá "
                   "«No está» la otra.")
    if item["es_null"]:
        st.caption(f"Sin dato en el informe para **{dato.get('campo')}**: si figura, corregilo con página "
                   "y cita.")
    elif tipo_dato == "metrica":
        st.caption(f"Rótulo: **{dato.get('label_original')}** · Literal: `{dato.get('value_raw')}` · "
                   f"Período: `{dato.get('period_raw')}`")
        if item.get("autor") == "calculadora":
            st.warning(f"Valor recalculado: **{dato.get('value_raw')}** (cambió un dato del que sale).")
    elif tipo_dato == "nota":
        st.caption(f"Instrumento: **{dato.get('instrument') or '—'}** · Nota: `{dato.get('rating')}`")
    key_base = f"frm_{item['dato_id']}"
    formulario = {"metrica": campos_metrica, "nota": campos_nota, "factor": campos_factor}[tipo_dato]
    corr = formulario(item, key_base)
    notas = _texto(st.text_area("Notas", key=f"{key_base}_notas", height=68)) or None
    _botones_dato(ruta_str, item, corr, notas, key_t)


def _etiqueta(item: dict) -> str:
    dato = item["dato"]
    nombre = dato.get("metric") or dato.get("rating") or dato.get("statement") or dato.get("campo") or "—"
    return f"{item['doc_id']} · {item['tipo_dato']} · {str(nombre)[:60]} ({item['motivo']})"


def _tab_datos(ruta_str: str, ops: dict) -> None:
    f1, f2, f3, f4, f5 = st.columns([1.1, 1.3, 1.3, 1.3, 1.5])
    tipo = f1.selectbox("Tipo de dato", ["Todos", "metrica", "nota", "factor"], key="hd_tipo")
    motivo = f2.selectbox("Motivo", ["Todos", *ops["motivos"]], key="hd_mot")
    senal = f3.selectbox("Señal", ["Todas", *ops["senales_datos"]], key="hd_sen")
    cal = f4.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="hd_cal")
    doc_txt = f5.text_input("Filtrar por doc_id exacto", value=st.session_state.get("hitl_doc_filtro", ""),
                            key="hd_doc")
    st.session_state["hitl_doc_filtro"] = doc_txt
    filtros = (_texto(doc_txt) or None, None if tipo == "Todos" else tipo,
               None if motivo == "Todos" else motivo, None if senal == "Todas" else senal,
               None if cal == "Todas" else cal)
    total = contar_pendientes_ui(ruta_str, *filtros)
    max_pag = max(0, (total - 1) // TAM_PAGINA)
    pag = st.session_state.get("hd_pag", 0)
    if pag > max_pag:
        pag = st.session_state["hd_pag"] = 0
    _paginar("hd_pag", f"Total en la bandeja: **{total}** · Página {pag + 1} de {max_pag + 1}", pag < max_pag)
    items = leer_pendientes(ruta_str, *filtros, TAM_PAGINA, pag * TAM_PAGINA)
    if not items:
        st.info("No hay datos en la bandeja con los filtros actuales.")
        return
    sel = st.selectbox("Seleccionar dato", range(len(items)), format_func=lambda i: _etiqueta(items[i]),
                       key=f"hd_sel_{st.session_state.get('hd_seq', 0)}")
    item = items[sel]
    ev_list = item["dato"].get("evidence") or []
    ev0 = ev_list[0] if ev_list else {"page": item["pagina"], "bloque_ref": item["bloque_ref"]}
    col_izq, col_der = st.columns([1.15, 1])
    with col_izq:
        _form_dato(ruta_str, item)
        with st.expander("Historia del dato"):
            st.dataframe(leer_historial(ruta_str, item["tipo_dato"], item["dato_id"]), width="stretch",
                         hide_index=True)
    with col_der:
        render_visor_informe(ruta_str, item["doc_id"], item.get("config_hash"), ev0, key_pref="vis_dat")


def render(ruta_str: str) -> None:
    """Dibuja la Bandeja HITL."""
    st.title("Bandeja de revisión humana (HITL)")
    ops = leer_opciones(ruta_str)
    tab_inf, tab_dat = st.tabs(["Informes pendientes", "Datos en revisión"])
    with tab_inf:
        _tab_informes(ruta_str, ops)
    with tab_dat:
        _tab_datos(ruta_str, ops)
