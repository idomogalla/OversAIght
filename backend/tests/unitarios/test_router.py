"""Tests unitarios de `router`: criterios 1 a 7 de D03."""
import sqlite3

import pytest
import yaml
from base_falsa import CUIT, HOLDOUT_CUIT, fila_catalogo, sembrar
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item

from oversaight import revision, router, rutas
from oversaight.base import escribir
from oversaight.confianza import ContextoLLM
from oversaight.documento import Documento
from oversaight.revision import SolicitudRevision, registrar_revision
from oversaight.schema import MetricObservation, ReportExtraction, ReportInfo, Revision

VERSION = (
    "openrouter:openai/gpt-6-luna|destino openai|esfuerzo low|seed 1|lecturas 3|prompt 1"
    "|perfil abc|respondio openai/gpt-6-luna"
)
GRUPO_LLM = "FIX SCR · metrica · null"
# Un grupo suelto necesita los cinco indicadores de su línea de base (D03b).
LINEA_BASE = {"pedidos_grupo": 0.2, "cerrados_candidatos": 0.5, "difiere_reglas_llm": 0.1,
              "lecturas_no_unanimes": 0.0, "llm_agotado": 0.0}


def _entrada(**cambios) -> router.EntradaDato:
    base_datos = {
        "doc_id": _doc_id("2024-03-15"),
        "clave": "metrica|ebitda|2023-12|12|fiscal_year|ARS|",
        "tipo_dato": "metrica",
        "calificadora": "FIX SCR",
        "metodo": "llm",
        "origen_llm": "null",
        "version": VERSION,
        "pendiente_extraccion": False,
        "incompleto": False,
        "duplicado": False,
        "incidencias_severidad": (),
        "cerrado_candidato": True,
    }
    return router.EntradaDato(**(base_datos | cambios))


def _config_autonoma(clave: str = "k-no-sorteada", version: str = VERSION) -> router.ConfigAutonomia:
    """Configuración con `GRUPO_LLM` en `autonomous` y una semilla que no sortea `clave`."""
    semilla = "semilla-prueba"
    doc_id = _doc_id("2024-03-15")
    while router.sorteado(semilla, doc_id, clave, 0.05):
        semilla += "x"
    return router.ConfigAutonomia(
        semilla=semilla,
        grupos={GRUPO_LLM: router.ConfigGrupo(modo="autonomous", version=version, linea_base=LINEA_BASE)},
    )


def _clave_sorteada(semilla: str, doc_id: str, tasa: float, esperar: bool) -> str:
    idx = 0
    while router.sorteado(semilla, doc_id, f"clave-{idx}", tasa) is not esperar:
        idx += 1
    return f"clave-{idx}"


@pytest.mark.parametrize(("caso", "estado_informe", "esperado"), [
    ("informe_pendiente", "pendiente", ("revisar", "informe_pendiente")),
    ("bloquea", "aprobado", ("bloquear", "bloqueado")),
    ("duplicado", "aprobado", ("revisar", "duplicado")),
    ("regla_limpia", "aprobado", ("aprobar", None)),
    ("regla_duda", "aprobado", ("revisar", "duda_router")),
    ("llm_duda", "aprobado", ("revisar", "duda_router")),
    ("calibration", "aprobado", ("revisar", "candidato_en_calibracion")),
    ("autonomous_sorteado", "aprobado", ("revisar", "auditoria_azar")),
    ("autonomous_ok", "aprobado", ("aprobar", None)),
])
def test_criterio_1_orden_de_la_tabla_y_bloquea_en_autonomous(caso, estado_informe, esperado):
    doc_id = _doc_id("2024-03-15")
    cfg_auto = router.ConfigAutonomia(
        semilla="semilla-orden",
        grupos={GRUPO_LLM: router.ConfigGrupo(modo="autonomous", version=VERSION, linea_base=LINEA_BASE)},
    )
    k_sort = _clave_sorteada("semilla-orden", doc_id, 0.05, True)
    k_no_sort = _clave_sorteada("semilla-orden", doc_id, 0.05, False)
    casos = {
        "informe_pendiente": (_entrada(incidencias_severidad=("bloquea",), duplicado=True), cfg_auto),
        "bloquea": (_entrada(clave=k_no_sort, incidencias_severidad=("bloquea",), duplicado=True), cfg_auto),
        "duplicado": (_entrada(clave=k_no_sort, duplicado=True, metodo="regla", origen_llm=None), cfg_auto),
        "regla_limpia": (
            _entrada(metodo="regla", origen_llm=None, version=None, cerrado_candidato=False), cfg_auto,
        ),
        "regla_duda": (_entrada(metodo="regla", origen_llm=None, version=None, pendiente_extraccion=True,
                                cerrado_candidato=False), cfg_auto),
        "llm_duda": (_entrada(clave=k_no_sort, cerrado_candidato=False), cfg_auto),
        "calibration": (_entrada(clave=k_no_sort), router.ConfigAutonomia()),
        "autonomous_sorteado": (_entrada(clave=k_sort), cfg_auto),
        "autonomous_ok": (_entrada(clave=k_no_sort), cfg_auto),
    }
    entrada, cfg = casos[caso]
    res = router.decidir(entrada, estado_informe, cfg)
    assert (res.decision, res.motivo) == esperado


def test_criterio_2_datos_de_regla_y_duplicados():
    cfg = router.ConfigAutonomia()
    regla_ok = _entrada(metodo="regla", origen_llm=None, version=None, cerrado_candidato=False)
    regla_pend = _entrada(metodo="regla", origen_llm=None, version=None, pendiente_extraccion=True,
                          cerrado_candidato=False)
    regla_rev = _entrada(metodo="regla", origen_llm=None, version=None, incidencias_severidad=("revision",),
                         cerrado_candidato=False)
    sin_metodo = _entrada(metodo=None, origen_llm=None, version=None, cerrado_candidato=False)
    duplicado = _entrada(metodo="regla", origen_llm=None, version=None, duplicado=True,
                         cerrado_candidato=False)

    assert router.decidir(regla_ok, "aprobado", cfg).decision == "aprobar"
    for dudoso in (regla_pend, regla_rev, sin_metodo):
        res = router.decidir(dudoso, "aprobado", cfg)
        assert (res.decision, res.motivo) == ("revisar", "duda_router")
    res_dup = router.decidir(duplicado, "aprobado", cfg)
    assert (res_dup.decision, res_dup.motivo) == ("revisar", "duplicado")


def test_criterio_3_modo_calibration():
    cfg = router.ConfigAutonomia(grupos={GRUPO_LLM: router.ConfigGrupo(modo="calibration", version=VERSION)})
    candidato = _entrada(cerrado_candidato=True)
    no_candidato = _entrada(cerrado_candidato=False)
    incidencia_cand = _entrada(metodo="regla", origen_llm="incidencia", cerrado_candidato=True)

    assert (router.decidir(candidato, "aprobado", cfg).decision,
            router.decidir(candidato, "aprobado", cfg).motivo) == ("revisar", "candidato_en_calibracion")
    assert (router.decidir(no_candidato, "aprobado", cfg).decision,
            router.decidir(no_candidato, "aprobado", cfg).motivo) == ("revisar", "duda_router")
    res_inc = router.decidir(incidencia_cand, "aprobado", cfg)
    assert (res_inc.decision, res_inc.motivo) == ("revisar", "candidato_en_calibracion")


def test_criterio_4_autonomous_y_version(repo):
    doc_id = _doc_id("2024-03-15")
    k_no_sort = _clave_sorteada("semilla-v", doc_id, 0.05, False)
    v_exacta = router.version_dato("openrouter:m|prompt 2", "hash123", "openai/gpt-6-luna")
    assert router.cargar_config().grupos == {}

    (repo / "config/sistema").mkdir(parents=True)
    rutas.config_autonomia().write_text(yaml.safe_dump({
        "semilla": "semilla-v",
        "grupos": {GRUPO_LLM: {"modo": "autonomous", "version": v_exacta, "linea_base": LINEA_BASE}},
    }), encoding="utf-8")
    cfg = router.cargar_config()

    ok = _entrada(clave=k_no_sort, version=v_exacta)
    otro_prompt = _entrada(
        clave=k_no_sort, version=router.version_dato("openrouter:m|prompt 3", "hash123", "openai/gpt-6-luna"),
    )
    otro_modelo = _entrada(
        clave=k_no_sort, version=router.version_dato("openrouter:m|prompt 2", "hash123", "anthropic/sonnet"),
    )
    otro_perfil = _entrada(
        clave=k_no_sort, version=router.version_dato("openrouter:m|prompt 2", "hash999", "openai/gpt-6-luna"),
    )
    sin_version = _entrada(clave=k_no_sort, version=None)
    otro_grupo = _entrada(clave=k_no_sort, calificadora="Moody's Local AR", version=v_exacta)

    assert (router.decidir(ok, "aprobado", cfg).decision,
            router.decidir(ok, "aprobado", cfg).motivo) == ("aprobar", None)
    for variante in (otro_prompt, otro_modelo, otro_perfil, sin_version, otro_grupo):
        res = router.decidir(variante, "aprobado", cfg)
        assert (res.decision, res.motivo) == ("revisar", "candidato_en_calibracion")

    # Versión incompleta (`modelo_respondio` None) y grupo `autonomous` con `version: None` nunca aprueban.
    v_incompleta = router.version_dato("openrouter:m|prompt 2", "hash123", None)
    cfg_incompleto = router.ConfigAutonomia(
        semilla="semilla-v",
        grupos={
            GRUPO_LLM: router.ConfigGrupo(modo="autonomous", version=v_incompleta, linea_base=LINEA_BASE),
            "Moody's Local AR · metrica · null": router.ConfigGrupo(
                modo="autonomous", version=None, linea_base=LINEA_BASE),
        },
    )
    assert (router.decidir(_entrada(clave=k_no_sort, version=v_incompleta), "aprobado", cfg_incompleto).motivo
            == "candidato_en_calibracion")
    assert (router.decidir(_entrada(clave=k_no_sort, calificadora="Moody's Local AR", version=v_exacta),
                           "aprobado", cfg_incompleto).motivo == "candidato_en_calibracion")


def test_criterio_5_sorteo_reproducible_y_nulos():
    cfg = _config_autonoma()
    doc_id = _doc_id("2024-03-15")
    claves_muestra = [f"metrica|ventas|2023-{i:04d}|12|fiscal_year|ARS|" for i in range(2000)]

    primera = [router.decidir(_entrada(clave=k), "aprobado", cfg).motivo for k in claves_muestra]
    segunda = [router.decidir(_entrada(clave=k), "aprobado", cfg).motivo for k in claves_muestra]
    assert primera == segunda
    auditados = sum(m == "auditoria_azar" for m in primera)
    assert 60 <= auditados <= 140  # ~5 % sobre 2000

    nulos_1 = [
        router.decidir_null(
            router.EntradaNull(
                k, "metricas", "metrica", "metrics.ventas", "null_confirmado", "FIX SCR", VERSION,
            ),
            doc_id, cfg,
        ).motivo
        for k in claves_muestra
    ]
    nulos_2 = [
        router.decidir_null(
            router.EntradaNull(
                k, "metricas", "metrica", "metrics.ventas", "null_confirmado", "FIX SCR", VERSION,
            ),
            doc_id, cfg,
        ).motivo
        for k in claves_muestra
    ]
    assert nulos_1 == nulos_2
    muestra = sum(m == "muestra_null" for m in nulos_1)
    assert 150 <= muestra <= 250  # ~10 % sobre 2000

    agotado = router.decidir_null(
        router.EntradaNull("null|metricas|metrics.ebitda||", "metricas", "metrica", "metrics.ebitda",
                           "llm_agotado", "FIX SCR", VERSION),
        doc_id, cfg,
    )
    assert (agotado.decision, agotado.motivo) == ("revisar", "llm_agotado")


def _insertar_decision(
    conexion: sqlite3.Connection, doc_id: str, clave: str, decision: str, motivo: str,
    grupo: str = GRUPO_LLM, version: str = VERSION,
) -> None:
    conexion.execute(
        "INSERT INTO decision (doc_id, clave, decision, valor_corregido, campos_corregidos, revisor, "
        "revisado_en, motivo, grupo, version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            doc_id, clave, decision,
            "100" if decision in ("corregir", "resolver_duplicado") else None,
            None, "ana", "2026-12-01T10:00:00", motivo, grupo, version,
        ),
    )


def test_criterio_6_gate_clopper_pearson_y_reglas(conexion, monkeypatch):
    assert router.habilita(150, 0)
    assert not router.habilita(149, 0)
    assert router.habilita(300, 1)
    assert not router.habilita(300, 5)
    assert router.cota_error(300, 5) > 0.03

    doc_dev = _doc_id("2023-03-15", CUIT)
    doc_hold = _doc_id("2024-03-15", HOLDOUT_CUIT)
    sembrar(fila_catalogo(doc_hold, cuit=HOLDOUT_CUIT, split="holdout"))

    # 149 confirmadas válidas + 1 en holdout (no cuenta) + 5 errores con motivo duda_router (no cuentan)
    # + 2 resolver_duplicado (no cuentan) -> n = 149 (no habilita)
    for i in range(149):
        _insertar_decision(conexion, doc_dev, f"k-{i}", "confirmar", "candidato_en_calibracion")
    _insertar_decision(conexion, doc_hold, "k-hold", "confirmar", "candidato_en_calibracion")
    for i in range(5):
        _insertar_decision(conexion, doc_dev, f"duda-{i}", "corregir", "duda_router")
    for i in range(2):
        _insertar_decision(conexion, doc_dev, f"dup-{i}", "resolver_duplicado", "candidato_en_calibracion")

    cfg = router.ConfigAutonomia()
    [estado] = router.gate_desde_base(conexion, cfg)
    assert (estado.grupo, estado.version, estado.modo) == (GRUPO_LLM, VERSION, "calibration")
    assert (estado.n, estado.errores, estado.habilitado) == (149, 0, False)
    with monkeypatch.context() as entorno:
        entorno.setenv("OVERSAIGHT_ENTORNO", "produccion")
        [produccion] = router.gate_desde_base(conexion, cfg)
        assert (produccion.n, produccion.errores, produccion.habilitado) == (150, 0, True)

    # La etiqueta 150 (auditoria_azar) habilita, pero el modo sigue `calibration` hasta editar el yaml.
    # Reemplazar una decisión existente (corregir -> confirmar) deja n en 150 y no duplica.
    _insertar_decision(conexion, doc_dev, "k-149", "corregir", "auditoria_azar")
    _insertar_decision(conexion, doc_dev, "k-149", "confirmar", "auditoria_azar")
    # `no_esta` cuenta como error y cobertura excluye `holdout`.
    conexion.execute("INSERT OR IGNORE INTO emisor (cuit, nombre) VALUES (?, ?)", (CUIT, "Emisor SA"))
    conexion.execute("INSERT OR IGNORE INTO emisor (cuit, nombre) VALUES (?, ?)", (HOLDOUT_CUIT, "Hold SA"))
    conexion.execute(
        "INSERT INTO informe (doc_id, sha256, cuit, calificadora, fecha_publicacion, incorporado_en, "
        "estado, senales, run_id, config_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (doc_dev, "sha-dev", CUIT, "FIX SCR", "2023-03-15", "2026-12-01T10:00:00",
         "aprobado", "[]", "r1", "c1"),
    )
    conexion.execute(
        "INSERT INTO informe (doc_id, sha256, cuit, calificadora, fecha_publicacion, incorporado_en, "
        "estado, senales, run_id, config_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (doc_hold, "sha-hold", HOLDOUT_CUIT, "FIX SCR", "2024-03-15", "2026-12-01T10:00:00",
         "aprobado", "[]", "r1", "c1"),
    )
    for idx, (doc, cand) in enumerate([(doc_dev, 1), (doc_dev, 0), (doc_hold, 1)]):
        conexion.execute(
            "INSERT INTO pendiente (doc_id, clave, tipo_dato, ruta, dato, senales, run_id, "
            "cerrado_candidato, motivo, grupo, version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (doc, f"p-{idx}", "metrica", f"metrics[{idx}]", "{}", "[]", "r1", cand,
             "candidato_en_calibracion", GRUPO_LLM, VERSION),
        )
    [estado] = router.gate_desde_base(conexion, cfg)
    assert (estado.n, estado.errores, estado.habilitado, estado.modo) == (150, 0, True, "calibration")
    assert estado.cota is not None and estado.cota <= 0.02
    assert estado.cobertura == pytest.approx(0.5)  # 1 de 2 en dev; holdout excluido

    _insertar_decision(conexion, doc_dev, "k-149", "no_esta", "auditoria_azar")
    [estado_err] = router.gate_desde_base(conexion, cfg)
    assert (estado_err.n, estado_err.errores, estado_err.habilitado) == (150, 1, False)


def test_criterio_7_etiqueta_completa_en_decision(conexion):
    doc_id = _doc_id("2023-03-15")
    m_bloq = MetricObservation(
        metric="ventas", label_original="Ventas", value_raw="10", kind="currency", currency="ARS",
        scale="millones", period_end="2023-12", period_months=12, period_type="fiscal_year",
        metodo_extraccion="regla", evidence=_evidencia(),
    )
    m_rev = m_bloq.model_copy(update={"metric": "resultado_neto", "label_original": "Resultado Neto"})
    ext = ReportExtraction(
        report=ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2024-01-01",
                          evidence=_evidencia()),
        metrics=[m_bloq, m_rev],
    )
    doc_obj = Documento(doc_id.ljust(64, "0"), "c0nf1g", (), (_item(0, "Ventas 10 Resultado 10"),), ())
    conf = {
        "metrics[0]": {"tipo_dato": "metrica", "senales": [], "cerrado_candidato": False, "faltantes": [],
                       "incidencias": [{"codigo": "quote_not_found", "severidad": "bloquea", "mensaje": "x"}],
                       "puntaje": 0.2},
        "metrics[1]": {"tipo_dato": "metrica", "senales": [], "cerrado_candidato": False, "faltantes": [],
                       "incidencias": [{"codigo": "value_wrong_column", "severidad": "revision",
                                        "mensaje": "y"}],
                       "puntaje": 0.5},
    }
    escribir.guardar(conexion, "run-1", doc_id, escribir.Paquete(ext, doc_obj, conf))

    # El informe quedó `pendiente` (fecha_no_coincide): al confirmarlo, las métricas con `bloquea`/`revision`
    # NO pasan a `v_hecho_vigente` y SÍ siguen visibles en `listar_pendientes`.
    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_id, clave="informe", tipo_dato="informe", accion="confirmar", revisor="ana",
    ))
    dec_inf = conexion.execute(
        "SELECT motivo, grupo FROM decision WHERE doc_id = ? AND clave = 'informe'", (doc_id,),
    ).fetchone()
    assert (dec_inf["motivo"], dec_inf["grupo"]) == ("informe_pendiente", "FIX SCR · informe · regla")
    assert conexion.execute(
        "SELECT COUNT(*) FROM v_hecho_vigente WHERE doc_id = ?", (doc_id,),
    ).fetchone()[0] == 0
    claves_bandeja = {p["clave"] for p in revision.listar_pendientes(conexion)}
    assert len(claves_bandeja) == 2

    # Sobre un informe aprobado, el dato LLM guarda su etiqueta completa y entra al gate.
    doc_ok = _doc_id("2024-03-15")
    m_llm = MetricObservation(
        metric="ebitda", label_original="EBITDA", value_raw="100", kind="currency", currency="ARS",
        scale="millones", period_end="2023-12", period_months=12, period_type="fiscal_year",
        revision=Revision(estado="pendiente", senales=["llm_propuesta_verificada"]),
        metodo_extraccion="llm", evidence=_evidencia(),
    )
    m_dup_2 = MetricObservation(
        metric="ventas", label_original="Ventas", value_raw="20", kind="currency", currency="ARS",
        scale="millones", period_end="2023-12", period_months=12, period_type="fiscal_year",
        metodo_extraccion="regla", evidence=_evidencia(),
    )
    ctx_llm = {"metrics[0]": ContextoLLM("null", "metricas", "EBITDA | 100", (), version=VERSION)}
    ext_ok = ReportExtraction(
        report=ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2024-03-15",
                          evidence=_evidencia()),
        metrics=[m_llm, m_bloq, m_dup_2],
    )
    conf_ok = {
        "metrics[0]": {"tipo_dato": "metrica", "senales": ["lecturas_unanimes"],
                       "cerrado_candidato": True, "faltantes": [], "incidencias": [], "puntaje": 0.9},
        "metrics[1]": {"tipo_dato": "metrica", "senales": [], "cerrado_candidato": False, "faltantes": [],
                       "incidencias": [], "puntaje": 0.5},
        "metrics[2]": {"tipo_dato": "metrica", "senales": [], "cerrado_candidato": False, "faltantes": [],
                       "incidencias": [], "puntaje": 0.5},
    }
    doc_obj_ok = Documento(doc_ok.ljust(64, "0"), "c0nf1g", (), (_item(0, "Ventas 10 Ventas 20"),), ())
    escribir.guardar(
        conexion, "run-2", doc_ok, escribir.Paquete(ext_ok, doc_obj_ok, conf_ok, contextos_llm=ctx_llm),
    )

    pends = {
        r["clave"]: r
        for r in conexion.execute(
            "SELECT clave, motivo, grupo, version FROM v_pendiente_estado WHERE doc_id = ?", (doc_ok,),
        ).fetchall()
    }
    clave_llm = "metrica|ebitda|2023-12|12|fiscal_year|ARS|"
    clave_dup = "metrica|ventas|2023-12|12|fiscal_year|ARS|"
    assert (pends[clave_llm]["motivo"], pends[clave_llm]["grupo"], pends[clave_llm]["version"]) == (
        "candidato_en_calibracion", GRUPO_LLM, VERSION,
    )
    assert pends[clave_dup]["motivo"] == "duplicado"

    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_ok, clave=clave_llm, tipo_dato="metrica", accion="confirmar", revisor="ana",
    ))
    registrar_revision(conexion, SolicitudRevision(
        doc_id=doc_ok, clave=clave_dup, tipo_dato="metrica", accion="resolver_duplicado", revisor="ana",
        correccion=revision.CorreccionMetrica(valor_literal="10"),
    ))
    dec = conexion.execute(
        "SELECT motivo, grupo, version FROM decision WHERE doc_id = ? AND clave = ?", (doc_ok, clave_llm),
    ).fetchone()
    assert (dec["motivo"], dec["grupo"], dec["version"]) == ("candidato_en_calibracion", GRUPO_LLM, VERSION)
    dec_dup = conexion.execute(
        "SELECT motivo, grupo FROM decision WHERE doc_id = ? AND clave = ?", (doc_ok, clave_dup),
    ).fetchone()
    assert (dec_dup["motivo"], dec_dup["grupo"]) == ("duplicado", "FIX SCR · metrica · regla")

    [gate] = router.gate_desde_base(conexion, router.ConfigAutonomia())
    assert (gate.grupo, gate.version, gate.n, gate.errores) == (GRUPO_LLM, VERSION, 1, 0)
