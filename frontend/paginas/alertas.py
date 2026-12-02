"""Alertas: las que lanzó el monitoreo (una baja de la nota del emisor, con sus causas y citas) y los últimos
cambios de nota de los informes (subas, bajas, retiros y Rating Watch), de los más nuevos a los más viejos."""
import streamlit as st
from componentes import tarjetas
from componentes.estado import leer_alertas, leer_emisores

_SENTIDO = {"upgraded": "sube", "downgraded": "baja"}
_FILTROS = {"Todos": None, "Bajas": ("downgraded",), "Subas": ("upgraded",), "Retiros": ("withdrawn",)}


def _monitoreo(alertas: list[dict]) -> None:
    st.markdown("**Alertas del monitoreo**")
    if not alertas:
        st.caption("El monitoreo todavía no lanzó alertas en esta base.")
        return
    for a in alertas:
        bajas = " · ".join(f"{b['anterior']['nota']} → {b['nueva']['nota']}" for b in a["bajas"])
        titulo = f"{a['nombre'] or a['cuit']} · bajó {a['notches_max']} escalón(es) · {bajas}"
        tarjetas.mostrar(tarjetas.avisos([("error", titulo, f"{a['fecha_publicacion']} · {a['resumen']}")]))
        if a["causas"]:
            with st.expander(f"Causas ({len(a['causas'])})"):
                for c in a["causas"]:
                    st.markdown(f"{c['orden']}. {c['enunciado']}  \n"
                                f":gray[{c['doc_id']}, página {c['pagina']}: «{c['cita']}»]")


def _cambios(eventos: list[dict], emisores: dict[str, str | None]) -> None:
    st.markdown("**Últimos cambios de nota**")
    elegido = st.pills("Tipo", list(_FILTROS), default="Todos", key="al_tipo", label_visibility="collapsed")
    tipos = _FILTROS.get(elegido or "Todos")
    filas = [e for e in eventos if tipos is None or e["tipo"] in tipos][:60]
    if not filas:
        st.caption("Sin cambios de nota.")
        return
    tarjetas.mostrar(tarjetas.cambios([
        (e["fecha_publicacion"] or "—", emisores.get(e["cuit"]) or e["cuit"] or e["doc_id"],
         e["titulo"].split(" · ", 1)[-1], _SENTIDO.get(e["tipo"], ""),
         f"{e['detalle'].split(':', 1)[0]} · {e['calificadora']}")  # el instrumento, sin repetir la nota
        for e in filas]))


def render(ruta_str: str) -> None:
    """Dibuja las alertas del monitoreo y los últimos cambios de nota."""
    res = leer_alertas(ruta_str, None)
    eventos = res["eventos_observables"]
    cuenta = {t: sum(e["tipo"] == t for e in eventos) for t in ("downgraded", "upgraded", "withdrawn")}
    tarjetas.mostrar(tarjetas.pastillas([
        (f"{len(res['alertas'])} alertas del monitoreo", "error" if res["alertas"] else "gris"),
        (f"{cuenta['downgraded']} bajas", "aviso"), (f"{cuenta['upgraded']} subas", "ok"),
        (f"{cuenta['withdrawn']} retiros", "gris")]))
    _monitoreo(res["alertas"])
    _cambios(eventos, leer_emisores(ruta_str))
