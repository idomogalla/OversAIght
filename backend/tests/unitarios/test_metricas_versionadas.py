"""Criterios 1 a 7 de D07: métricas versionadas con identidad propia. El 8 (funcionamiento: extraer, completar
con un LLM falso y leer la historia) está en `funcionamiento/test_router_flujo.py`."""
import sqlite3
import uuid
from dataclasses import replace

import pytest
import yaml
from base_falsa import CUIT, fila_catalogo
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item

from oversaight import base, rutas
from oversaight.base import escribir, leer
from oversaight.confianza import ContextoLLM
from oversaight.documento import Documento
from oversaight.schema import MetricObservation, ReportExtraction, ReportInfo, Revision

DOC = _doc_id("2023-03-15")


def _metrica(valor="100", metrica="ventas", **cambios) -> MetricObservation:
    datos = {"metric": metrica, "label_original": metrica.capitalize(), "value_raw": valor,
             "kind": "currency",
             "currency": "ARS", "scale": "millones", "period_raw": "2023", "period_end": "2023-12",
             "period_months": 12, "period_type": "fiscal_year", "metodo_extraccion": "regla",
             "evidence": _evidencia(cita=f"{metrica} {valor}")}
    return MetricObservation(**(datos | cambios))


def _extraccion(*metricas: MetricObservation, fecha: str = "2023-03-15") -> ReportExtraction:
    informe = ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date=fecha, evidence=_evidencia())
    return ReportExtraction(report=informe, metrics=list(metricas))


def _documento(doc_id: str = DOC, *items) -> Documento:
    return Documento(doc_id.ljust(64, "0"), "c0nf1g", (), tuple(items), ())


def _extraer(conexion, *metricas, doc_id=DOC, items=(), fecha="2023-03-15") -> str:
    """Guarda una extracción nueva de las reglas y devuelve su ejecución."""
    ejecucion = str(uuid.uuid4())
    paquete = escribir.Paquete(_extraccion(*metricas, fecha=fecha), _documento(doc_id, *items))
    escribir.guardar(conexion, ejecucion, doc_id, paquete)
    return ejecucion


def _filas(conexion, sql, *parametros):
    return [tuple(fila) for fila in conexion.execute(sql, parametros)]


# --- Criterio 1: la migración ---

def _base_en_v16(ruta):
    """Una base en la versión 16 con un informe extraído en el esquema anterior."""
    conexion = base.escritura(ruta)
    base.migrar(conexion, hasta=15)
    escribir.alta_catalogo(conexion, fila_catalogo(DOC, cuit=CUIT))
    base.migrar(conexion, hasta=16)
    conexion.execute("INSERT INTO emisor (cuit, nombre) VALUES (?, 'Emisor SA')", (CUIT,))
    conexion.execute("""INSERT INTO informe (doc_id, sha256, cuit, calificadora, fecha_publicacion,
        incorporado_en, estado, run_id, config_hash) VALUES (?, 'h', ?, 'FIX SCR', '2023-03-15', '2024-01-01',
        'aprobado', 'r1', 'c0nf1g')""", (DOC, CUIT))
    conexion.execute("""INSERT INTO hecho (doc_id, clave, concepto, etiqueta_original, valor_literal, valor,
        tipo, origen, estado_revision, pagina, cita, evidencia) VALUES (?, 'h1', 'ventas', 'Ventas', '100',
        '100', 'currency', 'extracted', 'automatico', 3, 'Ventas 100', '[]')""", (DOC,))
    return conexion


def test_criterio_1_la_migracion_deja_el_esquema_nuevo_vacio_y_conserva_el_catalogo(repo):
    conexion = _base_en_v16(repo / "base.sqlite")

    assert base.migrar(conexion) == base.VERSION_METRICAS

    tablas = {fila[0] for fila in conexion.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert not {"informe", "hecho", "nota", "pendiente", "decision"} & tablas
    assert {"ejecucion", "metrica", "calificacion", "factor", "fragmento"} <= tablas
    assert all(_filas(conexion, f"SELECT count(*) FROM {tabla}") == [(0,)]  # noqa: S608
               for tabla in ("ejecucion", "metrica", "calificacion", "factor", "fragmento"))
    assert _filas(conexion, "SELECT doc_id, cuit, extraccion_id FROM catalogo") == [(DOC, CUIT, None)]
    assert _filas(conexion, "SELECT cuit, nombre FROM emisor") == [(CUIT, "Emisor SA")]
    conexion.close()


@pytest.mark.parametrize("tabla", ["decision", "propuesta_llm"])
def test_criterio_1_con_decisiones_o_propuestas_la_migracion_aborta_sin_cambiar_nada(repo, tabla):
    conexion = _base_en_v16(repo / "base.sqlite")
    if tabla == "decision":
        conexion.execute("""INSERT INTO decision (doc_id, clave, decision, revisor, revisado_en)
            VALUES (?, 'h1', 'confirmar', 'ana', '2024-02-01')""", (DOC,))
    else:
        conexion.execute("""INSERT INTO propuesta_llm (doc_id, clave, huella, version, origen, tipo, campo,
            marca, datos, lecturas, run_id, creado_en) VALUES (?, 'k', 'h', 'v', 'null', 'metricas',
            'metrics.ebitda', 'null_confirmado', '[]', '[]', 'r1', '2024-02-01')""", (DOC,))
    esquema = "SELECT type, name, sql FROM sqlite_master ORDER BY name"
    antes = _filas(conexion, esquema)

    with pytest.raises(base.MigracionError, match="no se aplica"):
        base.migrar(conexion)

    assert base.version(conexion) == 16 and not conexion.in_transaction
    assert _filas(conexion, esquema) == antes
    assert _filas(conexion, f"SELECT count(*) FROM {tabla}") == [(1,)]  # noqa: S608
    conexion.close()


# --- Criterio 2: versiones con el mismo UUID ---

def test_criterio_2_extraer_y_completar_dejan_reglas_llm_y_ruteo_con_el_mismo_uuid(conexion):
    reglas = _metrica(period_end=None, period_months=None, period_type=None,
                      revision=Revision(estado="pendiente", senales=["periodo_incompleto"]))
    _extraer(conexion, reglas)
    completada = reglas.model_copy(update={
        "period_end": "2023-12", "period_months": 12, "period_type": "fiscal_year",
        "revision": Revision(estado="pendiente", senales=["llm_propuesta_verificada"])})
    contexto = {"metrics[0]": ContextoLLM("incidencia", "metricas", "Ventas | 100", ())}
    paquete = escribir.Paquete(_extraccion(completada), _documento(), contextos_llm=contexto,
                               reglas=_extraccion(reglas), comando="completar")

    escribir.guardar(conexion, "completar-1", DOC, paquete)

    [dato_id] = {fila[0] for fila in conexion.execute("SELECT metrica_id FROM metrica")}
    historia = leer.historia(conexion, "metrica", dato_id)
    assert [(v["version"], v["etapa"]) for v in historia] == [(1, "reglas"), (2, "ruteo"), (3, "llm"),
                                                               (4, "ruteo")]
    assert [v["fecha_cierre"] for v in historia] == [None, None, "2023-12", "2023-12"]
    assert [v["motivo"] for v in historia] == [None, "duda_router", None, "llm"]
    assert len({(v["ruta"], v["concepto"], v["valor"], v["pagina"], v["cita"]) for v in historia}) == 1
    assert {v["ejecucion_id"] for v in historia[2:]} == {"completar-1"}
    assert len({v["extraccion_id"] for v in historia}) == 1

    escribir.guardar(conexion, "completar-2", DOC, paquete)  # completar otra vez: nada nuevo
    assert len(leer.historia(conexion, "metrica", dato_id)) == 4


# --- Criterio 3: la PK ---

def test_criterio_3_la_misma_version_dos_veces_falla_y_no_deja_filas_a_medias(conexion, monkeypatch):
    _extraer(conexion, _metrica("100"), items=[_item(0, "Texto del informe.")])
    tablas = ("catalogo", "ejecucion", "metrica", "fragmento")
    antes = {tabla: _filas(conexion, f"SELECT * FROM {tabla}") for tabla in tablas}  # noqa: S608
    fijo = uuid.uuid4()
    monkeypatch.setattr(escribir.uuid, "uuid4", lambda: fijo)  # dos datos con el mismo UUID

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        _extraer(conexion, _metrica("100"), _metrica("5", "ebitda"))

    assert {tabla: _filas(conexion, f"SELECT * FROM {tabla}") for tabla in tablas} == antes  # noqa: S608
    assert not conexion.in_transaction


# --- Criterio 4: duplicados por columnas ---

def test_criterio_4_dos_lecturas_de_la_misma_cifra(conexion):
    otra_tabla = {"label_original": "Ventas netas", "evidence": _evidencia(5, "Ventas netas 100")}
    _extraer(conexion, _metrica("100"), _metrica("100", **otra_tabla))
    assert _filas(conexion, "SELECT valor, estado FROM v_metrica_vigente") == [("100", "aprobado")]

    _extraer(conexion, _metrica("100"), _metrica("200", **otra_tabla))
    assert _filas(conexion, "SELECT valor, estado, motivo FROM v_metrica_vigente ORDER BY valor") == [
        ("100", "pendiente", "duplicado"), ("200", "pendiente", "duplicado")]
    assert leer.hechos(conexion, CUIT, "2024-01-01") == []


# --- Criterio 5: el router ---

def test_criterio_5_el_router_aprueba_solo_las_reglas_limpias_aunque_el_yaml_tenga_grupos(conexion):
    rutas.config_autonomia().write_text(yaml.safe_dump({"grupos": {"FIX SCR · metrica · null": {
        "modo": "autonomous", "version": "v",
        "linea_base": {"pedidos_grupo": 1.0, "cerrados_candidatos": 1.0, "difiere_reglas_llm": 0.0,
                       "lecturas_no_unanimes": 0.0, "llm_agotado": 0.0}}}}), encoding="utf-8")
    sin_cierre = _metrica("5", "ebitda", period_end=None)
    del_llm = _metrica("7", "deuda_total", metodo_extraccion="llm",
                       revision=Revision(estado="pendiente", senales=["llm_propuesta_verificada"]))
    contexto = {"metrics[2]": ContextoLLM("null", "metricas", "Deuda | 7", (), version="v")}
    paquete = escribir.Paquete(_extraccion(_metrica(), sin_cierre, del_llm), _documento(),
                               {"metrics[2]": {"cerrado_candidato": True, "puntaje": 1.0}},
                               contextos_llm=contexto, reglas=_extraccion(_metrica(), sin_cierre))

    escribir.guardar(conexion, "run-1", DOC, paquete)

    assert _filas(conexion, "SELECT concepto, ruteo, motivo FROM v_metrica_vigente ORDER BY concepto") == [
        ("deuda_total", "revisar", "llm"), ("ebitda", "revisar", "duda_router"), ("ventas", "aprobar", None)]


# --- Criterio 6: reextraer ---

def test_criterio_6_reextraer_crea_una_ejecucion_nueva_y_las_lecturas_ven_solo_la_suya(conexion):
    primera = _extraer(conexion, _metrica("100"), _metrica("5", "ebitda"))
    segunda = _extraer(conexion, _metrica("120"))

    assert primera != segunda
    assert _filas(conexion, "SELECT extraccion_id FROM catalogo WHERE doc_id = ?", DOC) == [(segunda,)]
    assert {fila[0] for fila in conexion.execute("SELECT DISTINCT extraccion_id FROM metrica")} == {
        primera, segunda}  # lo anterior queda en la base
    assert [(h["concepto"], str(h["valor"])) for h in leer.hechos(conexion, CUIT, "2024-01-01")] == [
        ("ventas", "120")]
    assert {fila[0] for fila in conexion.execute("SELECT extraccion_id FROM v_metrica_vigente")} == {segunda}
    primeros = {f[0] for f in conexion.execute("SELECT metrica_id FROM metrica WHERE extraccion_id = ?",
                                                (primera,))}
    assert not primeros & {h["metrica_id"] for h in leer.hechos_de(conexion, DOC)}  # UUID nuevos


# --- Criterio 7: lecturas ---

def test_criterio_7_las_lecturas_son_parametrizadas_de_solo_lectura_y_sin_el_futuro(conexion):
    _extraer(conexion, _metrica("100"))
    _extraer(conexion, _metrica("200"), doc_id=_doc_id("2024-03-15"), fecha="2024-03-15")

    lectora = base.lectura()
    with pytest.raises(sqlite3.OperationalError):  # la conexión de lectura no escribe
        lectora.execute("INSERT INTO ejecucion (ejecucion_id, comando, inicio) VALUES ('x', 'extraer', '')")
    assert [str(h["valor"]) for h in leer.hechos(lectora, CUIT, "2024-03-15")] == ["100"]
    assert [str(h["valor"]) for h in leer.hechos(lectora, CUIT, "2024-03-16")] == ["100", "200"]
    assert leer.hechos(lectora, f"{CUIT}' OR '1'='1", "2025-01-01") == []
    lectora.close()


def test_criterio_7_buscar_saltea_las_definiciones_de_notas_salvo_que_se_pida_su_categoria(conexion):
    definicion = replace(_item(2, 'Categoría A(arg): "A" nacional implica una sólida calidad crediticia.'),
                         rotulo="Categoría A(arg):")
    texto = [_item(0, "Anexo IV. Dictamen de Calificación", "section_header"),
             _item(1, "El Consejo de Calificación confirmó la calidad crediticia en A(arg)."), definicion]
    _extraer(conexion, _metrica(), items=texto)

    def encontrados(**filtro):
        return [(f["categoria"], f["texto"][:9])
                for f in leer.buscar(conexion, "calidad crediticia", CUIT, "2024-01-01", **filtro)]

    assert encontrados() == [("calificaciones", "El Consej")]
    assert encontrados(categoria="metodologia_glosario") == [("metodologia_glosario", "Categoría")]


# --- Lo que encontró la revisión independiente ---

def _completar(conexion, *completadas, reglas, contexto=None, ejecucion="completar-1", fecha="2023-03-15"):
    paquete = escribir.Paquete(_extraccion(*completadas, fecha=fecha), _documento(), contextos_llm=contexto,
                               reglas=_extraccion(*reglas, fecha=fecha), comando="completar")
    return escribir.guardar(conexion, ejecucion, DOC, paquete)


def test_completar_rechaza_un_cambio_de_las_reglas_aunque_el_llm_complete_el_periodo(conexion):
    _extraer(conexion, _metrica("100", period_end=None))
    dato_id = conexion.execute("SELECT metrica_id FROM v_metrica_vigente").fetchone()[0]
    antes = leer.historia(conexion, "metrica", dato_id)
    contexto = {"metrics[0]": ContextoLLM("incidencia", "metricas", "Ventas | 200", ())}

    with pytest.raises(ValueError, match="reextraé"):
        _completar(conexion, _metrica("200"), reglas=[_metrica("200", period_end=None)], contexto=contexto)

    assert leer.historia(conexion, "metrica", dato_id) == antes
    assert _filas(conexion, "SELECT ejecucion_id FROM ejecucion WHERE comando = 'completar'") == []


def test_completar_no_pisa_la_revision_de_una_persona(conexion):
    _extraer(conexion, _metrica("100"))
    [vigente] = [dict(f) for f in conexion.execute("SELECT * FROM v_metrica_vigente")]
    revisada = {k: v for k, v in vigente.items() if k not in ("cuit", "calificadora", "fecha_publicacion",
                                                               "estado")}
    escribir._insertar(conexion, "metrica", revisada | {
        "version": vigente["version"] + 1, "etapa": "revision", "ejecucion_id": None, "valor": "110",
        "valor_literal": "110", "decision": "corregir", "autor": "ana"})

    _completar(conexion, _metrica("100"), reglas=[_metrica("100")])

    assert _filas(conexion, "SELECT valor, estado, etapa FROM v_metrica_vigente") == [
        ("110", "revisado", "revision")]


def test_completar_acepta_que_el_llm_vuelva_un_dato_igual_a_otro(conexion):
    sin_cierre = _metrica("100", period_raw="dic-23", period_end=None, period_months=None, period_type=None)
    _extraer(conexion, _metrica("100"), sin_cierre)
    igual = _metrica("100", period_raw="dic-23", metodo_extraccion="llm")
    contexto = {"metrics[1]": ContextoLLM("incidencia", "metricas", "Ventas | 100", ())}

    _completar(conexion, _metrica("100"), igual, reglas=[_metrica("100"), sin_cierre], contexto=contexto)

    assert ("metrics[0]", "aprobado") in _filas(conexion, "SELECT ruta, estado FROM v_metrica_vigente")


def test_lo_que_el_llm_completa_del_informe_no_lo_aprueba(conexion):
    _extraer(conexion, _metrica("100"), fecha=None)
    _completar(conexion, _metrica("100"), reglas=[_metrica("100")], fecha=None)
    completado = _extraccion(_metrica("100")).model_copy()  # el LLM puso la fecha impresa

    escribir.guardar(conexion, "completar-2", DOC, escribir.Paquete(
        completado, _documento(), reglas=_extraccion(_metrica("100"), fecha=None), comando="completar"))

    assert leer.informe(conexion, DOC)["estado"] == "pendiente"
    assert _filas(conexion, "SELECT etapa, version FROM metrica ORDER BY version") == [
        ("reglas", 1), ("ruteo", 2)]


def test_un_informe_sin_extraccion_queda_pendiente(conexion):
    escribir.guardar(conexion, "run-1", DOC, escribir.Paquete(None, _documento()))

    assert leer.informe(conexion, DOC)["estado"] == "pendiente"


def test_cargar_una_corrida_de_completar_como_extraccion_falla(conexion):
    escribir.ejecucion(conexion, "completar-1", "completar")

    with pytest.raises(ValueError, match="completar"):
        escribir.guardar(conexion, "completar-1", DOC,
                         escribir.Paquete(_extraccion(_metrica()), _documento()))
    assert _filas(conexion, "SELECT extraccion_id FROM catalogo WHERE doc_id = ?", DOC) == [(None,)]


def test_una_migracion_que_aborta_no_reemplaza_la_copia_anterior(repo):
    conexion = _base_en_v16(repo / "base.sqlite")
    conexion.execute("""INSERT INTO decision (doc_id, clave, decision, revisor, revisado_en)
        VALUES (?, 'h1', 'confirmar', 'ana', '2024-02-01')""", (DOC,))
    (repo / "base.sqlite.antes-v15").write_bytes(b"copia anterior")

    with pytest.raises(base.MigracionError):
        base.migrar(conexion)

    assert sorted(p.name for p in repo.glob("base.sqlite.*")) == ["base.sqlite.antes-v15"]
    conexion.close()


def test_la_version_de_reauditoria_no_es_la_vigente(conexion):
    _extraer(conexion, _metrica("100"))
    [vigente] = [dict(f) for f in conexion.execute("SELECT * FROM v_metrica_vigente")]
    vista = ("cuit", "calificadora", "fecha_publicacion", "estado")
    fila = {k: v for k, v in vigente.items() if k not in vista}
    escribir._insertar(conexion, "metrica", fila | {
        "version": vigente["version"] + 1, "etapa": "reauditoria", "ejecucion_id": None, "valor": "999",
        "decision": "corregir", "autor": "beto"})

    assert _filas(conexion, "SELECT valor, etapa, estado FROM v_metrica_vigente") == [
        ("100", "ruteo", "aprobado")]


def test_un_informe_sin_emisor_leido_no_queda_pendiente_porque_el_emisor_sale_del_catalogo(conexion):
    extraccion = _extraccion(_metrica("100"))
    sin_emisor = extraccion.report.model_copy(update={
        "issuer_name": None, "revision": Revision(estado="pendiente", senales=["informe_sin_emisor"])})
    paquete = escribir.Paquete(extraccion.model_copy(update={"report": sin_emisor}), _documento())

    escribir.guardar(conexion, "run-1", DOC, paquete)

    assert leer.informe(conexion, DOC)["estado"] == "aprobado"
    assert [h["concepto"] for h in leer.hechos(conexion, CUIT, "2024-01-01")] == ["ventas"]
