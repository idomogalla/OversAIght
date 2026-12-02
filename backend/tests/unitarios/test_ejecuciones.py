"""Criterios 1 a 5 y 7 de D0j: las ejecuciones del monitoreo en la base, desde el JSON que arma `salida`."""
import json
import sqlite3
from contextlib import closing
from decimal import Decimal

import pytest
from monitoreo_falso import CUIT, cargar, doc_id, llamada, paginas, preparar

from oversaight import base, escalas, llm, perfiles
from oversaight.base import ejecuciones
from oversaight.llm import LLMFalso
from oversaight.monitoreo import grafo, herramientas, recorrido, salida, skills
from oversaight.monitoreo.deteccion import Deteccion, detectar

ANTERIOR, NUEVO = doc_id("2023-03-15"), doc_id("2024-03-15")
CITA = "La baja refleja el aumento del endeudamiento a 3,2x y la menor liquidez."
MALA = "Una cita que no figura en ninguna página del informe."
TEXTO_NUEVO = paginas("Emisor A+(arg)", CITA)
TEXTO_ANTERIOR = paginas("Emisor AA(arg)", "Una suba sostenida del apalancamiento podría llevar a una baja.")
NOTA = {"tipo_instrumento": "issuer_long_term", "instrumento": "Emisor", "perspectiva": None}
CONFIG = llm.cargar_config("monitoreo")
VERSIONES = {"prompt": "1", "skills": {"analizar_causas": "2"}}


def _ejecucion(ejecutado_en: str = "2026-11-29T10:00:00", duracion_s: float = 0.1234) -> dict:
    return {"ejecutado_en": ejecutado_en, "mlflow_run_id": "mlflow-1", "duracion_s": duracion_s}


def _dos_informes(repo, nota_anterior="AA(arg)", nota_nueva="A+(arg)"):
    preparar(repo, [ANTERIOR, NUEVO])
    cargar(repo, ANTERIOR, nota_anterior, TEXTO_ANTERIOR)
    cargar(repo, NUEVO, nota_nueva, TEXTO_NUEVO)


def _detectar(doc: str) -> Deteccion:
    with closing(base.lectura()) as conexion:
        return detectar(conexion, doc, 2, perfiles.cargar(), escalas.cargar())


def _analisis_con_un_descarte() -> grafo.Analisis:
    """El grafo real con el LLM falso: una entrega con una causa buena y otra con la cita inventada."""
    deteccion = _detectar(NUEVO)
    with closing(base.lectura()) as conexion:
        historial = herramientas.historial(conexion, deteccion)
    contexto = herramientas.Contexto([deteccion.nuevo, *deteccion.previos], historial, skills.cargar())
    causas = [{"enunciado": "Más endeudamiento", "doc_id": NUEVO, "pagina": 2, "cita": CITA},
              {"enunciado": "Menor liquidez", "doc_id": NUEVO, "pagina": 2, "cita": MALA}]
    entrega = llamada("entregar_analisis", 1, causas=causas,
                      resumen="La nota bajó 2 notches por un apalancamiento de 3,2x.")
    config = CONFIG.model_copy(update={"reintentos_control": 0})
    return grafo.analizar(contexto, LLMFalso(respuestas=[entrega]), "sistema", config,
                          recorrido.fuentes_de_cifras(deteccion, historial))


def _downgrade_en_dos_alcances(analisis: grafo.Analisis) -> dict:
    """El JSON de una baja de la nota local (2 notches) y de la extranjera (3)."""
    informe = {"cuit": CUIT, "calificadora": "FIX SCR", "estado": "aprobado"}
    nuevo = informe | {"doc_id": NUEVO, "fecha_publicacion": "2024-03-15"}
    anterior = informe | {"doc_id": ANTERIOR, "fecha_publicacion": "2023-03-15"}
    notas = {NUEVO: [NOTA | {"alcance_moneda": "local", "nota": "A+(arg)"},
                     NOTA | {"alcance_moneda": "foreign", "nota": "BB(arg)"}],
             ANTERIOR: [NOTA | {"alcance_moneda": "local", "nota": "AA(arg)"},
                        NOTA | {"alcance_moneda": "foreign", "nota": "BBB+(arg)"}]}
    comparaciones = ({"alcance_moneda": "local", "notches": 2}, {"alcance_moneda": "foreign", "notches": 3})
    deteccion = Deteccion(True, "downgrade", nuevo, (anterior,), comparaciones, notas)
    return salida.armar(deteccion, analisis, CONFIG, VERSIONES, _ejecucion())


def _escribir(run_id: str, datos: dict) -> dict:
    with closing(base.escritura()) as conexion:
        base.migrar(conexion)
        return ejecuciones.escribir(conexion, run_id, datos)


def _filas(sql: str, *parametros) -> list[dict]:
    with closing(base.lectura()) as conexion:
        return [dict(fila) for fila in conexion.execute(sql, parametros)]


def _la_vista_coincide_con_el_motivo() -> None:
    """La regla de la alerta está en Python (`motivo`) y en SQL (`alerta`): tienen que decir lo mismo."""
    for fila in _filas("SELECT motivo, alerta FROM v_ultimo_monitoreo"):
        assert fila["alerta"] == (fila["motivo"] == "downgrade"), fila


def test_la_migracion_7_crea_las_tablas_y_vistas_y_son_solo_de_alta(repo):
    """Criterio 1."""
    _dos_informes(repo)
    _escribir("run-1", _downgrade_en_dos_alcances(_analisis_con_un_descarte()))
    nombres = {f["name"] for f in _filas("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
    assert {"monitoreo", "monitoreo_causa", "v_ultimo_monitoreo", "v_alerta"} <= nombres
    with closing(base.escritura()) as conexion:
        assert base.version(conexion) >= 7
        for sentencia in ("UPDATE monitoreo SET motivo = 'sin_cambio'", "DELETE FROM monitoreo",
                          "UPDATE monitoreo_causa SET cita = 'otra'", "DELETE FROM monitoreo_causa"):
            with pytest.raises(sqlite3.DatabaseError, match="solo de alta"):
                conexion.execute(sentencia)
    assert len(_filas("SELECT id FROM monitoreo_causa")) == 2


def test_un_downgrade_en_dos_alcances_deja_su_fila_y_sus_causas(repo):
    """Criterio 2."""
    _dos_informes(repo)
    datos = _downgrade_en_dos_alcances(_analisis_con_un_descarte())
    assert _escribir("run-1", datos) == {"escrito": True, "causas": 2}

    [fila] = _filas("SELECT *, typeof(costo_usd) AS tipo_costo FROM v_ultimo_monitoreo")
    assert (fila["alerta"], fila["notches_max"], fila["motivo"]) == (1, 3, "downgrade")
    lado = {"perspectiva": None}
    assert json.loads(fila["comparaciones"]) == [
        {"tipo": "nota", "tipo_instrumento": "issuer_long_term", "alcance_moneda": "local",
         "instrumento": "Emisor", "anterior": lado | {"nota": "AA(arg)"}, "nueva": lado | {"nota": "A+(arg)"},
         "notches": 2},
        {"tipo": "nota", "tipo_instrumento": "issuer_long_term", "alcance_moneda": "foreign",
         "instrumento": "Emisor", "anterior": lado | {"nota": "BBB+(arg)"},
         "nueva": lado | {"nota": "BB(arg)"}, "notches": 3}]
    assert (fila["cuit"], fila["doc_id_anterior"], fila["fecha_anterior"]) == (CUIT, ANTERIOR, "2023-03-15")
    assert (fila["resumen"], fila["resumen_origen"]) == (datos["resumen"]["texto"], "llm")
    assert (fila["causas_propuestas"], fila["rondas_de_control"], fila["llamadas"]) == (2, 1, 1)
    assert (fila["tokens_entrada"], fila["tokens_salida"]) == (1000, 100)
    assert fila["tipo_costo"] == "text" and Decimal(fila["costo_usd"]) == Decimal(datos["uso"]["costo_usd"])
    assert (fila["duracion_ms"], fila["version_prompt"]) == (123, "1")
    assert fila["duracion_llm_ms"] == round(datos["uso"]["duracion_llm_s"] * 1000)
    assert [f["name"] for f in _filas("SELECT name FROM pragma_table_info('monitoreo')")].count("alerta") == 0

    causas = _filas("SELECT aceptada, orden, enunciado, pagina, cita, error, ronda, posicion "
                    "FROM monitoreo_causa ORDER BY aceptada DESC, orden")
    assert causas[0] == {"aceptada": 1, "orden": 1, "enunciado": "Más endeudamiento", "pagina": 2,
                         "cita": CITA, "error": None, "ronda": None, "posicion": None}
    descartada = causas[1]
    assert (descartada["aceptada"], descartada["cita"], descartada["ronda"], descartada["posicion"]) == (
        0, MALA, 1, 2)
    assert descartada["error"] == datos["causas_descartadas"][0]["error"]
    real = salida.armar(_detectar(NUEVO), _analisis_con_un_descarte(), CONFIG, VERSIONES,
                        _ejecucion("2026-11-29T12:00:00"))
    _escribir("run-2", real)  # la detección real, no un `motivo` escrito a mano
    _la_vista_coincide_con_el_motivo()


@pytest.mark.parametrize(("motivo", "anterior", "nueva"), [
    ("sin_cambio", "AA(arg)", "AA(arg)"), ("sin_anterior", None, "AA(arg)"),
    ("upgrade", "A+(arg)", "AA(arg)"), ("nota_fuera_de_escala", "AA(arg)", "ZZ(arg)")])
def test_una_ejecucion_sin_alerta_deja_su_fila_sin_causas_y_no_es_alerta(repo, motivo, anterior, nueva):
    """Criterio 3, y el final del 2: con la detección real, la vista no ve alerta donde `motivo` no la ve."""
    if anterior:
        _dos_informes(repo, anterior, nueva)
    else:
        preparar(repo, [NUEVO])
        cargar(repo, NUEVO, "AA(arg)", TEXTO_NUEVO)
    deteccion = _detectar(NUEVO)
    assert deteccion.motivo == motivo
    _escribir("run-1", salida.armar(deteccion, None, CONFIG, {}, _ejecucion()))

    [fila] = _filas("SELECT motivo, alerta, resumen, versiones_skills, llamadas FROM v_ultimo_monitoreo")
    assert fila == {"motivo": motivo, "alerta": 0, "resumen": None, "versiones_skills": None,
                    "llamadas": None}
    assert _filas("SELECT id FROM monitoreo_causa") == []
    assert _filas("SELECT id FROM v_alerta") == []
    _la_vista_coincide_con_el_motivo()


def test_la_misma_ejecucion_queda_una_vez_y_la_ultima_es_la_mas_reciente(repo):
    """Criterio 4: la vista ordena por `ejecutado_en`, no por `run_id` ni por `id`, y una sin fecha pierde."""
    _dos_informes(repo)
    deteccion = _detectar(NUEVO)
    tarde = salida.armar(deteccion, None, CONFIG, {}, _ejecucion("2026-11-29T11:00:00"))
    temprano = salida.armar(deteccion, None, CONFIG, {}, _ejecucion("2026-11-29T09:00:00"))
    assert _escribir("run-a", tarde)["escrito"]
    assert _escribir("run-a", tarde) == {"escrito": False, "causas": 0}
    assert _escribir("run-b", temprano)["escrito"]
    assert [f["run_id"] for f in _filas("SELECT run_id FROM monitoreo ORDER BY id")] == ["run-a", "run-b"]
    assert [f["run_id"] for f in _filas("SELECT run_id FROM v_ultimo_monitoreo")] == ["run-a"]

    vieja = salida.armar(deteccion, None, CONFIG, {}, _ejecucion())
    del vieja["ejecutado_en"]  # una corrida anterior a D0j, cargada después: no le gana a una con fecha
    assert _escribir("run-0", vieja)["escrito"]
    assert [f["run_id"] for f in _filas("SELECT run_id FROM v_ultimo_monitoreo")] == ["run-a"]


def test_reprocesar_el_informe_no_borra_sus_ejecuciones(repo):
    """Criterio 5: `escribir.guardar` borra y reescribe el informe, como `extraer --force`."""
    _dos_informes(repo)
    _escribir("run-1", _downgrade_en_dos_alcances(_analisis_con_un_descarte()))
    cargar(repo, NUEVO, "A+(arg)", TEXTO_NUEVO)
    assert len(_filas("SELECT id FROM monitoreo WHERE doc_id = ?", NUEVO)) == 1
    assert len(_filas("SELECT id FROM monitoreo_causa")) == 2


def test_un_json_sin_los_campos_nuevos_entra_y_uno_anterior_a_d0i_no(repo):
    """Criterio 7: formato del 2026-11-29 (sin `ejecutado_en`, `mlflow_run_id` ni `nuevo.cuit`) y formato
    anterior a D0i (`comparaciones` arriba, `nuevo` sin `notas`)."""
    _dos_informes(repo)
    datos = salida.armar(_detectar(NUEVO), None, CONFIG, {}, _ejecucion())
    del datos["ejecutado_en"], datos["mlflow_run_id"], datos["nuevo"]["cuit"]
    _escribir("run-1", datos)
    [fila] = _filas("SELECT ejecutado_en, mlflow_run_id, cuit FROM monitoreo")
    assert fila == {"ejecutado_en": None, "mlflow_run_id": None, "cuit": None}

    viejo = {"doc_id": NUEVO, "alerta": False, "motivo": "sin_cambio", "detalle": "igual",
             "nuevo": {"doc_id": NUEVO, "calificadora": "FIX SCR", "fecha_publicacion": "2024-03-15",
                       "estado": "aprobado"},
             "previos": [], "comparaciones": [], "modelo": {"modelo": "m"}, "versiones": {}}
    with pytest.raises(ValueError, match="formato anterior a D0i"):
        _escribir("run-viejo", viejo)
    assert _filas("SELECT id FROM monitoreo WHERE run_id = 'run-viejo'") == []
