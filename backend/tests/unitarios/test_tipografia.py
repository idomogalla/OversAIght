"""Criterios 1 y 2 de D07c y 1 a 3 de D07d: la tipografía del PDF da el nivel de cada título, los títulos
partidos y el rótulo de cada párrafo."""
from docling_core.types.doc import DocItemLabel
from documentos_falsos import (
    NEGRO,
    TITULO_PARTIDO,
    con_tipografia,
    documento_tipografico,
    moodys_tipografia,
    pdf_con_tipografia,
    pdf_moodys_tipografia,
    pdf_tipografico,
    pdf_vacio,
)

from oversaight.ingesta import tipografia


def _leer(tmp_path, contenido: bytes) -> tuple[dict, dict]:
    """Lo que lee la tipografía, con el texto de cada ítem en lugar de su `self_ref`."""
    ruta = tmp_path / "informe.pdf"
    ruta.write_bytes(contenido)
    doc = con_tipografia()
    leido = tipografia.leer(ruta, doc)
    textos = {item.self_ref: item.text for item in doc.texts}
    return ({textos[ref]: nivel for ref, nivel in leido["niveles"].items()},
            {textos[ref]: rotulo for ref, rotulo in leido["rotulos"].items()})


def test_el_subtitulo_gris_es_nivel_2_y_solo_es_rotulo_la_negrita_que_termina_en_dos_puntos(tmp_path):
    niveles, rotulos = _leer(tmp_path, pdf_con_tipografia())

    assert niveles == {"Segmento Ganadero": 2, "Rentabilidad": 2}
    assert rotulos == {"Sólido perfil operativo: la empresa lidera su mercado.": "Sólido perfil operativo:"}


def test_sin_titulos_en_color_o_sin_capa_de_texto_todo_queda_en_nivel_1(tmp_path):
    niveles_sin_color, _ = _leer(tmp_path, pdf_con_tipografia(colores=False))
    niveles_escaneada, _ = _leer(tmp_path, pdf_con_tipografia(sin_texto=(2,)))  # el rojo de la 1 sí está
    niveles_sin_texto, rotulos_sin_texto = _leer(tmp_path, pdf_vacio("escaneado", paginas=2))

    assert niveles_sin_color == {}
    assert niveles_escaneada == {"Segmento Ganadero": 2}  # «Rentabilidad», en la página sin texto, queda en 1
    assert (niveles_sin_texto, rotulos_sin_texto) == ({}, {})


def _por_texto(tmp_path, contenido: bytes, doc) -> dict:
    """Lo que lee la tipografía, con el texto de cada ítem en lugar de su `self_ref`."""
    ruta = tmp_path / "informe.pdf"
    ruta.write_bytes(contenido)
    leido = tipografia.leer(ruta, doc)
    textos = {item.self_ref: item.text for item in doc.texts}
    return {"niveles": {textos[ref]: nivel for ref, nivel in leido["niveles"].items()},
            "continuaciones": {textos[ref]: textos[primero]
                               for ref, primero in leido["continuaciones"].items()},
            "rotulos": {textos[ref]: rotulo for ref, rotulo in leido["rotulos"].items()}}


def test_un_titulo_negro_del_tamano_del_titulo_en_color_queda_en_nivel_1(tmp_path):
    """Criterio 1 de D07d: «RESUMEN» (negro de 12 pt, como el título azul) es sección; la fortaleza, no."""
    leido = _por_texto(tmp_path, pdf_moodys_tipografia(), moodys_tipografia())

    assert "RESUMEN" not in leido["niveles"]
    assert leido["niveles"]["Sólidos márgenes de rentabilidad"] == 2


def test_dos_titulos_seguidos_con_la_misma_letra_uno_debajo_del_otro_son_uno_solo(tmp_path):
    """Criterio 2 de D07d: se unen solo con la misma letra y a no más de una línea."""
    segunda = DocItemLabel.SECTION_HEADER
    otra_letra = [TITULO_PARTIDO[0], (segunda, [("USD 15 millones)", False, NEGRO, 10)], 1, 618)]
    lejos = [TITULO_PARTIDO[0], (segunda, [("USD 15 millones)", True, NEGRO, 10)], 1, 570)]

    unido = _por_texto(tmp_path, pdf_moodys_tipografia(), moodys_tipografia())["continuaciones"]
    casos = [_por_texto(tmp_path, pdf_tipografico(entradas, 1), documento_tipografico("caso", entradas, 1))
             for entradas in (otra_letra, lejos)]

    assert unido == {"USD 15 millones)": "Obligaciones Negociables Clase XIII hasta"}
    assert [caso["continuaciones"] for caso in casos] == [{}, {}]


def test_el_rotulo_con_una_ligadura_en_el_pdf_sale_completo(tmp_path):
    """Criterio 3 de D07d: «\ufb01» es un carácter en el PDF y «fi», dos, en Docling."""
    rotulos = _por_texto(tmp_path, pdf_moodys_tipografia(), moodys_tipografia())["rotulos"]

    parrafo = "Diversificación moderada: la empresa opera en dos cuencas."
    assert rotulos == {parrafo: "Diversificación moderada:"}
