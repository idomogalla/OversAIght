"""Formularios de corrección HITL con parsing argentino y envíos diff-only. Cada uno devuelve la corrección,
`None` si nada cambió, o lanza `ValueError` si lo cambiado no se puede leer."""
import streamlit as st

from oversaight import catalog, escalas
from oversaight.numbers import parse_value
from oversaight.revision import CorreccionFactor, CorreccionMetrica, CorreccionNota


def _texto(valor: str | None) -> str:
    return (valor or "").strip()


def _a_literal_ar(valor: str | None) -> str:
    return "" if valor is None else str(valor).replace(".", ",")


def _sel(col, etiqueta: str, opciones: list[str], centinela: str, inicial: str | None, key: str,
         ayuda: str | None = None):
    lista = [centinela, *opciones]
    idx = lista.index(inicial) if inicial in lista else 0
    elegido = col.selectbox(etiqueta, lista, index=idx, key=key, help=ayuda)
    return None if elegido == centinela else elegido


def _evidencia_opcional(key_base: str) -> tuple[int | None, str | None, int | None, str]:
    pag_i, cita_i = None, ""
    with st.expander("Corregir página o cita"):
        e1, e2 = st.columns([1, 2.5])
        pag_num = e1.number_input("Página", min_value=0, value=int(pag_i or 0), step=1,
                                  key=f"{key_base}_epag")
        cita_txt = e2.text_input("Cita literal nueva", value=cita_i, key=f"{key_base}_ecita", live=True)
    return (int(pag_num) if pag_num > 0 else None), _texto(cita_txt) or None, pag_i, cita_i


def _solo_cambios(pares: tuple[tuple[str, object, object], ...]) -> dict:
    return {k: v for k, v, orig in pares if v != orig}


def campos_metrica(item: dict, key_base: str) -> CorreccionMetrica | None:
    """Campos editables de una métrica (la versión vigente, con lo ya corregido); interpreta `valor_literal`
    con convención argentina y envía solo lo que cambió."""
    dato = item["dato"]
    tipo = dato.get("kind", "currency")
    val_i = dato.get("value_raw") or _a_literal_ar(dato.get("value")) or ""
    esc_i, mon_i, cie_i = dato.get("scale"), dato.get("currency"), dato.get("period_end")
    mes_i, tp_i = dato.get("period_months"), dato.get("period_type")

    c1, c2, c3 = st.columns(3)
    val_limpio = _texto(c1.text_input("Valor", value=val_i, help="Como en el informe: 1.234 o 1.234,5",
                                      key=f"{key_base}_v", live=True))
    escala_sel = _sel(c2, "Escala", ["unidades", "miles", "millones", "miles_de_millones"],
                      "—", esc_i, f"{key_base}_esc") if tipo == "currency" else None
    if tipo != "currency":
        c2.selectbox("Escala", ["—"], disabled=True, key=f"{key_base}_esc_na")
    mon_sel = _sel(c3, "Moneda", ["ARS", "USD"], "—", mon_i, f"{key_base}_mon")

    p1, p2, p3 = st.columns(3)
    cierre_limpio = _texto(p1.text_input("Cierre", value=cie_i or "", help="AAAA-MM",
                                         key=f"{key_base}_cie", live=True)) or None
    meses_num = p2.number_input("Meses", min_value=0, max_value=12, value=int(mes_i or 0),
                                key=f"{key_base}_mes")
    tp_sel = _sel(p3, "Tipo período", ["fiscal_year", "interim", "ltm"],
                  "—", tp_i, f"{key_base}_tp")
    periodo_i = dato.get("period_raw")
    periodo = _texto(st.text_input("Período tal como figura", value=periodo_i or "",
                                   key=f"{key_base}_per", live=True)) or None
    base_i = dato.get("currency_basis")
    base_mon = _texto(st.text_input("Base monetaria", value=base_i or "",
                                    key=f"{key_base}_base", live=True)) or None

    pag_n, cita_n, pag_i, cita_i = _evidencia_opcional(key_base)
    if val_limpio != _texto(val_i):
        leido = parse_value(val_limpio)
        if leido.value is None:
            raise ValueError("Valor no legible en convención argentina (ej. `1.234` o `1.234,5`).")
        st.caption(f"Valor interpretado: `{leido.value}`")

    cambios = _solo_cambios((
        ("valor_literal", val_limpio or None, _texto(val_i) or None),
        ("escala", escala_sel, esc_i), ("moneda", mon_sel, mon_i),
        ("fecha_cierre", cierre_limpio, cie_i), ("meses", int(meses_num) or None, mes_i),
        ("tipo_periodo", tp_sel, tp_i), ("periodo_original", periodo, periodo_i),
        ("base_monetaria", base_mon, base_i), ("pagina", pag_n, pag_i),
        ("cita", cita_n, _texto(cita_i) or None),
    ))
    return CorreccionMetrica(**cambios) if cambios else None


def campos_nota(item: dict, key_base: str) -> CorreccionNota | None:
    """Campos editables de una calificación; envía solo los campos modificados."""
    dato = item["dato"]
    nota_i, inst_i = dato.get("rating") or "", dato.get("instrument") or ""
    persp_i, acc_i = dato.get("outlook"), dato.get("action")
    ti_i, am_i = dato.get("instrument_type"), dato.get("currency_scope")

    c1, c2 = st.columns(2)
    nota_limpia = _texto(c1.text_input("Nota", value=nota_i, key=f"{key_base}_n", live=True,
                                       help="La calificación tal como figura: «AA-(arg)», «AAA.ar»."))
    inst_limpio = _texto(c2.text_input(
        "Instrumento", value=inst_i, key=f"{key_base}_inst", live=True,
        help="Qué se califica, con el nombre del informe: «Emisor de Largo Plazo», «ON Clase 1», "
             "«Acciones ordinarias». Vacío si el informe no lo nombra."))
    p1, p2 = st.columns(2)
    persp_sel = _sel(p1, "Perspectiva", ["estable", "positiva", "negativa", "en_desarrollo"],
                     "—", persp_i, f"{key_base}_pe",
                     "Hacia dónde puede ir la nota en el mediano plazo. «—» si el informe no la da.")
    watch_i = dato.get("rating_watch")
    watch = _sel(p1, "Rating Watch", ["positiva", "negativa", "en_desarrollo"], "—",
                 watch_i, f"{key_base}_watch",
                 "Revisión especial de corto plazo, distinta de la perspectiva. «—» si no hay.")
    acc_sel = _sel(
        p2, "Acción", ["assigned", "affirmed", "upgraded", "downgraded", "withdrawn", "not_stated"],
        "—", acc_i, f"{key_base}_ac",
        "Qué hizo la calificadora en este informe: asignó, confirmó, subió, bajó o retiró la nota. "
        "«not_stated» si no lo dice.",
    )
    t1, t2 = st.columns(2)
    ti_sel = _sel(t1, "Tipo",
                  ["issuer_long_term", "issuer_short_term", "debt_instrument", "equity", "other"],
                  "—", ti_i, f"{key_base}_ti",
                  "Clase del instrumento: emisor de largo o corto plazo, un título de deuda (ON, VCP), "
                  "acciones u otro.")
    am_sel = _sel(t2, "Moneda", ["local", "foreign", "unspecified"],
                  "—", am_i, f"{key_base}_am",
                  "Si la nota es en moneda local o extranjera; «unspecified» si el informe no lo aclara.")

    if nota_limpia and nota_limpia != _texto(nota_i):
        escala_ok = any(
            escalas.normalizar(nota_limpia) in {escalas.normalizar(s) for s in v.orden}
            for e in escalas.cargar().values() for v in e.versiones
        )
        if not escala_ok:
            st.caption("Aviso: esta nota no figura tal cual en `config/sistema/escalas.yaml`.")

    pag_n, cita_n, pag_i, cita_i = _evidencia_opcional(key_base)
    cambios = _solo_cambios((
        ("nota", nota_limpia or None, _texto(nota_i) or None),
        ("instrumento", inst_limpio or None, _texto(inst_i) or None),
        ("perspectiva", persp_sel, persp_i), ("rating_watch", watch, watch_i),
        ("accion", acc_sel or ("not_stated" if acc_i is not None else None), acc_i),
        ("tipo_instrumento", ti_sel, ti_i),
        ("alcance_moneda", am_sel or ("unspecified" if am_i is not None else None), am_i),
        ("pagina", pag_n, pag_i), ("cita", cita_n, _texto(cita_i) or None),
    ))
    return CorreccionNota(**cambios) if cambios else None


def campos_factor(item: dict, key_base: str) -> CorreccionFactor | None:
    """Campos editables de un factor cualitativo; envía solo los campos modificados."""
    dato = item["dato"]
    t_i, c_i, p_i = dato.get("kind"), dato.get("category"), dato.get("polarity")
    enun_i = dato.get("statement") or ""

    c1, c2, c3 = st.columns(3)
    tipo_sel = _sel(c1, "Tipo", ["rating_driver", "upgrade_trigger", "downgrade_trigger"],
                    "—", t_i, f"{key_base}_ft")
    cat_sel = _sel(c2, "Categoría", list(catalog.FACTOR_CATEGORIES), "—", c_i,
                   f"{key_base}_fc")
    pol_sel = _sel(c3, "Polaridad", ["positive", "negative", "mixed"], "—", p_i,
                   f"{key_base}_fp")
    enun_limpio = _texto(st.text_area("Enunciado", value=enun_i, key=f"{key_base}_fe"))
    pag_n, cita_n, pag_i, cita_i = _evidencia_opcional(key_base)

    cambios = _solo_cambios((
        ("tipo", tipo_sel, t_i), ("categoria", cat_sel, c_i), ("polaridad", pol_sel, p_i),
        ("enunciado", enun_limpio or None, _texto(enun_i) or None),
        ("pagina", pag_n, pag_i), ("cita", cita_n, _texto(cita_i) or None),
    ))
    return CorreccionFactor(**cambios) if cambios else None

