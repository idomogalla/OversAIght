"""Componente visual reutilizable de Alertas y Monitoreo para Streamlit.

Usa exclusivamente elementos nativos de Streamlit (`st.container(border=True)`, `st.columns`,
`st.metric`, `st.badge`, `st.expander`, `st.error`/`st.success`/`st.info` y Markdown con blockquotes)
y tolera tanto dicts/`Mapping`/`sqlite3.Row` como modelos Pydantic.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import streamlit as st

from ._tarjetas_alerta_aux import (
    ALCANCE_ETIQUETA,
    MOTIVO_LEIBLE,
    ORIGEN_RESUMEN,
    como_dict,
    es_alerta_activa,
    etiqueta_emisor,
    extraer_bajas,
    extraer_eventos,
    extraer_modelo,
    extraer_resumen,
    formatear_costo,
    formatear_duracion,
    formatear_notches,
    notas_vigentes_texto,
    notches_maximos,
    separar_causas,
)


def _render_encabezado(datos: dict[str, Any], *, mostrar_emisor: bool) -> None:
    """Encabezado compacto de la tarjeta con emisor opcional, calificadora, fecha y `doc_id`."""
    calificadora = datos.get("calificadora") or "Calificadora sin detectar"
    fecha = datos.get("fecha_publicacion") or "Sin fecha"
    fecha_ant = datos.get("fecha_anterior")
    doc_id = datos.get("doc_id") or "—"
    if mostrar_emisor:
        st.markdown(f"#### {etiqueta_emisor(datos)}")
    tramo_fecha = f"{fecha} (anterior: {fecha_ant})" if fecha_ant else str(fecha)
    st.caption(f"{calificadora} · {tramo_fecha} · Informe `{doc_id}`")


def _render_bloque_baja(bajas: list[dict[str, Any]], max_notches: int | None) -> None:
    """Bloque visual destacado con la transición de notas y la magnitud de la baja en notches."""
    lineas: list[str] = []
    for baja in bajas:
        ant = (baja.get("anterior") or {}).get("nota") or "?"
        nva = (baja.get("nueva") or {}).get("nota") or "?"
        alcance = ALCANCE_ETIQUETA.get(str(baja.get("alcance_moneda") or ""), "")
        sufijo_notches = formatear_notches(baja.get("notches"))
        prefijo = f"{alcance}: " if alcance and len(bajas) > 1 else ""
        lineas.append(f"{prefijo}**{ant} → {nva}** ({sufijo_notches})")
    detalle = " · ".join(lineas) if lineas else f"Baja de calificación ({formatear_notches(max_notches)})"
    titulo = f"Baja de calificación · {formatear_notches(max_notches)}"
    st.error(detalle, title=titulo, icon=":material/trending_down:")


def _render_resumen(texto: str | None, origen: str | None) -> None:
    """Resumen ejecutivo con insignia explícita del origen (`LLM verificado` o `Plantilla`)."""
    etiqueta, color = ORIGEN_RESUMEN.get(str(origen or ""), ("Origen no especificado", "gray"))
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown("**Resumen ejecutivo**")
        if origen:
            icono = ":material/verified:" if origen == "llm" else ":material/rule:"
            st.badge(etiqueta, color=color, icon=icono)
    if texto:
        st.markdown(texto)
    else:
        st.caption("Sin resumen ejecutivo registrado para esta alerta.")


def _render_causas_verificadas(aceptadas: list[dict[str, Any]]) -> None:
    """Listado de causas verificadas con explicación, página y cita literal en blockquote."""
    st.markdown("**Causas verificadas**")
    if not aceptadas:
        st.caption("Sin causas verificadas registradas.")
        return
    for indice, causa in enumerate(aceptadas, start=1):
        orden = causa.get("orden") or indice
        enunciado = causa.get("enunciado") or "Causa sin enunciado"
        pagina = causa.get("pagina")
        doc_causa = causa.get("doc_id")
        cita = (causa.get("cita") or "").strip()
        st.markdown(f"**{orden}.** {enunciado}")
        ubicacion = f"Página {pagina}" if pagina is not None else "Página sin indicar"
        if doc_causa:
            ubicacion = f"{ubicacion} · `{doc_causa}`"
        st.caption(ubicacion)
        if cita:
            st.markdown(f"> «{cita}»")


def _texto_tokens(datos: dict[str, Any], uso: dict[str, Any]) -> str | None:
    """Formatea tokens de entrada y salida si al menos uno está presente."""
    tokens_in = datos.get("tokens_entrada", uso.get("tokens_entrada"))
    tokens_out = datos.get("tokens_salida", uso.get("tokens_salida"))
    if tokens_in is None and tokens_out is None:
        return None
    entrada = tokens_in if tokens_in is not None else "—"
    salida = tokens_out if tokens_out is not None else "—"
    return f"{entrada} entrada / {salida} salida"


def _lineas_metricas_tecnicas(datos: dict[str, Any]) -> list[str]:
    """Armado de metadatos técnicos disponibles de la corrida de monitoreo (incl. `extraccion_id` v19)."""
    uso = como_dict(datos.get("uso")) if datos.get("uso") else {}
    dur_total = formatear_duracion(ms=datos.get("duracion_ms"), segundos=datos.get("duracion_s"))
    dur_llm = formatear_duracion(ms=datos.get("duracion_llm_ms"), segundos=uso.get("duracion_llm_s"))
    duracion = f"{dur_total} (LLM: {dur_llm})" if dur_total and dur_llm else dur_total
    pares = (
        ("Modelo", f"`{m}`" if (m := extraer_modelo(datos)) else None),
        ("Tokens", _texto_tokens(datos, uso)),
        ("Costo", formatear_costo(datos.get("costo_usd", uso.get("costo_usd")))),
        ("Duración", duracion),
        ("Rondas de control", datos.get("rondas_de_control")),
        ("Extracción", f"`{ext}`" if (ext := datos.get("extraccion_id")) else None),
        ("Ejecutado en", f"`{ts}`" if (ts := datos.get("ejecutado_en")) else None),
    )
    return [f"**{etiqueta}:** {valor}" for etiqueta, valor in pares if valor is not None]


def _render_trazabilidad(
    datos: dict[str, Any],
    descartadas: list[dict[str, Any]],
    eventos: list[dict[str, Any]],
) -> None:
    """Expander cerrado con causas descartadas, metadata del LLM y eventos observables."""
    partes_meta = _lineas_metricas_tecnicas(datos)
    with st.expander("Trazabilidad técnica", expanded=False, icon=":material/fact_check:"):
        if partes_meta:
            st.markdown(" · ".join(partes_meta))
        if descartadas:
            st.markdown("**Causas descartadas por la verificación**")
            for desc in descartadas:
                motivo = desc.get("error") or "Sin motivo registrado"
                pag = f" (pág. {desc['pagina']})" if desc.get("pagina") is not None else ""
                st.markdown(f"- {desc.get('enunciado') or 'Causa sin enunciado'}{pag} — *Motivo:* {motivo}")
        if eventos:
            st.markdown("**Eventos observables relacionados**")
            for ev in eventos:
                st.markdown(f"- **{ev.get('titulo') or ev.get('tipo') or 'Evento'}** "
                            f"({ev.get('severidad') or 'media'}): {ev.get('detalle') or ''}")
        if not partes_meta and not descartadas and not eventos:
            st.caption("Sin detalles técnicos adicionales para esta ejecución.")


def render_tarjeta_alerta(
    alerta: Any,
    causas: Sequence[Any] | None = None,
    *,
    mostrar_emisor: bool = True,
) -> None:
    """Renderiza una tarjeta completa de alerta de baja de calificación con citas verificadas.

    Acepta modelos Pydantic, `dict`, `Mapping` o `sqlite3.Row` provenientes de
    `oversaight.revision.listar_alertas`, `v_alerta`, `v_ultimo_monitoreo` o JSON de monitoreo.
    """
    datos = como_dict(alerta)
    bajas = extraer_bajas(datos)
    max_notches = notches_maximos(datos, bajas)
    resumen_texto, resumen_origen = extraer_resumen(datos)
    aceptadas, descartadas = separar_causas(datos, causas)
    eventos = extraer_eventos(datos)

    with st.container(border=True):
        _render_encabezado(datos, mostrar_emisor=mostrar_emisor)
        _render_bloque_baja(bajas, max_notches)
        _render_resumen(resumen_texto, resumen_origen)
        _render_causas_verificadas(aceptadas)
        _render_trazabilidad(datos, descartadas, eventos)


def render_estado_monitoreo(
    ejecucion: Any,
    causas: Sequence[Any] | None = None,
    *,
    mostrar_emisor: bool = True,
) -> None:
    """Renderiza el resultado de una ejecución de monitoreo: alerta de baja o estado normal."""
    datos = como_dict(ejecucion)
    if es_alerta_activa(datos):
        render_tarjeta_alerta(datos, causas=causas, mostrar_emisor=mostrar_emisor)
        return

    motivo_clave = str(datos.get("motivo") or "sin_cambio")
    motivo_texto = MOTIVO_LEIBLE.get(motivo_clave, motivo_clave.replace("_", " ").capitalize())
    notas_txt = notas_vigentes_texto(datos)
    meta = _lineas_metricas_tecnicas(datos)

    with st.container(border=True):
        _render_encabezado(datos, mostrar_emisor=mostrar_emisor)
        if motivo_clave in {"sin_cambio", "upgrade"}:
            st.success(motivo_texto, title="Sin alerta de baja", icon=":material/check_circle:")
        else:
            st.info(motivo_texto, title="Monitoreo sin alerta", icon=":material/info:")
        if notas_txt:
            st.markdown(f"**Calificación vigente:** {' · '.join(notas_txt)}")
        if meta:
            st.caption(" · ".join(meta).replace("**", ""))


def render_lista_alertas(
    alertas: Sequence[Any],
    *,
    mostrar_emisor: bool = True,
) -> None:
    """Renderiza un resumen compacto de KPIs y la lista de tarjetas de alerta."""
    items = [como_dict(a) for a in alertas]
    if not items:
        st.info("No hay alertas de monitoreo para mostrar.", icon=":material/notifications_off:")
        return

    bajas_max = [notches_maximos(item, extraer_bajas(item)) for item in items]
    notches_validos = [n for n in bajas_max if n is not None]
    mayor_baja = max(notches_validos) if notches_validos else None

    if mostrar_emisor:
        emisores = {str(item.get("cuit") or item.get("nombre") or item.get("doc_id")) for item in items}
        col1, col2, col3 = st.columns(3)
        col1.metric("Alertas activas", len(items), border=True, height="stretch")
        col2.metric("Emisores afectados", len(emisores), border=True, height="stretch")
        col3.metric("Mayor baja", formatear_notches(mayor_baja), border=True, height="stretch")
    else:
        col1, col2 = st.columns(2)
        col1.metric("Alertas activas", len(items), border=True, height="stretch")
        col2.metric("Mayor baja", formatear_notches(mayor_baja), border=True, height="stretch")

    for item in items:
        render_tarjeta_alerta(item, mostrar_emisor=mostrar_emisor)
