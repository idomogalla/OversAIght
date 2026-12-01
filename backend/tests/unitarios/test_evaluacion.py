"""Criterios 1, 2, 4 a 6, 8 a 10 de D0e: `oversaight evaluar` contra un ground truth armado a mano
(`gt_falso.py`)."""
import pytest
from gt_falso import ANUAL, CELDAS, DEV, IDENTICA, TEST, evaluar, extraccion, metrica, nota
from gt_falso import variable as _variable

from oversaight.evaluacion import dataset


def test_una_prediccion_identica_da_todo_bien(repo):
    resultado = evaluar(repo, {DEV: IDENTICA, TEST: IDENTICA})

    for grupo, cuentas in resultado["por_grupo"]["todos"].items():
        assert (grupo, cuentas["recall"], cuentas["precision"]) == (grupo, 1.0, 1.0)
    assert resultado["errores"] == []


def test_escala_valor_y_periodo_son_un_error_cada_uno(repo):
    otra = extraccion([metrica("ebitda", "16.023", "miles"), metrica("margen_ebitda", "12,06"),
                       metrica("deuda_total_ebitda", "1,7x", periodo=("2022-12", 12, "ANUAL"))])

    resultado = evaluar(repo, {DEV: otra}, celdas={TEST: CELDAS[:1]})

    errores = {(e["doc_id"], e["variable"], e["tipo"]) for e in resultado["errores"]}
    celdas = {"ebitda", "margen_ebitda", "deuda_total_ebitda"}
    assert {e for e in errores if e[0] == DEV and e[1] in celdas} == {
        (DEV, "ebitda", "escala"), (DEV, "margen_ebitda", "valor"), (DEV, "deuda_total_ebitda", "periodo")}
    periodo = _variable(resultado, "deuda_total_ebitda")
    assert (periodo["anotados"], periodo["extraidos"], periodo["errores"]["faltante"],
            periodo["errores"]["inexistente"]) == (1, 1, 0, 0)


def test_la_precision_sale_del_literal_aunque_valor_tenga_menos_decimales(repo):
    """`2,0x` se anota con `valor` 2: se acepta ±0,05 y no ±0,5."""
    celdas = [("deuda_total_ebitda", "2,0x", "", ANUAL, "2")]
    lejos, cerca = (extraccion([metrica("deuda_total_ebitda", v)]) for v in ("2,3x", "2,04x"))

    resultado = evaluar(repo, {DEV: lejos, TEST: cerca}, celdas={DEV: celdas, TEST: celdas})

    deuda = _variable(resultado, "deuda_total_ebitda")
    assert (deuda["aciertos"], deuda["errores"]["valor"]) == (1, 1)


def test_las_celdas_na_y_guion_no_se_puntuan(repo):
    celdas = [*CELDAS[:1], ("ventas", "NA", "millones", ANUAL), ("total_activos", "-", "millones", ANUAL),
              ("patrimonio", "--", "millones", ANUAL)]
    sobre_na = extraccion([metrica("ebitda", "16.023", "millones"), metrica("ventas", "500", "millones"),
                           metrica("patrimonio", "700", "millones")])

    resultado = evaluar(repo, {DEV: sobre_na, TEST: sobre_na}, celdas={DEV: celdas, TEST: celdas})

    for variable in ("ventas", "total_activos", "patrimonio"):
        cuentas = _variable(resultado, variable)
        assert (cuentas["anotados"], cuentas["extraidos"]) == (0, 0)


def test_duplicado_e_inexistente_son_errores(repo):
    ebitda = metrica("ebitda", "16.023", "millones")
    con_errores = extraccion([ebitda, ebitda, metrica("resultado_neto", "1.234", "millones")])

    resultado = evaluar(repo, {DEV: con_errores}, celdas={DEV: CELDAS[:1], TEST: CELDAS[:1]})

    ebitda, neto = _variable(resultado, "ebitda"), _variable(resultado, "resultado_neto")
    assert (ebitda["errores"]["duplicado"], ebitda["precision"]) == (1, 0.5)
    assert (neto["errores"]["inexistente"], neto["precision"]) == (1, 0.0)


def test_lo_anotado_que_no_se_extrajo_es_faltante(repo):
    sin_margen = extraccion([metrica("ebitda", "16.023", "millones"), metrica("deuda_total_ebitda", "1,7x")])
    margen_null = extraccion([metrica("ebitda", "16.023", "millones"), metrica("margen_ebitda", "n/d"),
                              metrica("deuda_total_ebitda", "1,7x")])

    resultado = evaluar(repo, {DEV: sin_margen, TEST: margen_null})

    margen = _variable(resultado, "margen_ebitda")
    assert (margen["errores"]["faltante"], margen["extraidos"], margen["recall"]) == (2, 0, 0.0)


def test_f1_se_calcula_a_mano_y_sin_datos_es_null(repo):
    sobra = extraccion([metrica("ebitda", "16.023", "millones"), metrica("resultado_neto", "1", "millones"),
                        metrica("margen_ebitda", "99,99")])

    resultado = evaluar(repo, {DEV: sobra}, celdas={DEV: CELDAS[:2], TEST: CELDAS[1:2]})

    dev = resultado["por_grupo"]["dev"]
    assert (dev["montos"]["precision"], dev["montos"]["recall"]) == (0.5, 1.0)
    assert round(dev["montos"]["f1"], 3) == 0.667
    assert dev["ratios_pct"]["f1"] == 0.0
    assert dev["ratios_veces"] | {"errores": None} == {
        "anotados": 0, "extraidos": 0, "aciertos": 0, "precision": None, "recall": None, "f1": None,
        "errores": None}


def test_los_costos_se_suman_por_informe_y_por_corrida_y_sin_campo_son_null(repo):
    # La duración suma solo las etapas: las llamadas `llm` ya están dentro de la etapa del informe (D01b).
    eventos = [{"doc_id": DEV, "etapa": "completado", "evento": "fin", "duracion_ms": 150},
               {"doc_id": DEV, "etapa": "llm", "evento": "fin", "duracion_ms": 100, "tokens_entrada": 10,
                "tokens_salida": 5, "costo_usd": 0.01},
               {"doc_id": DEV, "etapa": "llm", "evento": "fin", "duracion_ms": 50, "tokens_entrada": 20,
                "tokens_salida": 7, "costo_usd": 0.02},
               {"doc_id": TEST, "etapa": "reglas", "evento": "fin", "duracion_ms": 30},
               {"doc_id": TEST, "etapa": "documento", "evento": "inicio", "duracion_ms": None},
               {"doc_id": "30000000009-SIN-GT-20250101", "etapa": "reglas", "evento": "fin",
                "duracion_ms": 999}]

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: IDENTICA}, eventos=eventos)

    costos = resultado["costos"]
    assert costos["por_informe"][DEV] == {"duracion_ms": 150, "tokens_entrada": 30, "tokens_salida": 12,
                                          "costo_usd": pytest.approx(0.03)}
    assert costos["por_informe"][TEST] == {"duracion_ms": 30, "tokens_entrada": None, "tokens_salida": None,
                                           "costo_usd": None}
    assert costos["corrida"] == {"duracion_ms": 180, "tokens_entrada": 30, "tokens_salida": 12,
                                 "costo_usd": pytest.approx(0.03)}


def test_por_grupo_separa_dev_y_test_aunque_el_split_sea_dev(repo):
    mal = extraccion([metrica("ebitda", "1", "millones")])

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: mal}, split="dev")

    assert (resultado["por_grupo"]["dev"]["montos"]["recall"],
            resultado["por_grupo"]["test"]["montos"]["recall"]) == (1.0, 0.0)


@pytest.mark.parametrize(("split", "aciertos"), [("dev", 1), ("test", 0)])
def test_el_split_elige_los_informes_de_la_tabla_por_variable(repo, split, aciertos):
    mal = extraccion([metrica("ebitda", "1", "millones")])

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: mal}, split=split)

    ebitda = _variable(resultado, "ebitda")
    assert (ebitda["anotados"], ebitda["aciertos"], resultado["informes"]) == (1, aciertos, 1)


def test_el_split_elige_los_informes_sin_prediccion(repo):
    resultado = evaluar(repo, {TEST: IDENTICA}, split="test")

    assert (resultado["informes"], resultado["sin_prediccion"]) == (1, [])


@pytest.mark.parametrize(("split", "listados"), [("dev", {DEV}), ("test", set()), ("all", {DEV})])
def test_la_lista_de_errores_es_solo_de_dev(repo, split, listados):
    mal = extraccion([metrica("ebitda", "1", "millones")])

    resultado = evaluar(repo, {DEV: mal, TEST: mal}, split=split)

    assert {e["doc_id"] for e in resultado["errores"]} == listados
    assert resultado["por_grupo"]["test"]["montos"]["errores"]["valor"] == 1


def test_notas_sin_ambito_emparejan_con_cualquiera_y_local_no_con_foreign(repo):
    anotadas = [("Emisor de largo plazo", "EMISOR_LP", "local", "AA(arg)"),
                ("Obligaciones Negociables Clase 5", "INSTRUMENTO_DEUDA", "extranjera", "A(arg)")]
    extraidas = extraccion(notas=[nota("Emisor", "issuer_long_term", "unspecified", "AA (arg)"),
                                  nota("ON Clase 5", "debt_instrument", "local", "A(arg)")])

    resultado = evaluar(repo, {DEV: extraidas, TEST: IDENTICA}, notas={DEV: anotadas})

    tipos = sorted(e["tipo"] for e in resultado["errores"] if e["doc_id"] == DEV and e["variable"] == "notas")
    assert tipos == ["faltante", "inexistente"]
    assert _variable(resultado, "notas")["aciertos"] == 2
    assert resultado["ambito_notas"] == {"pares": 2, "exactos": 1}


def test_una_metrica_en_usd_no_suma_ni_resta(repo):
    en_usd = extraccion([*IDENTICA["metrics"], metrica("patrimonio", "300", "millones", moneda="USD")],
                        IDENTICA["ratings"], IDENTICA["factors"])

    resultado = evaluar(repo, {DEV: en_usd, TEST: IDENTICA})

    patrimonio = _variable(resultado, "patrimonio")
    assert (patrimonio["anotados"], patrimonio["extraidos"], resultado["no_puntuadas_usd"]) == (0, 0, 1)
    assert resultado["errores"] == []


def test_la_precision_por_estado_separa_automatico_y_pendiente(repo):
    celdas = [CELDAS[0], ("ventas", "84.512", "millones", ANUAL),
              ("total_activos", "9.000", "millones", ANUAL)]
    estados = extraccion([metrica("ebitda", "16.023", "millones"), metrica("ventas", "1.000", "millones"),
                          metrica("total_activos", "9.000", "millones", estado="pendiente")])

    resultado = evaluar(repo, {DEV: estados}, celdas={DEV: celdas, TEST: CELDAS[1:2]})

    assert resultado["por_estado"]["montos"] == {
        "automatico": {"puntuados": 2, "aciertos": 1, "precision": 0.5},
        "pendiente": {"puntuados": 1, "aciertos": 1, "precision": 1.0}}
    assert resultado["pendientes_puntuados"] == 1


def test_un_informe_sin_prediccion_tiene_todo_faltante(repo):
    resultado = evaluar(repo, {TEST: IDENTICA})

    assert resultado["sin_prediccion"] == [DEV]
    faltantes = {e["variable"] for e in resultado["errores"] if e["doc_id"] == DEV}
    assert {e["tipo"] for e in resultado["errores"] if e["doc_id"] == DEV} == {"faltante"}
    assert faltantes == {"ebitda", "margen_ebitda", "deuda_total_ebitda", "ventas", "notas", "issuer_name",
                         "agency", "report_date", "report_type", "factor_calificacion"}


def test_sin_el_ground_truth_dice_que_falta_y_de_donde_copiarlo(repo):
    (repo / "data/corpus").mkdir(parents=True)
    (repo / "data/corpus/manifest.csv").write_text("doc_id,file_name,sha256,split\n", encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="gt_informes.csv.*Drive"):
        dataset.cargar({"FIX"})
