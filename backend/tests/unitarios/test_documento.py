"""Criterios 2 y 3 de D0b: la lectura trae la procedencia de cada ítem y tabla, el OCR y las tablas unidas;
criterio 4 de D07c: la tipografía se aplica en formato Docling."""
import json

from docling_core.types.doc import DoclingDocument, InlineGroup, RefItem
from documentos_falsos import (
    CONFIG,
    ConvertidorFalso,
    con_tipografia,
    moodys_portada,
    pdf_con_tipografia,
    tabla_partida,
)

from oversaight import documento
from oversaight.ingesta import Ingesta
from oversaight.registro import Corrida


def _leer(repo, pdf, convertir):
    with Corrida("test") as corrida:
        return documento.leer(Ingesta(CONFIG, corrida, convertir).documento("DOC", pdf))


def test_items_y_tablas_con_su_procedencia_y_el_ocr(repo, pdf):
    leido = _leer(repo, pdf, ConvertidorFalso(moodys_portada, paginas_ocr=(2,)))

    items = {item.bloque_ref: item for item in leido.items}
    encabezado, parrafo = items["#/texts/0"], items["#/texts/8"]
    assert (encabezado.texto, encabezado.etiqueta, encabezado.pagina, encabezado.bbox, encabezado.capa) == (
        "CORPORATIVOS - EMISORA EJEMPLO S.A.", "page_header", 1, (50.0, 790.0, 550.0, 770.0), "furniture")
    assert (parrafo.etiqueta, parrafo.pagina, parrafo.bbox, parrafo.capa) == (
        "text", 2, (50.0, 700.0, 550.0, 680.0), "body")
    assert parrafo.texto.startswith("La calificación refleja")

    indicadores = leido.tablas[1]
    assert (indicadores.bloque_ref, indicadores.pagina, indicadores.capa) == ("#/tables/1", 1, "body")
    assert indicadores.procedencia == ((1, (50.0, 610.0, 550.0, 510.0)),)
    ebitda = indicadores.filas[2][0]
    assert (ebitda.texto, ebitda.fila, ebitda.columna, ebitda.encabezado_fila) == ("EBITDA", 2, 0, True)
    periodo = indicadores.filas[0][1]
    assert (periodo.texto, periodo.encabezado_columna) == ("31/12/23 12 Meses", True)

    assert leido.paginas_ocr == (2,)


def test_tabla_partida_se_lee_como_una_sola(repo, pdf):
    leido = _leer(repo, pdf, ConvertidorFalso(tabla_partida))

    assert len(leido.tablas) == 2
    unida, deuda = leido.tablas
    assert [fila[0].texto for fila in unida.filas] == [
        "Resumen Financiero (miles de ARS)", "Flujo de Caja", "EBITDA Operativo",
        "Inversiones de Capital", "Flujo de Fondos Libre"]
    assert [celda.fila for celda in unida.filas[4]] == [4, 4, 4, 4]
    assert unida.paginas_por_fila == (2, 2, 2, 3, 3)
    assert [pagina for pagina, _ in unida.procedencia] == [2, 3]
    assert (unida.bloque_ref, unida.pagina) == ("#/tables/0", 2)
    assert deuda.paginas_por_fila == (4, 4)
    encabezados = [any(c.encabezado_columna for c in fila) for fila in unida.filas]
    assert encabezados == [True, False, False, False, False]


def test_la_tipografia_se_aplica_en_formato_docling(repo, pdf):
    """Criterio 4 de D07c: nivel del título e `InlineGroup` con el rótulo; el párrafo se lee completo."""
    pdf.write_bytes(pdf_con_tipografia())
    with Corrida("test") as corrida:
        carpeta = Ingesta(CONFIG, corrida, ConvertidorFalso(con_tipografia)).documento("DOC", pdf)
    original = {item.text: item.self_ref for item in con_tipografia().texts}
    parrafo = "Sólido perfil operativo: la empresa lidera su mercado."

    leido = documento.leer(carpeta)

    items = {item.texto: item for item in leido.items}
    assert [items[t].nivel for t in ("Perfil del Negocio", "Segmento Ganadero")] == [1, 2]
    rotulo = "Sólido perfil operativo:"
    assert (items[parrafo].bloque_ref, items[parrafo].rotulo) == (original[parrafo], rotulo)
    assert sum(item.rotulo is not None for item in leido.items) == 1
    assert rotulo not in items  # el rótulo no se lee además como un ítem suelto
    doc = DoclingDocument.load_from_json(carpeta / "docling.json")
    documento.aplicar_tipografia(doc, json.loads((carpeta / "tipografia.json").read_text(encoding="utf-8")))
    grupo = RefItem(cref=original[parrafo]).resolve(doc).parent.resolve(doc)
    negrita, resto = (hijo.resolve(doc) for hijo in grupo.children)
    assert (isinstance(grupo, InlineGroup), negrita.text, negrita.formatting.bold) == (True, rotulo, True)
    assert resto.self_ref == original[parrafo]
    markdown = (carpeta / "documento.md").read_text(encoding="utf-8")
    assert "## Perfil del Negocio" in markdown and "### Segmento Ganadero" in markdown
    assert "**Sólido perfil operativo:** la empresa lidera su mercado." in markdown
