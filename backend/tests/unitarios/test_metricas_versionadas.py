"""Criterios 1 a 7 de D07: métricas versionadas con identidad propia. El 8 (funcionamiento: extraer, completar
con un LLM falso y leer la historia) está en `funcionamiento/test_router_flujo.py`."""
import json
import sqlite3
import uuid
from dataclasses import replace

import pytest
import yaml
from base_falsa import CUIT, fila_catalogo
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item

from oversaight import base, ratios, revision, router, rutas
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

    assert base.migrar(conexion, hasta=base.VERSION_METRICAS) == base.VERSION_METRICAS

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


@pytest.mark.parametrize("rotulo", ["Categoría A(arg):", "Rating watch:"])
def test_buscar_solo_saltea_las_definiciones_de_notas_del_anexo_del_dictamen(conexion, rotulo):
    texto = [_item(0, "Fundamentos de la calificación", "section_header"),
             replace(_item(1, f"{rotulo} Calidad crediticia del emisor."), rotulo=rotulo),
             _item(2, "Anexo IV. Dictamen de Calificación", "section_header"),
             replace(_item(3, "Escala nacional", "section_header"), nivel=2),
             replace(_item(4, f"{rotulo} Definición de calidad crediticia."), rotulo=rotulo)]
    _extraer(conexion, _metrica(), items=texto)

    def encontrados(**filtro):
        return [(f["categoria"], f["texto"])
                for f in leer.buscar(conexion, "calidad crediticia", CUIT, "2024-01-01", **filtro)]

    assert encontrados() == [("fundamentos", texto[1].texto)]
    assert encontrados(categoria="metodologia_glosario") == [("metodologia_glosario", texto[4].texto)]


# --- Lo que encontró la revisión independiente ---

def test_importar_prediccion_antigua_excluye_el_ratio_que_mezclaba_periodos(conexion):
    def operando(valor, concepto):
        ev = _evidencia(cita=f"{concepto} {valor}")[0].model_copy(update={"column": "2023"})
        return _metrica(valor, concepto, evidence=[ev])

    original = ratios.agregar_derivados(_extraccion(operando("300", "ebitda"), operando("1000", "ventas")))
    ebitda, ventas, margen = original.metrics
    antigua = original.model_copy(update={"metrics": [
        ebitda, ventas.model_copy(update={"period_end": "2023-06"}), margen]})
    corrida = "20261130-120000-extraccion-prueba"
    paquete = escribir.Paquete(antigua, _documento(), comando="cargar")
    escribir.guardar(conexion, corrida, DOC, paquete)
    assert {r["concepto"] for r in leer.hechos_de(conexion, DOC)} == {"ventas", "ebitda"}
    assert revision.avisos_periodo(conexion, DOC)
    assert escribir.guardar(conexion, corrida, DOC, paquete)["versiones"] == 0
    alterada = antigua.model_copy(update={"metrics": antigua.metrics[:-1]})
    with pytest.raises(ValueError, match="predicción.*cambió"):
        escribir.guardar(conexion, corrida, DOC, replace(paquete, extraccion=alterada))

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


def test_d07f_3_completar_separa_lecturas_originalmente_iguales(conexion):
    a = _metrica("100", period_end=None)
    b = _metrica("100", period_end=None, evidence=_evidencia(4, "Ventas 100"))
    _extraer(conexion, a, b)
    contexto = {"metrics[1]": ContextoLLM("incidencia", "metricas", "Ventas 100", ())}
    for corrida in ("c1", "c2"):
        _completar(conexion, a, b.model_copy(update={"period_end": "2023-12"}), reglas=[a, b],
                   contexto=contexto, ejecucion=corrida)
    assert _filas(conexion, "SELECT ruta, fecha_cierre FROM v_metrica_vigente ORDER BY ruta") == [
        ("metrics[0]", None), ("metrics[1]", "2023-12")]


@pytest.mark.parametrize("limpia_primero", [True, False])
def test_d07f_5_retirar_repetido_conserva_la_lectura_limpia(conexion, limpia_primero):
    sin_cierre = _metrica("100", period_raw="dic-23", period_end=None, period_months=None, period_type=None)
    limpia = _metrica("100")
    reglas = [limpia, sin_cierre] if limpia_primero else [sin_cierre, limpia]
    _extraer(conexion, *reglas)
    igual = _metrica("100", period_raw="dic-23", metodo_extraccion="llm")
    cambiada = reglas.index(sin_cierre)
    contexto = {f"metrics[{cambiada}]": ContextoLLM("incidencia", "metricas", "Ventas | 100", ())}
    completadas = reglas.copy()
    completadas[cambiada] = igual
    for corrida in ("c1", "c2"):
        _completar(conexion, *completadas, reglas=reglas, contexto=contexto, ejecucion=corrida)
        [hecho] = leer.hechos_de(conexion, DOC)
        assert hecho["ruta"] == f"metrics[{1 - cambiada}]" and hecho["version"] == 2
        [retiro] = conexion.execute("SELECT * FROM v_metrica_vigente WHERE estado = 'retirado'")
        assert (retiro["motivo"], retiro["autor"], retiro["decision"]) == ("repetido", None, None)
        assert json.loads(retiro["confianza"])["igual_a"] == hecho["metrica_id"]
        assert not _filas(conexion, "SELECT 1 FROM v_bandeja")
    assert not _filas(conexion, "SELECT 1 FROM metrica WHERE ejecucion_id = 'c2'")


def test_d07f_5_restaurar_copia_respeta_cabecera_ya_resuelta(conexion):
    limpia, incompleta = _metrica(), _metrica(period_end=None)
    _extraer(conexion, limpia, incompleta, fecha="2023-03-14")
    contexto = {"metrics[1]": ContextoLLM("incidencia", "metricas", "Ventas 100", ())}
    igual = _metrica(metodo_extraccion="llm")
    _completar(conexion, limpia, igual, reglas=[limpia, incompleta], contexto=contexto, fecha="2023-03-14")
    revision.registrar_revision(conexion, revision.SolicitudRevision(
        doc_id=DOC, tipo_dato="informe", accion="confirmar", revisor="ana"))
    [hecho] = leer.hechos_de(conexion, DOC)
    revision.registrar_revision(conexion, revision.SolicitudRevision(
        doc_id=DOC, tipo_dato="metrica", dato_id=hecho["metrica_id"], accion="corregir", revisor="ana",
        correccion={"fecha_cierre": "2022-12"}))
    assert leer.informe(conexion, DOC)["estado"] == "aprobado"
    assert _filas(conexion, "SELECT motivo FROM v_bandeja") == [("llm",)]


def _propuesta(conexion, huella, marca, *, falla=False, clave="ebitda"):
    datos = '[{"metric":"ebitda"}]' if marca == "llm_propuesta_verificada" else '[]'
    return conexion.execute("""INSERT INTO propuesta_llm (doc_id, clave, huella, version, origen, tipo,
        campo, marca, datos, lecturas, run_id, creado_en) VALUES (?, ?, ?, 'v', 'null', 'metricas',
        'metrics.ebitda', ?, ?, ?, 'c', '2024-01-01') RETURNING id""",
        (DOC, clave, huella, marca, datos, json.dumps([{"sin_respuesta": falla}]))).fetchone()[0]


def _guardar_respuesta(conexion, huella, prop_id, valores=(), nulo=None):
    reglas = _extraccion()
    contexto = {f"metrics[{i}]": ContextoLLM("null", "metricas", "EBITDA", (), propuesta_id=prop_id)
                for i in range(len(valores))}
    paquete = escribir.Paquete(_extraccion(*valores), _documento(), contextos_llm=contexto,
                               nulos_llm=(nulo,) if nulo else (), reglas=reglas, comando="completar",
                               pedidos_llm={"ebitda": (huella, prop_id)})
    escribir.guardar(conexion, str(uuid.uuid4()), DOC, paquete)


@pytest.mark.parametrize("cantidad", [1, 2])
def test_d07f_7_retirar_null_y_datos_sin_propuesta(conexion, cantidad):
    _extraer(conexion)
    agotada = _propuesta(conexion, "h1", "llm_agotado", falla=True)
    nulo = router.EntradaNull("ebitda", "metricas", "metrica", "metrics.ebitda", "llm_agotado", agotada)
    _guardar_respuesta(conexion, "h1", agotada, nulo=nulo)
    propuesta = _propuesta(conexion, "h1", "llm_propuesta_verificada")
    valores = [_metrica("5", "ebitda", period_end=f"{2023-i}-12", metodo_extraccion="llm")
               for i in range(cantidad)]
    _guardar_respuesta(conexion, "h1", propuesta, valores)
    [retiro] = conexion.execute("SELECT * FROM v_metrica_vigente WHERE ruta = 'null:metrics.ebitda'")
    assert (retiro["estado"], retiro["motivo"], retiro["propuesta_id"]) == (
        "retirado", "sin_propuesta", agotada)
    nuevos = list(conexion.execute("SELECT dato_id FROM v_bandeja WHERE tipo_dato = 'metrica'"))
    assert len(nuevos) == cantidad and not leer.hechos_de(conexion, DOC)
    enlace = json.loads(retiro["confianza"]).get("reemplazado_por")
    assert enlace == (nuevos[0][0] if cantidad == 1 else None)
    revision.registrar_revision(conexion, revision.SolicitudRevision(
        doc_id=DOC, tipo_dato="metrica", dato_id=nuevos[0][0], accion="confirmar", revisor="ana"))
    assert [f["metrica_id"] for f in leer.hechos_de(conexion, DOC)] == [nuevos[0][0]]
    siguiente = _propuesta(conexion, "h2", "null_confirmado")
    _guardar_respuesta(conexion, "h2", siguiente,
                       nulo=replace(nulo, marca="null_confirmado", propuesta_id=siguiente))
    if cantidad == 2:
        assert _filas(conexion, "SELECT motivo FROM v_metrica_vigente WHERE metrica_id = ?", nuevos[1][0]
                      ) == [("sin_propuesta",)]


def test_d07f_8_conservar_sin_respuesta_y_revisiones_humanas(conexion):
    _extraer(conexion)
    prop = _propuesta(conexion, "antes", "llm_propuesta_verificada")
    valores = [_metrica("5", "ebitda", metodo_extraccion="llm", period_end=f"{a}-12") for a in (2022, 2023)]
    _guardar_respuesta(conexion, "antes", prop, valores)
    ids = [f[0] for f in conexion.execute("SELECT metrica_id FROM v_metrica_vigente ORDER BY ruta")]
    revision.registrar_revision(conexion, revision.SolicitudRevision(
        doc_id=DOC, tipo_dato="metrica", dato_id=ids[0], accion="confirmar", revisor="ana"))
    _guardar_respuesta(conexion, "hoy", None)  # el tope impidió preguntar por la huella nueva
    falla = _propuesta(conexion, "hoy", "llm_agotado", falla=True)
    _guardar_respuesta(conexion, "hoy", falla)
    assert _filas(conexion, "SELECT estado FROM v_metrica_vigente ORDER BY ruta") == [
        ("revisado",), ("pendiente",)]
    respuesta = _propuesta(conexion, "hoy", "null_confirmado")
    _guardar_respuesta(conexion, "hoy", respuesta, nulo=router.EntradaNull(
        "ebitda", "metricas", "metrica", "metrics.ebitda", "null_confirmado", respuesta))
    assert _filas(conexion, "SELECT estado FROM v_metrica_vigente WHERE ruta LIKE 'metrics+%' ORDER BY ruta"
                  ) == [("revisado",), ("retirado",)]


def test_d07f_7_y_8_dos_pedidos_del_mismo_campo_conservan_sus_uuid(conexion):
    _extraer(conexion)
    claves = ("null|metricas|metrics.ebitda|2023|", "null|metricas|metrics.ebitda|dic-23|")
    nulos, valores = {}, {}
    dato = _metrica("5", "ebitda", metodo_extraccion="llm")
    for clave in claves:
        vacia = _propuesta(conexion, "antes", "null_confirmado", clave=clave)
        nulos[clave] = router.EntradaNull(clave, "metricas", "metrica", "metrics.ebitda", "null_confirmado",
                                          vacia)
        valores[clave] = _propuesta(conexion, "hoy", "llm_propuesta_verificada", clave=clave)

    def guardar(corrida, respuestas, vacios):
        pedidos = dict.fromkeys(claves, ("sin responder", None))
        pedidos.update({c: ("hoy", valores[c]) for c in respuestas})
        pedidos.update({c: ("antes", nulos[c].propuesta_id) for c in vacios})
        contexto = {f"metrics[{i}]": ContextoLLM("null", "metricas", "EBITDA", (), propuesta_id=valores[c])
                    for i, c in enumerate(respuestas)}
        paquete = escribir.Paquete(_extraccion(*([dato] * len(respuestas))), _documento(),
                                   contextos_llm=contexto, nulos_llm=tuple(nulos[c] for c in vacios),
                                   reglas=_extraccion(), comando="completar", pedidos_llm=pedidos)
        return escribir.guardar(conexion, corrida, DOC, paquete)["versiones"]

    a, b = claves
    guardar("c1", [], [a, b])
    assert guardar("c2", [], [b, a]) == 0
    guardar("c3", [a], [b])
    filas = {f["propuesta_id"]: f for f in conexion.execute("SELECT * FROM v_metrica_vigente")}
    ganador = filas[valores[a]]["metrica_id"]
    assert json.loads(filas[nulos[a].propuesta_id]["confianza"])["reemplazado_por"] == ganador
    assert filas[nulos[b].propuesta_id]["estado"] == "pendiente"
    guardar("c4", [b], [])  # el pedido A con otra huella quedó sin respuesta
    filas = {f["propuesta_id"]: f for f in conexion.execute("SELECT * FROM v_metrica_vigente")}
    assert filas[valores[a]]["metrica_id"] == ganador
    assert filas[valores[a]]["ruta"].endswith("#1") and filas[valores[b]]["ruta"].endswith("#2")
    assert filas[valores[a]]["estado"] == "pendiente" and filas[valores[b]]["estado"] == "retirado"
    assert json.loads(filas[valores[b]]["confianza"])["igual_a"] == ganador
    assert json.loads(filas[nulos[b].propuesta_id]["confianza"])["reemplazado_por"] == ganador
    assert guardar("c5", [b, a], []) == 0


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
