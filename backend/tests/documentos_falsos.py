"""Informes falsos para los tests: `DoclingDocument` armados a mano, sin PDF ni Docling.

Copian la forma de los informes del corpus (labels, capas, páginas, forma de las tablas); los textos y los
valores son inventados, porque el texto de los informes no se versiona. Cada constructor devuelve un
documento nuevo, y las specs siguientes los citan por nombre:

- `moodys_portada()`: Moody's Local con los indicadores en la portada; encabezado y pie en cada página.
- `moodys_anexo()`: Moody's Local con la tabla de indicadores en el Anexo I, al final.
- `fix_integral()`: informe integral de FIX; calificaciones en textos sueltos y resumen financiero en tabla.
- `untref_sin_tabla()`: UNTREF ACR UP, sin ninguna tabla financiera.
- `mismo_emisor_2023()` y `mismo_emisor_2024()`: el mismo emisor en dos fechas, con otra nota y otros valores.
- `tabla_partida()`: un resumen que Docling parte entre las páginas 2 y 3, y en la 4 otra tabla de otro ancho.
- `escaneado()`: lo que deja el OCR de una página escaneada; va con `ConvertidorFalso(..., paginas_ocr=(1,))`.
- `fix_con_tabla(filas, ...)`: un informe de FIX con una sola tabla a medida, para probar cómo se lee.

Los cuatro primeros terminan con los datos de portada que leen las reglas (calificadora, emisor y fecha), al
final del documento para no mover los `self_ref` de lo anterior.

`ConvertidorFalso` reemplaza a Docling: devuelve el documento de un constructor y cuenta las llamadas.
`pdf_vacio(nombre)` da los bytes de un PDF real sin texto, con las páginas de esos documentos (la
tipografía lo abre y no encuentra nada); `con_tipografia()` y `pdf_con_tipografia()` son un informe y su PDF
con títulos en color y en gris y párrafos con y sin rótulo, en las mismas cajas, y `moodys_tipografia()` y
`pdf_moodys_tipografia()`, una portada de Moody's con un título negro grande, un rótulo con ligadura y un
título partido. `documento_tipografico` y `pdf_tipografico` arman los dos a partir de las mismas entradas.
"""
import unicodedata
from collections.abc import Callable
from pathlib import Path

import pymupdf
from docling_core.types.doc import (
    BoundingBox,
    ContentLayer,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)

from oversaight.ingesta.conversion import Conversion

FURNITURE = ContentLayer.FURNITURE
ALTO_PAGINA = 800
# Configuración de prueba: el convertidor falso no la lee, pero entra en el hash del artefacto.
CONFIG = {"umbral_caracteres_pagina": 50, "table_structure_mode": "ACCURATE"}


def _prov(pagina: int, top: float, alto: float = 20) -> ProvenanceItem:
    """Procedencia como la da Docling para un PDF: origen abajo a la izquierda."""
    bbox = BoundingBox(l=50, t=top, r=550, b=top - alto, coord_origin=CoordOrigin.BOTTOMLEFT)
    return ProvenanceItem(page_no=pagina, bbox=bbox, charspan=(0, 0))


def _tabla(filas: list[list[str]], encabezado: bool = True) -> TableData:
    """Primera fila como encabezado de columnas (si `encabezado`) y primera columna, de filas."""
    data = TableData(num_rows=len(filas), num_cols=len(filas[0]))
    for i, fila in enumerate(filas):
        for j, texto in enumerate(fila):
            data.table_cells.append(TableCell(
                text=texto, start_row_offset_idx=i, end_row_offset_idx=i + 1,
                start_col_offset_idx=j, end_col_offset_idx=j + 1,
                column_header=encabezado and i == 0, row_header=j == 0 and (i > 0 or not encabezado)))
    return data


def _documento(nombre: str, paginas: int) -> DoclingDocument:
    doc = DoclingDocument(name=nombre)
    for pagina in range(1, paginas + 1):
        doc.add_page(page_no=pagina, size=Size(width=600, height=ALTO_PAGINA))
    return doc


def _texto(doc: DoclingDocument, label: DocItemLabel, texto: str, pagina: int, top: float,
           capa: ContentLayer = ContentLayer.BODY, alto: float = 20) -> None:
    doc.add_text(label=label, text=texto, prov=_prov(pagina, top, alto), content_layer=capa)


def _portada(doc: DoclingDocument, *textos: str) -> None:
    """Datos de portada al final del documento (página 1), para no mover los `self_ref` anteriores."""
    for n, texto in enumerate(textos):
        _texto(doc, DocItemLabel.TEXT, texto, 1, 300 - 20 * n)


def _encabezados_y_pies(doc: DoclingDocument, encabezado: str) -> None:
    for pagina in doc.pages:
        _texto(doc, DocItemLabel.PAGE_HEADER, encabezado, pagina, 790, FURNITURE)
        _texto(doc, DocItemLabel.PAGE_FOOTER, f"Página {pagina}", pagina, 30, FURNITURE)


# --- Moody's Local ------------------------------------------------------------------------------------------

MOODYS_CALIFICACIONES = [
    ["Calificación", "Actual", "Anterior"],
    ["Emisor en moneda local", "AA+.ar", "AA.ar"],
    ["Perspectiva", "Estable", "Positiva"],
]

MOODYS_INDICADORES = [
    ["", "31/12/23 12 Meses", "31/12/22 12 Meses", "30/06/23 6 Meses"],
    ["Ventas (millones de ARS)", "84.512", "61.207", "39.884"],
    ["EBITDA", "16.023", "10.716", "7.540"],
    ["Margen EBITDA (%)", "19,0%", "17,5%", "18,9%"],
    ["Deuda Total/EBITDA", "0,8x", "1,2x", "0,9x"],
]


def moodys_portada() -> DoclingDocument:
    """Portada con calificaciones e indicadores; fundamentos en la 2 y factores de cambio en la 3."""
    doc = _documento("moodys_portada", 3)
    _encabezados_y_pies(doc, "CORPORATIVOS - EMISORA EJEMPLO S.A.")
    doc.add_table(data=_tabla(MOODYS_CALIFICACIONES), prov=_prov(1, 740, 60))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Indicadores relevantes", 1, 640)
    doc.add_table(data=_tabla(MOODYS_INDICADORES), prov=_prov(1, 610, 100))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Fundamentos de la calificación", 2, 740)
    _texto(doc, DocItemLabel.TEXT, "La calificación refleja la posición competitiva de la compañía y su "
           "adecuada flexibilidad financiera.", 2, 700)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Factores que podrían generar una suba", 3, 740)
    _texto(doc, DocItemLabel.TEXT, "Una mejora sostenida de los márgenes con menor endeudamiento.", 3, 700)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Factores que podrían generar una baja", 3, 640)
    _texto(doc, DocItemLabel.TEXT, "Un deterioro sostenido de la liquidez podría presionar la nota.", 3, 600)
    _portada(doc, "Moody's Local Argentina", "10 de abril de 2024")
    return doc


def moodys_anexo() -> DoclingDocument:
    """Calificaciones en la portada y los indicadores en el «Anexo I» de la última página."""
    doc = _documento("moodys_anexo", 4)
    _encabezados_y_pies(doc, "FINANZAS CORPORATIVAS - EMISORA ANEXO S.A.")
    doc.add_table(data=_tabla(MOODYS_CALIFICACIONES), prov=_prov(1, 740, 60))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Fundamentos de la calificación", 1, 640)
    _texto(doc, DocItemLabel.TEXT, "La compañía mantiene una estructura de capital conservadora.", 1, 600)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Factores que podrían generar una baja", 2, 740)
    _texto(doc, DocItemLabel.TEXT, "Un aumento del endeudamiento por encima de 3,0x.", 2, 700)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Anexo I - Información financiera", 4, 740)
    doc.add_table(data=_tabla(MOODYS_INDICADORES), prov=_prov(4, 700, 100))
    _portada(doc, "Moody's Local Argentina", "12 de marzo de 2025")
    return doc


# --- FIX ----------------------------------------------------------------------------------------------------

FIX_RESUMEN = [
    ["Resumen Financiero (miles de ARS)", "dic-23", "dic-22", "dic-21"],
    ["EBITDA Operativo", "41.208.112", "30.115.903", "25.880.410"],
    ["Margen de EBITDA", "14,2", "13,1", "12,8"],
    ["Deuda Total Ajustada / EBITDA Operativo", "1,6", "2,0", "2,3"],
]


def fix_integral() -> DoclingDocument:
    """Calificaciones en textos sueltos (instrumento y nota en ítems distintos) y una figura en la portada."""
    doc = _documento("fix_integral", 3)
    doc.add_picture(prov=_prov(1, 790))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Factores relevantes de la calificación", 1, 720)
    _texto(doc, DocItemLabel.TEXT, "Sólida posición de negocio: la compañía lidera su mercado local.", 1, 690)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Calificaciones", 1, 600)
    for n, texto in enumerate(["Emisor de Largo Plazo", "AAA(arg)", "Perspectiva Estable"]):
        _texto(doc, DocItemLabel.TEXT, texto, 1, 570 - 30 * n)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Resumen Financiero", 2, 760)
    doc.add_table(data=_tabla(FIX_RESUMEN), prov=_prov(2, 720, 80))
    for pagina in doc.pages:
        _texto(doc, DocItemLabel.PAGE_FOOTER, f"Finanzas Corporativas | {pagina}", pagina, 30, FURNITURE)
    _portada(doc, "FIX SCR", "Emisora Integral S.A.", "15 de marzo de 2024")
    return doc


# --- UNTREF -------------------------------------------------------------------------------------------------

def untref_sin_tabla() -> DoclingDocument:
    """Dictamen sin tablas: la nota y los fundamentos están solo en el texto."""
    doc = _documento("untref_sin_tabla", 2)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Dictamen de calificación", 1, 760)
    _texto(doc, DocItemLabel.TEXT, "Calificación asignada a las obligaciones negociables: A+ (Perspectiva "
           "Estable).", 1, 720)
    _texto(doc, DocItemLabel.TEXT, "El emisor presenta una cartera diversificada y buena liquidez.", 1, 680)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Fundamentos", 2, 760)
    _texto(doc, DocItemLabel.TEXT, "Un deterioro de la cobranza podría afectar la calificación.", 2, 720)
    _portada(doc, "UNTREF ACR UP", "Emisora Social S.A.", "4 de junio de 2025")
    return doc


# --- El mismo emisor en dos fechas --------------------------------------------------------------------------

def _mismo_emisor(fecha: str, nota: str, filas: list[list[str]]) -> DoclingDocument:
    doc = _documento(f"mismo_emisor_{fecha}", 2)
    _encabezados_y_pies(doc, "CORPORATIVOS - EMISORA SERIE S.A.")
    _texto(doc, DocItemLabel.TEXT, f"Fecha de calificación: {fecha}", 1, 760)
    doc.add_table(data=_tabla([["Calificación", "Actual"], ["Emisor en moneda local", nota]]),
                  prov=_prov(1, 720, 40))
    doc.add_table(data=_tabla(filas), prov=_prov(2, 740, 60))
    return doc


def mismo_emisor_2023() -> DoclingDocument:
    """Primer informe del emisor: AA.ar y EBITDA de 2022."""
    return _mismo_emisor("2023-04-10", "AA.ar", [
        ["", "31/12/22 12 Meses"], ["EBITDA", "10.716"], ["Deuda Total/EBITDA", "1,2x"]])


def mismo_emisor_2024() -> DoclingDocument:
    """Informe siguiente del mismo emisor: baja a A+.ar y sube el endeudamiento."""
    return _mismo_emisor("2024-04-12", "A+.ar", [
        ["", "31/12/23 12 Meses"], ["EBITDA", "9.104"], ["Deuda Total/EBITDA", "2,6x"]])


# --- Tabla partida entre páginas ----------------------------------------------------------------------------

FLUJO = [
    ["Resumen Financiero (miles de ARS)", "dic-23", "dic-22", "dic-21"],
    ["Flujo de Caja", "", "", ""],
    ["EBITDA Operativo", "41.208.112", "30.115.903", "25.880.410"],
]

# Continuación en la página siguiente: mismo ancho y sin la fila de períodos; Docling marca su primera fila
# como encabezado de columnas.
FLUJO_SIGUE = [
    ["Inversiones de Capital", "(8.402.117)", "(6.950.330)", "(5.120.008)"],
    ["Flujo de Fondos Libre", "12.774.502", "9.034.881", "7.301.226"],
]

# Primera tabla de la página siguiente a la continuación: tampoco tiene períodos, pero es más angosta.
DEUDA = [
    ["Deuda de corto plazo", "1.200.000", "900.000"],
    ["Deuda de largo plazo", "5.400.000", "4.100.000"],
]


def tabla_partida() -> DoclingDocument:
    """Resumen financiero partido entre las páginas 2 y 3; en la 4, una tabla de otro ancho que no se une."""
    doc = _documento("tabla_partida", 4)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Resumen Financiero", 2, 760)
    doc.add_table(data=_tabla(FLUJO), prov=_prov(2, 200, 60))
    doc.add_table(data=_tabla(FLUJO_SIGUE), prov=_prov(3, 760, 40))
    _texto(doc, DocItemLabel.TEXT, "Fuente: estados contables de la compañía.", 3, 600)
    doc.add_table(data=_tabla(DEUDA, encabezado=False), prov=_prov(4, 760, 40))
    return doc


# --- Documento escaneado ------------------------------------------------------------------------------------

def escaneado() -> DoclingDocument:
    """Una página cuyo texto salió del OCR."""
    doc = _documento("escaneado", 1)
    _texto(doc, DocItemLabel.TEXT, "Calificación del emisor: BBB+(arg). Perspectiva Negativa.", 1, 700)
    return doc


# --- Una tabla a medida -------------------------------------------------------------------------------------

def fix_con_tabla(filas: list[list[str]], titulo: str = "Resumen Financiero",
                  textos: tuple[str, ...] = ()) -> DoclingDocument:
    """FIX con calificadora, emisor y fecha en la portada, `textos` sueltos y una tabla bajo `titulo`."""
    doc = _documento("fix_con_tabla", 2)
    _portada(doc, "FIX SCR", "Emisora Tabla S.A.", "15 de marzo de 2024", *textos)
    _texto(doc, DocItemLabel.SECTION_HEADER, titulo, 2, 760)
    doc.add_table(data=_tabla(filas), prov=_prov(2, 720, 80))
    return doc


def fix_sin_margen() -> DoclingDocument:
    """FIX con Ventas y EBITDA en millones de ARS para 12 meses y sin margen publicado."""
    return fix_con_tabla([
        ["Resumen Financiero (millones de ARS)", "dic-23 12 meses"],
        ["Ventas", "84.512"],
        ["EBITDA", "16.023"],
    ])


def moodys_con_tabla(filas: list[list[str]], titulo: str = "Anexo I - Información financiera",
                     titulo_despues: bool = False, previo: str | None = None,
                     resumen: list[list[str]] | None = None) -> DoclingDocument:
    """Moody's con calificadora y fecha en la portada y una tabla bajo `titulo` (o con el título después, en
    el orden de lectura, como a veces lo deja Docling), un párrafo `previo` justo antes de la tabla y, si se
    da, una tabla `resumen` en la portada."""
    doc = _documento("moodys_con_tabla", 2)
    if resumen:
        doc.add_table(data=_tabla(resumen), prov=_prov(1, 600, 60))
    _portada(doc, "Moody's Local Argentina", "Emisora Tabla S.A.", "12 de marzo de 2025")
    if previo:
        _texto(doc, DocItemLabel.TEXT, previo, 2, 780)
    if not titulo_despues:
        _texto(doc, DocItemLabel.SECTION_HEADER, titulo, 2, 760)
    doc.add_table(data=_tabla(filas), prov=_prov(2, 720, 80))
    if titulo_despues:
        _texto(doc, DocItemLabel.TEXT, titulo, 2, 400)
    return doc


def fix_tabla_que_sigue(primera: list[list[str]], segunda: list[list[str]], titulo: str | None = None,
                        etiqueta: DocItemLabel = DocItemLabel.SECTION_HEADER, pie: str | None = None,
                        en_otra_pagina: str | None = None, encabezado: str | None = None) -> DoclingDocument:
    """FIX con el «Resumen Financiero» en la página 2 y otra tabla al empezar la 3, con `titulo` (con
    `etiqueta`) si se da. La segunda trae una nota con fecha, así que la ingesta no las une. `pie` va al pie
    de la página 2, después de la primera tabla, `en_otra_pagina` es un título de la página 1 y `encabezado`,
    un encabezado de página que Docling dejó en el cuerpo de las páginas 2 y 3, a la misma altura."""
    doc = _documento("fix_tabla_que_sigue", 3)
    if en_otra_pagina:
        _texto(doc, DocItemLabel.SECTION_HEADER, en_otra_pagina, 1, 700)
    _portada(doc, "FIX SCR", "Emisora Tabla S.A.", "15 de marzo de 2024")
    if encabezado:
        _texto(doc, DocItemLabel.SECTION_HEADER, encabezado, 2, 805)
    _texto(doc, DocItemLabel.SECTION_HEADER, "Resumen Financiero", 2, 760)
    doc.add_table(data=_tabla(primera), prov=_prov(2, 720, 80))
    if pie:
        _texto(doc, DocItemLabel.TEXT, pie, 2, 300)
    if encabezado:
        _texto(doc, DocItemLabel.SECTION_HEADER, encabezado, 3, 805)
    if titulo:
        _texto(doc, etiqueta, titulo, 3, 790)
    doc.add_table(data=_tabla(segunda, encabezado=False), prov=_prov(3, 760, 60))
    return doc


# --- Notas de emisor (D01c) -----------------------------------------------------------------------------

def fix_notas(textos: list[str], calificaciones: list[list[str]] | None = None,
              seccion: str = "Factores relevantes de la calificación") -> DoclingDocument:
    """FIX con una tabla de calificaciones opcional en la página 1 y `textos` bajo `seccion` en la 2."""
    doc = _documento("fix_notas", 2)
    if calificaciones:
        doc.add_table(data=_tabla(calificaciones), prov=_prov(1, 740, 60))
    _texto(doc, DocItemLabel.SECTION_HEADER, seccion, 2, 760)
    for n, texto in enumerate(textos):
        _texto(doc, DocItemLabel.TEXT, texto, 2, 720 - 30 * n)
    _portada(doc, "FIX SCR", "Emisora Notas S.A.", "15 de marzo de 2024", "Resumen Financiero")
    return doc


def moodys_notas(calificaciones: list[list[str]], seccion: str = "Fundamentos de la calificación",
                 textos: tuple[str, ...] = ()) -> DoclingDocument:
    """Moody's de portada con una tabla de calificaciones y `textos` bajo `seccion` en la página 2."""
    doc = _documento("moodys_notas", 2)
    doc.add_table(data=_tabla(calificaciones), prov=_prov(1, 740, 60))
    _texto(doc, DocItemLabel.SECTION_HEADER, "Indicadores relevantes", 1, 640)
    _texto(doc, DocItemLabel.SECTION_HEADER, seccion, 2, 760)
    for n, texto in enumerate(textos):
        _texto(doc, DocItemLabel.TEXT, texto, 2, 720 - 30 * n)
    _portada(doc, "Moody's Local Argentina", "10 de abril de 2024")
    return doc


# --- Convertidor falso --------------------------------------------------------------------------------------

class ConvertidorFalso:
    """Reemplaza a Docling: devuelve `construir()` y cuenta las llamadas; un PDF de `fallan` lanza."""

    def __init__(self, construir: Callable[[], DoclingDocument], paginas_ocr: tuple[int, ...] = (),
                 fallan: tuple[str, ...] = ()) -> None:
        self.construir, self.paginas_ocr, self.fallan = construir, paginas_ocr, fallan
        self.llamadas = 0

    def __call__(self, pdf: Path, config: dict) -> Conversion:
        if pdf.name in self.fallan:
            raise RuntimeError("PDF ilegible")
        self.llamadas += 1
        return Conversion(self.construir(), self.paginas_ocr, "cpu", "falso", ())


# --- PDF ----------------------------------------------------------------------------------------------------

def pdf_vacio(nombre: str, paginas: int = 6) -> bytes:
    """Un PDF real sin texto, del tamaño de las páginas de los documentos falsos; el nombre cambia su hash."""
    with pymupdf.open() as pdf:
        for _ in range(paginas):
            pdf.new_page(width=600, height=ALTO_PAGINA)
        pdf.set_metadata({"title": nombre})
        return pdf.tobytes()


ROJO, AZUL, GRIS, NEGRO = (0.8, 0.0, 0.2), (0.0, 0.3, 0.6), (0.2, 0.2, 0.2), (0.0, 0.0, 0.0)
# Cada entrada: (etiqueta, tramos (texto, negrita, color, tamaño), página, top con origen abajo a la izq.).
Entrada = tuple[DocItemLabel, list[tuple[str, bool, tuple, float]], int, float]
_CON_TIPOGRAFIA: list[Entrada] = [
    (DocItemLabel.SECTION_HEADER, [("Perfil del Negocio", True, ROJO, 12)], 1, 760),
    (DocItemLabel.SECTION_HEADER, [("Segmento Ganadero", True, GRIS, 10)], 1, 720),
    (DocItemLabel.TEXT, [("Sólido perfil operativo:", True, GRIS, 10),
                         (" la empresa lidera su mercado.", False, GRIS, 10)], 1, 680),
    (DocItemLabel.TEXT, [("Deuda Total y Endeudamiento", True, GRIS, 10)], 1, 640),
    (DocItemLabel.TEXT, [("La compañía exporta el 40% de su producción.", False, GRIS, 10)], 1, 600),
    (DocItemLabel.SECTION_HEADER, [("Perfil Financiero", True, ROJO, 12)], 2, 760),
    (DocItemLabel.SECTION_HEADER, [("Rentabilidad", True, GRIS, 10)], 2, 720),
    (DocItemLabel.TEXT, [("El margen EBITDA fue de 19%.", False, GRIS, 10)], 2, 680),
]
ALTO_LINEA = 12  # alto de la caja de Docling de cada entrada: un renglón
TITULO_PARTIDO = [  # dos renglones seguidos de la misma letra: PyMuPDF los pone en un mismo bloque
    (DocItemLabel.SECTION_HEADER, [("Obligaciones Negociables Clase XIII hasta", True, NEGRO, 10)], 1, 630),
    (DocItemLabel.SECTION_HEADER, [("USD 15 millones)", True, NEGRO, 10)], 1, 630 - ALTO_LINEA),
]
_MOODYS_TIPOGRAFIA: list[Entrada] = [
    (DocItemLabel.SECTION_HEADER, [("RESUMEN", True, NEGRO, 12)], 1, 760),
    (DocItemLabel.TEXT, [("Moody's Local afirma la calificación de la compañía.", False, NEGRO, 10)], 1, 730),
    (DocItemLabel.SECTION_HEADER, [("Sólidos márgenes de rentabilidad", True, NEGRO, 10)], 1, 700),
    (DocItemLabel.TEXT, [("Diversiﬁcación moderada:", True, NEGRO, 10),
                         (" la empresa opera en dos cuencas.", False, NEGRO, 10)], 1, 670),
    *TITULO_PARTIDO,
    (DocItemLabel.TEXT, [("Se emitieron en marzo de 2024.", False, NEGRO, 10)], 1, 570),
    (DocItemLabel.SECTION_HEADER, [("Fortalezas crediticias", True, AZUL, 12)], 1, 530),
    (DocItemLabel.TEXT, [("Operaciones integradas.", False, NEGRO, 10)], 1, 500),
]


def documento_tipografico(nombre: str, entradas: list[Entrada], paginas: int) -> DoclingDocument:
    """El `DoclingDocument` de unas entradas: el texto de cada una, con las ligaduras separadas (Docling)."""
    doc = _documento(nombre, paginas)
    for etiqueta, tramos, pagina, top in entradas:
        texto = unicodedata.normalize("NFKC", "".join(t[0] for t in tramos))
        _texto(doc, etiqueta, texto, pagina, top, alto=ALTO_LINEA)
    return doc


def pdf_tipografico(entradas: list[Entrada], paginas: int, colores: bool = True,
                    sin_texto: tuple[int, ...] = ()) -> bytes:
    """El PDF de unas entradas: cada texto en la caja de su ítem; sin `colores`, todo en gris; las páginas de
    `sin_texto` quedan sin capa de texto (como una escaneada)."""
    with pymupdf.open() as pdf:
        for _ in range(paginas):
            pdf.new_page(width=600, height=ALTO_PAGINA)
        for _, tramos, pagina, top in entradas:
            if pagina in sin_texto:
                continue
            x = 50
            for texto, negrita, color, tamano in tramos:
                fuente = pymupdf.Font("hebo" if negrita else "helv")
                escritor = pymupdf.TextWriter(pdf[pagina - 1].rect)
                escritor.append((x, ALTO_PAGINA - top + 9), texto, font=fuente, fontsize=tamano)
                escritor.write_text(pdf[pagina - 1], color=color if colores else GRIS)
                x += fuente.text_length(texto, tamano)
        return pdf.tobytes()


def con_tipografia() -> DoclingDocument:
    """Un FIX: dos secciones en rojo, una subsección en gris en cada una, un rótulo y una negrita entera."""
    return documento_tipografico("con_tipografia", _CON_TIPOGRAFIA, 2)


def pdf_con_tipografia(colores: bool = True, sin_texto: tuple[int, ...] = ()) -> bytes:
    """El PDF de `con_tipografia()`."""
    return pdf_tipografico(_CON_TIPOGRAFIA, 2, colores, sin_texto)


def moodys_tipografia() -> DoclingDocument:
    """Un Moody's: «RESUMEN» en negro del tamaño del título azul, una fortaleza en negro más chica, un rótulo
    con «ﬁ» en el PDF y «fi» en Docling, y un título partido en dos líneas."""
    return documento_tipografico("moodys_tipografia", _MOODYS_TIPOGRAFIA, 1)


def pdf_moodys_tipografia() -> bytes:
    """El PDF de `moodys_tipografia()`."""
    return pdf_tipografico(_MOODYS_TIPOGRAFIA, 1)
