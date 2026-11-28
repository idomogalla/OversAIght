"""Tests unitarios de la capa HITL (`oversaight.revision`) sobre base SQLite temporal."""
import shutil
import sqlite3
from decimal import Decimal

import pytest
from pydantic import ValidationError

from oversaight import base, rutas
from oversaight.base import escribir
from oversaight.documento import Documento, Item
from oversaight.revision import (
    ConsultaTextoInforme,
    CorreccionMetrica,
    CorreccionNota,
    FiltroInformes,
    FiltroPendientes,
    ResolucionInforme,
    SolicitudRevision,
    asegurar,
    asegurar_ruta,
    buscar_en_informe,
    contar_pendientes,
    ficha_emisor,
    historial_decisiones,
    listar_alertas,
    listar_informes,
    listar_pendientes,
    opciones_filtros,
    registrar_revision,
    resumen_corpus,
)
from oversaight.schema import (
    Evidence,
    MetricObservation,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)

CONFIG_SECCIONES = rutas.config_secciones()
CUIT = "30500000003"
OTRO_CUIT = "30600000000"


def _doc_id(fecha: str, cuit: str = CUIT) -> str:
    return f"{cuit}-EMISOR-FIX-{fecha.replace('-', '')}"


@pytest.fixture
def conexion(repo):
    """Base migrada con esquema HITL inicializado y catálogo sintético."""
    filas = ["doc_id,file_name,cuit"] + [
        f"{_doc_id(fecha, cuit)},{fecha}.pdf,{cuit}"
        for fecha in ("2023-03-15", "2024-03-15") for cuit in (CUIT, OTRO_CUIT)
    ]
    (repo / "data/corpus").mkdir(parents=True)
    (repo / "data/corpus/manifest.csv").write_text("\n".join(filas) + "\n", encoding="utf-8")
    (repo / "config/sistema").mkdir(parents=True)
    shutil.copy(CONFIG_SECCIONES, repo / "config/sistema/secciones.yaml")
    abierta = base.escritura()
    asegurar(abierta)
    yield abierta
    abierta.close()


def _evidencia(pagina: int = 3, cita: str = "Ventas 101.978,5") -> list[Evidence]:
    return [Evidence(page=pagina, quote=cita, bloque_ref="#/tables/0")]


def _metrica(
    valor="101.978,5",
    *,
    metric="ventas",
    kind="currency",
    moneda="ARS",
    escala="millones",
    cierre="2023-12",
    meses=12,
    tipo_p="fiscal_year",
    estado="automatico",
    senales=(),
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


def _item(orden: int, texto: str, etiqueta: str = "text", pagina: int = 1) -> Item:
    return Item(texto, etiqueta, pagina, f"#/texts/{orden}", None, "body", orden)


def _cargar(conexion, doc_id, fecha_impresa, *datos, items=()):
    metricas = [d for d in datos if isinstance(d, MetricObservation)]
    notas = [d for d in datos if isinstance(d, RatingObservation)]
    info = ReportInfo(
        issuer_name="Emisor SA", agency="FIX SCR", report_date=fecha_impresa,
        evidence=_evidencia(1, "Portada"),
    )
    ext = ReportExtraction(report=info, ratings=notas, metrics=metricas)
    doc = Documento(doc_id.ljust(64, "0"), "c0nf1g", (), tuple(items), ())
    return escribir.informe(conexion, "run-1", doc_id, ext, doc)


def test_esquema_hitl_no_cambia_version_base_y_es_solo_de_alta(conexion, repo):
    assert base.version(conexion) == 5
    assert asegurar_ruta(repo / "inexistente.sqlite") is False
    assert asegurar_ruta() is True

    doc_id = _doc_id("2023-03-15")
    m_pend = _metrica("100", estado="pendiente", senales=("monto_sin_escala",))
    _cargar(conexion, doc_id, "2023-03-15", m_pend)
    clave = conexion.execute("SELECT clave FROM pendiente").fetchone()["clave"]
    res = registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=clave, tipo_dato="metrica", accion="confirmar", revisor="analista",
    ))
    assert res.sincronizado_decision is True
    with pytest.raises(sqlite3.DatabaseError):
        conexion.execute("UPDATE revision_humana SET revisor = 'otro'")
    with pytest.raises(sqlite3.DatabaseError):
        conexion.execute("DELETE FROM revision_humana")


def test_validaciones_pydantic_rechazan_datos_invalidos():
    with pytest.raises(ValidationError):
        ResolucionInforme(cuit="30500000001")  # dígito verificador inválido
    with pytest.raises(ValidationError):
        ResolucionInforme(fecha_publicacion="2024-02-31")
    with pytest.raises(ValidationError):
        CorreccionMetrica(tipo_periodo="ltm", meses=6)
    with pytest.raises(ValidationError):
        SolicitudRevision(doc_id="d", clave="k", tipo_dato="metrica", accion="corregir", revisor="  ")
    with pytest.raises(ValidationError):
        SolicitudRevision(
            doc_id="d", clave="k", tipo_dato="metrica", accion="confirmar",
            revisor="ana", correccion=CorreccionMetrica(escala="millones"),
        )
    with pytest.raises(ValueError):
        CorreccionMetrica(escala="millones").validar_tipo("times")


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
    sql_v = "SELECT valor, escala, fecha_cierre, estado_revision, conflicto FROM v_hitl_hecho_vigente"
    assert tuple(conexion.execute(sql_v).fetchone()) == ("1500", "millones", "2023-12", "corregido", 0)

    # Re-correr extraer con el mismo dato conserva la corrección sin conflicto.
    _cargar(conexion, doc_id, "2023-03-15", m)
    sql_c = "SELECT valor, escala, fecha_cierre, conflicto FROM v_hitl_hecho_vigente"
    assert tuple(conexion.execute(sql_c).fetchone()) == ("1500", "millones", "2023-12", 0)

    # Si cambia el valor leído (sin override de valor), adopta el valor nuevo y marca conflicto = 1.
    m_cambio = _metrica("1.900", escala=None, cierre=None, meses=None, tipo_p=None,
                        estado="pendiente", senales=("monto_sin_escala",))
    _cargar(conexion, doc_id, "2023-03-15", m_cambio)
    assert tuple(conexion.execute(sql_c).fetchone()) == ("1900", "millones", "2023-12", 1)

    # Si el humano además fija el valor explícitamente, ese valor prevalece tras reprocesar.
    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave=pend[0]["clave"], tipo_dato="metrica", accion="corregir",
        revisor="sofia", correccion=CorreccionMetrica(valor=Decimal("1550"), escala="millones"),
    ))
    _cargar(conexion, doc_id, "2023-03-15", m)
    assert tuple(conexion.execute(sql_c).fetchone()) == ("1550", "millones", "2023-12", 1)
    assert len(listar_pendientes(conexion, FiltroPendientes(solo_conflictos=True))) == 1
    assert len(historial_decisiones(conexion, doc_id, pend[0]["clave"])) == 2


def test_resolver_informe_pendiente_por_cuit_y_fecha_y_no_esta(conexion, repo):
    catalogo = repo / "data/corpus/manifest.csv"
    catalogo.write_text("doc_id,file_name,cuit\nDOC-SIN-CUIT-FIX,sin.pdf,\n", encoding="utf-8")

    limpia = _metrica("500", metric="ventas")
    pendiente_dato = _metrica(
        "200", metric="ebitda", escala=None, estado="pendiente", senales=("monto_sin_escala",),
    )
    _cargar(conexion, "DOC-SIN-CUIT-FIX", None, limpia, pendiente_dato)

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
        ),
    ))
    inf = listar_informes(conexion, FiltroInformes(cuit=CUIT))[0]
    assert (inf["estado_efectivo"], inf["vigente"], inf["cuit_efectivo"], inf["fecha_efectiva"]) == (
        "corregido", 1, CUIT, "2024-05-10",
    )
    # La métrica limpia pasa a vigente automáticamente; la métrica con señal sigue en bandeja.
    hechos_vig = conexion.execute("SELECT concepto FROM v_hitl_hecho_vigente").fetchall()
    assert [r["concepto"] for r in hechos_vig] == ["ventas"]
    assert [p["dato"]["metric"] for p in listar_pendientes(conexion)] == ["ebitda"]

    # Marcar no_esta saca un dato de v_hitl_hecho_vigente y también un informe de vigente.
    clave_ventas = conexion.execute(
        "SELECT clave FROM v_hitl_hecho_vigente WHERE concepto = 'ventas'",
    ).fetchone()["clave"]
    registrar_revision(conexion, SolicitudRevision(
        doc_id="DOC-SIN-CUIT-FIX", clave=clave_ventas, tipo_dato="metrica",
        accion="no_esta", revisor="ana",
    ))
    assert conexion.execute("SELECT count(*) FROM v_hitl_hecho_vigente").fetchone()[0] == 0
    registrar_revision(conexion, SolicitudRevision(
        doc_id="DOC-SIN-CUIT-FIX", clave="informe", tipo_dato="informe", accion="no_esta", revisor="ana",
    ))
    assert listar_informes(conexion, FiltroInformes(estado_efectivo="excluido"))[0]["vigente"] == 0


def test_resolver_clave_repetida_sin_romper_decision(conexion):
    doc_id = _doc_id("2023-03-15")
    m1 = _metrica("100", metric="ebitda")
    m2 = _metrica("200", metric="ebitda")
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
    fila = conexion.execute("SELECT valor, estado_revision, conflicto FROM v_hitl_hecho_vigente").fetchone()
    assert tuple(fila) == ("200", "corregido", 0)
    # `decision` sigue vacía para clave_repetida, respetando la regla de base/0002.
    assert conexion.execute("SELECT count(*) FROM decision").fetchone()[0] == 0

    # Si cambia un candidato en un reproceso, marca conflicto = 1.
    _cargar(conexion, doc_id, "2023-03-15", m1, _metrica("250", metric="ebitda"))
    assert conexion.execute("SELECT conflicto FROM v_hitl_hecho_vigente").fetchone()["conflicto"] == 1


def test_buscar_en_informe_incluye_pendientes_y_respeta_texto_fijo(conexion):
    doc_id = _doc_id("2024-03-15")
    items = [
        _item(0, "Analistas", "section_header", pagina=1),
        _item(1, "Analista de riesgo: María Pérez.", pagina=1),
        _item(2, "Factores relevantes de la calificación", "section_header", pagina=2),
        _item(3, "La liquidez y calificación reflejan holgura financiera.", pagina=2),
    ]
    _cargar(conexion, doc_id, "2024-03-10", _metrica("100"), items=items)  # fecha_no_coincide

    sin_fijo = buscar_en_informe(
        conexion, ConsultaTextoInforme(doc_id=doc_id, texto="calificacion", incluir_texto_fijo=False),
    )
    assert len(sin_fijo) == 1 and "[calificación]" in sin_fijo[0]["extracto"]

    portada = buscar_en_informe(
        conexion, ConsultaTextoInforme(doc_id=doc_id, pagina=1, incluir_texto_fijo=True),
    )
    assert len(portada) == 1 and portada[0]["categoria"] == "administrativo"


def test_ficha_emisor_separa_ratios_de_montos_ars_y_prepara_alertas(conexion):
    d1, d2 = _doc_id("2023-03-15"), _doc_id("2024-03-15")
    _cargar(
        conexion, d1, "2023-03-15",
        _metrica("2,5x", metric="deuda_total_ebitda", kind="times", moneda=None,
                 escala=None, cierre="2022-12"),
        _metrica("1.000", metric="ventas", cierre="2022-12"),
        _metrica("300", metric="ebitda", cierre="2022-12"),
        _nota("AA-(arg)", accion="affirmed"),
    )
    _cargar(
        conexion, d2, "2024-03-15",
        _metrica("1,8x", metric="deuda_total_ebitda", kind="times", moneda=None,
                 escala=None, cierre="2023-12"),
        _metrica("2.500", metric="ventas", cierre="2023-12"),
        _metrica("340", metric="ebitda", cierre="2022-12"),  # mismo período con otro valor: reexpresión
        _nota("AA(arg)", accion="upgraded"),
    )
    # También una corrección de nota en staging para validar el flujo de notas.
    _cargar(
        conexion, _doc_id("2024-03-15", OTRO_CUIT), "2024-03-15",
        _nota("X(arg)", instrumento=None, estado="pendiente", senales=("nota_sin_instrumento",)),
    )
    pend_nota = listar_pendientes(conexion, FiltroPendientes(cuit=OTRO_CUIT))[0]
    registrar_revision(conexion, SolicitudRevision(
        doc_id=pend_nota["doc_id"], clave=pend_nota["clave"], tipo_dato="nota", accion="corregir",
        revisor="ana", correccion=CorreccionNota(nota="A(arg)", instrumento="Emisor Largo Plazo"),
    ))

    ficha = ficha_emisor(conexion, CUIT)
    assert [r["valor"] for r in ficha["ratios"]] == [Decimal("2.5"), Decimal("1.8")]
    assert set(ficha["montos_por_informe"]) == {d1, d2}
    assert len(ficha["reexpresiones"]) == 1 and ficha["reexpresiones"][0]["concepto"] == "ebitda"
    assert [n["nota"] for n in ficha["calificaciones"]] == ["AA-(arg)", "AA(arg)"]

    alertas = listar_alertas(conexion)
    assert alertas["motor_conectado"] is False
    assert len(alertas["eventos_observables"]) == 1
    assert alertas["eventos_observables"][0]["tipo"] == "upgraded"
    resumen = resumen_corpus(conexion)
    assert resumen["informes"]["aprobados"] == 3 and resumen["datos_pendientes"] == 0
    ops = opciones_filtros(conexion)
    assert ops["calificadoras"] == ["FIX SCR"] and len(ops["emisores"]) == 2
    assert all(e["vigentes"] >= 1 for e in ops["emisores"])


def test_paginacion_de_pendientes_no_corta_duplicados(conexion):
    d1, d2 = _doc_id("2023-03-15"), _doc_id("2024-03-15")
    _cargar(conexion, d1, "2023-03-15", _metrica("100", metric="ebitda"), _metrica("200", metric="ebitda"))
    _cargar(conexion, d2, "2024-03-15", _metrica("300", metric="ventas", escala=None,
            estado="pendiente", senales=("monto_sin_escala",)))

    assert contar_pendientes(conexion) == 2
    pag1 = listar_pendientes(conexion, FiltroPendientes(limite=1, offset=0))
    pag2 = listar_pendientes(conexion, FiltroPendientes(limite=1, offset=1))
    assert len(pag1) == 1 and pag1[0]["es_repetida"] and len(pag1[0]["candidatos"]) == 2
    assert len(pag2) == 1 and pag2[0]["dato"]["metric"] == "ventas"
