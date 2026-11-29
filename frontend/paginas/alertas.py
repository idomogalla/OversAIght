"""Espacio preparado para alertas del agente de monitoreo y eventos observables."""
import pandas as pd
import streamlit as st
from componentes.estado import leer_alertas, leer_opciones


def _etiqueta_emisor(e: dict) -> str:
    nombre = (e.get("nombre") or "").strip()
    cuit = e["cuit"]
    return f"{cuit} · {nombre}" if nombre and nombre != cuit else cuit


def render(ruta_str: str) -> None:
    """Dibuja la vista de alertas y eventos de calificación / conflictos."""
    st.title("Alertas y monitoreo")
    ops = leer_opciones(ruta_str)

    f1, f2, f3 = st.columns([2, 1.2, 1.2])
    emisor_opts = ["Todos", *(_etiqueta_emisor(e) for e in ops["emisores"])]
    em_sel = f1.selectbox("Emisor", emisor_opts, key="al_em")
    cal_sel = f2.selectbox("Calificadora", ["Todas", *ops["calificadoras"]], key="al_cal")
    sev_sel = f3.selectbox("Severidad", ["Todas", "alta", "media", "baja"], key="al_sev")

    cuit_f = None if em_sel == "Todos" else em_sel.split(" · ", 1)[0]
    cal_f = None if cal_sel == "Todas" else cal_sel
    res = leer_alertas(ruta_str, cuit_f, cal_f)

    if res["motor_conectado"]:
        st.success("Motor de alertas conectado (tabla `alerta` detectada en SQLite).")
        alertas = res["alertas"]
        if alertas:
            st.dataframe(pd.DataFrame(alertas), use_container_width=True, hide_index=True)
        else:
            st.info("La tabla `alerta` aún no tiene filas.")
    else:
        st.info(
            "Motor de alertas pendiente de conexión: cuando se cree la tabla `alerta` en SQLite, "
            "esta pestaña mostrará automáticamente cambios de nota/perspectiva, umbrales de ratios, "
            "caídas de EBITDA y reexpresiones."
        )

    st.subheader("Eventos ya observables en la base vigente")
    eventos = [
        e for e in res["eventos_observables"]
        if sev_sel == "Todas" or e["severidad"] == sev_sel
    ]
    if not eventos:
        st.caption("Sin cambios de nota declarados, Rating Watch ni conflictos de reproceso.")
        return
    st.dataframe(pd.DataFrame(eventos), use_container_width=True, hide_index=True)
