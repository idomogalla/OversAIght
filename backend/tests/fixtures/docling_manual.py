"""DoclingDocument armados a mano (sin correr Docling) con la forma de los informes del corpus.

La estructura (labels, capas, páginas, forma de las tablas) copia la de documentos reales convertidos con
Docling; los textos y los valores son inventados: el texto de los informes no se versiona.

- `construir_moodys()`: informe de revisión de Moody's Local, 3 páginas, encabezado y pie en cada una.
- `construir_fix()`: informe integral de FIX, 3 páginas, calificaciones como textos sueltos.
- `construir_fix_partida()`: tabla que Docling parte entre dos páginas y otra de distinto ancho.
- `construir_fix_planilla()`: planilla de puntaje del consejo de FIX, una página, casi todo en celdas.
"""
from docling_core.types.doc import (
    BoundingBox,
    ContentLayer,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)

FURNITURE = ContentLayer.FURNITURE


def _prov(pagina: int, top: float) -> ProvenanceItem:
    return ProvenanceItem(page_no=pagina, bbox=BoundingBox(l=50, t=top, r=550, b=top - 20),
                          charspan=(0, 0))


def _tabla(filas: list[list[str]]) -> TableData:
    """Tabla con la primera fila como encabezado de columnas y la primera columna como encabezado de filas."""
    data = TableData(num_rows=len(filas), num_cols=len(filas[0]))
    for i, fila in enumerate(filas):
        for j, texto in enumerate(fila):
            data.table_cells.append(TableCell(
                text=texto, start_row_offset_idx=i, end_row_offset_idx=i + 1,
                start_col_offset_idx=j, end_col_offset_idx=j + 1,
                column_header=i == 0, row_header=j == 0 and i > 0))
    return data


def _documento(nombre: str, paginas: int) -> DoclingDocument:
    doc = DoclingDocument(name=nombre)
    for pagina in range(1, paginas + 1):
        doc.add_page(page_no=pagina, size=Size(width=600, height=800))
    return doc


def _texto(doc: DoclingDocument, label: DocItemLabel, texto: str, pagina: int, top: float,
           capa: ContentLayer = ContentLayer.BODY) -> None:
    doc.add_text(label=label, text=texto, prov=_prov(pagina, top), content_layer=capa)


# --- Moody's Local -----------------------------------------------------------------------------

MOODYS_CALIFICACIONES = [
    ["Calificación de emisor en moneda local", "AA+.ar"],
    ["Perspectiva", "Estable"],
]

MOODYS_INDICADORES = [
    ["", "31/12/21 12 Meses", "31/12/20 12 Meses", "30/06/21 6 Meses"],
    ["Ventas (millones de ARS)", "84.512", "61.207", "39.884"],
    ["EBITDA", "16.023", "10.716", "7.540"],
    ["Margen EBITDA (%)", "19,0%", "17,5%", "18,9%"],
    ["Deuda Total/EBITDA(1)", "(0.8)", "1,2x", "0,9x"],
    ["EBITDA/Gastos financieros(2)", "12,4x", "8,1x", "10,3x"],
]


def construir_moodys() -> DoclingDocument:
    """Informe de revisión: calificaciones y párrafos en la página 1, indicadores en la 2, texto en la 3."""
    doc = _documento("moodys_manual", 3)
    for pagina in (1, 2, 3):
        _texto(doc, DocItemLabel.PAGE_HEADER, "CORPORATIVOS - EMISORA EJEMPLO S.A.", pagina, 790, FURNITURE)
    doc.add_table(data=_tabla(MOODYS_CALIFICACIONES), prov=_prov(1, 740))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Fundamentos de la calificación", 1, 600)
    _texto(doc, DocItemLabel.TEXT, "La calificación refleja la posición competitiva de la compañía y su "
           "adecuada flexibilidad financiera.", 1, 560)
    _texto(doc, DocItemLabel.TEXT, "Esperamos que el endeudamiento se mantenga en niveles moderados.", 1, 500)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Indicadores anualizados", 2, 740)
    doc.add_table(data=_tabla(MOODYS_INDICADORES), prov=_prov(2, 700))
    _texto(doc, DocItemLabel.FOOTNOTE, "(1) Deuda neta de caja. (2) Intereses devengados.", 2, 400)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Factores que podrían generar un cambio", 3, 740)
    _texto(doc, DocItemLabel.TEXT, "Un deterioro sostenido de la liquidez podría presionar la nota.", 3, 700)
    for pagina in (1, 2, 3):
        _texto(doc, DocItemLabel.PAGE_FOOTER, f"{pagina}", pagina, 20, FURNITURE)
    return doc


# --- FIX: informe integral ---------------------------------------------------------------------

FIX_RESUMEN = [
    ["Resumen Financiero - Emisora Ejemplo S.A. (miles de ARS)", "dic-21", "dic-20", "dic-19"],
    ["Rentabilidad", "", "", ""],
    ["EBITDA Operativo", "41.208.112", "30.115.903", "25.880.410"],
    ["Margen de EBITDA", "14,2", "13,1", "12,8"],
    ["Deuda Total Ajustada / EBITDA Operativo", "1,6", "2,0", "2,3"],
]

FIX_OBLIGACIONES = [
    ["Obligación Negociable Clase 9", ""],
    ["Monto autorizado", "USD 50 millones"],
    ["Fecha de vencimiento", "15/03/2025"],
    ["Amortización de capital", "Al vencimiento"],
]


def construir_fix() -> DoclingDocument:
    """Informe integral: calificaciones en textos sueltos (instrumento y nota en ítems distintos)."""
    doc = _documento("fix_manual", 3)
    doc.add_picture(prov=_prov(1, 790))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Emisora Ejemplo S.A.", 1, 760)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Factores relevantes de la calificación", 1, 720)
    _texto(doc, DocItemLabel.TEXT, "Sólida posición de negocio: la compañía lidera su mercado local.", 1, 690)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Calificaciones", 1, 600)
    calificaciones = ["Emisor de Largo Plazo", "AAA(arg)", "Emisor de Corto Plazo", "A1+(arg)",
                      "Perspectiva Estable"]
    for n, texto in enumerate(calificaciones):
        _texto(doc, DocItemLabel.TEXT, texto, 1, 570 - 30 * n)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Resumen Financiero", 2, 760)
    doc.add_table(data=_tabla(FIX_RESUMEN), prov=_prov(2, 720))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Anexo - Instrumentos", 3, 760)
    doc.add_table(data=_tabla(FIX_OBLIGACIONES), prov=_prov(3, 720))
    for pagina in (1, 2, 3):
        _texto(doc, DocItemLabel.PAGE_FOOTER, f"Finanzas Corporativas | {pagina}", pagina, 20, FURNITURE)
    return doc


# --- FIX: tabla partida entre páginas ----------------------------------------------------------

FIX_FLUJO = [
    ["Resumen Financiero - Emisora Ejemplo S.A. (miles de ARS)", "dic-21", "dic-20", "dic-19"],
    ["Flujo de Caja", "", "", ""],
    ["EBITDA Operativo", "41.208.112", "30.115.903", "25.880.410"],
]

# Continuación en la página siguiente: mismo ancho y sin la fila de períodos.
FIX_FLUJO_SIGUE = [
    ["Inversiones de Capital", "(8.402.117)", "(6.950.330)", "(5.120.008)"],
    ["Flujo de Fondos Libre", "12.774.502", "9.034.881", "7.301.226"],
]

# Primera tabla de la página siguiente a la continuación: tampoco tiene períodos, pero es más angosta.
FIX_DEUDA = [
    ["Deuda de corto plazo", "1.200.000", "900.000"],
    ["Deuda de largo plazo", "5.400.000", "4.100.000"],
]


def construir_fix_partida() -> DoclingDocument:
    """Resumen financiero que Docling parte entre las páginas 2 y 3; en la 4, una tabla de otro ancho."""
    doc = _documento("fix_partida_manual", 4)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Resumen Financiero", 2, 760)
    doc.add_table(data=_tabla(FIX_FLUJO), prov=_prov(2, 200))
    doc.add_table(data=_tabla(FIX_FLUJO_SIGUE), prov=_prov(3, 760))
    _texto(doc, DocItemLabel.TEXT, "Fuente: estados contables de la compañía.", 3, 600)
    doc.add_table(data=_tabla(FIX_DEUDA), prov=_prov(4, 760))
    return doc


# --- FIX: planilla del consejo -----------------------------------------------------------------

FIX_PUNTAJE = [
    ["Calificación del Emisor", "Puntaje (1)", "Ponderación Parcial (2)", "Ponderación Total (3)",
     "Puntaje (1)*(2)*(3)"],
    ["Factores Cualitativos", "", "", "50%", "4,4"],
    ["Riesgo del Sector", "8,0", "45%", "", ""],
    ["Posición Competitiva", "9,0", "35%", "", ""],
    ["Administración y Accionistas", "9,5", "20%", "", ""],
    ["Factores Cuantitativos", "", "", "50%", "4,6"],
    ["Rentabilidad", "9,0", "20%", "", ""],
    ["Flujo de Fondos", "9,5", "20%", "", ""],
    ["Endeudamiento", "9,0", "25%", "", ""],
    ["Liquidez", "9,5", "20%", "", ""],
    ["Fondeo y Flexibilidad", "9,0", "15%", "", ""],
    ["Total", "", "", "100%", "9,0"],
    ["Calificación", "", "", "", "AAA(arg)"],
    ["Perspectiva", "", "", "", "Estable"],
]


def construir_fix_planilla() -> DoclingDocument:
    """Planilla de una página: dos encabezados y una tabla de 14×5; sin párrafos."""
    doc = _documento("fix_planilla_manual", 1)
    _texto(doc, DocItemLabel.SECTION_HEADER, "EMISOR: Emisora Ejemplo S.A.", 1, 780)
    _texto(doc, DocItemLabel.SECTION_HEADER, "FECHA DEL CONSEJO: 05-10-2022", 1, 750)
    doc.add_table(data=_tabla(FIX_PUNTAJE), prov=_prov(1, 700))
    return doc
