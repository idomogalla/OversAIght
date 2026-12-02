"""Tests unitarios de `evaluacion`: `etiquetas.jsonl` y «¿Las señales sirven?» (criterios 6 y 10)."""
import json

from gt_falso import DEV, IDENTICA, TEST, evaluar, extraccion, factor, metrica, nota

from oversaight.evaluacion import score


def test_criterio_6_etiquetas_jsonl_solo_dev_incluye_factores_y_excluye_test(repo):
    conf_dev = {
        "metrics[0]": {
            "tipo_dato": "metrica",
            "senales": ["periodo_en_encabezado", "clave_completa"],
            "cerrado_candidato": True,
            "puntaje": 0.9,
        },
        "ratings[0]": {
            "tipo_dato": "nota",
            "senales": ["numero_en_cita"],
            "cerrado_candidato": False,
            "puntaje": 0.6,
        },
        "factors[0]": {
            "tipo_dato": "factor",
            "senales": ["lecturas_unanimes", "cita_literal_encontrada"],
            "cerrado_candidato": True,
            "puntaje": 0.85,
        },
    }
    conf_test = {
        "metrics[0]": {
            "tipo_dato": "metrica",
            "senales": ["secreto_test"],
            "cerrado_candidato": True,
            "puntaje": 0.95,
        },
    }
    ext_dev = {**IDENTICA}
    ext_dev["factors"][0]["metodo_extraccion"] = "llm"
    comp_dev = {"origenes": {"factors[0]": "null"}, "marcas": {}}

    evaluar(
        repo,
        {DEV: ext_dev, TEST: IDENTICA},
        split="all",
        completados={DEV: comp_dev},
        confianza={DEV: conf_dev, TEST: conf_test},
    )

    ruta = repo / "runs/corrida-de-prueba/evaluacion/etiquetas.jsonl"
    assert ruta.is_file()
    filas = [json.loads(linea) for linea in ruta.read_text(encoding="utf-8").splitlines() if linea.strip()]
    assert filas
    assert {f["doc_id"] for f in filas} == {DEV}
    assert all(f["doc_id"] != TEST for f in filas)
    assert any(
        f["tipo_dato"] == "factor"
        and f["veredicto"] == "respaldado"
        and f["cerrado_candidato"] is True
        for f in filas
    )
    assert all("secreto_test" not in json.dumps(f) for f in filas)


def test_criterio_10_las_senales_sirven_calcula_acierto_con_y_sin_senal_y_excluye_test(repo):
    # 3 aciertos con `periodo_en_encabezado` (100 %) y 1 acierto + 2 errores sin ella (33,3 %)
    m_con = [
        metrica("ebitda", "16.023", "millones"),
        metrica("margen_ebitda", "11,06"),
        metrica("deuda_total_ebitda", "1,7x"),
    ]
    m_sin = [
        metrica("ventas", "8.000", "millones", ("2024-06", 6, "PARCIAL")),  # acierto
    ]
    ext_dev = extraccion(
        [
            *m_con,
            *m_sin,
            metrica("resultado_neto", "999", "millones"),
            metrica("caja_inversiones", "888", "millones"),
        ],
        [nota("Emisor de largo plazo", "issuer_long_term", "local", "AA(arg)")],
        [factor()],
    )
    for idx in range(3):
        ext_dev["metrics"][idx]["metodo_extraccion"] = "llm"
    conf_dev = {
        "metrics[0]": {
            "tipo_dato": "metrica",
            "senales": ["periodo_en_encabezado"],
            "cerrado_candidato": True,
            "puntaje": 0.9,
        },
        "metrics[1]": {
            "tipo_dato": "metrica",
            "senales": ["periodo_en_encabezado"],
            "cerrado_candidato": True,
            "puntaje": 0.9,
        },
        "metrics[2]": {
            "tipo_dato": "metrica",
            "senales": ["periodo_en_encabezado"],
            "cerrado_candidato": False,
            "puntaje": 0.7,
        },
        "metrics[3]": {"tipo_dato": "metrica", "senales": [], "cerrado_candidato": False, "puntaje": 0.3},
        "metrics[4]": {"tipo_dato": "metrica", "senales": [], "cerrado_candidato": False, "puntaje": 0.2},
        "metrics[5]": {"tipo_dato": "metrica", "senales": [], "cerrado_candidato": False, "puntaje": 0.2},
    }
    conf_test = {
        "metrics[0]": {
            "tipo_dato": "metrica",
            "senales": ["senal_solo_test"],
            "cerrado_candidato": True,
            "puntaje": 0.9,
        },
    }
    comp_dev = {"origenes": {"metrics[0]": "null", "metrics[1]": "null", "metrics[2]": "null"}, "marcas": {}}

    resultado = evaluar(
        repo,
        {DEV: ext_dev, TEST: IDENTICA},
        split="all",
        completados={DEV: comp_dev},
        confianza={DEV: conf_dev, TEST: conf_test},
    )

    tabla = resultado["confianza"]
    assert "senal_solo_test" not in tabla["por_senal"]
    p_enc = tabla["por_senal"]["periodo_en_encabezado"]
    assert p_enc["con"]["total"] == 3 and p_enc["con"]["aciertos"] == 3
    assert p_enc["con"]["precision"] == 1.0
    assert p_enc["sin"]["aciertos"] == 7  # ventas (1) + nota (1) + factor (1) + 4 datos informe
    assert p_enc["sin"]["total"] == 9  # los 7 anteriores + resultado_neto + caja_inversiones
    # Con etiquetas armadas directamente en el calculador puro: 3 aciertos con señal, 1 acierto y 2 errores
    datos_puros = [
        score.Dato(
            "d1", "ebitda", "acierto",
            score.Procedencia("pendiente", "llm", "null", False, "k1", ("s1",), True),
        ),
        score.Dato(
            "d1", "ventas", "acierto",
            score.Procedencia("pendiente", "llm", "null", False, "k2", ("s1",), True),
        ),
        score.Dato(
            "d1", "margen_ebitda", "acierto",
            score.Procedencia("pendiente", "llm", "null", False, "k3", ("s1",), False),
        ),
        score.Dato(
            "d1", "caja_inversiones", "acierto",
            score.Procedencia("pendiente", "llm", "null", False, "k4", (), False),
        ),
        score.Dato(
            "d1", "deuda_total", "valor",
            score.Procedencia("pendiente", "llm", "null", False, "k5", (), False),
        ),
        score.Dato(
            "d1", "patrimonio", "inexistente",
            score.Procedencia("pendiente", "llm", "null", False, "k6", (), False),
        ),
        score.Dato(
            "t1", "ebitda", "valor",
            score.Procedencia("pendiente", "llm", "null", False, "k7", ("s_test",), True),
        ),
    ]
    res_puro = score.resumen_confianza(
        datos_puros, {"d1": "dev", "t1": "test"}, {"d1": "FIX SCR", "t1": "FIX SCR"},
    )
    assert "s_test" not in res_puro["por_senal"]
    assert res_puro["por_senal"]["s1"]["con"]["precision"] == 1.0
    assert abs(res_puro["por_senal"]["s1"]["sin"]["precision"] - (1 / 3)) < 1e-9
    grupo = res_puro["por_grupo"]["FIX SCR · metrica · null"]
    assert (grupo["total"], grupo["candidatos"], grupo["candidatos_bien"]) == (6, 2, 2)
    reporte = (repo / "runs/corrida-de-prueba/evaluacion/reporte.md").read_text(encoding="utf-8")
    assert "## ¿Las señales sirven?" in reporte
