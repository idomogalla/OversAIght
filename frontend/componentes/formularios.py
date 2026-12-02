"""Formularios de corrección HITL con parsing argentino y envíos diff-only."""
import streamlit as st

from oversaight import catalog, escalas
from oversaight.numbers import parse_value
from oversaight.revision import CorreccionFactor, CorreccionMetrica, CorreccionNota


def _texto(valor: str | None) -> str:
    return (valor or "").strip()


def _a_literal_ar(valor: str | None) -> str:
    return "" if valor is None else str(valor).replace(".", ",")


def _sel(col, etiqueta: str, opciones: list[str], centinela: str, inicial: str | None, key: str):
    lista = [centinela, *opciones]
    idx = lista.index(inicial) if inicial in lista else 0
    elegido = col.selectbox(etiqueta, lista, index=idx, key=key)
    return None if elegido == centinela else elegido


def _evidencia_opcional(corr_prev: dict, key_base: str) -> tuple[int | None, str | None, int | None, str]:
    pag_i, cita_i = corr_prev.get("pagina"), corr_prev.get("cita") or ""
    with st.expander("Evidencia opcional (página / cita corregida)"):
        e1, e2 = st.columns([1, 2.5])
        pag_num = e1.number_input("Página (0 = mantener)", min_value=0, value=int(pag_i or 0), step=1,
                                  key=f"{key_base}_epag")
        cita_txt = e2.text_input("Cita literal nueva", value=cita_i, key=f"{key_base}_ecita")
    return (int(pag_num) if pag_num > 0 else None), _texto(cita_txt) or None, pag_i, cita_i


def _solo_cambios(pares: tuple[tuple[str, object, object], ...], enviar_todo: bool) -> dict:
    return {k: v for k, v, orig in pares if v is not None and (enviar_todo or v != orig)}


def _construir_modelo(cls, cambios: dict):
    if not cambios:
        return None
    try:
        return cls(**cambios)
    except Exception as error:
        st.caption(f"Validación pendiente: {error}")
        return None


def campos_metrica(item: dict, prefill: dict | None, key_base: str) -> CorreccionMetrica | None:
    """Campos editables de una métrica; interpreta `valor_literal` con convención argentina."""
    dato, corr_prev = item["dato"], item.get("campos_corregidos") or {}
    tipo, src = dato.get("kind", "currency"), prefill or {}
    val_i = (src.get("value_raw") or _a_literal_ar(src.get("value"))) if prefill else (
        corr_prev.get("valor_literal") or _a_literal_ar(corr_prev.get("valor"))
        or src.get("value_raw") or dato.get("value_raw") or "")
    esc_i = src.get("scale") if prefill else (corr_prev.get("escala") or dato.get("scale"))
    mon_i = src.get("currency") if prefill else (corr_prev.get("moneda") or dato.get("currency"))
    cie_i = src.get("period_end") if prefill else (corr_prev.get("fecha_cierre") or dato.get("period_end"))
    mes_i = src.get("period_months") if prefill else (
        corr_prev.get("meses") or dato.get("period_months"))
    tp_i = src.get("period_type") if prefill else (corr_prev.get("tipo_periodo") or dato.get("period_type"))

    c1, c2, c3 = st.columns(3)
    val_limpio = _texto(c1.text_input("Valor (convención AR)", value=val_i, key=f"{key_base}_v"))
    escala_sel = _sel(c2, "Escala", ["unidades", "miles", "millones", "miles_de_millones"],
                      "(sin escala)", esc_i, f"{key_base}_esc") if tipo == "currency" else None
    if tipo != "currency":
        c2.selectbox("Escala", ["(no aplica)"], disabled=True, key=f"{key_base}_esc_na")
    mon_sel = _sel(c3, "Moneda", ["ARS", "USD"], "(sin moneda)", mon_i, f"{key_base}_mon")

    p1, p2, p3 = st.columns(3)
    cierre_limpio = _texto(p1.text_input("Cierre (YYYY-MM)", value=cie_i or "",
                                         key=f"{key_base}_cie")) or None
    meses_num = p2.number_input("Meses (0 = vacío)", min_value=0, max_value=12, value=int(mes_i or 0),
                                key=f"{key_base}_mes")
    tp_sel = _sel(p3, "Tipo período", ["fiscal_year", "interim", "ltm"],
                  "(sin tipo)", tp_i, f"{key_base}_tp")

    if val_limpio and (prefill is not None or val_limpio != _texto(val_i)):
        leido = parse_value(val_limpio)
        if leido.value is None:
            st.error("Valor no legible en convención argentina (ej. `1.234` o `1.234,5`).")
            return None
        st.caption(f"Valor interpretado: `{leido.value}`")

    pag_n, cita_n, pag_i, cita_i = _evidencia_opcional(corr_prev, key_base)
    cambios = _solo_cambios((
        ("valor_literal", val_limpio or None, _texto(val_i) or None),
        ("escala", escala_sel, esc_i), ("moneda", mon_sel, mon_i),
        ("fecha_cierre", cierre_limpio, cie_i), ("meses", int(meses_num) or None, mes_i),
        ("tipo_periodo", tp_sel, tp_i), ("pagina", pag_n, pag_i), ("cita", cita_n, _texto(cita_i) or None),
    ), prefill is not None)
    return _construir_modelo(CorreccionMetrica, cambios)


def campos_nota(item: dict, prefill: dict | None, key_base: str) -> CorreccionNota | None:
    """Campos editables de una calificación; envía solo los campos modificados."""
    dato, corr_prev, src = item["dato"], item.get("campos_corregidos") or {}, prefill or {}
    nota_i = (src.get("rating") or "") if prefill else (corr_prev.get("nota") or dato.get("rating") or "")
    inst_i = (src.get("instrument") or "") if prefill else (
        corr_prev.get("instrumento") or dato.get("instrument") or "")
    persp_i = src.get("outlook") if prefill else (corr_prev.get("perspectiva") or dato.get("outlook"))
    acc_i = src.get("action") if prefill else (corr_prev.get("accion") or dato.get("action"))
    ti_i = src.get("instrument_type") if prefill else (
        corr_prev.get("tipo_instrumento") or dato.get("instrument_type"))
    am_i = src.get("currency_scope") if prefill else (
        corr_prev.get("alcance_moneda") or dato.get("currency_scope"))

    c1, c2 = st.columns(2)
    nota_limpia = _texto(c1.text_input("Nota", value=nota_i, key=f"{key_base}_n"))
    inst_limpio = _texto(c2.text_input("Instrumento", value=inst_i, key=f"{key_base}_inst"))
    p1, p2 = st.columns(2)
    persp_sel = _sel(p1, "Perspectiva", ["estable", "positiva", "negativa", "en_desarrollo"],
                     "(ninguna)", persp_i, f"{key_base}_pe")
    acc_sel = _sel(
        p2, "Acción", ["assigned", "affirmed", "upgraded", "downgraded", "withdrawn", "not_stated"],
        "(sin especificar)", acc_i, f"{key_base}_ac",
    )
    t1, t2 = st.columns(2)
    ti_sel = _sel(t1, "Tipo instrumento",
                  ["issuer_long_term", "issuer_short_term", "debt_instrument", "equity", "other"],
                  "(sin tipo)", ti_i, f"{key_base}_ti")
    am_sel = _sel(t2, "Alcance moneda", ["local", "foreign", "unspecified"],
                  "(sin alcance)", am_i, f"{key_base}_am")

    if nota_limpia and (prefill is not None or nota_limpia != _texto(nota_i)):
        escala_ok = any(
            escalas.normalizar(nota_limpia) in {escalas.normalizar(s) for s in v.orden}
            for e in escalas.cargar().values() for v in e.versiones
        )
        if not escala_ok:
            st.caption("Aviso: esta nota no figura tal cual en `config/sistema/escalas.yaml`.")

    pag_n, cita_n, pag_i, cita_i = _evidencia_opcional(corr_prev, key_base)
    cambios = _solo_cambios((
        ("nota", nota_limpia or None, _texto(nota_i) or None),
        ("instrumento", inst_limpio or None, _texto(inst_i) or None),
        ("perspectiva", persp_sel, persp_i), ("accion", acc_sel, acc_i),
        ("tipo_instrumento", ti_sel, ti_i), ("alcance_moneda", am_sel, am_i),
        ("pagina", pag_n, pag_i), ("cita", cita_n, _texto(cita_i) or None),
    ), prefill is not None)
    return _construir_modelo(CorreccionNota, cambios)


def campos_factor(item: dict, prefill: dict | None, key_base: str) -> CorreccionFactor | None:
    """Campos editables de un factor cualitativo; envía solo los campos modificados."""
    dato, corr_prev, src = item["dato"], item.get("campos_corregidos") or {}, prefill or {}
    t_i = src.get("kind") if prefill else (corr_prev.get("tipo") or dato.get("kind"))
    c_i = src.get("category") if prefill else (corr_prev.get("categoria") or dato.get("category"))
    p_i = src.get("polarity") if prefill else (corr_prev.get("polaridad") or dato.get("polarity"))
    enun_i = (src.get("statement") or "") if prefill else (
        corr_prev.get("enunciado") or dato.get("statement") or "")

    c1, c2, c3 = st.columns(3)
    tipo_sel = _sel(c1, "Tipo", ["rating_driver", "upgrade_trigger", "downgrade_trigger"],
                    "(sin especificar)", t_i, f"{key_base}_ft")
    cat_sel = _sel(c2, "Categoría", list(catalog.FACTOR_CATEGORIES), "(sin especificar)", c_i,
                   f"{key_base}_fc")
    pol_sel = _sel(c3, "Polaridad", ["positive", "negative", "mixed"], "(sin especificar)", p_i,
                   f"{key_base}_fp")
    enun_limpio = _texto(st.text_area("Enunciado", value=enun_i, key=f"{key_base}_fe"))
    pag_n, cita_n, pag_i, cita_i = _evidencia_opcional(corr_prev, key_base)

    cambios = _solo_cambios((
        ("tipo", tipo_sel, t_i), ("categoria", cat_sel, c_i), ("polaridad", pol_sel, p_i),
        ("enunciado", enun_limpio or None, _texto(enun_i) or None),
        ("pagina", pag_n, pag_i), ("cita", cita_n, _texto(cita_i) or None),
    ), prefill is not None)
    return _construir_modelo(CorreccionFactor, cambios)


def elegir_candidato(item: dict, key_base: str | None = None) -> dict | None:
    """Tabla + selector para elegir candidato base ante `clave_repetida`."""
    if not item["es_repetida"]:
        return None
    import pandas as pd  # noqa: PLC0415

    doc_id, clave, tipo_dato, cands = item["doc_id"], item["clave"], item["tipo_dato"], item["candidatos"]
    st.markdown("**Candidatos en conflicto (`clave_repetida`):**")
    filas = [
        {"N°": i + 1, "Ruta": c["ruta"], "Pág.": c["pagina"], "Método": c["metodo_extraccion"],
         "Valor/Nota": c["dato"].get("value") if tipo_dato == "metrica" else c["dato"].get("rating"),
         "Literal": c["dato"].get("value_raw") or c["dato"].get("outlook"),
         "Escala/Inst.": c["dato"].get("scale") or c["dato"].get("instrument")}
        for i, c in enumerate(cands)
    ]
    st.dataframe(pd.DataFrame(filas), use_container_width=True, hide_index=True)
    idx = st.radio("Elegir candidato base", range(len(cands)),
                   format_func=lambda i: f"Candidato {i + 1} ({cands[i]['ruta']}, p. {cands[i]['pagina']})",
                   horizontal=True, key=f"cand_{key_base or f'{doc_id}_{clave}'}")
    return cands[idx]["dato"]
