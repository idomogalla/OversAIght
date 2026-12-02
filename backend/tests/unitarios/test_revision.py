"""Tests unitarios de la capa HITL (`oversaight.revision`) sobre una base SQLite temporal."""
import json
import sqlite3
from decimal import Decimal

import pytest
from base_falsa import CUIT, HOLDOUT_CUIT, OTRO_CUIT
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item
from pydantic import ValidationError

from oversaight import base, rutas
from oversaight.base import ejecuciones, escribir, leer
from oversaight.documento import Documento
from oversaight.revision import (
    ConsultaTextoInforme,
    CorreccionFactor,
    CorreccionMetrica,
    CorreccionNota,
    FiltroAlertas,
    FiltroInformes,
    FiltroPendientes,
    ResolucionInforme,
    SolicitudRevision,
    buscar_en_emisor,
    buscar_en_informe,
    contar_pendientes,
    ficha_emisor,
    historial_decisiones,
    holdout_ids,
    leer_despliegue,
    listar_alertas,
    listar_informes,
    listar_pendientes,
    opciones_filtros,
    registrar_revision,
    resumen_corpus,
    tablas_ingesta_locales,
)
from oversaight.schema import (
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)


def _metrica(
    valor="101.978,5", *, metric="ventas", kind="currency", moneda="ARS", escala="millones",
    cierre="2023-12", meses=12, tipo_p="fiscal_year", estado="automatico", senales=(),
) -> MetricObservation:
    rev = Revision(estado=estado, senales=list(senales)) if estado == "pendiente" or senales else None
    return MetricObservation(
        metric=metric, label_original=metric.capitalize(), value_raw=valor, kind=kind,
        currency=moneda, scale=escala if kind == "currency" else None,
        period_raw=cierre or "2023", period_end=cierre, period_months=meses, period_type=tipo_p,
        revision=rev, metodo_extraccion="regla", evidence=_evidencia(),
    )


def _nota(nota="AA-(arg)", instrumento="ON Clase 1", accion="affirmed", estado="automatico", senales=()):
    rev = Revision(estado=estado, senales=list(senales)) if estado == "pendiente" or senales else None
    return RatingObservation(
        instrument=instrumento, instrument_type="debt_instrument", currency_scope="local",
        rating=nota, outlook="estable", action=accion, revision=rev,
        metodo_extraccion="regla", evidence=_evidencia(1, f"Nota {nota}"),
    )


def _factor(enunciado="Alta liquidez operativa del emisor.", *, pagina=2, estado="automatico", senales=()):
    rev = Revision(estado=estado, senales=list(senales)) if estado == "pendiente" or senales else None
    return QualitativeFactor(
        kind="rating_driver", category="endeudamiento_liquidez", polarity="positive", statement=enunciado,
        revision=rev, metodo_extraccion="regla", evidence=_evidencia(pagina, enunciado, "#/texts/2"),
    )


def _cargar(conexion, doc_id, fecha_impresa, *datos, items=()):
    metricas = [d for d in datos if isinstance(d, MetricObservation)]
    notas = [d for d in datos if isinstance(d, RatingObservation)]
    factores = [d for d in datos if isinstance(d, QualitativeFactor)]
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date=fecha_impresa,
                      evidence=_evidencia(1, "Portada", "#/texts/0"))
    ext = ReportExtraction(report=info, ratings=notas, metrics=metricas, factors=factores)
    doc = Documento(doc_id.ljust(64, "0"), "c0nf1g", (), tuple(items), ())
    return escribir.guardar(conexion, "run-1", doc_id, escribir.Paquete(ext, doc))


def test_decision_unificada_es_solo_de_alta(conexion):
    assert base.version(conexion) == max(int(m.name[:4]) for m in base.MIGRACIONES.glob("[0-9]*_*.sql"))
    doc_id = _doc_id("2023-03-15")
    m_pend = _metrica("100", estado="pendiente", senales=("monto_sin_escala",))
    _cargar(conexion, doc_id, "2023-03-15", m_pend)
    clave = conexion.execute("SELECT clave FROM pendiente").fetchone()["clave"]
    res = registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=clave, tipo_dato="metrica", accion="confirmar", revisor="analista",
    ))
    assert res.accion == "confirmar"
    with pytest.raises(sqlite3.DatabaseError):
        conexion.execute("UPDATE decision SET revisor = 'otro'")
    with pytest.raises(sqlite3.DatabaseError):
        conexion.execute("DELETE FROM decision")


def test_validaciones_pydantic_y_convencion_argentina():
    with pytest.raises(ValidationError):
        ResolucionInforme(cuit="30500000001")
    with pytest.raises(ValidationError):
        ResolucionInforme(fecha_publicacion="2024-02-31")
    with pytest.raises(ValidationError):
        CorreccionMetrica(tipo_periodo="ltm", meses=6)
    with pytest.raises(ValidationError):
        CorreccionMetrica(valor_literal="1.2345")
    with pytest.raises(ValidationError):
        SolicitudRevision(doc_id="d", clave="k", tipo_dato="metrica", accion="corregir", revisor="  ")
    with pytest.raises(ValidationError):
        SolicitudRevision(doc_id="d", clave="k", tipo_dato="metrica", accion="confirmar",
                          revisor="ana", correccion=CorreccionMetrica(escala="millones"))
    with pytest.raises(ValueError):
        CorreccionMetrica(escala="millones").validar_tipo("times")

    assert CorreccionMetrica(valor_literal="1.234").valor == Decimal("1234")
    assert CorreccionMetrica(valor_literal="1.234,5").valor == Decimal("1234.5")


def test_corregir_escala_y_periodo_sobrevive_reproceso_y_detecta_conflicto(conexion):
    doc_id = _doc_id("2023-03-15")
    m = _metrica("1.500", escala=None, cierre=None, meses=None, tipo_p=None,
                 estado="pendiente", senales=("monto_sin_escala", "periodo_sin_cierre"))
    _cargar(conexion, doc_id, "2023-03-15", m)
    pend = listar_pendientes(conexion)
    assert len(pend) == 1

    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=pend[0]["clave"], tipo_dato="metrica", accion="corregir",
        revisor="sofia", duracion_seg=25, notas="Escala en encabezado p.3",
        correccion=CorreccionMetrica(
            escala="millones", fecha_cierre="2023-12", meses=12, tipo_periodo="fiscal_year",
        ),
    ))
    assert listar_pendientes(conexion) == []
    sql_v = "SELECT valor, escala, fecha_cierre, estado_revision, conflicto FROM v_hecho_vigente"
    assert tuple(conexion.execute(sql_v).fetchone()) == ("1500", "millones", "2023-12", "corregido", 0)

    _cargar(conexion, doc_id, "2023-03-15", m)
    sql_c = "SELECT valor, escala, fecha_cierre, conflicto FROM v_hecho_vigente"
    assert tuple(conexion.execute(sql_c).fetchone()) == ("1500", "millones", "2023-12", 0)

    m_cambio = _metrica("1.900", escala=None, cierre=None, meses=None, tipo_p=None,
                        estado="pendiente", senales=("monto_sin_escala",))
    _cargar(conexion, doc_id, "2023-03-15", m_cambio)
    assert tuple(conexion.execute(sql_c).fetchone()) == ("1900", "millones", "2023-12", 1)

    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=pend[0]["clave"], tipo_dato="metrica", accion="corregir",
        revisor="sofia", correccion=CorreccionMetrica(valor=Decimal("1550"), escala="millones"),
    ))
    _cargar(conexion, doc_id, "2023-03-15", m)
    assert tuple(conexion.execute(sql_c).fetchone()) == ("1550", "millones", "2023-12", 1)
    assert len(listar_pendientes(conexion, FiltroPendientes(solo_conflictos=True))) == 1
    assert len(historial_decisiones(conexion, doc_id, pend[0]["clave"])) == 2


def test_confirmar_despues_de_corregir_arrastra_campos_corregidos(conexion):
    doc_id = _doc_id("2023-03-15")
    m = _metrica("1.000", escala=None, cierre=None, meses=None, tipo_p=None,
                 estado="pendiente", senales=("monto_sin_escala",))
    _cargar(conexion, doc_id, "2023-03-15", m)
    clave = listar_pendientes(conexion)[0]["clave"]

    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=clave, tipo_dato="metrica", accion="corregir", revisor="sofia",
        correccion=CorreccionMetrica(valor_literal="1.234,5", escala="millones", fecha_cierre="2023-12"),
    ))
    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=clave, tipo_dato="metrica", accion="confirmar", revisor="supervisor",
    ))

    _cargar(conexion, doc_id, "2023-03-15", m)
    hecho = leer.hechos(conexion, CUIT, "2024-01-01")[0]
    assert (hecho["valor"], hecho["escala"], hecho["fecha_cierre"]) == (
        Decimal("1234.5"), "millones", "2023-12",
    )
    hist = historial_decisiones(conexion, doc_id, clave)
    assert hist[0]["accion"] == "confirmar"
    assert hist[0]["campos_corregidos"]["escala"] == "millones"
    assert hist[0]["valor_corregido"] == "1234.5"


def test_evidencia_opcional_y_validacion_narrativa(conexion):
    doc_id = _doc_id("2023-03-15")
    items = [
        _item(0, "Factores clave", "section_header", pagina=2),
        _item(1, "La liquidez operativa mejoró notablemente respecto al año previo.", "text", pagina=2),
    ]
    m_tab = _metrica("100", escala=None, estado="pendiente", senales=("monto_sin_escala",))
    f_nar = _factor(
        "Alta liquidez operativa del emisor.", pagina=2, estado="pendiente", senales=("revision_manual",),
    )
    _cargar(conexion, doc_id, "2023-03-15", m_tab, f_nar, items=items)
    claves_p = {p["tipo_dato"]: p["clave"] for p in listar_pendientes(conexion)}

    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=claves_p["metrica"], tipo_dato="metrica", accion="corregir", revisor="ana",
        correccion=CorreccionMetrica(escala="miles"),
    ))
    vig_m = conexion.execute("SELECT pagina, cita FROM v_hecho_vigente").fetchone()
    assert (vig_m["pagina"], vig_m["cita"]) == (3, "Ventas 101.978,5")
    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=claves_p["metrica"], tipo_dato="metrica", accion="corregir", revisor="ana",
        correccion=CorreccionMetrica(pagina=4, cita="Tabla 2 ventas en miles"),
    ))
    vig_m2 = conexion.execute("SELECT pagina, cita FROM v_hecho_vigente").fetchone()
    assert (vig_m2["pagina"], vig_m2["cita"]) == (4, "Tabla 2 ventas en miles")

    with pytest.raises(ValueError, match="fragmento"):
        registrar_revision(conexion, SolicitudRevision(
            doc_id=doc_id, clave=claves_p["factor"], tipo_dato="factor", accion="corregir", revisor="ana",
            correccion=CorreccionFactor(cita="Texto inexistente en página dos"),
        ))
    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=claves_p["factor"], tipo_dato="factor", accion="corregir", revisor="ana",
        correccion=CorreccionFactor(
            polaridad="mixed", pagina=2, cita="liquidez operativa mejoró notablemente",
        ),
    ))
    vig_f = conexion.execute("SELECT polaridad, pagina, cita FROM v_factor_vigente").fetchone()
    assert tuple(vig_f) == ("mixed", 2, "liquidez operativa mejoró notablemente")


def test_factor_con_empate_no_se_confirma_sin_completar_categoria(conexion):
    doc_id = _doc_id("2023-03-15")
    empatado = _factor(estado="pendiente", senales=("empate_categoria",))
    _cargar(conexion, doc_id, "2023-03-15", empatado.model_copy(update={"category": None}))
    (clave,) = [p["clave"] for p in listar_pendientes(conexion) if p["tipo_dato"] == "factor"]
    solicitud = {"doc_id": doc_id, "clave": clave, "tipo_dato": "factor", "revisor": "ana"}

    sin_categoria = CorreccionFactor(enunciado="Otro enunciado.")
    for accion, correccion in (("confirmar", None), ("corregir", sin_categoria)):
        with pytest.raises(ValueError, match="no tiene categoria"):
            registrar_revision(conexion, SolicitudRevision(**solicitud, accion=accion, correccion=correccion))
    assert conexion.execute("SELECT count(*) FROM decision").fetchone()[0] == 0

    registrar_revision(conexion, SolicitudRevision(
        **solicitud, accion="corregir", correccion=CorreccionFactor(categoria="otro")))
    registrar_revision(conexion, SolicitudRevision(**solicitud, accion="confirmar"))
    vigente = conexion.execute("SELECT categoria, estado_revision FROM v_factor_vigente").fetchone()
    assert tuple(vigente) == ("otro", "confirmado")


def test_resolver_informe_pendiente_por_cuit_fecha_tipo_y_no_esta(conexion, repo):
    catalogo = repo / "data/corpus/manifest.csv"
    catalogo.write_text("doc_id,file_name,cuit,split\nDOC-SIN-CUIT-FIX,sin.pdf,,dev\n", encoding="utf-8")

    limpia = _metrica("500", metric="ventas")
    pend_dato = _metrica(
        "200", metric="ebitda", escala=None, estado="pendiente", senales=("monto_sin_escala",),
    )
    _cargar(conexion, "DOC-SIN-CUIT-FIX", None, limpia, pend_dato)

    infs = listar_informes(conexion, FiltroInformes(estado_efectivo="pendiente"))
    assert infs[0]["senales"] == ["sin_fecha", "sin_cuit"]
    with pytest.raises(ValueError):
        registrar_revision(conexion, SolicitudRevision(
            doc_id="DOC-SIN-CUIT-FIX", clave="informe", tipo_dato="informe",
            accion="confirmar", revisor="ana",
        ))

    registrar_revision(conexion, SolicitudRevision(
        doc_id="DOC-SIN-CUIT-FIX", clave="informe", tipo_dato="informe", accion="corregir", revisor="ana",
        correccion=ResolucionInforme(
            cuit=CUIT, fecha_publicacion="2024-05-10", nombre_impreso="Emisor Corregido SA",
            tipo_informe="Actualización",
        ),
    ))
    inf = listar_informes(conexion, FiltroInformes(cuit=CUIT))[0]
    esperado = ("corregido", 1, CUIT, "2024-05-10", "Actualización")
    actual = (
        inf["estado_efectivo"], inf["vigente"], inf["cuit_efectivo"],
        inf["fecha_efectiva"], inf["tipo_efectivo"],
    )
    assert actual == esperado
    assert [r["concepto"] for r in conexion.execute("SELECT concepto FROM v_hecho_vigente")] == ["ventas"]
    assert [p["dato"]["metric"] for p in listar_pendientes(conexion)] == ["ebitda"]

    clave_ventas = conexion.execute(
        "SELECT clave FROM v_hecho_vigente WHERE concepto = 'ventas'",
    ).fetchone()["clave"]
    registrar_revision(conexion, SolicitudRevision(
        doc_id="DOC-SIN-CUIT-FIX", clave=clave_ventas, tipo_dato="metrica",
        accion="no_esta", revisor="ana",
    ))
    assert conexion.execute("SELECT count(*) FROM v_hecho_vigente").fetchone()[0] == 0
    registrar_revision(conexion, SolicitudRevision(
        doc_id="DOC-SIN-CUIT-FIX", clave="informe", tipo_dato="informe", accion="no_esta", revisor="ana",
    ))
    assert listar_informes(conexion, FiltroInformes(estado_efectivo="excluido"))[0]["vigente"] == 0


def test_resolver_clave_repetida_en_decision(conexion):
    doc_id = _doc_id("2023-03-15")
    m1, m2 = _metrica("100", metric="ebitda"), _metrica("200", metric="ebitda")
    _cargar(conexion, doc_id, "2023-03-15", m1, m2)

    items = listar_pendientes(conexion)
    assert len(items) == 1 and items[0]["es_repetida"] and len(items[0]["candidatos"]) == 2
    with pytest.raises(ValueError):
        registrar_revision(conexion, SolicitudRevision(
            doc_id=doc_id, clave=items[0]["clave"], tipo_dato="metrica", accion="confirmar", revisor="ana",
        ))

    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=items[0]["clave"], tipo_dato="metrica", accion="resolver_duplicado",
        revisor="ana", correccion=CorreccionMetrica(valor=Decimal("200"), escala="millones"),
    ))
    assert listar_pendientes(conexion) == []
    fila = conexion.execute("SELECT valor, estado_revision, conflicto FROM v_hecho_vigente").fetchone()
    assert tuple(fila) == ("200", "corregido", 0)
    assert conexion.execute("SELECT decision FROM decision").fetchall()[0][0] == "resolver_duplicado"

    _cargar(conexion, doc_id, "2023-03-15", m1, _metrica("250", metric="ebitda"))
    assert conexion.execute("SELECT conflicto FROM v_hecho_vigente").fetchone()["conflicto"] == 1


def test_holdout_excluido_de_todas_las_lecturas_y_rechazado_en_revision(repo, conexion):
    doc_dev = _doc_id("2023-03-15", CUIT)
    doc_hold = _doc_id("2024-03-15", HOLDOUT_CUIT)
    catalogo = repo / "data/corpus/manifest.csv"
    catalogo.write_text(
        "doc_id,file_name,cuit,split\n"
        f"{doc_dev},dev.pdf,{CUIT},dev\n"
        f"{doc_hold},hold.pdf,{HOLDOUT_CUIT},holdout\n",
        encoding="utf-8",
    )
    items_h = [_item(0, "Factores clave", "section_header"),
               _item(1, "Texto confidencial de holdout sobre liquidez.")]
    _cargar(conexion, doc_dev, "2023-03-15", _metrica("100"), _nota("AA(arg)", accion="upgraded"))
    _cargar(
        conexion, doc_hold, "2024-03-15",
        _metrica("999", escala=None, estado="pendiente", senales=("monto_sin_escala",)),
        _nota("B(arg)", accion="downgraded"),
        items=items_h,
    )
    csv_dir = repo / "artifacts/ingesta" / doc_hold / "c0nf1g" / "tablas"
    csv_dir.mkdir(parents=True)
    (csv_dir / "t1.csv").write_text("a,b\n1,2\n", encoding="utf-8")

    with pytest.raises(ValueError, match="holdout"):
        registrar_revision(conexion, SolicitudRevision(
            doc_id=doc_hold, clave="informe", tipo_dato="informe", accion="confirmar", revisor="ana",
        ))
    assert resumen_corpus(conexion)["informes"]["total"] == 1
    assert resumen_corpus(conexion)["emisores"] == 1
    assert resumen_corpus(conexion)["datos_pendientes"] == 0
    assert [i["doc_id"] for i in listar_informes(conexion)] == [doc_dev]
    assert listar_pendientes(conexion) == []
    assert contar_pendientes(conexion) == 0
    assert buscar_en_informe(conexion, ConsultaTextoInforme(doc_id=doc_hold, texto="confidencial")) == []
    assert buscar_en_informe(conexion, ConsultaTextoInforme(doc_id=doc_hold, pagina=1)) == []
    assert buscar_en_emisor(conexion, "confidencial", HOLDOUT_CUIT, "2025-01-01") == []
    assert ficha_emisor(conexion, HOLDOUT_CUIT)["informes"] == []
    assert [e["cuit"] for e in opciones_filtros(conexion)["emisores"]] == [CUIT]
    assert [e["doc_id"] for e in listar_alertas(conexion)["eventos_observables"]] == [doc_dev]
    assert historial_decisiones(conexion, doc_hold, "informe") == []
    assert tablas_ingesta_locales(doc_hold, "c0nf1g") == []

    assert holdout_ids() == frozenset({doc_hold})


def test_sin_catalogo_la_revision_no_lee_ni_escribe(repo, conexion):
    doc_id = _doc_id("2023-03-15")
    _cargar(conexion, doc_id, "2023-03-15", _metrica("100"))
    (repo / "data/corpus/manifest.csv").unlink()

    for leer_algo in (
        lambda: listar_informes(conexion),
        lambda: listar_pendientes(conexion),
        lambda: resumen_corpus(conexion),
        lambda: buscar_en_informe(conexion, ConsultaTextoInforme(doc_id=doc_id, pagina=1)),
    ):
        with pytest.raises(FileNotFoundError, match="holdout"):
            leer_algo()
    with pytest.raises(FileNotFoundError, match="holdout"):
        registrar_revision(conexion, SolicitudRevision(
            doc_id=doc_id, clave="informe", tipo_dato="informe", accion="confirmar", revisor="ana",
        ))
    assert conexion.execute("SELECT count(*) FROM decision").fetchone()[0] == 0


def test_resolver_un_informe_pendiente_vuelve_vigentes_sus_datos_automaticos(conexion, repo):
    """Corregir o confirmar el informe pasa a vigentes sus datos de staging que no están `pendiente`."""
    doc_id = _doc_id("2023-03-15")
    (repo / "data/corpus/manifest.csv").write_text(
        f"doc_id,file_name,cuit,split\n{doc_id},a.pdf,,dev\n", encoding="utf-8",
    )
    automatica = _metrica("500", metric="ventas")
    con_senal = _metrica(
        "200", metric="ebitda", escala=None, estado="pendiente", senales=("monto_sin_escala",),
    )
    _cargar(conexion, doc_id, "2023-03-15", automatica, con_senal, _nota())
    assert conexion.execute("SELECT estado FROM informe").fetchone()[0] == "pendiente"
    assert conexion.execute("SELECT count(*) FROM v_hecho_vigente").fetchone()[0] == 0
    assert conexion.execute("SELECT count(*) FROM v_nota_vigente").fetchone()[0] == 0
    assert leer.hechos_de(conexion, doc_id) == []
    assert leer.notas(conexion, doc_id) == []

    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave="informe", tipo_dato="informe", accion="corregir", revisor="ana",
        correccion=ResolucionInforme(cuit=CUIT),
    ))

    # Lo que lee `monitorear` (`base.leer`): la métrica automática y la nota del informe, que pasó a
    # vigente con el CUIT corregido; la métrica con señal sigue fuera hasta que una persona la decida.
    assert conexion.execute("SELECT cuit FROM v_informe_vigente").fetchone()[0] == CUIT
    assert [(h["concepto"], h["estado_revision"]) for h in leer.hechos_de(conexion, doc_id)] == [
        ("ventas", "automatico"),
    ]
    assert [n["nota"] for n in leer.notas(conexion, doc_id)] == ["AA-(arg)"]
    assert [p["dato"]["metric"] for p in listar_pendientes(conexion)] == ["ebitda"]


def test_buscar_ficha_alertas_y_paginacion_duplicados(conexion):
    d1, d2 = _doc_id("2023-03-15"), _doc_id("2024-03-15")
    items = [_item(0, "Analistas", "section_header"), _item(1, "Analista: María Pérez."),
             _item(2, "Factores relevantes", "section_header", pagina=2),
             _item(3, "La liquidez y calificación reflejan holgura.", pagina=2)]
    _cargar(conexion, d1, "2023-03-15",
            _metrica("2,5x", metric="deuda_total_ebitda", kind="times", moneda=None,
                     escala=None, cierre="2022-12"),
            _metrica("1.000", metric="ventas", cierre="2022-12"),
            _metrica("300", metric="ebitda", cierre="2022-12"),
            _nota("AA-(arg)", accion="affirmed"), items=items)
    _cargar(conexion, d2, "2024-03-15",
            _metrica("1,8x", metric="deuda_total_ebitda", kind="times", moneda=None,
                     escala=None, cierre="2023-12"),
            _metrica("2.500", metric="ventas", cierre="2023-12"),
            _metrica("340", metric="ebitda", cierre="2022-12"),
            _nota("AA(arg)", accion="upgraded"))
    _cargar(conexion, _doc_id("2024-03-15", OTRO_CUIT), "2024-03-15",
            _metrica("100", metric="ebitda"), _metrica("200", metric="ebitda"),
            _nota("X(arg)", instrumento=None, estado="pendiente", senales=("nota_sin_instrumento",)))

    sin_fijo = buscar_en_informe(
        conexion, ConsultaTextoInforme(doc_id=d1, texto="calificacion", incluir_texto_fijo=False),
    )
    assert len(sin_fijo) == 1 and "[calificación]" in sin_fijo[0]["extracto"]
    portada = buscar_en_informe(
        conexion, ConsultaTextoInforme(doc_id=d1, pagina=1, incluir_texto_fijo=True),
    )
    assert portada[0]["categoria"] == "administrativo"

    p_nota = next(
        p for p in listar_pendientes(conexion, FiltroPendientes(cuit=OTRO_CUIT))
        if p["tipo_dato"] == "nota"
    )
    registrar_revision(conexion, SolicitudRevision(
        doc_id=p_nota["doc_id"], clave=p_nota["clave"], tipo_dato="nota", accion="corregir",
        revisor="ana", correccion=CorreccionNota(nota="A(arg)", instrumento="Emisor Largo Plazo"),
    ))
    ficha = ficha_emisor(conexion, CUIT)
    assert [r["valor"] for r in ficha["ratios"]] == [Decimal("2.5"), Decimal("1.8")]
    assert set(ficha["montos_por_informe"]) == {d1, d2} and len(ficha["reexpresiones"]) == 1
    assert listar_alertas(conexion)["eventos_observables"][0]["tipo"] == "upgraded"
    assert contar_pendientes(conexion) == 1
    assert len(listar_pendientes(conexion, FiltroPendientes(limite=1, offset=0))[0]["candidatos"]) == 2


def _ejecucion(doc_id: str, cuit: str, calificadora: str, notches: dict[str, int], causas=()) -> dict:
    """El JSON de una ejecución del monitoreo (formato de D0j) con una nota por alcance y sus notches."""
    nota = {"tipo_instrumento": "issuer_long_term", "instrumento": "Emisor", "perspectiva": None}
    informe = {"calificadora": calificadora, "estado": "aprobado"}
    alerta = max(notches.values()) > 0
    datos = {"doc_id": doc_id, "alerta": alerta, "motivo": "downgrade" if alerta else "sin_cambio",
             "ejecutado_en": "2026-11-29T10:00:00", "mlflow_run_id": None, "duracion_s": 1.0,
             "nuevo": informe | {"cuit": cuit, "doc_id": doc_id, "fecha_publicacion": "2024-03-15",
                                 "notas": [nota | {"alcance_moneda": a, "nota": f"B{n}", "notches": n}
                                           for a, n in notches.items()]},
             "previos": [informe | {"doc_id": f"{doc_id}-ANT", "fecha_publicacion": "2023-03-15",
                                    "notas": [nota | {"alcance_moneda": a, "nota": "AA"} for a in notches]}],
             "modelo": {"modelo": "m"}, "versiones": {}}
    if not alerta:
        return datos
    return datos | {"causas": [{"enunciado": e, "doc_id": doc_id, "pagina": 2, "cita": f"Cita de {e}"}
                               for e in causas],
                    "causas_descartadas": [], "causas_propuestas": len(causas), "rondas_de_control": 1,
                    "resumen": {"texto": "Bajó.", "origen": "llm"}, "uso": {"llamadas": 1}}


def test_listar_alertas_da_una_por_informe_con_filtros_sin_holdout_y_causas_en_orden(repo, conexion):
    """Criterio 9 de D0j."""
    fix, moodys = _doc_id("2024-03-15"), _doc_id("2024-03-15", OTRO_CUIT).replace("FIX", "ML")
    sin_cambio, holdout = _doc_id("2023-03-15"), _doc_id("2024-03-15", HOLDOUT_CUIT)
    catalogo = [(fix, CUIT, "dev"), (moodys, OTRO_CUIT, "dev"), (sin_cambio, CUIT, "dev"),
                (holdout, HOLDOUT_CUIT, "holdout")]
    (repo / "data/corpus/manifest.csv").write_text(
        "doc_id,file_name,cuit,split\n" + "".join(f"{d},{d}.pdf,{c},{s}\n" for d, c, s in catalogo),
        encoding="utf-8")
    for datos in [_ejecucion(fix, CUIT, "FIX SCR", {"local": 2, "foreign": 3, "unspecified": 0},
                             ["Segunda en ningún orden alfabético", "Además, la liquidez"]),
                  _ejecucion(moodys, OTRO_CUIT, "Moody's Local AR", {"local": 1}, ["Deuda"]),
                  _ejecucion(sin_cambio, CUIT, "FIX SCR", {"local": 0}),
                  _ejecucion(holdout, HOLDOUT_CUIT, "FIX SCR", {"local": 4}, ["Oculta"])]:
        ejecuciones.escribir(conexion, "run-1", datos)

    alertas = listar_alertas(conexion)["alertas"]
    assert sorted(a["doc_id"] for a in alertas) == sorted([fix, moodys])
    [de_fix] = [a for a in alertas if a["doc_id"] == fix]
    assert [(b["alcance_moneda"], b["notches"]) for b in de_fix["bajas"]] == [("local", 2), ("foreign", 3)]
    assert de_fix["notches_max"] == 3
    assert [(c["orden"], c["enunciado"]) for c in de_fix["causas"]] == [
        (1, "Segunda en ningún orden alfabético"), (2, "Además, la liquidez")]
    por_cuit = listar_alertas(conexion, FiltroAlertas(cuit=CUIT))["alertas"]
    por_calificadora = listar_alertas(conexion, FiltroAlertas(calificadora="Moody's Local AR"))["alertas"]
    assert ([a["doc_id"] for a in por_cuit], [a["doc_id"] for a in por_calificadora]) == ([fix], [moodys])


def test_una_alerta_sin_cuit_en_la_ejecucion_toma_el_del_informe(conexion):
    """Una corrida anterior a D0j (sin `nuevo.cuit`) muestra el emisor y entra en el filtro por CUIT."""
    doc = _doc_id("2024-03-15")
    _cargar(conexion, doc, "2024-03-15", _nota())
    datos = _ejecucion(doc, CUIT, "FIX SCR", {"local": 2}, ["Deuda"])
    del datos["nuevo"]["cuit"]
    ejecuciones.escribir(conexion, "run-1", datos)

    [alerta] = listar_alertas(conexion, FiltroAlertas(cuit=CUIT))["alertas"]
    assert (alerta["doc_id"], alerta["cuit"], alerta["nombre"]) == (doc, CUIT, "Emisor SA")


def test_listar_alertas_en_una_base_sin_el_monitoreo_no_falla_y_da_los_eventos(conexion):
    """Una base que la web no migró (copiada encima con la app abierta): sin `v_alerta`, sin alertas."""
    doc = _doc_id("2024-03-15")
    _cargar(conexion, doc, "2024-03-15", _nota(accion="upgraded"))
    conexion.execute("DROP VIEW v_alerta")

    resultado = listar_alertas(conexion)
    assert (resultado["monitoreo"], resultado["alertas"]) == (False, [])
    assert [e["doc_id"] for e in resultado["eventos_observables"]] == [doc]


def test_registro_del_deploy_none_sin_archivo_y_sus_campos_con_archivo(repo):
    assert leer_despliegue() is None

    registro = {"rama": "main", "commit": "4ef58b4" + "0" * 33, "titulo": "docs(despliegue): base al día",
                "fecha_commit": "2026-11-29T12:10:00-03:00", "desplegado_en": "2026-11-29T12:14:03-03:00",
                "commit_base": "4ef58b4" + "0" * 33,
                "reextraccion": {"estado": "ok", "inicio": "2026-11-29T12:14:30-03:00",
                                 "fin": "2026-11-29T12:24:10-03:00"}}
    rutas.despliegue().parent.mkdir(parents=True)
    rutas.despliegue().write_text(json.dumps(registro), encoding="utf-8")
    assert leer_despliegue() == registro


def test_criterio_9_listar_pendientes_y_decision_copian_senales_de_confianza(conexion):
    doc = _doc_id("2023-03-15")
    m_pend = _metrica("100", estado="pendiente", senales=("monto_sin_escala",))
    info = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2023-03-15",
                      evidence=_evidencia(1, "Portada", "#/texts/0"))
    ext = ReportExtraction(report=info, metrics=[m_pend])
    conf = {
        "metrics[0]": {
            "tipo_dato": "metrica",
            "senales": ["periodo_en_encabezado", "clave_completa"],
            "cerrado_candidato": False,
            "faltantes": ["lecturas_unanimes"],
            "puntaje": 0.65,
        }
    }
    doc_obj = Documento(doc.ljust(64, "0"), "c0nf1g", (), (), ())
    escribir.guardar(conexion, "run-1", doc, escribir.Paquete(ext, doc_obj, conf))

    [item] = listar_pendientes(conexion)
    assert item["confianza"]["senales"] == ["periodo_en_encabezado", "clave_completa"]
    assert item["cerrado_candidato"] is False

    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc, clave=item["clave"], tipo_dato="metrica", accion="confirmar", revisor="ana",
    ))
    vistas = historial_decisiones(conexion, doc, item["clave"])[0]["senales_vistas"]
    assert "monto_sin_escala" in vistas
    assert {"periodo_en_encabezado", "clave_completa"} <= set(vistas)
