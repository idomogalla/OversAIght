"""Criterios 1 a 6, 8 a 10 y 12 a 15 de D0e: `oversaight evaluar` contra un ground truth armado a mano.

Las predicciones se arman con el contrato del sistema; el ground truth, como CSV con las columnas de
`data/experimentos/ground_truth/`. El `doc_id` del ground truth no lleva el CUIT: se cruza por `sha256`.
"""
import csv
import json

import pytest
from typer.testing import CliRunner

from oversaight import cli
from oversaight.catalog import POR_ID
from oversaight.schema import Evidence, MetricObservation, RatingObservation, ReportInfo, Revision

DEV, TEST = "30000000001-ACME-FIX-20250101", "30000000002-BETA-FIX-20260101"
GT_ID = {DEV: "ACME-FIX-20250101", TEST: "BETA-FIX-20260101"}
EVIDENCIA = [Evidence(page=1, quote="cita de prueba")]
INFORME = {"emisor": "Acme S.A.", "calificadora": "FIX SCR", "fecha_informe": "2025-01-01",
           "tipo_informe": "Informe Integral", "alcance_metricas": "*", "alcance_ratings": "*"}
ANUAL = ("2023-12", 12, "ANUAL")
CELDAS = [("ebitda", "16.023", "millones", ANUAL), ("margen_ebitda", "11,06", "", ANUAL),
          ("deuda_total_ebitda", "1,7x", "", ANUAL)]
NOTAS = [("Emisor de largo plazo", "EMISOR_LP", "local", "AA(arg)")]
_TIPO = {"ANUAL": "fiscal_year", "PARCIAL": "interim", "LTM": "ltm"}


def metrica(metric, valor, escala=None, periodo=ANUAL, moneda="ARS", estado=None) -> dict:
    """Una métrica del contrato, como la escribe `extraer`."""
    kind = POR_ID[metric].kind
    return MetricObservation(
        metric=metric, label_original=metric, value_raw=valor, kind=kind, currency=moneda,
        scale=escala if kind == "currency" else None, period_end=periodo[0], period_months=periodo[1],
        period_type=_TIPO[periodo[2]], revision=Revision(estado=estado) if estado else None,
        evidence=EVIDENCIA).model_dump(mode="json")


def nota(instrumento, tipo, ambito, calificacion) -> dict:
    """Una nota del contrato."""
    return RatingObservation(instrument=instrumento, instrument_type=tipo, currency_scope=ambito,
                             rating=calificacion, evidence=EVIDENCIA).model_dump(mode="json")


def extraccion(metricas=(), notas=(), **informe) -> dict:
    """Una extracción del contrato, con los datos del informe anotados salvo los que se pasen."""
    datos = {"issuer_name": "ACME S.A.", "agency": "FIX SCR", "report_date": "2025-01-01",
             "report_type": "Informe Integral", **informe}
    reporte = ReportInfo(**datos, evidence=EVIDENCIA).model_dump(mode="json")
    return {"schema_version": "0.2", "report": reporte,
            "ratings": list(notas), "metrics": list(metricas), "factors": [], "comparability_notes": []}


IDENTICA = extraccion(
    [metrica("ebitda", "16.023", "millones"), metrica("margen_ebitda", "11,06"),
     metrica("deuda_total_ebitda", "1,7x")],
    [nota("Emisor de largo plazo", "issuer_long_term", "local", "AA(arg)")])


def _csv(ruta, filas: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=list(filas[0]))
        escritor.writeheader()
        escritor.writerows(filas)


def _ground_truth(repo, informes: dict, celdas: dict, notas: dict) -> None:
    gt = repo / "data/experimentos/ground_truth"
    _csv(gt / "gt_informes.csv", [
        {"doc_id": GT_ID[d], "sha256": f"hash-{d}", **INFORME, **informes.get(d, {})} for d in GT_ID])
    _csv(gt / "gt_observaciones.csv", [
        {"doc_id": GT_ID[d], "indicador": i, "valor_literal": literal, "valor": "".join(valor),
         "moneda": "ARS", "escala": escala, "fecha_cierre": p[0], "meses": p[1], "tipo_periodo": p[2]}
        for d in GT_ID for i, literal, escala, p, *valor in celdas.get(d, CELDAS)])
    _csv(gt / "gt_ratings.csv", [
        {"doc_id": GT_ID[d], "instrumento": i, "objeto": o, "ambito_moneda": a, "rating": r}
        for d in GT_ID for i, o, a, r in notas.get(d, NOTAS)])
    _csv(repo / "data/corpus/manifest.csv", [{"doc_id": d, "sha256": f"hash-{d}", "split": s}
                                             for d, s in ((DEV, "dev"), (TEST, "test"))])


def evaluar(repo, predicciones: dict, informes=None, celdas=None, notas=None, eventos=(), split="all"):
    """Escribe ground truth, catálogo y corrida, corre `oversaight evaluar` y devuelve `resultado.json`."""
    _ground_truth(repo, informes or {}, celdas or {}, notas or {})
    corrida = repo / "runs/corrida-de-prueba"
    (corrida / "predictions").mkdir(parents=True)
    for doc_id, extraida in predicciones.items():
        texto = json.dumps({"doc_id": doc_id, "extraction": extraida})
        (corrida / f"predictions/{doc_id}.json").write_text(texto, encoding="utf-8")
    (corrida / "eventos.jsonl").write_text("".join(json.dumps(e) + "\n" for e in eventos), encoding="utf-8")
    resultado = CliRunner().invoke(cli.app, ["evaluar", "--run", "corrida-de-prueba", "--split", split])
    assert resultado.exit_code == 0, resultado.output
    assert (corrida / "evaluacion/reporte.md").is_file()
    return json.loads((corrida / "evaluacion/resultado.json").read_text(encoding="utf-8"))


def _variable(resultado, variable):
    return resultado["por_variable"][variable]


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
    assert {e for e in errores if e[0] == DEV and e[1] != "notas"} == {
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


def test_lo_que_esta_fuera_del_alcance_no_suma_ni_resta(repo):
    fuera = extraccion([metrica("ebitda", "16.023", "millones"), metrica("margen_ebitda", "99,99")],
                       [nota("Emisor de largo plazo", "issuer_long_term", "local", "AA(arg)"),
                        nota("Emisor de corto plazo", "issuer_short_term", "local", "A1(arg)")])

    resultado = evaluar(repo, {DEV: fuera}, informes={
        DEV: {"alcance_metricas": "ebitda", "alcance_ratings": "EMISOR_LP"}, TEST: {"alcance_metricas": ""}})

    margen, notas = _variable(resultado, "margen_ebitda"), _variable(resultado, "notas")
    assert (margen["anotados"], margen["extraidos"]) == (0, 0)
    assert (notas["anotados"], notas["extraidos"], notas["aciertos"]) == (2, 1, 1)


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
    eventos = [{"doc_id": DEV, "etapa": "llm", "evento": "fin", "duracion_ms": 100, "tokens_entrada": 10,
                "tokens_salida": 5, "costo_usd": 0.01},
               {"doc_id": DEV, "etapa": "llm", "evento": "fin", "duracion_ms": 50, "tokens_entrada": 20,
                "tokens_salida": 7, "costo_usd": 0.02},
               {"doc_id": TEST, "etapa": "reglas", "evento": "fin", "duracion_ms": 30},
               {"doc_id": TEST, "etapa": "documento", "evento": "inicio", "duracion_ms": None}]

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: IDENTICA}, eventos=eventos)

    costos = resultado["costos"]
    assert costos["por_informe"][DEV] == {"duracion_ms": 150, "tokens_entrada": 30, "tokens_salida": 12,
                                          "costo_usd": pytest.approx(0.03)}
    assert costos["por_informe"][TEST] == {"duracion_ms": 30, "tokens_entrada": None, "tokens_salida": None,
                                           "costo_usd": None}
    assert costos["corrida"] == {"duracion_ms": 180, "tokens_entrada": 30, "tokens_salida": 12,
                                 "costo_usd": pytest.approx(0.03)}


def test_la_particion_separa_dev_y_test_y_split_dev_no_cuenta_test(repo):
    mal = extraccion([metrica("ebitda", "1", "millones")])

    resultado = evaluar(repo, {DEV: IDENTICA, TEST: mal}, split="dev")

    assert (resultado["por_grupo"]["dev"]["montos"]["recall"],
            resultado["por_grupo"]["test"]["montos"]["recall"]) == (1.0, 0.0)
    assert _variable(resultado, "ebitda")["aciertos"] == 1 and _variable(resultado, "ebitda")["anotados"] == 1
    assert resultado["informes"] == 1 and not [e for e in resultado["errores"] if e["doc_id"] == TEST]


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
    en_usd = extraccion([*IDENTICA["metrics"], metrica("ventas", "300", "millones", moneda="USD")],
                        IDENTICA["ratings"])

    resultado = evaluar(repo, {DEV: en_usd, TEST: IDENTICA})

    ventas = _variable(resultado, "ventas")
    assert (ventas["anotados"], ventas["extraidos"], resultado["no_puntuadas_usd"]) == (0, 0, 1)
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
    resultado = evaluar(repo, {DEV: IDENTICA})

    assert resultado["sin_prediccion"] == [TEST]
    faltantes = {e["variable"] for e in resultado["errores"] if e["doc_id"] == TEST}
    assert {e["tipo"] for e in resultado["errores"] if e["doc_id"] == TEST} == {"faltante"}
    assert faltantes == {"ebitda", "margen_ebitda", "deuda_total_ebitda", "notas", "issuer_name", "agency",
                         "report_date", "report_type"}


def test_una_nota_sin_ambito_entra_en_un_alcance_con_ambito(repo):
    """Criterio 12: `unspecified` también va con cualquier ámbito del alcance de notas."""
    extraidas = extraccion(notas=[nota("Emisor", "issuer_long_term", "unspecified", "AA(arg)")])

    resultado = evaluar(repo, {DEV: extraidas, TEST: IDENTICA},
                        informes={DEV: {"alcance_ratings": "EMISOR_LP:local"}})

    notas = _variable(resultado, "notas")
    assert (notas["anotados"], notas["extraidos"], notas["aciertos"]) == (2, 2, 2)
