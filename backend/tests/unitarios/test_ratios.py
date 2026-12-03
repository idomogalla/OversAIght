"""Criterios 1 a 7 de D10: calculadora de ratios derivados y comparaciones intra-informe."""
import ast
from decimal import Decimal
from pathlib import Path

import pytest

from oversaight import ratios
from oversaight.base import claves
from oversaight.catalog import POR_ID
from oversaight.evaluacion import dataset
from oversaight.evaluacion.derivados import _valores_gt
from oversaight.numbers import parse_value
from oversaight.ratios.derivados import agrupar_columnas, contenido, preparar_operandos
from oversaight.schema import Evidence, MetricObservation, ReportExtraction, ReportInfo, Revision


def _m(metric: str, valor: str, escala: str | None = "millones", *, col: str = "dic-23 12 meses",
       bloque: str = "#/tables/0", meses: int | None = 12, tipo: str | None = "fiscal_year",
       moneda: str | None = "ARS", base: str | None = "constante", origen: str = "extracted",
       estado: str | None = None) -> MetricObservation:
    kind = POR_ID[metric].kind
    rev = Revision(estado=estado) if estado else None
    return MetricObservation(
        metric=metric, label_original=POR_ID[metric].nombre, value_raw=valor, kind=kind,
        currency=moneda, scale=escala if kind == "currency" else None, currency_basis=base,
        period_raw=col, period_end="2023-12", period_months=meses, period_type=tipo,
        origin=origen, metodo_extraccion="regla", revision=rev,
        evidence=[Evidence(page=1, quote=f"{metric} {valor}", row=metric, column=col, bloque_ref=bloque)],
    )


def _extraccion(*metricas: MetricObservation) -> ReportExtraction:
    return ReportExtraction(
        report=ReportInfo(issuer_name="Emisora S.A.", agency="FIX SCR", report_date="2024-03-15",
                          evidence=[Evidence(page=1, quote="FIX SCR")]),
        metrics=list(metricas),
    )


def test_1_derivados_en_decimal_exacto_y_sin_float_en_ast():
    """Criterio 1: calcula los 4 derivados en `Decimal`, con evidencia múltiple y sin `float`."""
    for archivo in Path(ratios.__file__).parent.glob("*.py"):
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Constant):
                assert not isinstance(nodo.value, float), f"literal float en {archivo.name}"
            if isinstance(nodo, ast.Name):
                assert nodo.id != "float", f"uso de float en {archivo.name}"
            if isinstance(nodo, ast.Import):
                assert all(alias.name != "math" for alias in nodo.names)
            if isinstance(nodo, ast.ImportFrom):
                assert nodo.module != "math"

    operandos = [
        _m("ventas", "84.512"),
        _m("ebitda", "16.023"),
        _m("deuda_total", "20.000"),
        _m("caja_inversiones", "5.000"),
        _m("flujo_caja_operativo", "1"),
    ]
    resultado = ratios.agregar_derivados(_extraccion(*operandos))
    derivados = {m.metric: m for m in resultado.metrics if m.origin == "derived"}
    assert set(derivados) == {"margen_ebitda", "deuda_total_ebitda", "deuda_neta_ebitda", "cfo_deuda"}

    margen = derivados["margen_ebitda"]
    esperado = Decimal("16023") / Decimal("84512") * Decimal(100)
    assert margen.value == esperado
    assert parse_value(margen.value_raw).value == esperado
    assert margen.metodo_extraccion == "regla" and margen.scale is None and margen.anualizado is None
    assert [e.quote for e in margen.evidence] == ["ebitda 16.023", "ventas 84.512"]
    assert derivados["deuda_neta_ebitda"].value == Decimal("15000") / Decimal("16023")
    assert len(derivados["cfo_deuda"].evidence) == 2

    # Número muy chico: `value_raw` sin notación científica, para que `parse_value` lo lea igual.
    chico = ratios.agregar_derivados(_extraccion(_m("ventas", "1.000.000.000"), _m("ebitda", "1")))
    derivado_chico = next(m for m in chico.metrics if m.origin == "derived")
    assert "e" not in derivado_chico.value_raw.lower()
    assert parse_value(derivado_chico.value_raw).value == Decimal("1") / Decimal("1000000000") * Decimal(100)
    # El signo no recorta dígitos ni deja un cero negativo, que no coincidiría con lo ya guardado.
    largo = parse_value("-33333,319547289432625869882860").value
    assert str(largo) == "-33333.319547289432625869882860"
    assert str(parse_value("(0)").value) == "0" and str(parse_value("-0,0").value) == "0.0"


def test_2_el_informe_manda_en_la_columna_y_entre_tablas():
    """Criterio 2: si el informe publica el ratio no deriva y nunca genera claves naturales repetidas."""
    misma_col = ratios.agregar_derivados(_extraccion(
        _m("ventas", "84.512"), _m("ebitda", "16.023"), _m("margen_ebitda", "19,0%", escala=None),
    ))
    assert len([m for m in misma_col.metrics if m.metric == "margen_ebitda"]) == 1
    assert all(m.origin == "extracted" for m in misma_col.metrics)

    # Otra tabla publica el margen para la misma clave natural: tampoco deriva desde Tabla 1.
    otra_tabla = ratios.agregar_derivados(_extraccion(
        _m("ventas", "84.512", bloque="#/tables/0"),
        _m("ebitda", "16.023", bloque="#/tables/0"),
        _m("margen_ebitda", "19,0%", escala=None, bloque="#/tables/1"),
    ))
    assert len([m for m in otra_tabla.metrics if m.metric == "margen_ebitda"]) == 1
    assert all(m.origin == "extracted" for m in otra_tabla.metrics)

    # Dos tablas sin margen publicado, en millones y miles: conserva solo el derivado de escala más fina.
    dos_tablas = ratios.agregar_derivados(_extraccion(
        _m("ventas", "84.512", escala="millones", bloque="#/tables/0"),
        _m("ebitda", "16.023", escala="millones", bloque="#/tables/0"),
        _m("ventas", "84.512.340", escala="miles", bloque="#/tables/1"),
        _m("ebitda", "16.023.110", escala="miles", bloque="#/tables/1"),
    ))
    derivados = [m for m in dos_tablas.metrics if m.origin == "derived"]
    assert len(derivados) == 1
    assert derivados[0].value == Decimal("16023110") / Decimal("84512340") * Decimal(100)
    # Idempotente.
    assert ratios.agregar_derivados(dos_tablas).metrics == dos_tablas.metrics


def test_3_operandos_inservibles_o_separados_no_agregan_derivado():
    """Criterio 3: operando faltante, nulo, con cota, en otra columna o tabla no deriva (nunca cero)."""
    casos = [
        ([_m("ventas", "84.512")], "operando_faltante"),
        ([_m("ventas", "84.512"), _m("ebitda", "n/d")], "operando_sin_valor"),
        ([_m("ventas", "84.512"), _m("ebitda", ">1000")], "operando_con_cota"),
        ([_m("ventas", "84.512", col="dic-23"), _m("ebitda", "16.023", col="dic-22")], "operando_faltante"),
        ([_m("ventas", "84.512", bloque="#/tables/0"), _m("ebitda", "16.023", bloque="#/tables/1")],
         "operando_faltante"),
        ([_m("ventas", "84.512", moneda="ARS"), _m("ebitda", "16.023", moneda="USD")], "moneda_distinta"),
        ([_m("ventas", "84.512", moneda=None), _m("ebitda", "16.023", moneda="ARS")], "moneda_distinta"),
        ([_m("ventas", "84.512", base="nominal"), _m("ebitda", "16.023")], "moneda_distinta"),
        ([_m("ventas", "84.512", base=None), _m("ebitda", "16.023")], "moneda_distinta"),
        ([_m("ventas", "84.512"), _m("ebitda", "16.023.000", escala=None)], "escala_distinta"),
        ([_m("ventas", "84.512"), _m("ebitda", "16.023"), _m("ebitda", "17.000")], "operando_duplicado"),
    ]
    for metricas, razon in casos:
        extr = ratios.agregar_derivados(_extraccion(*metricas))
        assert [m for m in extr.metrics if m.origin == "derived"] == []
        columnas = agrupar_columnas(metricas).values()
        assert {preparar_operandos(col, ("ebitda", "ventas"))[2] for col in columnas} == {razon}

    sin_op = ratios.calcular_margen_ebitda(None, Decimal(100))
    assert sin_op.valor is None and sin_op.razon == "operando_faltante"

    # Operandos en la misma columna con distinta escala explícita se llevan a unidades.
    mix_escala = ratios.agregar_derivados(_extraccion(
        _m("ventas", "84.512", escala="millones"),
        _m("ebitda", "16.023.000", escala="miles"),
    ))
    margen = next(m for m in mix_escala.metrics if m.origin == "derived")
    assert margen.value == Decimal("16023000000") / Decimal("84512000000") * Decimal(100)

    # Sin escala en ninguno se divide tal cual (la misma escala desconocida).
    sin_escala = ratios.agregar_derivados(_extraccion(
        _m("ventas", "1.000", escala=None), _m("ebitda", "200", escala=None),
    ))
    assert next(m for m in sin_escala.metrics if m.origin == "derived").value == Decimal(20)

    # El diagnóstico de `evaluar` aplica la misma regla de escala a las celdas del ground truth.
    def celda(metric: str, valor: str, escala: str | None) -> dataset.Celda:
        return dataset.Celda((metric, "2023-12", 12, "fiscal_year"), Decimal(valor), None, 0, escala)

    ops = ("ebitda", "ventas")
    assert _valores_gt({"ventas": celda("ventas", "84512", "millones"),
                        "ebitda": celda("ebitda", "16023000", None)}, ops) is None
    assert _valores_gt({"ventas": celda("ventas", "84512", "millones"),
                        "ebitda": celda("ebitda", "16023000", "miles")}, ops) == {
        "ventas": Decimal("84512000000"), "ebitda": Decimal("16023000000")}


def test_4_columna_parcial_calcula_solo_margen_y_12_meses_los_cuatro():
    """Criterio 4: 6 meses calcula solo margen; LTM de 12 meses calcula todos."""
    parcial = [
        _m("ventas", "40.000", col="30/06/23 6m", meses=6, tipo="interim"),
        _m("ebitda", "8.000", col="30/06/23 6m", meses=6, tipo="interim"),
        _m("deuda_total", "12.000", col="30/06/23 6m", meses=6, tipo="interim"),
        _m("caja_inversiones", "2.000", col="30/06/23 6m", meses=6, tipo="interim"),
        _m("flujo_caja_operativo", "3.000", col="30/06/23 6m", meses=6, tipo="interim"),
    ]
    derivados = [m for m in ratios.agregar_derivados(_extraccion(*parcial)).metrics if m.origin == "derived"]
    assert [m.metric for m in derivados] == ["margen_ebitda"]
    assert derivados[0].value == Decimal(20)
    assert ratios.calcular_deuda_total_ebitda(Decimal(12000), Decimal(8000), 6).razon == "periodo_no_anual"
    neta_6 = ratios.calcular_deuda_neta_ebitda(Decimal(12000), Decimal(2000), Decimal(8000), 6)
    assert neta_6.razon == "periodo_no_anual"
    assert ratios.calcular_cfo_deuda(Decimal(3000), Decimal(12000), None).razon == "periodo_no_anual"

    ltm = [_m("ventas", "40.000", tipo="ltm"), _m("ebitda", "8.000", tipo="ltm"),
           _m("deuda_total", "12.000", tipo="ltm"), _m("caja_inversiones", "2.000", tipo="ltm"),
           _m("flujo_caja_operativo", "3.000", tipo="ltm")]
    assert len([m for m in ratios.agregar_derivados(_extraccion(*ltm)).metrics if m.origin == "derived"]) == 4


@pytest.mark.parametrize("ventas", [Decimal(0), Decimal(-100)])
def test_5_denominadores_no_positivos_y_margen_negativo(ventas):
    """Criterio 5: ventas/ebitda/deuda <= 0 no calculan con su razón; EBITDA negativo da margen negativo."""
    assert ratios.calcular_margen_ebitda(Decimal(10), ventas).razon == "ventas_no_positivas"
    assert ratios.calcular_deuda_total_ebitda(Decimal(10), Decimal(0), 12).razon == "ebitda_no_positivo"
    neta_neg = ratios.calcular_deuda_neta_ebitda(Decimal(10), Decimal(2), Decimal(-5), 12)
    assert neta_neg.razon == "ebitda_no_positivo"
    assert ratios.calcular_cfo_deuda(Decimal(5), Decimal(0), 12).razon == "deuda_no_positiva"
    assert ratios.calcular_cfo_deuda(Decimal(5), Decimal(-10), 12).razon == "deuda_no_positiva"

    neg = ratios.agregar_derivados(_extraccion(_m("ventas", "1.000"), _m("ebitda", "-250")))
    margen = next(m for m in neg.metrics if m.origin == "derived")
    assert margen.value == Decimal("-25")


def test_6_estado_heredado_de_los_operandos():
    """Criterio 6: con un operando `pendiente`, `pendiente` y señal; si no, `automatico` (un operando
    `corregido` o `confirmado` ya está aprobado)."""
    auto = ratios.agregar_derivados(_extraccion(_m("ventas", "1.000"), _m("ebitda", "200")))
    m_auto = next(m for m in auto.metrics if m.origin == "derived")
    assert m_auto.revision is not None
    assert m_auto.revision.estado == "automatico" and m_auto.revision.senales == []

    pend = ratios.agregar_derivados(_extraccion(
        _m("ventas", "1.000", estado="automatico"),
        _m("ebitda", "200", estado="pendiente"),
    ))
    m_pend = next(m for m in pend.metrics if m.origin == "derived")
    assert m_pend.revision is not None and m_pend.revision.estado == "pendiente"
    assert m_pend.revision.senales == ["operando_pendiente"]

    aprobado = ratios.agregar_derivados(_extraccion(
        _m("ventas", "1.000", estado="corregido"), _m("ebitda", "200", estado="confirmado"),
    ))
    m_apr = next(m for m in aprobado.metrics if m.origin == "derived")
    assert m_apr.revision is not None and m_apr.revision.estado == "automatico"

    # Un operando que la base manda a `pendiente` por `clave_repetida` (el mismo EBITDA con otro valor en
    # otra tabla) tampoco deja el derivado `automatico`.
    repetido = ratios.agregar_derivados(_extraccion(
        _m("ventas", "1.000", estado="automatico", bloque="#/tables/0"),
        _m("ebitda", "200", estado="automatico", bloque="#/tables/0"),
        _m("ebitda", "250", estado="automatico", bloque="#/tables/1"),
    ))
    m_rep = next(m for m in repetido.metrics if m.origin == "derived")
    assert m_rep.revision is not None and m_rep.revision.estado == "pendiente"
    assert m_rep.revision.senales == ["operando_pendiente"]

    # El mismo EBITDA en millones y en miles (D10 consistente): la base guarda uno solo, aprobado, y el
    # derivado tampoco queda pendiente.
    consistente = ratios.agregar_derivados(_extraccion(
        _m("ventas", "1.000", estado="automatico", bloque="#/tables/0"),
        _m("ebitda", "200", estado="automatico", bloque="#/tables/0"),
        _m("ebitda", "200.000", escala="miles", estado="automatico", bloque="#/tables/1"),
    ))
    m_con = next(m for m in consistente.metrics if m.origin == "derived")
    assert m_con.revision is not None and m_con.revision.estado == "automatico"

    # Si la copia más precisa está `pendiente`, la base guarda esa: el derivado queda pendiente.
    copia_pendiente = ratios.agregar_derivados(_extraccion(
        _m("ventas", "1.000", estado="automatico", bloque="#/tables/0"),
        _m("ebitda", "200", estado="automatico", bloque="#/tables/0"),
        _m("ebitda", "200.000", escala="miles", estado="pendiente", bloque="#/tables/1"),
    ))
    m_cp = next(m for m in copia_pendiente.metrics if m.origin == "derived")
    assert m_cp.revision is not None and m_cp.revision.estado == "pendiente"

    # La misma clave con otro tipo de dato y un monto sin escala no se compara (antes, `KeyError`).
    monto = _m("ebitda", "200", escala=None, bloque="#/tables/1")
    otro_tipo = _m("ebitda", "5", bloque="#/tables/0").model_copy(update={"kind": "times", "scale": None})
    assert ratios.agregar_derivados(_extraccion(otro_tipo, monto)).metrics[:2] == [otro_tipo, monto]


def test_7_comparaciones_margen_deuda_y_dos_tablas():
    """Criterio 7: consistente, inconsistente y no calculable en las tres comparaciones, y clave natural."""
    ejemplo = _m("ventas", "84.512")
    assert ratios.clave_metrica(ejemplo) == claves.metrica(ejemplo)
    assert contenido(ejemplo) == claves.contenido(ejemplo)

    # Margen (tolerancia 1 pp, incluye truncado -48,5 vs -48,561; derivado no se compara contra sí mismo).
    assert ratios.comparar_margen([
        _m("ventas", "84.512"), _m("ebitda", "16.023"), _m("margen_ebitda", "19,0%", escala=None),
    ])[0].estado == "consistente"
    assert ratios.comparar_margen([
        _m("ventas", "1.000"), _m("ebitda", "-485,61"), _m("margen_ebitda", "-48,5%", escala=None),
    ])[0].estado == "consistente"
    incons_m = ratios.comparar_margen([
        _m("ventas", "84.512"), _m("ebitda", "16.023"), _m("margen_ebitda", "21,0%", escala=None),
    ])[0]
    assert incons_m.estado == "inconsistente" and incons_m.tolerancia == Decimal("1.0")
    falta_op = ratios.comparar_margen([_m("ventas", "84.512"), _m("margen_ebitda", "19,0%", escala=None)])
    assert falta_op[0].razon == "operando_faltante"
    solo_der = ratios.comparar_margen([
        _m("ventas", "84.512"), _m("ebitda", "16.023"),
        _m("margen_ebitda", "99,0", escala=None, origen="derived"),
    ])
    assert len(solo_der) == 1 and solo_der[0].estado == "no_calculable"
    assert solo_der[0].razon == "margen_faltante"

    # Deuda neta contra bruta (+0,05x, y deuda_total_ebitda <= 0 -> no_calculable).
    deuda_ok = ratios.comparar_deuda([
        _m("deuda_total_ebitda", "1,5x", escala=None), _m("deuda_neta_ebitda", "1,55x", escala=None),
    ])
    deuda_bad = ratios.comparar_deuda([
        _m("deuda_total_ebitda", "1,5x", escala=None), _m("deuda_neta_ebitda", "1,6x", escala=None),
    ])
    deuda_neg = ratios.comparar_deuda([
        _m("deuda_total_ebitda", "-1,2x", escala=None), _m("deuda_neta_ebitda", "-1,5x", escala=None),
    ])
    deuda_sin = ratios.comparar_deuda([_m("deuda_total_ebitda", "1,5x", escala=None)])
    assert deuda_ok[0].estado == "consistente" and deuda_bad[0].estado == "inconsistente"
    assert deuda_neg[0].estado == "no_calculable" and deuda_sin[0].razon == "operando_faltante"

    # Mismo dato en dos tablas (1 unidad del último dígito en la escala de la cifra menos precisa).
    cons = ratios.comparar_dos_tablas([
        _m("total_activos", "67.363", escala="millones", bloque="#/tables/0"),
        _m("total_activos", "67.363.141", escala="miles", bloque="#/tables/1"),
    ])[0]
    assert cons.estado == "consistente" and cons.tolerancia == Decimal("1000000")
    assert {r.bloque_ref for r in cons.involucrados} == {"#/tables/0", "#/tables/1"}
    incons_t = ratios.comparar_dos_tablas([
        _m("total_activos", "67.363", escala="millones", bloque="#/tables/0"),
        _m("total_activos", "70.000.000", escala="miles", bloque="#/tables/1"),
    ])[0]
    assert incons_t.estado == "inconsistente"
    sin_esc = ratios.comparar_dos_tablas([
        _m("total_activos", "67.363", escala=None, bloque="#/tables/0"),
        _m("total_activos", "67.363.141", escala="miles", bloque="#/tables/1"),
    ])[0]
    assert sin_esc.estado == "no_calculable" and sin_esc.razon == "sin_escala"
