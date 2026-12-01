"""Criterios 3, 10, 12 y 13 de D0e y `anualizado`: lo pedido es estándar, el holdout no se mide, atributos de
nota y factores (`gt_falso.py`); criterio 13 de D01b: el desglose por método y por origen del pedido."""
import pytest
from gt_falso import (
    ANUAL,
    DEV,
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
                        informes={HOLDOUT: {"alcance_metricas": "ebitda;ventas"}},
                        factores={HOLDOUT: [("clase_mala", "invalida", "mala", "", "", "0")]})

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

    numeros = _factores(repo, factor(cita=del_medio), factor(category="otro"),
                        factor(category=None, polarity=None))

    clase = numeros["factor_calificacion"]
    assert (clase["anotados"], clase["aciertos"], clase["extraidos"], clase["precision"]) == (1, 1, 3, 1.0)
    assert (numeros["categoria"]["aciertos"], numeros["categoria"]["errores"]["valor"],
            numeros["categoria"]["errores"]["faltante"]) == (1, 1, 1)
    assert (numeros["polaridad"]["aciertos"], numeros["polaridad"]["errores"]["faltante"]) == (2, 1)


def test_factor_de_otra_clase_o_fuera_de_la_region_no_acierta(repo):
    otra_clase = _factores(repo, factor(kind="downgrade_trigger", polarity="negative"))
    assert otra_clase["factor_calificacion"]["recall"] == 0.0
    assert otra_clase["condicion_baja"]["errores"]["inexistente"] == 1

    afuera = _factores(repo, factor(cita="El mercado internacional muestra demanda creciente y sostenida"))
    errores = afuera["factor_calificacion"]["errores"]
    assert (errores["inexistente"], errores["faltante"]) == (1, 1)


@pytest.mark.parametrize(("fila_mala", "esperado"), [
    ({"clase": "otra_clase"}, "clase"),
    ({"polaridad": "desconocida"}, "polaridad"),
    ({"clase": "condicion_suba", "polaridad": "negativa"}, "positiva"),
    ({"clase": "condicion_baja", "polaridad": "positiva"}, "negativa"),
    ({"categoria": "inexistente"}, "categoría"),
    ({"pagina": "0"}, "pagina"),
    ({"pagina": ""}, "pagina"),
    ({"doc_id": "NO-EXISTE-FIX-20250101"}, "gt_informes"),
    ({"cita": ""}, "cita"),
    ({"region": ""}, "region"),
], ids=["clase", "polaridad", "suba_negativa", "baja_positiva", "categoria", "pagina_cero", "pagina_vacia",
        "doc_id", "cita_vacia", "region_vacia"])
def test_9_gt_factores_invalido_falla_con_archivo_y_linea(repo, fila_mala, esperado):
    """Criterio 9 de D04: `gt_factores.csv` con una fila mala hace fallar a `evaluar` con `archivo:línea`."""
    import csv

    from typer.testing import CliRunner

    from oversaight import cli

    ground_truth(repo)
    ruta = repo / "data/sistema/ground_truth/gt_factores.csv"
    filas = list(csv.DictReader(ruta.open(encoding="utf-8")))
    filas[0]["region"] += "\ncontinúa en otra línea"  # un campo entre comillas que ocupa dos líneas
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)
        archivo.write("\r\n")  # una línea en blanco antes de la fila mala: no es fila, pero se cuenta
        escritor.writerow({**filas[0], **fila_mala})
    linea = len(filas) + 4

    with pytest.raises(ValueError, match=rf"gt_factores\.csv:{linea}:.*{esperado}"):
        dataset.cargar({"FIX SCR"})

    corrida = repo / "runs/corrida-gt-malo"
    (corrida / "predictions").mkdir(parents=True)
    resultado = CliRunner().invoke(cli.app, ["evaluar", "--run", corrida.name])
    assert resultado.exit_code != 0 and f"gt_factores.csv:{linea}:" in resultado.output


def _del_llm(dato: dict) -> dict:
    return {**dato, "metodo_extraccion": "llm", "revision": {"estado": "pendiente",
                                                              "senales": ["llm_propuesta_verificada"]}}


def test_13_un_campo_del_informe_completado_por_el_llm_no_arrastra_a_los_demas(repo):
    reglas = [metrica("ebitda", "16.023", "millones"), metrica("ventas", "8.000", "millones", PARCIAL)]
    salida = {"origenes": {"report.issuer_name": "null"}, "marcas": {}}

    resultado = evaluar(repo, {DEV: extraccion(reglas, [NOTA_IDENTICA])}, split="dev",
                        completados={DEV: salida})

    metodos = resultado["metodos"]
    assert {m: (c["extraidos"], c["correctos"]) for m, c in metodos["por_metodo"].items()} == \
        {"regla": (2 + 6 + 3, 2 + 6 + 3), "llm": (1, 1)}  # solo el emisor; calificadora, fecha y tipo no
    assert metodos["llm_por_origen"]["null"]["extraidos"] == 1


def test_13_separa_regla_y_llm_y_lo_del_llm_por_origen(repo):
    reglas = [metrica("ebitda", "16.023", "millones"), metrica("ventas", "8.000", "millones", PARCIAL)]
    del_llm = [_del_llm(metrica("margen_ebitda", "11,06")), _del_llm(metrica("deuda_total_ebitda", "9,9x"))]
    salida = {"origenes": {"metrics[2]": "null", "metrics[3]": "incidencia"},
              "marcas": {"a": {"origen": "null", "marca": "llm_propuesta_verificada"},
                         "b": {"origen": "null", "marca": "null_confirmado"},
                         "c": {"origen": "incidencia", "marca": "llm_agotado"}}}

    resultado = evaluar(repo, {DEV: extraccion([*reglas, *del_llm], [NOTA_IDENTICA])}, split="dev",
                        completados={DEV: salida})

    metodos = resultado["metodos"]
    assert {m: (c["extraidos"], c["correctos"]) for m, c in metodos["por_metodo"].items()} == \
        {"regla": (2 + 6 + 4, 2 + 6 + 4), "llm": (2, 1)}  # métricas, nota con sus atributos y el informe
    assert {o: (c["extraidos"], c["correctos"]) for o, c in metodos["llm_por_origen"].items()} == \
        {"null": (1, 1), "incidencia": (1, 0)}
    assert metodos["llm_por_origen"]["null"]["recall"] > 0
    assert list(metodos["llm_por_calificadora"]) == ["FIX SCR"]
    assert metodos["marcas"]["null"]["null_confirmado"] == 1
    assert metodos["marcas"]["incidencia"]["llm_agotado"] == 1
    reporte = (repo / "runs/corrida-de-prueba/evaluacion/reporte.md").read_text(encoding="utf-8")
    assert "## Por método" in reporte and "LLM, origen · incidencia" in reporte


def _de_reglas(dato: dict) -> dict:
    return {**dato, "metodo_extraccion": "regla"}


def test_5_mide_aparte_las_incidencias_completadas_y_los_atributos_sin_aplicar(repo):
    completada = _de_reglas(metrica("ebitda", "16.023", "millones"))
    sin_completar = _de_reglas(metrica("ventas", "9.999", "millones", PARCIAL))
    sin_accion = nota("Emisor de largo plazo", "issuer_long_term", "local", "AA(arg)", outlook="estable")
    propuesto = {"action": "affirmed", "outlook": "negativa", "previous_rating": "A(arg)", "evidence": []}
    salida = {"origenes": {"metrics[0]": "incidencia", "metrics[1]": "incidencia"},
              "completadas": ["metrics[0]"], "sin_aplicar": {"ratings[0]": propuesto}, "marcas": {}}

    resultado = evaluar(repo, {DEV: extraccion([completada, sin_completar], [sin_accion])}, split="dev",
                        completados={DEV: salida})

    metodos = resultado["metodos"]
    assert {k: (c["extraidos"], c["aciertos"]) for k, c in metodos["incidencias"].items()} == \
        {"clave completada": (1, 1), "sin completar": (1, 0)}
    atributos = metodos["atributos_sin_aplicar"]
    assert (atributos["accion"]["recall_hoy"], atributos["accion"]["recall_aplicados"]) == (0.0, 1.0)
    assert {v: (c["propuestos"], c["correctos"]) for v, c in atributos.items()} == \
        {"accion": (1, 1), "perspectiva": (0, 0), "rating_anterior": (1, 0)}  # lo leído no se pisa
    assert variable(resultado, "accion")["extraidos"] == 0  # sin aplicar: la evaluación de siempre no cambia
    reporte = (repo / "runs/corrida-de-prueba/evaluacion/reporte.md").read_text(encoding="utf-8")
    assert "Métricas con incidencia · clave completada" in reporte and "Recall aplicándolos" in reporte


def test_8_evaluar_excluye_derivados_de_metricas_y_reporta_diagnostico(repo):
    """Criterio 8 de D10: `origin="derived"` no mueve F1, estado ni USD, y suma su diagnóstico."""
    base_dev = [metrica("ebitda", "16.023", "millones"), metrica("ventas", "84.512", "millones"),
                metrica("ventas", "8.000", "millones", PARCIAL)]
    celdas = {
        DEV: [("ebitda", "16.023", "millones", ANUAL), ("ventas", "84.512", "millones", ANUAL),
              ("deuda_total_ebitda", "1,7x", "", ANUAL), ("ventas", "8.000", "millones", PARCIAL)],
        TEST: [("ebitda", "10.000", "millones", ANUAL), ("ventas", "50.000", "millones", ANUAL)],
    }
    test_ops = [metrica("ebitda", "10.000", "millones"), metrica("ventas", "50.000", "millones")]
    sin_der = evaluar(repo, {DEV: extraccion(base_dev, [NOTA_IDENTICA], [factor()]),
                             TEST: extraccion(test_ops, [NOTA_IDENTICA], [factor()])},
                      celdas=celdas, split="dev")

    derivados_trampa = [
        metrica("margen_ebitda", "18,96", origin="derived"),  # coincide (16023/84512*100 = 18.9594...)
        metrica("deuda_total_ebitda", "2,0", origin="derived"),  # sin_referencia (falta deuda en GT)
        metrica("cfo_deuda", "25,0", estado="pendiente", origin="derived"),  # pendiente sin ref
        metrica("margen_ebitda", "15,0", moneda="USD", origin="derived"),  # USD: sin_referencia, no suma USD
    ]
    con_der = evaluar(repo, {
        DEV: extraccion([*base_dev, *derivados_trampa], [NOTA_IDENTICA], [factor()]),
        TEST: extraccion([*test_ops, metrica("margen_ebitda", "99,0", origin="derived")],
                         [NOTA_IDENTICA], [factor()]),
    }, celdas=celdas, split="dev")

    assert {k: v for k, v in con_der.items() if k != "derivados"} == {
        k: v for k, v in sin_der.items() if k != "derivados"}
    assert con_der["derivados"]["total"] == 4
    assert con_der["derivados"]["coinciden"] == 1
    assert con_der["derivados"]["difieren"] == 0
    assert con_der["derivados"]["sin_referencia"] == 3
    reporte = (repo / "runs/corrida-de-prueba/evaluacion/reporte.md").read_text(encoding="utf-8")
    assert "## Derivados" in reporte and "| `margen_ebitda` | 2 | 1 | 0 | 1 |" in reporte

    con_all = evaluar(repo, {
        DEV: extraccion([*base_dev, *derivados_trampa], [NOTA_IDENTICA], [factor()]),
        TEST: extraccion([*test_ops, metrica("margen_ebitda", "99,0", origin="derived")],
                         [NOTA_IDENTICA], [factor()]),
    }, celdas=celdas, split="all")
    assert (con_all["derivados"]["total"], con_all["derivados"]["difieren"]) == (5, 1)
