"""Criterios 3, 10, 12 y 13 de D0e y `anualizado`: lo pedido es estándar, el holdout no se mide, atributos de
nota y factores (`gt_falso.py`)."""
import pytest
from gt_falso import (
    DEV,
    FACTORES,
    IDENTICA,
    NOTA_IDENTICA,
    NOTAS,
    PARCIAL,
    TEST,
    evaluar,
    extraccion,
    factor,
    ground_truth,
    metrica,
    nota,
    variable,
)

from oversaight.evaluacion import dataset

HOLDOUT, UNTREF = "30000000003-GAMA-FIX-20260601", "30000000004-DELTA-UNTREF-20250101"
ATRIBUTOS = ("perspectiva", "rating_watch", "accion", "rating_anterior", "perspectiva_anterior")


def test_alcance_vacio_no_recorta_y_lo_extraido_es_inexistente(repo):
    sin_tabla = {"alcance_metricas": ""}

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: IDENTICA}, informes={DEV: sin_tabla}, celdas={DEV: []})

    ebitda = variable(resultado, "ebitda")
    assert (ebitda["anotados"], ebitda["extraidos"], ebitda["errores"]["inexistente"]) == (1, 2, 1)


def test_alcance_con_lista_falla_con_el_doc_id(repo):
    ground_truth(repo, informes={DEV: {"alcance_metricas": "ebitda;ventas"}})

    with pytest.raises(ValueError, match="ACME-FIX-20250101"):
        dataset.cargar({"FIX SCR"})


def test_calificadora_sin_perfil_no_entra_y_se_cuenta(repo):
    particion = {DEV: "dev", TEST: "test", UNTREF: "dev"}

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: IDENTICA}, particion=particion,
                        informes={UNTREF: {"calificadora": "UNTREF ACR UP"}})

    assert (resultado["informes"], resultado["sin_perfil"], resultado["sin_prediccion"]) == (2, 1, [])
    assert resultado["por_grupo"]["todos"]["montos"]["recall"] == 1.0


@pytest.mark.parametrize(("parte", "split"), [("dev", "test"), ("holdout", "all")])
def test_la_calificadora_sin_perfil_no_se_cuenta_fuera_de_la_particion_elegida(repo, parte, split):
    resultado = evaluar(repo, {DEV: IDENTICA, TEST: IDENTICA}, split=split,
                        particion={DEV: "dev", TEST: "test", UNTREF: parte},
                        informes={UNTREF: {"calificadora": "UNTREF ACR UP"}})

    assert resultado["sin_perfil"] == 0


def test_un_informe_del_holdout_no_se_lee(repo):
    particion = {DEV: "dev", TEST: "test", HOLDOUT: "holdout"}

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: IDENTICA}, particion=particion,
                        informes={HOLDOUT: {"alcance_metricas": "ebitda;ventas"}})

    assert resultado["informes"] == 2


def test_holdout_no_cuenta_en_ningun_numero_ni_en_los_costos(repo):
    eventos = [{"doc_id": d, "evento": "fin", "duracion_ms": ms} for d, ms in ((DEV, 10), (HOLDOUT, 1000))]

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: IDENTICA, HOLDOUT: extraccion()}, eventos=eventos,
                        particion={DEV: "dev", TEST: "test", HOLDOUT: "holdout"})

    assert resultado["informes"] == 2 and HOLDOUT not in resultado["costos"]["por_informe"]
    assert resultado["por_grupo"]["todos"]["montos"]["anotados"] == 4
    assert resultado["costos"]["corrida"]["duracion_ms"] == 10


def _anualizado(repo, *metricas) -> dict:
    return variable(evaluar(repo, {DEV: extraccion(metricas)}, celdas={TEST: []}), "anualizado")


def test_anualizado_se_puntua_en_las_parciales_acertadas(repo):
    anualizada = metrica("ventas", "8.000", "millones", PARCIAL, anualizado=True)
    assert _anualizado(repo, anualizada)["errores"]["valor"] == 1
    assert _anualizado(repo, metrica("ventas", "8.000", "millones", PARCIAL))["aciertos"] == 1


def test_anualizado_no_se_puntua_en_una_celda_errada_ni_en_anual(repo):
    errada = metrica("ventas", "9.000", "millones", PARCIAL, anualizado=True)
    anual = metrica("ebitda", "16.023", "millones", anualizado=True)

    anualizado = _anualizado(repo, errada, anual)

    assert (anualizado["anotados"], anualizado["extraidos"]) == (0, 0)


def _notas(repo, *notas, anotadas=None) -> dict:
    resultado = evaluar(repo, {DEV: extraccion(notas=notas)}, notas={DEV: anotadas or NOTAS, TEST: []})
    return {nombre: variable(resultado, nombre) for nombre in ("notas", *ATRIBUTOS)}


def test_nota_acertada_con_otra_perspectiva(repo):
    otra = {**NOTA_IDENTICA, "outlook": "negativa"}

    numeros = _notas(repo, otra)

    assert numeros["notas"]["aciertos"] == 1
    assert numeros["perspectiva"]["errores"]["valor"] == 1
    assert all(numeros[a]["errores"]["valor"] == 0 for a in ATRIBUTOS if a != "perspectiva")


def test_nota_faltante_no_suma_faltantes_a_sus_atributos(repo):
    numeros = _notas(repo)

    assert numeros["notas"]["errores"]["faltante"] == 1
    assert all(numeros[a]["anotados"] == 0 for a in ATRIBUTOS)


def test_atributo_vacio_en_el_ground_truth_y_extraido_es_inexistente(repo):
    sin_anterior = [(*NOTAS[0], {"rating_anterior": "", "perspectiva_anterior": ""})]

    numeros = _notas(repo, NOTA_IDENTICA, anotadas=sin_anterior)

    assert numeros["perspectiva_anterior"]["errores"]["inexistente"] == 1
    anterior = numeros["perspectiva_anterior"]
    assert (anterior["anotados"], anterior["precision"]) == (0, 0.0)


def test_accion_not_stated_es_faltante(repo):
    """`not_stated` es `null`: la regla no encontró la acción."""
    sin_accion = nota("Emisor de largo plazo", "issuer_long_term", "local", "AA(arg)")

    accion = _notas(repo, sin_accion)["accion"]
    assert (accion["errores"]["faltante"], accion["errores"]["valor"], accion["extraidos"]) == (1, 0, 0)


def test_accion_anotada_indeterminada_es_null(repo):
    """`INDETERMINADA` anotada (el informe no dice la acción) es `null`: `not_stated` no cuenta y una acción
    extraída es `inexistente`."""
    indeterminada = [(*NOTAS[0], {"accion": "INDETERMINADA"})]
    sin_accion = nota("Emisor de largo plazo", "issuer_long_term", "local", "AA(arg)")

    accion = _notas(repo, sin_accion, anotadas=indeterminada)["accion"]
    assert (accion["anotados"], accion["extraidos"], sum(accion["errores"].values())) == (0, 0, 0)
    accion = _notas(repo, NOTA_IDENTICA, anotadas=indeterminada)["accion"]
    assert (accion["anotados"], accion["errores"]["inexistente"]) == (0, 1)


def _factores(repo, *extraidos) -> dict:
    resultado = evaluar(repo, {DEV: extraccion(factores=extraidos)}, factores={TEST: []})
    nombres = ("factor_calificacion", "condicion_baja", "categoria", "polaridad")
    return {nombre: variable(resultado, nombre) for nombre in nombres}


def test_sin_factores_recall_cero_y_precision_null(repo):
    clase = _factores(repo)["factor_calificacion"]

    assert (clase["recall"], clase["precision"], clase["errores"]["faltante"]) == (0.0, None, 1)


def test_factor_con_la_cita_en_la_region_y_la_misma_clase_acierta(repo):
    del_medio = "lidera el mercado local de envases, con una participación cercana al 40 %"

    numeros = _factores(repo, factor(cita=del_medio), factor(category="otro"))

    clase = numeros["factor_calificacion"]
    assert (clase["anotados"], clase["aciertos"], clase["extraidos"], clase["precision"]) == (1, 1, 2, 1.0)
    assert (numeros["categoria"]["aciertos"], numeros["categoria"]["errores"]["valor"]) == (1, 1)
    assert numeros["polaridad"]["aciertos"] == 2


def test_factor_de_otra_clase_o_fuera_de_la_region_no_acierta(repo):
    otra_clase = _factores(repo, factor(kind="downgrade_trigger", polarity="negative"))
    assert otra_clase["factor_calificacion"]["recall"] == 0.0
    assert otra_clase["condicion_baja"]["errores"]["inexistente"] == 1

    afuera = _factores(repo, factor(cita="El mercado internacional muestra demanda creciente y sostenida"))
    errores = afuera["factor_calificacion"]["errores"]
    assert (errores["inexistente"], errores["faltante"]) == (1, 1)


def test_factores_sin_ninguna_region_fallan_con_el_informe(repo):
    ground_truth(repo, factores={DEV: [(*FACTORES[0][:4], "")]})

    with pytest.raises(ValueError, match="ACME-FIX-20250101"):
        dataset.cargar({"FIX SCR"})
