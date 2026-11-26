"""Criterios 1 a 3 de D07b: la categoría de un título según `config/sistema/secciones.yaml`."""
import pytest
from pydantic import ValidationError

from oversaight import secciones

FIX, MOODYS = "FIX SCR", "Moody's Local AR"


@pytest.mark.parametrize(("titulos", "esperada"), [
    ([(FIX, "Sensibilidad de la calificación"), (FIX, "SENSIBILIDAD DE LA CALIFICACION:"),
      (MOODYS, "Factores que pueden generar un deterioro de la calificación"),
      (MOODYS, "Factores que pueden generar una mejora de la calificación")], "sensibilidad"),
    ([(FIX, "Factores relevantes de la calificación"), (FIX, "Factores Relevantes de la Calificación."),
      (MOODYS, "Fortalezas crediticias"), (MOODYS, "RESUMEN")], "fundamentos"),
    ([(FIX, "Anexo II. Glosario"), (FIX, "Anexo III. Glosario"), (MOODYS, "Anexo III: GLOSARIO TÉCNICO"),
      (MOODYS, "Metodología Utilizada.")], "metodologia_glosario"),
    ([(FIX, "Riesgo del Sector"), (MOODYS, "Principales aspectos crediticios Estabilidad del sector"),
      (MOODYS, "Análisis de los factores estándares de calificación Estabilidad del sector")],
     "riesgo_regulatorio_sectorial"),
    ([(FIX, "Factores ESG"), (FIX, "Factores ambientales, sociales y de gobierno corporativo (ESG)"),
      (MOODYS, "Ambientales"), (MOODYS, "Gobierno corporativo")], "esg"),  # en FIX, gobierno_corporativo
])
def test_las_variantes_de_un_concepto_dan_la_misma_categoria(titulos, esperada):
    reglas = secciones.cargar()

    assert {reglas.categoria(calificadora, titulo) for calificadora, titulo in titulos} == {esperada}


@pytest.mark.parametrize("calificadora", [FIX, MOODYS, "UNTREF ACR UP", None])
def test_un_titulo_sin_regla_queda_otra_sin_fallar(calificadora):
    reglas = secciones.cargar()

    assert reglas.categoria(calificadora, "Conservas de pimientos y tomates (12% de las ventas)") == "otra"
    assert reglas.categoria(calificadora, None) == "otra"


CATEGORIAS = {"fundamentos": "Fundamentos.", "otra": "Lo demás."}


@pytest.mark.parametrize("config", [
    {"categorias": CATEGORIAS, "comun": {"falsos": ["(sin cerrar"]}},
    {"categorias": CATEGORIAS, "comun": {"reglas": [{"categoria": "inventada", "titulos": ["x"]}]}},
    {"categorias": {"fundamentos": "  ", "otra": "Lo demás."}, "comun": {}},
    {"categorias": {"fundamentos": "Fundamentos."}, "comun": {}},
])
def test_un_yaml_con_regex_invalida_o_categoria_sin_describir_no_carga(config):
    with pytest.raises(ValidationError):
        secciones.Secciones.model_validate(config)


@pytest.mark.parametrize(("calificadora", "titulo"), [
    (FIX, "Finanzas Corporativas"), (FIX, "La Perspectiva es Estable."),
    (FIX, "El Rating Watch es Negativo."),
    (MOODYS, "Argentina"), (MOODYS, "MOODY'S LOCAL | ARGENTINA"), (MOODYS, "FIGURA 3: Liquidez"),
    (MOODYS, "romina.retamal@moodys.com"), (MOODYS, "8 de enero de 2025"), (FIX, "Perspectiva"),
])
def test_los_titulos_falsos_de_la_exploracion_son_falsos(calificadora, titulo):
    """Criterio 4, del lado del YAML: los encabezados y oraciones que vio la exploración no abren sección."""
    assert secciones.cargar().es_falso(calificadora, titulo)


@pytest.mark.parametrize(("calificadora", "texto"), [
    (FIX, "La reproducción o distribución total o parcial de este informe por terceros está prohibida."),
    (FIX, "TODAS LAS CALIFICACIONES CREDITICIAS DE FIX SCR S.A. ESTÁN SUJETAS A CIERTAS LIMITACIONES."),
    (MOODYS, "© 2024 Moody's Corporation, Moody's Investors Service, Inc. Todos los derechos reservados."),
    (MOODYS, "LAS CALIFICACIONES CREDITICIAS EMITIDAS POR LAS FILIALES DE CALIFICACIÓN DE MOODY'S…"),
])
def test_el_comienzo_del_descargo_de_cada_calificadora_se_reconoce(calificadora, texto):
    """Criterio 6, del lado del YAML: las frases fijas con que empieza el descargo de FIX y de Moody's."""
    reglas = secciones.cargar()

    assert reglas.es_descargo(calificadora, texto)
    assert not reglas.es_descargo(calificadora, "La compañía mantiene una liquidez holgada.")
