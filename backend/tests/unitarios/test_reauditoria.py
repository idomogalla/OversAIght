"""Tests unitarios de la re-auditoría a ciegas y acuerdo entre revisores (D05b)."""
import json
from decimal import Decimal

import pytest
from base_falsa import HOLDOUT_CUIT, OTRO_CUIT
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item

from oversaight import ratios, router, vigilancia
from oversaight.base import escribir
from oversaight.documento import Documento
from oversaight.revision import (
    CorreccionFactor,
    CorreccionMetrica,
    FiltroReauditoria,
    SolicitudRevision,
    acciones,
    acuerdo_revisores,
    contar_reauditoria,
    listar_reauditoria,
    registrar_revision,
)
from oversaight.schema import (
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)

DOC = _doc_id("2023-03-15")
OTRO_DOC = _doc_id("2024-03-15", OTRO_CUIT)
HOLDOUT_DOC = _doc_id("2026-06-01", HOLDOUT_CUIT)
VERSION = "openrouter:x|perfil abc|respondio x"
GRUPO_M = "FIX SCR · metrica · null"


def _agregar_holdout(repo) -> None:
    manifest = repo / "data/corpus/manifest.csv"
    texto = manifest.read_text(encoding="utf-8")
    manifest.write_text(texto + f"{HOLDOUT_DOC},hold.pdf,{HOLDOUT_CUIT},holdout\n", encoding="utf-8")


def _metrica(metric: str = "ventas", literal: str = "100", *, pendiente: bool = False,
             senales: tuple[str, ...] = ()) -> MetricObservation:
    rev = Revision(estado="pendiente", senales=list(senales)) if pendiente or senales else None
    return MetricObservation(
        metric=metric, label_original=metric.capitalize(), value_raw=literal, kind="currency",
        currency="ARS", scale="millones", period_end="2023-12", period_months=12,
        period_type="fiscal_year", revision=rev, metodo_extraccion="regla",
        evidence=[Evidence(page=13, quote=f"{metric} {literal}", bloque_ref="#/tables/5", column="dic-23")],
    )


def _nota(nota: str = "AA-(arg)", *, pendiente: bool = False) -> RatingObservation:
    rev = Revision(estado="pendiente", senales=["nota_sin_instrumento"]) if pendiente else None
    return RatingObservation(
        instrument="ON Clase 1", instrument_type="debt_instrument", currency_scope="local",
        rating=nota, outlook="estable", action="affirmed", revision=rev,
        metodo_extraccion="regla", evidence=_evidencia(1, f"Nota {nota}"),
    )


def _factor(enunciado: str = "Alta liquidez operativa.", *, pendiente: bool = False) -> QualitativeFactor:
    rev = Revision(estado="pendiente", senales=["empate_categoria"]) if pendiente else None
    return QualitativeFactor(
        kind="rating_driver", category="endeudamiento_liquidez", polarity="positive",
        statement=enunciado, revision=rev, metodo_extraccion="regla",
        evidence=_evidencia(2, enunciado, "#/texts/0"),
    )


def _guardar(conexion, doc_id: str, datos: tuple, *, nulos: tuple = (),
             confianza: dict | None = None, contextos_llm: dict | None = None) -> None:
    metricas = [d for d in datos if isinstance(d, MetricObservation)]
    notas = [d for d in datos if isinstance(d, RatingObservation)]
    factores = [d for d in datos if isinstance(d, QualitativeFactor)]
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2023-03-15",
                      evidence=_evidencia(1, "Portada", "#/texts/0"))
    ext = ratios.agregar_derivados(ReportExtraction(
        report=info, ratings=notas, metrics=metricas, factors=factores,
    ))
    doc = Documento(doc_id.ljust(64, "0"), "c0nf1g", (), (_item(0, "Alta liquidez operativa."),), ())
    escribir.guardar(conexion, "run-1", doc_id, escribir.Paquete(
        ext, doc, confianza, contextos_llm=contextos_llm, nulos_llm=nulos,
    ))


def _reauditar_todo(repo) -> None:
    """`tasa_reauditoria: 1.0` en la config del repo de prueba: todo dato elegible entra a la cola."""
    archivo = repo / "config/sistema/autonomia.yaml"
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text("tasa_reauditoria: 1.0\n", encoding="utf-8")


def _r1(conexion, doc_id: str, clave: str, decision: str, valor: str | None = None,
        campos: str | None = None, motivo: str = "auditoria_azar", revisor: str = "ana") -> None:
    """Una decisión de ronda 1 escrita a mano (datos ya aprobados: no tienen motivo en `pendiente`), con lo
    extraído que vio el revisor como lo guarda `registrar_revision` (si no, la vista da conflicto)."""
    tipo = clave.split("|", 1)[0]
    try:
        ctx = acciones._ctx_dato(conexion, SolicitudRevision(  # noqa: SLF001
            doc_id=doc_id, clave=clave, tipo_dato=tipo, accion="confirmar", revisor=revisor,
        ))
        snapshot, extraido = json.dumps(ctx.snapshot, sort_keys=True), ctx.valor_extraido
    except LookupError:  # el dato no existe
        snapshot, extraido = "{}", None
    conexion.execute(
        "INSERT INTO decision (doc_id, clave, decision, valor_corregido, campos_corregidos, valor_extraido, "
        "snapshot_extraido, senales_vistas, motivo, grupo, version, revisor, revisado_en) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, ?, '2026-12-01T10:00:00')",
        (doc_id, clave, decision, valor, campos, extraido, snapshot, motivo, GRUPO_M, VERSION, revisor),
    )
    conexion.commit()


def _foto_vigente(conexion) -> dict:
    tablas = ("v_ultima_decision", "v_hecho_vigente", "v_nota_vigente", "v_factor_vigente",
              "v_pendiente_estado", "v_informe_estado")
    return {
        t: [dict(r) for r in conexion.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall()]  # noqa: S608
        for t in tablas
    }


def test_criterio_1_segunda_ronda_no_cambia_vigentes_ni_ultima_decision(conexion, repo):
    _reauditar_todo(repo)
    m_ap = _metrica("ventas", "100")
    m_pend = _metrica("ebitda", "50", pendiente=True, senales=("monto_sin_escala",))
    n_ap = _nota("AA-(arg)")
    f_pend = _factor("Alta liquidez operativa.", pendiente=True)
    nulo = router.EntradaNull("null|metricas|deuda_total||#0", "metricas", "metrica",
                              "metrics.deuda_total", "llm_agotado", "FIX SCR", VERSION)
    _guardar(conexion, DOC, (m_ap, m_pend, n_ap, f_pend), nulos=(nulo,))
    conexion.execute("UPDATE pendiente SET motivo = 'auditoria_azar' WHERE doc_id = ?", (DOC,))
    conexion.commit()

    clave_m_ap = conexion.execute("SELECT clave FROM hecho WHERE concepto = 'ventas'").fetchone()[0]
    clave_m_pend = conexion.execute(
        "SELECT clave FROM pendiente WHERE dato ->> '$.metric' = 'ebitda'",
    ).fetchone()[0]
    clave_n = conexion.execute("SELECT clave FROM nota").fetchone()[0]
    clave_f = conexion.execute("SELECT clave FROM pendiente WHERE tipo_dato = 'factor'").fetchone()[0]
    clave_null = nulo.clave

    # Ronda 2 sin ronda 1 previa debe fallar.
    with pytest.raises(LookupError):
        registrar_revision(conexion, SolicitudRevision(
            doc_id=DOC, clave=clave_m_ap, tipo_dato="metrica", accion="confirmar",
            revisor="bruno", ronda=2,
        ))

    # Ronda 1 sobre todos los ítems (los aprobados, a mano: no tienen motivo en `pendiente`).
    _r1(conexion, DOC, clave_m_ap, "corregir", "110", '{"valor": "110"}')
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_m_pend, tipo_dato="metrica", accion="confirmar", revisor="ana",
    ))
    _r1(conexion, DOC, clave_n, "corregir", "AA(arg)", '{"nota": "AA(arg)"}')
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_f, tipo_dato="factor", accion="corregir", revisor="ana",
        correccion=CorreccionFactor(polaridad="negative"),
    ))
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_null, tipo_dato="metrica", accion="corregir", revisor="ana",
        correccion=CorreccionMetrica(valor=Decimal("25"), fecha_cierre="2023-12", meses=12,
                                     pagina=4, cita="Deuda 25"),
    ))

    antes = _foto_vigente(conexion)

    # Ronda 2 con decisiones opuestas (no_esta, corregir distinto, confirmar); su tiempo no suma al informe.
    res2 = registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_m_ap, tipo_dato="metrica", accion="no_esta", revisor="bruno", ronda=2,
        duracion_seg=60,
    ))
    assert res2.ronda == 2
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_m_pend, tipo_dato="metrica", accion="corregir", revisor="bruno",
        correccion=CorreccionMetrica(valor=Decimal("999")), ronda=2,
    ))
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_n, tipo_dato="nota", accion="no_esta", revisor="bruno", ronda=2,
    ))
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_f, tipo_dato="factor", accion="no_esta", revisor="bruno", ronda=2,
    ))
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_null, tipo_dato="metrica", accion="no_esta", revisor="bruno", ronda=2,
    ))

    assert _foto_vigente(conexion) == antes

    # Un dato admite una sola segunda ronda.
    with pytest.raises(LookupError, match="no está en la re-auditoría"):
        registrar_revision(conexion, SolicitudRevision(
            doc_id=DOC, clave=clave_m_ap, tipo_dato="metrica", accion="confirmar", revisor="carla", ronda=2,
        ))


def test_criterio_2_segunda_ronda_no_arrastra_ni_entra_al_gate_ni_vigilancia(conexion, repo):
    _reauditar_todo(repo)
    deuda = _metrica("deuda_total", "2.289")
    cfo = _metrica("flujo_caja_operativo", "207")
    _guardar(conexion, DOC, (deuda, cfo))
    claves = dict(conexion.execute("SELECT concepto, clave FROM hecho").fetchall())
    clave_deuda, clave_cfo = claves["deuda_total"], claves["flujo_caja_operativo"]
    clave_derivado = claves["cfo_deuda"]

    # Etiquetas del gate y vigilancia en ronda 1.
    _r1(conexion, DOC, clave_deuda, "corregir", "1747", '{"valor": "1747", "escala": "millones"}',
        motivo="candidato_en_calibracion")
    _r1(conexion, DOC, clave_derivado, "confirmar")
    _r1(conexion, DOC, clave_cfo, "confirmar")

    gate_antes = router.gate_desde_base(conexion)
    vent_antes = vigilancia.ventana_auditoria(conexion, GRUPO_M, VERSION)
    derivado_antes = conexion.execute(
        "SELECT valor FROM v_hecho_vigente WHERE clave = ?", (clave_derivado,),
    ).fetchone()[0]

    # Ronda 2 `confirmar` sobre un dato corregido en ronda 1 no arrastra campos_corregidos ni valor_corregido.
    res_conf = registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_deuda, tipo_dato="metrica", accion="confirmar", revisor="bruno", ronda=2,
    ))
    fila_conf = conexion.execute(
        "SELECT decision, valor_corregido, campos_corregidos, ronda FROM decision WHERE id = ?",
        (res_conf.id,),
    ).fetchone()
    assert tuple(fila_conf) == ("confirmar", None, None, 2)

    # Ronda 2 `corregir` sobre el operando no dispara `calculadora` ni altera el derivado ni el gate/ventana.
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_cfo, tipo_dato="metrica", accion="corregir", revisor="carla",
        correccion=CorreccionMetrica(valor=Decimal("500")), ronda=2,
    ))
    assert conexion.execute("SELECT COUNT(*) FROM decision WHERE revisor = 'calculadora'").fetchone()[0] == 0
    assert conexion.execute(
        "SELECT valor FROM v_hecho_vigente WHERE clave = ?", (clave_derivado,),
    ).fetchone()[0] == derivado_antes

    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_derivado, tipo_dato="metrica", accion="no_esta", revisor="bruno", ronda=2,
    ))
    assert router.gate_desde_base(conexion) == gate_antes
    assert vigilancia.ventana_auditoria(conexion, GRUPO_M, VERSION) == vent_antes


def test_ronda_2_parte_de_la_misma_sugerencia_de_la_calculadora_que_vio_la_ronda_1(conexion, repo):
    _reauditar_todo(repo)
    _guardar(conexion, DOC, (_metrica("deuda_total", "2.289"), _metrica("flujo_caja_operativo", "207")))
    claves = dict(conexion.execute("SELECT concepto, clave FROM hecho").fetchall())
    clave_derivado = claves["cfo_deuda"]
    # Corregir el operando deja una sugerencia de la `calculadora` sobre el derivado; la ronda 1 la confirmó
    # (se guarda como `corregir` con los campos recalculados, como hace `registrar_revision`).
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=claves["deuda_total"], tipo_dato="metrica", accion="corregir", revisor="ana",
        correccion=CorreccionMetrica(valor=Decimal("1747")),
    ))
    calc = conexion.execute(
        "SELECT valor_corregido, campos_corregidos FROM decision WHERE revisor = 'calculadora' AND clave = ?",
        (clave_derivado,),
    ).fetchone()
    assert calc is not None
    _r1(conexion, DOC, clave_derivado, "corregir", calc["valor_corregido"], calc["campos_corregidos"])

    [item] = listar_reauditoria(conexion, FiltroReauditoria(doc_id=DOC))
    assert item["clave"] == clave_derivado
    assert item["revisor"] == "calculadora"
    assert item["campos_corregidos"] == json.loads(calc["campos_corregidos"])

    res = registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=clave_derivado, tipo_dato="metrica", accion="confirmar", revisor="bruno", ronda=2,
    ))
    fila = conexion.execute(
        "SELECT decision, valor_corregido, campos_corregidos FROM decision WHERE id = ?", (res.id,),
    ).fetchone()
    assert tuple(fila) == ("corregir", calc["valor_corregido"], calc["campos_corregidos"])
    total = acuerdo_revisores(conexion)["total"]
    assert (total["n"], total["coinciden_accion"], total["coinciden_exacto"]) == (1, 1, 1)


def test_criterio_3_seleccion_reproducible_y_solo_etiquetas_decididas_en_ronda_1(conexion, repo):
    _agregar_holdout(repo)
    _reauditar_todo(repo)
    # 10 métricas válidas con clave distinta en DOC y 1 en HOLDOUT_DOC.
    nombres = ("ventas", "ebitda", "deuda_total", "resultado_neto", "caja_inversiones", "patrimonio",
               "total_activos", "flujo_caja_operativo", "flujo_fondos_libre", "ebitda_intereses")
    metricas = tuple(_metrica(n, "100", pendiente=True, senales=("monto_sin_escala",)) for n in nombres)
    _guardar(conexion, DOC, metricas)
    _guardar(
        conexion, HOLDOUT_DOC,
        (_metrica("ventas", "100", pendiente=True, senales=("monto_sin_escala",)),),
    )

    claves_doc = [r[0] for r in conexion.execute(
        "SELECT clave FROM pendiente WHERE doc_id = ? AND tipo_dato = 'metrica' ORDER BY clave", (DOC,),
    ).fetchall()]
    clave_holdout = conexion.execute(
        "SELECT clave FROM pendiente WHERE doc_id = ? AND tipo_dato = 'metrica'", (HOLDOUT_DOC,),
    ).fetchone()[0]

    # Etiquetas elegibles en ronda 1 (candidato_en_calibracion y auditoria_azar), más excluidos.
    for i, clave in enumerate(claves_doc[:8]):
        motivo = "auditoria_azar" if i % 2 == 0 else "candidato_en_calibracion"
        _r1(conexion, DOC, clave, "corregir", "200", '{"valor": "200"}', motivo=motivo)
    # Motivo excluido (`duda_router`), decisión solo de calculadora, sin decisión y holdout.
    conexion.execute(
        "INSERT INTO decision (doc_id, clave, decision, motivo, revisor, revisado_en) "
        "VALUES (?, ?, 'confirmar', 'duda_router', 'ana', '2026-12-01T10:00:00')",
        (DOC, claves_doc[8]),
    )
    conexion.execute(
        "INSERT INTO decision (doc_id, clave, decision, valor_corregido, campos_corregidos, "
        "motivo, revisor, revisado_en) VALUES (?, ?, 'corregir', '300', '{\"valor\": \"300\"}', "
        "NULL, 'calculadora', '2026-12-01T10:00:00')",
        (DOC, claves_doc[9]),
    )
    conexion.execute(
        "INSERT INTO decision (doc_id, clave, decision, motivo, revisor, revisado_en) "
        "VALUES (?, ?, 'confirmar', 'candidato_en_calibracion', 'ana', '2026-12-01T10:00:00')",
        (HOLDOUT_DOC, clave_holdout),
    )
    conexion.commit()
    # Fuera también: una ronda 1 que vio precargada otra decisión humana, y un dato que ya no existe.
    _r1(conexion, DOC, claves_doc[8], "confirmar")
    _r1(conexion, DOC, "metrica|inexistente|2023-12|12|fiscal_year|ARS|", "confirmar")

    cfg_100 = router.ConfigAutonomia(tasa_reauditoria=1.0)
    todos = listar_reauditoria(conexion, FiltroReauditoria(revisor_actual="ANA"), config=cfg_100)
    assert contar_reauditoria(conexion, FiltroReauditoria(), config=cfg_100) == 8
    assert {i["clave"] for i in todos} == set(claves_doc[:8])
    for item in todos:
        assert item["campos_corregidos"] is None
        assert "revisor" not in item
        assert "accion_humana" not in item
        assert "revisado_en" not in item
        assert item["mismo_revisor"] is True

    # Determinismo y semilla distinta de `config.semilla` (de 30 claves de `auditoria_azar`, no salen todas).
    cfg_20 = router.ConfigAutonomia(semilla_reauditoria="s-fija", tasa_reauditoria=0.20)
    esp = [c for c in claves_doc[:8] if router.sorteado("s-fija", DOC, c, 0.20)]
    items_20 = listar_reauditoria(conexion, FiltroReauditoria(revisor_actual="bruno"), config=cfg_20)
    assert [i["clave"] for i in items_20] == sorted(esp)
    assert contar_reauditoria(conexion, FiltroReauditoria(), config=cfg_20) == len(esp)
    assert all(i["mismo_revisor"] is False for i in items_20)
    claves_aud = []
    idx = 0
    while len(claves_aud) < 30:
        cand = f"k-{idx}"
        idx += 1
        if router.sorteado(cfg_20.semilla, DOC, cand, cfg_20.tasa_auditoria):
            claves_aud.append(cand)
    sorteadas_reaud = sum(
        router.sorteado(cfg_20.semilla_reauditoria, DOC, c, cfg_20.tasa_reauditoria)
        for c in claves_aud
    )
    assert 0 < sorteadas_reaud < len(claves_aud)

    # Al registrar ronda 2 sobre uno, deja de aparecer en la cola.
    elegido = todos[0]["clave"]
    registrar_revision(conexion, SolicitudRevision(
        doc_id=DOC, clave=elegido, tipo_dato="metrica", accion="confirmar", revisor="bruno", ronda=2,
    ))
    assert contar_reauditoria(conexion, FiltroReauditoria(), config=cfg_100) == 7
    assert elegido not in {i["clave"] for i in listar_reauditoria(conexion, config=cfg_100)}


def test_criterio_5_acuerdo_revisores_simple_kappa_y_exacto(conexion, repo):
    _agregar_holdout(repo)
    pares = [
        # 1: metrica, auditoria_azar -> coinciden en confirmar (acción y exacto), distinto revisor.
        (DOC, "metrica|ventas|2023-12|12|fiscal_year|ARS|", "auditoria_azar",
         "confirmar", None, None, "ana", "confirmar", None, None, "bruno"),
        # 2: metrica, auditoria_azar -> coinciden en corregir con distinta cita/página -> exacto sí.
        (DOC, "metrica|ebitda|2023-12|12|fiscal_year|ARS|", "auditoria_azar",
         "corregir", "1000",
         '{"valor": "1000", "valor_literal": "1.000", "pagina": 2, "cita": "a"}', "ana",
         "corregir", "1000.0",
         '{"valor": "1000.0", "valor_literal": "1000,0", "pagina": 5, "cita": "b"}', "bruno"),
        # 3: metrica, candidato_en_calibracion -> mismo corregir, otro valor -> acción sí, exacto no.
        (DOC, "metrica|deuda_total|2023-12|12|fiscal_year|ARS|", "candidato_en_calibracion",
         "corregir", "1200", '{"valor": "1200"}', "ana",
         "corregir", "1350", '{"valor": "1350"}', "bruno"),
        # 4: nota, candidato_en_calibracion -> confirman ambos -> caso degenerado kappa = None, mismo revisor.
        (DOC, "nota|ON 1|debt_instrument|local", "candidato_en_calibracion",
         "confirmar", None, None, "ana", "confirmar", None, None, "ana"),
        # 5: factor, auditoria_azar -> discrepan confirmar vs no_esta -> acción no, exacto no.
        (DOC, "factor|rating_driver|entorno_macro|abc123", "auditoria_azar",
         "confirmar", None, None, "ana", "no_esta", None, None, "bruno"),
        # 6: null|metricas|... cuenta como `metrica`, ambos no_esta -> coinciden acción y exacto.
        (DOC, "null|metricas|caja||#0", "candidato_en_calibracion",
         "no_esta", None, None, "ana", "no_esta", None, None, "bruno"),
        # Excluido: holdout.
        (HOLDOUT_DOC, "metrica|ventas|2023-12|12|fiscal_year|ARS|", "auditoria_azar",
         "confirmar", None, None, "ana", "no_esta", None, None, "bruno"),
    ]
    for doc_id, clave, mot, a1, vc1, cc1, r1, a2, vc2, cc2, r2 in pares:
        conexion.execute(
            "INSERT INTO decision (doc_id, clave, decision, valor_corregido, campos_corregidos, "
            "motivo, revisor, revisado_en, ronda) VALUES (?, ?, ?, ?, ?, ?, ?, '2026-12-01T10:00:00', 1)",
            (doc_id, clave, a1, vc1, cc1, mot, r1),
        )
        conexion.execute(
            "INSERT INTO decision (doc_id, clave, decision, valor_corregido, campos_corregidos, "
            "motivo, revisor, revisado_en, ronda) VALUES (?, ?, ?, ?, ?, ?, ?, '2026-12-02T10:00:00', 2)",
            (doc_id, clave, a2, vc2, cc2, mot, r2),
        )
    # Decisión de calculadora en ronda 1 no debe contaminar el par.
    conexion.execute(
        "INSERT INTO decision (doc_id, clave, decision, valor_corregido, campos_corregidos, "
        "revisor, revisado_en, ronda) VALUES (?, ?, 'corregir', '99', '{\"valor\": \"99\"}', "
        "'calculadora', '2026-12-01T11:00:00', 1)",
        (DOC, "metrica|ventas|2023-12|12|fiscal_year|ARS|"),
    )
    conexion.commit()

    res = acuerdo_revisores(conexion)
    tot = res["total"]
    # n=6; coinciden_accion=5 (1,2,3,4,6); coinciden_exacto=4 (1,2,4,6); mismo_revisor=1 (caso 4).
    # R1 acciones: confirmar=3, corregir=2, no_esta=1; R2 acciones: confirmar=2, corregir=2, no_esta=2.
    # po = 5/6; pe = (3*2 + 2*2 + 1*2)/36 = 12/36 = 1/3; kappa = (5/6 - 1/3)/(1 - 1/3) = 0.75.
    assert tot["n"] == 6
    assert tot["coinciden_accion"] == 5
    assert tot["acuerdo_accion"] == pytest.approx(5 / 6)
    assert tot["kappa_accion"] == pytest.approx(0.75)
    assert tot["coinciden_exacto"] == 4
    assert tot["acuerdo_exacto"] == pytest.approx(4 / 6)
    assert tot["mismo_revisor"] == 1

    assert res["por_tipo_dato"]["metrica"]["n"] == 4
    assert res["por_tipo_dato"]["metrica"]["coinciden_accion"] == 4
    assert res["por_tipo_dato"]["metrica"]["coinciden_exacto"] == 3
    assert res["por_tipo_dato"]["nota"]["kappa_accion"] is None  # 100 % confirmar en ambas rondas
    assert res["por_tipo_dato"]["factor"]["coinciden_accion"] == 0

    assert res["por_motivo"]["auditoria_azar"]["n"] == 3
    assert res["por_motivo"]["auditoria_azar"]["coinciden_accion"] == 2
    assert res["por_motivo"]["candidato_en_calibracion"]["n"] == 3
    assert res["por_motivo"]["candidato_en_calibracion"]["coinciden_accion"] == 3
    assert res["por_motivo"]["candidato_en_calibracion"]["coinciden_exacto"] == 2


def test_acuerdo_compara_con_la_ronda_1_anterior_a_la_ronda_2(conexion):
    """Una decisión de ronda 1 posterior a la ronda 2 (p. ej. tras un conflicto) no es la que se auditó."""
    clave = "metrica|ventas|2023-12|12|fiscal_year|ARS|"
    filas = [
        ("confirmar", "auditoria_azar", "ana", "2026-12-01T10:00:00", 1),
        ("confirmar", "auditoria_azar", "bruno", "2026-12-02T10:00:00", 2),
        ("no_esta", "duda_router", "carla", "2026-12-03T10:00:00", 1),
    ]
    for accion, mot, revisor, cuando, ronda in filas:
        conexion.execute(
            "INSERT INTO decision (doc_id, clave, decision, motivo, revisor, revisado_en, ronda) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)", (DOC, clave, accion, mot, revisor, cuando, ronda),
        )
    conexion.commit()

    res = acuerdo_revisores(conexion)
    assert res["total"]["n"] == 1
    assert res["total"]["coinciden_accion"] == 1
    assert set(res["por_motivo"]) == {"auditoria_azar"}


def test_dato_reextraido_con_otro_valor_sale_de_la_reauditoria(conexion, repo):
    """Si se reextrajo y el dato ya no es el que vio la ronda 1 (conflicto), no se re-audita."""
    _reauditar_todo(repo)
    _guardar(conexion, DOC, (_metrica("ventas", "100"),))
    clave = conexion.execute("SELECT clave FROM hecho WHERE concepto = 'ventas'").fetchone()[0]
    _r1(conexion, DOC, clave, "corregir", "120", '{"valor": "120"}')
    cfg_100 = router.ConfigAutonomia(tasa_reauditoria=1.0)
    assert [i["clave"] for i in listar_reauditoria(conexion, config=cfg_100)] == [clave]

    _guardar(conexion, DOC, (_metrica("ventas", "120"),))  # la reextracción ahora lee 120

    assert listar_reauditoria(conexion, config=cfg_100) == []
    with pytest.raises(LookupError, match="no está en la re-auditoría"):
        registrar_revision(conexion, SolicitudRevision(
            doc_id=DOC, clave=clave, tipo_dato="metrica", accion="confirmar", revisor="bruno", ronda=2,
        ))
