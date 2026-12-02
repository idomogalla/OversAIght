"""Bandeja HITL: informes pendientes y datos que el router mandó a revisión. Cada revisión es una versión
nueva del dato."""
from time import monotonic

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
from oversaight.revision import ResultadoRevision, SolicitudRevision

TAM_PAGINA = 25


def _iniciar_formulario(clave_notas: str) -> None:
    # Streamlit quita la clave del widget cuando deja de mostrarse, incluso al cambiar de página.
    if clave_notas not in st.session_state:
        st.session_state["inicio_revision"] = monotonic()


def _texto(valor: str | None) -> str:
    return (valor or "").strip()


def _guardar(ruta_str: str, **campos) -> None:
    try:
        duracion = round(monotonic() - st.session_state.inicio_revision)
        solicitud = SolicitudRevision(**campos, duracion_seg=duracion)
        resultado = guardar_revision(ruta_str, solicitud)
    except Exception as error:
        st.error(f"No se pudo guardar: {error}")
        return
    clave = "hi" if resultado.tipo_dato == "informe" else "hd"
    st.session_state[f"{clave}_recibo"] = (ruta_str, resultado)
    st.session_state[f"{clave}_seq"] = st.session_state.get(f"{clave}_seq", 0) + 1
    st.rerun()


def _recibo(ruta_str: str, clave: str) -> ResultadoRevision | None:
    origen, resultado = st.session_state.get(clave, (None, None))
    if origen == ruta_str:
        return resultado
    st.session_state.pop(clave, None)
    return None


def _avisar_sin_revisor(revisor: str | None) -> None:
    if not revisor:
        st.warning("Ingresá tu nombre en «Revisor» en la barra lateral para guardar decisiones.")


def _form_informe(ruta_str: str, inf: dict) -> None:
    doc_id = inf["doc_id"]
    st.markdown(f"**Señales:** {', '.join(f'`{s}`' for s in inf['senales']) or 'Ninguna'} · "
                f"**Datos que esperan:** {inf['datos_pendientes']}")
    st.caption(f"Calificadora: {inf['calificadora'] or '—'} · Fecha impresa: {inf['fecha_impresa'] or '—'} · "
               f"Fecha del catálogo: {inf['fecha_publicacion'] or '—'}")
    if inf["estado"] == "pendiente" and not inf["datos_pendientes"]:
        st.info("La extracción no dejó datos para revisar.")
    cabecera = (inf["extraccion_id"], inf["cuit"], inf["fecha_publicacion"], inf["nombre"])
    clave = f"{doc_id}_{cabecera!r}"
    clave_notas = f"inf_notas_{clave}"
    _iniciar_formulario(clave_notas)
    cuit_i, fec_i = inf["cuit"] or "", inf["fecha_publicacion"] or ""
    nom_i = inf["nombre"] or inf["razon_social"] or ""
    fijo = inf["estado"] != "pendiente"
    if fijo:
        st.caption("El informe está aprobado: el CUIT y la fecha se corrigen solo en un informe pendiente.")
    c1, c2, c3 = st.columns(3)
    cuit_v = c1.text_input("CUIT (11 dígitos)", value=cuit_i, key=f"inf_cuit_{clave}", disabled=fijo)
    fecha_v = c2.text_input("Fecha de publicación (YYYY-MM-DD)", value=fec_i, key=f"inf_fec_{clave}",
                            disabled=fijo)
    nom_v = c3.text_input("Razón social / emisor", value=nom_i, key=f"inf_nom_{clave}")
    notas = _texto(st.text_area("Notas de revisión", key=clave_notas, height=68)) or None
    revisor = exigir_revisor()
    _avisar_sin_revisor(revisor)
    cambios = {k: v for k, v, o in (
        ("cuit", _texto(cuit_v) or None, _texto(cuit_i) or None),
        ("fecha_publicacion", _texto(fecha_v) or None, _texto(fec_i) or None),
        ("nombre_impreso", _texto(nom_v) or None, _texto(nom_i) or None),
    ) if v != o}
    comun = {"doc_id": doc_id, "tipo_dato": "informe", "revisor": revisor, "notas": notas,
             "cabecera_vista": cabecera}
    b1, b2 = st.columns(2)
    se_puede_confirmar = inf["estado"] == "pendiente" and inf["datos_pendientes"]
    confirmar = se_puede_confirmar and b1.form_submit_button("Confirmar el catálogo", disabled=not revisor,
                                                             key=f"inf_ok_{clave}", width="stretch")
    guardar = "Guardar y resolver el informe" if se_puede_confirmar else "Guardar corrección"
    corregir = b2.form_submit_button(guardar, disabled=not revisor, key=f"inf_fix_{clave}", width="stretch")
    if confirmar and cambios:
        st.warning(f"Hay cambios en la cabecera. Usá «{guardar}» para registrarlos.")
    elif confirmar:
        _guardar(ruta_str, **comun, accion="confirmar")
    elif corregir:
        if not cambios:
            st.warning("Editá al menos un campo de la cabecera.")
        elif None in cambios.values():
            st.warning("Ingresá un valor para cada campo de la cabecera que modificaste.")
        else:
            _guardar(ruta_str, **comun, accion="corregir", correccion=cambios)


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


def _elegir_informe_pendiente(ruta_str: str, ops: dict) -> dict | None:
    f1, f2 = st.columns(2)
    senal = f1.selectbox("Señal", ["Todas", *ops["senales_informe"]], key="hi_sen")
    cal = f2.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="hi_cal")
    pag = st.session_state.setdefault("hi_pag", 0)
    informes = leer_informes(ruta_str, "pendiente", None if cal == "Todas" else cal, None,
                             None if senal == "Todas" else senal, TAM_PAGINA + 1, pag * TAM_PAGINA)
    if pag and not informes:
        st.session_state["hi_pag"] = 0
        st.rerun()
    hay_mas = len(informes) > TAM_PAGINA
    informes = informes[:TAM_PAGINA]
    _paginar("hi_pag", f"Página {pag + 1} · {len(informes)} informe(s)", hay_mas)
    if not informes:
        st.info("No hay informes pendientes con esos filtros.")
        return None
    return st.selectbox(
        "Seleccionar informe", informes,
        format_func=lambda inf: f"{inf['doc_id']} · {', '.join(inf['senales']) or 'ok'}",
        key=f"hi_sel_{st.session_state.get('hi_seq', 0)}",
    )


def _tab_informes(ruta_str: str, ops: dict) -> None:
    if recibo := _recibo(ruta_str, "hi_recibo"):
        st.success(f"Informe guardado ({recibo.accion}) · {recibo.doc_id}")
        if st.button("Volver a los informes", key="hi_continuar"):
            del st.session_state["hi_recibo"]
            st.session_state.pop("hitl_informe_abierto", None)  # vuelve a la cola, no al informe resuelto
            st.rerun()
        return
    if doc_id := st.session_state.get("hitl_informe_abierto"):
        st.markdown(f"**Informe abierto desde el resumen:** `{doc_id}`")
        if st.button("Volver a la lista de informes pendientes"):
            st.session_state.pop("hitl_informe_abierto")
            st.rerun()
        filas = leer_informes(ruta_str, None, None, None, None, 1, 0, doc_id)
        if not filas:
            st.info("El informe elegido ya no está disponible.")
            return
        inf = filas[0]
    else:
        inf = _elegir_informe_pendiente(ruta_str, ops)
        if inf is None:
            return
    col_izq, col_der = st.columns([1.15, 1])
    with col_izq:
        with st.form(f"cabecera_{inf['doc_id']}_{inf['extraccion_id']}", enter_to_submit=False):
            _form_informe(ruta_str, inf)
    with col_der:
        render_visor_informe(ruta_str, inf["doc_id"], inf["config_hash"], {"page": 1}, key_pref="vis_inf")


def _botones_dato(ruta_str: str, item: dict, corr, editado: bool, notas: str | None, key_base: str) -> None:
    revisor = exigir_revisor()
    _avisar_sin_revisor(revisor)
    comun = {"doc_id": item["doc_id"], "tipo_dato": item["tipo_dato"], "dato_id": item["dato_id"],
             "revisor": revisor, "version_vista": item["version"], "notas": notas}
    # El backend no acepta revisar ningún dato de un informe pendiente, sea cual sea su motivo.
    informe = leer_informes(ruta_str, None, None, None, None, 1, 0, item["doc_id"])
    pendiente = not informe or informe[0]["estado"] == "pendiente"
    bloqueado = not revisor or pendiente
    if pendiente:
        st.info("Resolvé primero el catálogo en «Informes pendientes».")
    b1, b2, b3 = st.columns(3)
    sin_calculo = item["dato"].get("origin") == "derived" and item["dato"].get("value") is None
    if sin_calculo:
        st.info("El derivado no tiene un valor calculado que confirmar.")
    confirmar = b1.form_submit_button("Confirmar", disabled=bloqueado or item["es_null"] or sin_calculo,
                                      key=f"{key_base}_ok", width="stretch")
    corregir = b2.form_submit_button("Guardar corrección", disabled=bloqueado, key=f"{key_base}_fix",
                                     width="stretch")
    descartar = b3.form_submit_button("No está", disabled=bloqueado, key=f"{key_base}_no", width="stretch")
    if corregir and corr is not None:
        _guardar(ruta_str, **comun, accion="corregir", correccion=corr)
    elif corregir and not editado:
        st.warning("Editá al menos un campo para guardar una corrección.")
    elif confirmar or descartar:
        if editado:
            st.warning("Hay campos editados. Usá «Guardar corrección» o restablecé los valores originales.")
        else:
            _guardar(ruta_str, **comun, accion="confirmar" if confirmar else "no_esta")


def _form_dato(ruta_str: str, item: dict) -> None:
    tipo_dato, dato = item["tipo_dato"], item["dato"]
    key_base = f"frm_{item['dato_id']}_{item['version']}"
    clave_notas = f"{key_base}_notas"
    _iniciar_formulario(clave_notas)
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
    formulario = {"metrica": campos_metrica, "nota": campos_nota, "factor": campos_factor}[tipo_dato]
    with st.form(key_base, enter_to_submit=False):
        try:
            corr = formulario(item, key_base)
            editado = corr is not None
        except ValueError as error:
            st.error(str(error))
            corr, editado = None, True
        notas = _texto(st.text_area("Notas", key=clave_notas, height=68)) or None
        _botones_dato(ruta_str, item, corr, editado, notas, key_base)


def _etiqueta(item: dict) -> str:
    dato = item["dato"]
    nombre = dato.get("metric") or dato.get("rating") or dato.get("statement") or dato.get("campo") or "—"
    detalle = dato.get("value_raw") or dato.get("instrument") or ""
    return f"{item['doc_id']} · {str(nombre)[:60]} {detalle} ({item['motivo']}) · {item['ruta']}"


def _tab_datos(ruta_str: str, ops: dict) -> None:
    if recibo := _recibo(ruta_str, "hd_recibo"):
        st.success(f"Revisión guardada · {recibo.accion}")
        st.text(f"{recibo.doc_id} · {recibo.dato_id} · versión {recibo.version}")
        historia = leer_historial(ruta_str, recibo.tipo_dato, recibo.dato_id)
        for fila in historia:
            if fila["version"] == recibo.version:
                campo = {"metrica": "valor_literal", "nota": "nota", "factor": "enunciado"}[recibo.tipo_dato]
                st.text(f"{fila['ruta']}\n{fila.get(campo) or 'Sin valor'}\n"
                        f"{fila['autor']} · {fila['creado_en']}")
                if fila["notas"]:
                    st.text(fila["notas"])
                break
        if st.button("Revisar otro dato", key="hd_continuar"):
            del st.session_state["hd_recibo"]
            st.rerun()
        return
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
    st.session_state.setdefault("panel_revision", "Informes pendientes")  # el Resumen también lo fija
    panel = st.segmented_control("Bandeja", ["Informes pendientes", "Datos en revisión"],
                                 key="panel_revision")
    if panel == "Informes pendientes":
        _tab_informes(ruta_str, ops)
    elif panel == "Datos en revisión":
        _tab_datos(ruta_str, ops)
