"""B2b: las reglas de B2, sin cambios, sobre el texto con layout dibujado desde los artefactos de Docling."""
from pathlib import Path

import pytest

from oversaight_experimentos.baselines.deterministic import extract_deterministic
from oversaight_experimentos.parsing import CeldaParseada, ItemParseado, ParsedDocument, TablaParseada


def _tabla(ref, pagina, filas):
    celdas = [[CeldaParseada(texto=t, fila=i, columna=j, encabezado_fila=j == 0 and i > 0,
                             encabezado_columna=i == 0) for j, t in enumerate(fila)]
              for i, fila in enumerate(filas)]
    return TablaParseada(pagina=pagina, bloque_ref=ref, celdas=celdas, paginas_por_fila=[pagina] * len(filas))


def _docling(n_paginas, items, tablas):
    """Documento leído con el parser `docling`: ítems en orden de lectura; `pages` (el markdown) no se usa."""
    items = [ItemParseado(texto=None if etiqueta == "table" else texto, etiqueta=etiqueta, pagina=pagina,
                          bloque_ref=texto if etiqueta == "table" else f"#/texts/{n}", bbox=None)
             for n, (etiqueta, texto, pagina) in enumerate(items)]
    return ParsedDocument(Path("sintetico.pdf"), "0", ["markdown"] * n_paginas, "docling", tablas=tablas,
                          items=items)


def _layout(*filas):
    return "\n".join(f"{f[0]:<45}" + "".join(f"{v:>16}" for v in f[1:]) for f in filas)


FIX_TABLA = [["", "dic-24", "dic-23", "dic-22"], ["Período", "12 meses", "12 meses", "12 meses"],
             ["Ventas Netas", "1.000", "900", "800"], ["EBITDA Operativo", "200", "150", "100"]]

FIX_TEXTO = ParsedDocument(Path("sintetico.pdf"), "0", [
    "Informe de Calificación | 13 octubre 2025 fixscr.com\n"
    + _layout(["Emisor de Largo Plazo", "AA(arg)"], ["Perspectiva", "Estable"]) + "\n"
    "FIX SCR confirmó en categoría AA(arg) al emisor.",
    "Resumen Financiero - Emisora Ejemplo S.A.\n(millones de ARS, año fiscal finalizado en diciembre)\n"
    + _layout(*FIX_TABLA),
], "pdftotext")

FIX_DOCLING = _docling(2, [
    ("text", "Informe de Calificación | 13 octubre 2025 fixscr.com", 1),
    ("table", "#/tables/0", 1),
    ("text", "FIX SCR confirmó en categoría AA(arg) al emisor.", 1),
    ("section_header", "Resumen Financiero - Emisora Ejemplo S.A.", 2),
    ("text", "(millones de ARS, año fiscal finalizado en diciembre)", 2),
    ("table", "#/tables/1", 2),
], [
    _tabla("#/tables/0", 1, [["Emisor de Largo Plazo", "AA(arg)"], ["Perspectiva", "Estable"]]),
    _tabla("#/tables/1", 2, FIX_TABLA),
])

MOODYS_CALIFICACIONES = [
    ["Instrumento", "Calificación actual", "Perspectiva actual", "Calificación anterior",
     "Perspectiva anterior"],
    ["Calificación de emisor en moneda local", "AA-.ar", "Estable", "A+.ar", "Estable"],
]
MOODYS_TABLA = [["", "Dic-2024", "Dic-2023", "Dic-2022"], ["Ventas netas", "1.000", "900", "800"],
                ["EBITDA", "200", "150", "100"]]

MOODYS_TEXTO = ParsedDocument(Path("sintetico.pdf"), "0", [
    "Moody's Local Argentina 13 de octubre de 2025\nInformación Complementaria\n"
    + _layout(*MOODYS_CALIFICACIONES),
    "Anexo I: Información contable e indicadores\nEn millones de ARS\n" + _layout(*MOODYS_TABLA),
], "pdftotext")

MOODYS_DOCLING = _docling(2, [
    ("text", "Moody's Local Argentina 13 de octubre de 2025", 1),
    ("section_header", "Información Complementaria", 1),
    ("table", "#/tables/0", 1),
    ("section_header", "Anexo I: Información contable e indicadores", 2),
    ("text", "En millones de ARS", 2),
    ("table", "#/tables/1", 2),
], [_tabla("#/tables/0", 1, MOODYS_CALIFICACIONES), _tabla("#/tables/1", 2, MOODYS_TABLA)])


def _metricas(ex):
    return {(m.metric, m.period_end, m.period_months, m.period_type, m.value_raw, m.scale, m.currency)
            for m in ex.metrics}


def _notas(ex):
    return {(r.instrument, r.rating, r.outlook, r.action) for r in ex.ratings}


@pytest.mark.parametrize("texto,docling", [(FIX_TEXTO, FIX_DOCLING), (MOODYS_TEXTO, MOODYS_DOCLING)],
                         ids=["FIX", "Moodys"])
def test_b2b_extrae_lo_mismo_que_b2_con_texto_equivalente(texto, docling):
    b2, b2b = extract_deterministic(texto), extract_deterministic(docling)

    assert len(_metricas(b2)) == 6 and _notas(b2)
    assert _metricas(b2b) == _metricas(b2)
    assert _notas(b2b) == _notas(b2)


def test_observacion_de_la_continuacion_lleva_su_pagina():
    unida = _tabla("#/tables/0", 2, FIX_TABLA[:3] + [["Flujo de Fondos Libre (FFL)", "50", "40", "30"]])
    unida.paginas_por_fila = [2, 2, 2, 3]  # la última fila viene de la continuación, en la página 3
    doc = _docling(3, [
        ("text", "fixscr.com", 1),
        ("section_header", "Resumen Financiero - Emisora Ejemplo S.A.", 2),
        ("text", "(millones de ARS, año fiscal finalizado en diciembre)", 2),
        ("table", "#/tables/0", 2),
        ("table", "#/tables/1", 3),  # el ítem de la continuación: sus filas ya salen con la tabla unida
    ], [unida])

    observaciones = extract_deterministic(doc).metrics

    paginas = {o.label_original: o.evidence[0].page for o in observaciones}
    assert paginas == {"Ventas Netas": 2, "Flujo de Fondos Libre (FFL)": 3}
