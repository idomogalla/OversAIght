"""Emisores: los totales del corpus como pastillas, el buscador y la ficha del emisor elegido: un encabezado
azul noche con su nombre y su nota vigente, y debajo una tarjeta por tema (un ratio por ejercicio, notas por
informe, montos, la historia de un dato, sus alertas y la búsqueda en el texto)."""
from datetime import date, datetime, timedelta

import altair as alt
import pandas as pd
import streamlit as st
from componentes import tarjetas
from componentes.buscador import buscador
from componentes.estado import (
    BaseWeb,
    hace,
    leer_alertas,
    leer_buscar_emisor,
    leer_dato_revisado,
    leer_ficha_emisor,
    leer_historial,
    leer_resumen,
    leer_ultimos,
)
from paginas import alertas, bandeja_hitl

from oversaight import catalog

_ACENTO = "#534AB7"  # el de `.streamlit/config.toml`
_VALOR_PASO = ("valor_literal", "escala", "nota", "perspectiva", "enunciado")


def _miles(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _totales(ruta_str: BaseWeb | str) -> None:
    """Los totales del corpus como pastillas: lo que hay en índigo, lo que falta revisar en ámbar."""
    res = leer_resumen(ruta_str)
    tarjetas.mostrar(tarjetas.pastillas([
        (f"{_miles(res['informes'])} informes", "indigo"), (f"{_miles(res['emisores'])} emisores", "indigo"),
        (f"{_miles(res['notas_vigentes'])} notas", "indigo"),
        (f"{_miles(res['metricas_vigentes'])} métricas", "indigo"),
        (f"{_miles(res['datos_pendientes'])} en la bandeja", "aviso"),
        (f"{_miles(res['revisiones'])} revisiones", "ok")]))


def _ratio(ratios: list[dict]) -> None:
    """Un ratio por ejercicio, en barras: el valor de la publicación más reciente de cada cierre anual."""
    st.markdown("**Ratios por ejercicio**")
    anuales = [r for r in ratios if r["fecha_cierre"] and r["valor"] is not None
               and r["tipo_periodo"] in ("fiscal_year", None)]
    if not anuales:
        st.caption("Sin ratios anuales vigentes.")
        return
    conceptos = sorted({r["concepto"] for r in anuales})
    elegido = st.selectbox("Ratio", conceptos, key="fe_ratio",
                           format_func=lambda c: catalog.POR_ID[c].nombre if c in catalog.POR_ID else c)
    ultimo: dict[str, dict] = {}
    for r in sorted((r for r in anuales if r["concepto"] == elegido),
                    key=lambda r: (r["fecha_publicacion"] or "", r["doc_id"])):
        ultimo[r["fecha_cierre"]] = r
    datos = pd.DataFrame([{"Ejercicio": c, "Valor": float(r["valor"]), "Informe": r["doc_id"]}
                          for c, r in sorted(ultimo.items())])
    st.altair_chart(alt.Chart(datos).mark_bar(color=_ACENTO).encode(
        x=alt.X("Ejercicio:O", title=None), y=alt.Y("Valor:Q", title=None),
        tooltip=["Ejercicio", "Valor", "Informe"],
    ).properties(height=180), width="stretch")


def _historia(ruta_str: BaseWeb | str, ficha: dict) -> None:
    """La historia de un dato (nota, métrica o factor) como una fila de pasos, de las reglas a la última
    versión; uno revisado o descartado se puede volver a revisar."""
    st.markdown("**Historia de un dato**")
    datos = [(d["tipo_dato"], d["dato_id"], d["etiqueta"]) for d in ficha["datos_historia"]]
    if not datos:
        st.caption("Sin datos con historia.")
        return
    elegido = st.selectbox("Dato", range(len(datos)), format_func=lambda i: datos[i][2], key="fe_hist")
    tipo, dato_id, _ = datos[elegido]
    versiones = leer_historial(ruta_str, tipo, dato_id)
    tarjetas.mostrar(tarjetas.pasos([
        (v["etapa"], f"{v['creado_en'][:10]} · {v['autor'] or '—'} · {v['decision'] or v['ruteo'] or ''} · "
                     f"{next((v[c] for c in _VALOR_PASO if v.get(c)), '—')}") for v in versiones]))
    # Un dato que ya revisó una persona se puede volver a revisar, con el mismo formulario de la bandeja.
    if (item := leer_dato_revisado(ruta_str, tipo, dato_id)) is None:
        return
    clave = f"fe_revisar_{dato_id}"
    if st.button("Revisar de nuevo", key=f"{clave}_boton", icon=":material/edit:", type="tertiary"):
        st.session_state[clave] = not st.session_state.get(clave, False)
    if st.session_state.get(clave):
        bandeja_hitl.revisar(ruta_str, item)


def _alertas(ruta_str: BaseWeb | str, cuit: str) -> None:
    st.markdown("**Alertas y cambios de nota**")
    res = leer_alertas(ruta_str, cuit)
    for i, a in enumerate(res["alertas"]):
        if alertas.renglon_alerta(a, i, nueva=False):
            alertas.ir_al_informe(a["doc_id"])
    eventos = [{"Fecha": e["fecha_publicacion"], "Evento": e["titulo"], "Detalle": e["detalle"],
                "Informe": e["doc_id"]} for e in res["eventos_observables"]]
    if eventos:
        st.dataframe(pd.DataFrame(eventos), width="stretch", hide_index=True)
    elif not res["alertas"]:
        st.caption("Sin alertas ni cambios de nota.")


_EMISOR = ("issuer_long_term", "issuer_short_term")


def _del_emisor(notas: list[dict]) -> list[dict]:
    """Las notas del emisor (largo y corto plazo); si el emisor no tiene, todas."""
    return [n for n in notas if n["tipo_instrumento"] in _EMISOR] or notas


_SENTIDO = {"upgraded": "sube", "downgraded": "baja"}
_PLAZO = {"issuer_long_term": "Largo plazo", "issuer_short_term": "Corto plazo"}


def _cabecera(ficha: dict, cuit: str) -> None:
    """La banda azul noche: el emisor, su CUIT y calificadoras, y su nota vigente con la perspectiva."""
    notas = _del_emisor(ficha["calificaciones"])
    vigente = notas[-1] if notas else None
    calificadoras = sorted({i["calificadora"] for i in ficha["informes"] if i["calificadora"]})
    detalle_nota = (f"{vigente['perspectiva'] or 'sin perspectiva'} · {vigente['fecha_publicacion']}"
                    if vigente else "")
    detalle = f"CUIT {cuit} · {', '.join(calificadoras)} · {len(ficha['informes'])} informes"
    tarjetas.mostrar(tarjetas.cabecera(ficha["nombre"] or cuit, detalle, vigente["nota"] if vigente else "—",
                                       detalle_nota))


def _notas(notas: list[dict]) -> None:
    """Las notas del emisor de cada informe, de la más nueva a la más vieja."""
    st.markdown("**Notas por informe**")
    notas = _del_emisor(notas)
    if not notas:
        st.caption("Sin notas vigentes.")
        return
    tarjetas.mostrar(tarjetas.notas([
        (n["fecha_publicacion"], n["nota"], _SENTIDO.get(n["accion"], ""),
         _PLAZO.get(n["tipo_instrumento"]) or n["instrumento"] or "Emisor")
        for n in reversed(notas[-12:])]))


def _montos(montos: dict[str, list[dict]]) -> None:
    st.markdown("**Montos de un informe**")
    st.caption("Los montos en pesos no se comparan entre informes (inflación y moneda homogénea).")
    if montos:
        doc = st.selectbox("Informe", list(montos), key="fe_doc_m", label_visibility="collapsed")
        filas = [{"Concepto": m["concepto"], "Cierre": m["fecha_cierre"] or m["periodo_original"],
                  "Valor": str(m["valor"]), "Moneda": m["moneda"], "Escala": m["escala"],
                  "Página": m["pagina"]} for m in montos[doc]]
        st.dataframe(pd.DataFrame(filas), width="stretch", hide_index=True, height=240)


def _ficha(ruta_str: BaseWeb | str, cuit: str) -> None:
    ficha = leer_ficha_emisor(ruta_str, cuit)
    if not ficha["informes"]:
        st.info("Este emisor no tiene informes extraídos.")
        return
    _cabecera(ficha, cuit)
    izq, der = st.columns([1.5, 1])
    with izq.container(border=True):
        _ratio(ficha["ratios"])
    with der.container(border=True):
        _notas(ficha["calificaciones"])
    izq, der = st.columns([1.5, 1])
    with izq.container(border=True):
        _montos(ficha["montos_por_informe"])
    with der.container(border=True):
        _alertas(ruta_str, cuit)
    with st.container(border=True):
        _historia(ruta_str, ficha)
    with st.container(border=True):
        _texto(ruta_str, cuit)


def _texto(ruta_str: BaseWeb | str, cuit: str) -> None:
    st.markdown("**Buscar en el texto de sus informes**")
    consulta = st.text_input("Texto", key="fe_fts", placeholder="Ej.: liquidez, deuda, perspectiva",
                             label_visibility="collapsed", live="500ms")
    if not consulta.strip():
        return
    manana = (date.today() + timedelta(days=1)).isoformat()
    resultados = leer_buscar_emisor(ruta_str, consulta, cuit, manana)
    st.caption(f"{len(resultados)} fragmento(s)")
    for r in resultados:
        with st.expander(f"{r['fecha_publicacion']} · {r['seccion'] or r['categoria']} · {r['doc_id']}"):
            st.markdown(r["extracto"])
            st.text(r["texto"])


# Cada calificadora con su nombre corto y su tono (Moody's violeta, FIX verde, UNTREF ámbar, las demás gris).
_CALIFICADORA = {"MOODYS_LOCAL_AR": ("Moody's Local", "indigo"), "FIX_SCR": ("FIX", "ok"),
                 "UNTREF_ACR_UP": ("UNTREF", "aviso")}


def _ultimos(ruta_str: BaseWeb | str) -> None:
    """Los últimos informes extraídos, uno por renglón con las iniciales del emisor; «›» abre su ficha."""
    st.markdown("**Últimos informes procesados**")
    with st.container(border=True, key="ultimos"):
        for i, inf in enumerate(leer_ultimos(ruta_str)):
            nombre, tono = _CALIFICADORA.get(inf["calificadora"], (inf["calificadora"] or "—", "gris"))
            detalle = (f"publicado {inf['fecha_publicacion'] or '—'} · procesado "
                       f"{hace(inf['procesado'], datetime.now())}")
            with st.container(key=f"ult_{i}"):
                c1, c2 = st.columns([12, 1], vertical_alignment="center")
                with c1:
                    tarjetas.mostrar(tarjetas.renglon_informe(inf["nombre"] or inf["cuit"] or inf["doc_id"],
                                                              detalle, nombre, tono))
                if c2.button("", key=f"em_ver_{i}", type="tertiary", icon=":material/chevron_right:",
                             disabled=not inf["cuit"], help="Ver la ficha del emisor"):
                    st.session_state["em_elegido"] = {"tipo": "emisor", "cuit": inf["cuit"],
                                                      "nombre": inf["nombre"]}
                    st.rerun()


def render(ruta_str: BaseWeb | str) -> None:
    """Dibuja los totales, el buscador y la ficha del emisor elegido (sin elegido, los últimos informes)."""
    _totales(ruta_str)
    elegido = buscador(ruta_str, "em", "Buscar un emisor por nombre o CUIT, o un informe")
    if elegido and elegido["cuit"]:
        _ficha(ruta_str, elegido["cuit"])
    else:
        _ultimos(ruta_str)
