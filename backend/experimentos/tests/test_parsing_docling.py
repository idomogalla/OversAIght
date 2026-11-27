"""Backend `docling` de parse_pdf: lee los artefactos que deja la ingesta (sin Docling real)."""
from fixtures.docling_manual import construir_fix_partida, construir_moodys

from oversaight_experimentos.validation import locate_quote


def test_locate_quote_sobre_backend_docling(parsear_docling):
    doc = parsear_docling(construir_moodys())

    assert doc.backend == "docling" and doc.n_pages == 3
    assert locate_quote(doc, "Esperamos que el endeudamiento se mantenga") == [1]
    indicadores = next(t for t in doc.tablas if t.pagina == 2)
    assert indicadores.celdas[0][1].encabezado_columna and indicadores.celdas[1][0].encabezado_fila
    assert doc.items and all(i.bloque_ref.startswith("#/") for i in doc.items)


def test_entrega_las_tablas_unidas_con_la_pagina_de_cada_fila(parsear_docling):
    doc = parsear_docling(construir_fix_partida())

    resumen, deuda = doc.tablas
    assert resumen.paginas_por_fila == [2, 2, 2, 3, 3]
    assert resumen.celdas[-1][0].texto == "Flujo de Fondos Libre"
    assert (deuda.pagina, deuda.paginas_por_fila) == (4, [4, 4])
