"""Alertas: las que lanzó el monitoreo (una baja de la nota del emisor, con sus causas y citas) y los últimos
cambios de nota de los informes (subas, bajas, retiros y Rating Watch), de los más nuevos a los más viejos."""
import streamlit as st
from componentes import tarjetas
from componentes.estado import BaseWeb, leer_alertas, leer_emisores

_SENTIDO = {"upgraded": "sube", "downgraded": "baja"}
_FILTROS = {"Todos": None, "Bajas": ("downgraded",), "Subas": ("upgraded",), "Retiros": ("withdrawn",)}


def _ir_a_la_ficha(cuit: str, nombre: str | None) -> None:
    """Abre la ficha del emisor en Emisores (sin la navegación, solo vuelve a dibujar)."""
    st.session_state["em_elegido"] = {"tipo": "emisor", "cuit": cuit, "nombre": nombre}
    if pagina := st.session_state.get("pagina_emisores"):
        st.switch_page(pagina)
    st.rerun()


def _a_la_ficha(clave: str, cuit: str | None, nombre: str | None) -> None:
    """El botón «›» que se estira sobre la fila entera (`estilo.css`) y abre la ficha del emisor."""
    if st.button("", key=clave, type="tertiary", icon=":material/chevron_right:", disabled=not cuit,
                 help="Ver la ficha del emisor"):
        _ir_a_la_ficha(cuit, nombre)


def _monitoreo(alertas: list[dict]) -> None:
    st.markdown("**Alertas del monitoreo**")
    if not alertas:
        st.caption("El monitoreo todavía no lanzó alertas en esta base.")
        return
    for i, a in enumerate(alertas):
        bajas = " · ".join(f"{b['anterior']['nota']} → {b['nueva']['nota']}" for b in a["bajas"])
        titulo = f"{a['nombre'] or a['cuit']} · bajó {a['notches_max']} escalón(es) · {bajas}"
        detalle = f"{a['fecha_publicacion']} · {a['resumen']}"
        with st.container(key=f"renglon_alerta_{i}"):
            tarjetas.mostrar(tarjetas.avisos([("error", titulo, detalle)]))
            _a_la_ficha(f"mon_ver_{i}", a["cuit"], a["nombre"])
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
    # Una fila por cambio, entera clickeable: abre la ficha del emisor.
    with st.container(key="cambios"):
        for i, e in enumerate(filas):
            nombre = emisores.get(e["cuit"])
            instrumento = e["detalle"].split(":", 1)[0]  # sin repetir la nota
            with st.container(key=f"renglon_cambio_{i}"):
                tarjetas.mostrar(tarjetas.cambios([
                    (e["fecha_publicacion"] or "—", nombre or e["cuit"] or e["doc_id"],
                     e["titulo"].split(" · ", 1)[-1], _SENTIDO.get(e["tipo"], ""),
                     f"{instrumento} · {e['calificadora']}")]))
                _a_la_ficha(f"cam_ver_{i}", e["cuit"], nombre)


def render(ruta_str: BaseWeb | str) -> None:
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
