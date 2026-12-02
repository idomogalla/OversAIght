"""Criterios 1 a 8 de D01c (nota de emisor única): la tabla gana, «desde», «ME», unicidad, terceros, glosario
y definiciones."""
import shutil
from contextlib import closing

import pytest
from documentos_falsos import CONFIG, ConvertidorFalso, fix_con_tabla, fix_notas, moodys_notas

from oversaight import base, documento, escalas, perfiles, rutas
from oversaight.base import escribir
from oversaight.documento import Documento
from oversaight.extraccion.reglas import extraer
from oversaight.ingesta import Ingesta
from oversaight.registro import Corrida
from oversaight.schema import Evidence, RatingObservation, ReportExtraction, ReportInfo

CONFIG_REAL = rutas.RAIZ / "config/sistema"
CUIT = "30500000003"
DOC_ID = f"{CUIT}-EMISOR-FIX-20240315"
CALIFICACIONES_FIX = [["Calificación", "Actual"], ["Emisor de Largo Plazo", "A-(arg)"],
                      ["Emisor de Corto Plazo", "A2(arg)"]]


@pytest.fixture
def sistema(repo):
    """El repo de prueba con los perfiles, las escalas y las secciones del sistema, y un catálogo."""
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copy(CONFIG_REAL / "confianza.yaml", repo / "config/sistema/confianza.yaml")
    for nombre in ("escalas.yaml", "secciones.yaml"):
        shutil.copy(CONFIG_REAL / nombre, repo / "config/sistema" / nombre)
    (repo / "data/corpus").mkdir(parents=True, exist_ok=True)
    (repo / "data/corpus/manifest.csv").write_text(f"doc_id,file_name,cuit\n{DOC_ID},x.pdf,{CUIT}\n",
                                                   encoding="utf-8")
    return repo


def _extraer(pdf, construir):
    with Corrida("test") as corrida:
        ingesta = Ingesta(CONFIG, corrida, ConvertidorFalso(construir))
        leido = documento.leer(ingesta.documento("DOC", pdf, True))
    return extraer(leido, perfiles.cargar(), escalas.cargar())


def _notas(resultado) -> list[tuple]:
    return [(n.instrument_type, n.currency_scope, n.rating, n.revision.senales if n.revision else [])
            for n in resultado.extraccion.ratings]


def test_la_nota_de_emisor_de_la_tabla_gana_sobre_la_del_texto(sistema, pdf):
    """Criterio 1."""
    texto = "FIX confirmó la calificación de Emisor de Largo Plazo en A(arg) y asignó A(arg) a las ON."
    resultado = _extraer(pdf, lambda: fix_notas([texto], CALIFICACIONES_FIX))
    emisor = [n for n in _notas(resultado) if n[0] == "issuer_long_term"]
    assert emisor == [("issuer_long_term", "unspecified", "A-(arg)", [])]


def test_la_nota_que_sigue_a_desde_no_es_otra_vigente_y_la_de_emisor_queda_pendiente(sistema, pdf):
    """Criterio 2."""
    texto = "FIX bajó la calificación de Emisor de Largo Plazo a Categoría BBB(arg) desde Categoría A(arg)."
    resultado = _extraer(pdf, lambda: fix_notas([texto]))
    assert _notas(resultado) == [("issuer_long_term", "unspecified", "BBB(arg)", ["nota_con_desde"])]
    assert resultado.extraccion.ratings[0].revision.estado == "pendiente"


def test_me_es_moneda_extranjera_en_moodys(sistema, pdf):
    """Criterio 3."""
    calificaciones = [["Calificación", "Actual"], ["Calificación de emisor en moneda local (ML)", "AA-.ar"],
                      ["Calificación de emisor en ME", "A+.ar"]]
    resultado = _extraer(pdf, lambda: moodys_notas(calificaciones))
    alcances = {n.rating: n.currency_scope for n in resultado.extraccion.ratings}
    assert alcances == {"AA-.ar": "local", "A+.ar": "foreign"}


def _nota(instrumento: str, tipo: str, nota: str) -> RatingObservation:
    return RatingObservation(
        instrument=instrumento, instrument_type=tipo, rating=nota,
        metodo_extraccion="regla", evidence=[Evidence(page=1, quote=f"{instrumento} {nota}")],
    )


def _escribir(*notas: RatingObservation) -> list[tuple]:
    """Escribe un informe aprobado con esas notas; devuelve (tabla, nota, señales) de cada una."""
    informe = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2024-03-15",
                         evidence=[Evidence(page=1, quote="Emisor SA")])
    with closing(base.escritura()) as conexion:
        base.migrar(conexion)
        extraccion = ReportExtraction(report=informe, ratings=list(notas))
        documento = Documento(DOC_ID.ljust(64, "0"), "c0nf1g", (), (), ())
        escribir.guardar(conexion, "run", DOC_ID, escribir.Paquete(extraccion, documento))
        final = [("nota", f["nota"], "[]") for f in conexion.execute("SELECT nota FROM nota ORDER BY nota")]
        pendientes = [("pendiente", f[0], f[1]) for f in conexion.execute(
            "SELECT dato ->> '$.rating', senales FROM pendiente WHERE tipo_dato = 'nota' ORDER BY 1")]
    return final + pendientes


def test_dos_notas_de_emisor_distintas_del_mismo_tipo_y_alcance_van_las_dos_a_pendiente(sistema):
    """Criterio 4: distinto texto de instrumento, misma clave; con la misma nota, una sola."""
    distintas = _escribir(_nota("Emisor de Largo Plazo", "issuer_long_term", "BBB(arg)"),
                          _nota("emisor de largo plazo", "issuer_long_term", "A(arg)"))
    assert distintas == [("pendiente", "A(arg)", '["clave_repetida"]'),
                         ("pendiente", "BBB(arg)", '["clave_repetida"]')]
    iguales = _escribir(_nota("Emisor de Largo Plazo", "issuer_long_term", "BBB(arg)"),
                        _nota("emisor de largo plazo", "issuer_long_term", "BBB(arg)"))
    assert iguales == [("nota", "BBB(arg)", "[]")]


def test_dos_series_de_obligaciones_negociables_siguen_entrando_las_dos(sistema):
    """Criterio 5."""
    series = _escribir(_nota("ON Serie I", "debt_instrument", "A(arg)"),
                       _nota("ON Serie II", "debt_instrument", "BBB(arg)"))
    assert series == [("nota", "A(arg)", "[]"), ("nota", "BBB(arg)", "[]")]


def test_la_nota_de_un_accionista_leida_como_del_emisor_lleva_las_dos_a_pendiente(sistema, pdf):
    """Criterio 6: las reglas no reconocen al tercero; la unicidad frena las dos."""
    textos = ["FIX asignó en AA(arg) la calificación de emisor de largo plazo de la compañía.",
              "Los accionistas son YPF S.A. (calificada por FIX en 'AAA(arg)') y otros."]
    resultado = _extraer(pdf, lambda: fix_notas(textos))
    assert [(n[0], n[2]) for n in _notas(resultado)] == [("issuer_long_term", "AA(arg)"),
                                                          ("issuer_long_term", "AAA(arg)")]
    filas = _escribir(*resultado.extraccion.ratings)
    assert filas == [("pendiente", "AA(arg)", '["clave_repetida"]'),
                     ("pendiente", "AAA(arg)", '["clave_repetida"]')]


def test_el_glosario_no_da_metricas_ni_notas(sistema, pdf):
    """Criterio 7: una tabla de métricas o una nota en una sección `metodologia_glosario`."""
    filas = [["Resumen Financiero (miles de ARS)", "31/12/23 12 meses"], ["EBITDA", "100"]]
    en_resumen = _extraer(pdf, lambda: fix_con_tabla(filas, textos=("Resumen Financiero",)))
    en_glosario = _extraer(pdf, lambda: fix_con_tabla(filas, titulo="Glosario",
                                                      textos=("Resumen Financiero",)))
    assert [m.value_raw for m in en_resumen.extraccion.metrics] == ["100"]
    assert en_glosario.extraccion.metrics == []
    texto = ("Las obligaciones negociables Clase I están calificadas en AA.ar.",)  # ON: no la tapa la tabla
    portada = [["Calificación", "Actual"], ["Emisor en moneda local", "AA+.ar"]]
    fuera = _extraer(pdf, lambda: moodys_notas(portada, textos=texto))
    dentro = _extraer(pdf, lambda: moodys_notas(portada, "Definición de las calificaciones asignadas", texto))
    assert sorted(n[2] for n in _notas(fuera)) == ["AA+.ar", "AA.ar"]
    assert [n[2] for n in _notas(dentro)] == ["AA+.ar"]


def test_las_definiciones_de_la_escala_no_dan_notas(sistema, pdf):
    """Criterio 8: en el dictamen de FIX, sin tabla que las tape, y en Moody's fuera del glosario."""
    dictamen = ["El Consejo de Calificación de FIX confirmó en la Categoría A-(arg) a la calificación de "
                "Emisor de Largo Plazo de la compañía.",
                'Categoría A(arg): "A" nacional implica una sólida calidad crediticia frente a otros.',
                'Categoría "BBB(arg)": "BBB" nacional implica una adecuada calidad crediticia.']
    fix = _extraer(pdf, lambda: fix_notas(dictamen, seccion="Anexo IV. Dictamen de Calificación"))
    assert _notas(fix) == [("issuer_long_term", "unspecified", "A-(arg)", [])]
    definicion = ("→ BBB.ar: Emisores o emisiones calificados en BBB.ar con una calidad crediticia promedio "
                  "en comparación con otros emisores locales del emisor.")
    portada = [["Calificación", "Actual"], ["Emisor en moneda local", "AA+.ar"]]
    moodys = _extraer(pdf, lambda: moodys_notas(portada, textos=(definicion,)))
    assert [n[2] for n in _notas(moodys)] == ["AA+.ar"]
