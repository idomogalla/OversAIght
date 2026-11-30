"""Alertas del monitoreo (la última ejecución de cada informe, si alertó) y eventos observables."""
import pandas as pd
import streamlit as st
from componentes.estado import leer_alertas, leer_opciones

_ALCANCE = {"local": "local", "foreign": "extranjera", "unspecified": "sin alcance"}


def _etiqueta_emisor(e: dict) -> str:
    nombre = (e.get("nombre") or "").strip()
    cuit = e["cuit"]
    return f"{cuit} · {nombre}" if nombre and nombre != cuit else cuit


def _bajas(alerta: dict) -> str:
    """Todas las notas que bajaron: «local A-.ar → BB.ar (5) · extranjera B.ar → CCC.ar (2)»."""
    return " · ".join(f"{_ALCANCE.get(b['alcance_moneda'], b['alcance_moneda'])} {b['anterior']['nota']} → "
                      f"{b['nueva']['nota']} ({b['notches']})" for b in alerta["bajas"])


def _detalle(alerta: dict) -> None:
    """El resumen y las causas aceptadas de una alerta, con página y cita."""
    st.markdown(f"**Resumen** ({alerta['resumen_origen']}): {alerta['resumen']}")
    if not alerta["causas"]:
        st.caption("Sin causas aceptadas.")
    for causa in alerta["causas"]:
        st.markdown(f"{causa['orden']}. {causa['enunciado']}  \n"
                    f"`{causa['doc_id']}`, página {causa['pagina']}: «{causa['cita']}»")


def render(ruta_str: str) -> None:
    """Dibuja la tabla de alertas del monitoreo, su detalle y los eventos observables."""
    st.title("Alertas y monitoreo")
    ops = leer_opciones(ruta_str)

    f1, f2 = st.columns([2, 1.2])
    emisor_opts = ["Todos", *(_etiqueta_emisor(e) for e in ops["emisores"])]
    em_sel = f1.selectbox("Emisor", emisor_opts, key="al_em")
    cal_sel = f2.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="al_cal")

    cuit_f = None if em_sel == "Todos" else em_sel.split(" · ", 1)[0]
    cal_f = None if cal_sel == "Todas" else cal_sel
    res = leer_alertas(ruta_str, cuit_f, cal_f)

    alertas = res["alertas"]
    if not res["monitoreo"]:
        st.warning("La base no está migrada al monitoreo: «Recargar base / limpiar caché» la migra.")
    elif not alertas:
        st.info("Sin alertas del monitoreo para este filtro.")
    else:
        tabla = [{"Emisor": a["nombre"] or a["cuit"], "Calificadora": a["calificadora"],
                  "Fecha": a["fecha_publicacion"], "Anterior": a["fecha_anterior"], "Notas": _bajas(a),
                  "Notches": a["notches_max"], "Informe": a["doc_id"]} for a in alertas]
        st.dataframe(pd.DataFrame(tabla), use_container_width=True, hide_index=True)
        elegida = st.selectbox("Alerta", [a["doc_id"] for a in alertas], key="al_doc")
        _detalle(next(a for a in alertas if a["doc_id"] == elegida))

    st.subheader("Eventos ya observables en la base vigente")
    sev_sel = st.selectbox("Severidad", ["Todas", "alta", "media", "baja"], key="al_sev")
    eventos = [
        e for e in res["eventos_observables"]
        if sev_sel == "Todas" or e["severidad"] == sev_sel
    ]
    if not eventos:
        st.caption("Sin cambios de nota declarados, Rating Watch ni conflictos de reproceso.")
        return
    st.dataframe(pd.DataFrame(eventos), use_container_width=True, hide_index=True)
