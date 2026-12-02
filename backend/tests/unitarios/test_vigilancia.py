"""Tests unitarios de `vigilancia` y bajadas de `router`: criterios 1 a 6 de D03b."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
import yaml
from base_falsa import CUIT, HOLDOUT_CUIT, fila_catalogo, sembrar
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _evidencia
from base_falsa import item as _item
from typer.testing import CliRunner

from oversaight import base, cli, router, vigilancia
from oversaight.base import escribir
from oversaight.confianza import ContextoLLM
from oversaight.documento import Documento
from oversaight.registro import Corrida
from oversaight.schema import MetricObservation, ReportExtraction, ReportInfo, Revision

pytestmark = pytest.mark.skip(reason="autonomía desactivada (D07)")

VERSION = (
    "openrouter:openai/gpt-6-luna|destino openai|esfuerzo low|seed 1|lecturas 3|prompt 4"
    "|perfil abc|respondio openai/gpt-6-luna"
)
GRUPO_INC = "FIX SCR · metrica · incidencia"
GRUPO_NULL = "FIX SCR · metrica · null"
LINEA_BASE = {"pedidos_grupo": 0.20, "cerrados_candidatos": 0.50, "difiere_reglas_llm": 0.10,
              "lecturas_no_unanimes": 0.0, "llm_agotado": 0.0}


def _escribir_router_doc(
    corrida: Path, doc_id: str, datos: list[dict], nulos: list[dict] | None = None,
) -> None:
    ruta = corrida / "router" / f"{doc_id}.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    contenido = {"doc_id": doc_id, "estado_informe": "aprobado", "datos": datos, "nulos": nulos or []}
    ruta.write_text(json.dumps(contenido, ensure_ascii=False), encoding="utf-8")


def _item_dato(
    grupo: str, version: str | None, *, cand: bool = False, difiere: bool = False,
    unanimes: bool = False, agotado: bool = False,
) -> dict:
    return {
        "clave": "k", "tipo_dato": "metrica", "ruta": "metrics[0]", "decision": "revisar",
        "motivo": "candidato_en_calibracion", "grupo": grupo, "version": version,
        "cerrado_candidato": cand, "difiere_reglas_llm": difiere,
        "lecturas_unanimes": unanimes, "llm_agotado": agotado,
    }


def _item_nulo(grupo: str, version: str, marca: str = "null_confirmado") -> dict:
    return {
        "clave": "null|k", "tipo": "metricas", "tipo_dato": "metrica", "campo": "metrics.ebitda",
        "marca": marca, "decision": "aprobar", "motivo": None, "grupo": grupo, "version": version,
    }


def _insertar_decision(
    conexion: sqlite3.Connection, doc_id: str, clave: str, decision: str, motivo: str,
    *, grupo: str = GRUPO_INC, version: str = VERSION, revisado_en: str = "2026-12-01T10:00:00",
) -> None:
    conexion.execute(
        "INSERT INTO decision (doc_id, clave, decision, valor_corregido, campos_corregidos, revisor, "
        "revisado_en, motivo, grupo, version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            doc_id, clave, decision, "100" if decision == "corregir" else None,
            None, "ana", revisado_en, motivo, grupo, version,
        ),
    )


def _clave_no_sorteada(semilla: str, doc_id: str) -> str:
    idx = 0
    while router.sorteado(semilla, doc_id, f"k-{idx}", 0.05):
        idx += 1
    return f"k-{idx}"


def test_criterio_1_indicadores_por_grupo(repo, monkeypatch):
    doc_dev = _doc_id("2024-03-15", CUIT)
    doc_hold = _doc_id("2024-06-15", HOLDOUT_CUIT)
    sembrar(fila_catalogo(doc_dev, cuit=CUIT, split="produccion"),
            fila_catalogo(doc_hold, cuit=HOLDOUT_CUIT, split="holdout"))
    corrida = repo / "runs/run-c1"
    datos_dev = [
        *([_item_dato("FIX SCR · metrica · regla", None)] * 10),
        _item_dato(GRUPO_INC, VERSION, cand=True, difiere=False, agotado=False),
        _item_dato(GRUPO_INC, VERSION, cand=False, difiere=True, agotado=False),
        _item_dato(GRUPO_INC, VERSION, cand=False, difiere=False, agotado=True),
        _item_dato(GRUPO_INC, VERSION, cand=True, difiere=True, agotado=False),
        _item_dato(GRUPO_NULL, VERSION, cand=True, unanimes=True),
        _item_dato(GRUPO_NULL, VERSION, cand=False, unanimes=False),
    ]
    nulos_dev = [
        _item_nulo(GRUPO_NULL, VERSION, "null_confirmado"),
        _item_nulo(GRUPO_NULL, VERSION, "llm_agotado"),
    ]
    _escribir_router_doc(corrida, doc_dev, datos_dev, nulos_dev)
    # El holdout no debe entrar en ninguna cuenta (ni en n ni en total_tipo).
    _escribir_router_doc(corrida, doc_hold, [_item_dato(GRUPO_INC, VERSION, cand=True, agotado=True)] * 20)

    with closing(base.lectura()) as conexion:
        inds = vigilancia.indicadores_corrida(corrida, conexion)
    assert set(inds) == {(GRUPO_INC, VERSION), (GRUPO_NULL, VERSION)}

    # FIX SCR · metrica: 10 regla + 4 incidencia + 2 null datos + 2 null nulos = 18 total_tipo
    inc = inds[(GRUPO_INC, VERSION)]
    assert (inc.n, inc.total_tipo) == (4, 18)
    assert inc.pedidos_grupo == pytest.approx(4 / 18)
    assert inc.cerrados_candidatos == pytest.approx(2 / 4)
    assert inc.difiere_reglas_llm == pytest.approx(2 / 4)
    assert inc.lecturas_no_unanimes == pytest.approx(0.0)
    assert inc.llm_agotado == pytest.approx(1 / 4)

    nul = inds[(GRUPO_NULL, VERSION)]
    assert (nul.n, nul.total_tipo) == (4, 18)
    assert nul.pedidos_grupo == pytest.approx(4 / 18)
    assert nul.cerrados_candidatos == pytest.approx(1 / 4)
    assert nul.difiere_reglas_llm == pytest.approx(0.0)
    assert nul.lecturas_no_unanimes == pytest.approx(1 / 4)
    assert nul.llm_agotado == pytest.approx(1 / 4)
    monkeypatch.setenv("OVERSAIGHT_ENTORNO", "produccion")
    with closing(base.lectura()) as conexion:
        inc_prod = vigilancia.indicadores_corrida(corrida, conexion)[(GRUPO_INC, VERSION)]
    assert (inc_prod.n, inc_prod.total_tipo) == (24, 38)


@pytest.mark.parametrize(("n_datos", "pedidos", "agotado", "base_ped", "espera_baja", "texto_motivo"), [
    (30, 0.40, 0.0, 0.20, True, "pedidos"),
    (30, 0.10, 0.0, 0.20, True, "pedidos"),
    (29, 0.40, 0.0, 0.20, False, ""),
    (30, 0.35, 0.0, 0.20, False, ""),
    (100, 0.20, 0.02, 0.20, True, "agotado"),
    (100, 0.20, 0.01, 0.20, False, ""),
    (30, 0.20, 0.0, 0.20, False, ""),
])
def test_criterio_2_banda_y_minimo_30(
    conexion, repo, n_datos, pedidos, agotado, base_ped, espera_baja, texto_motivo,
):
    doc_id = _doc_id("2024-03-15", CUIT)
    (repo / "config/sistema/autonomia.yaml").write_text(yaml.safe_dump({
        "grupos": {
            GRUPO_INC: {
                "modo": "autonomous", "version": VERSION, "fecha": "2026-12-01",
                "linea_base": {
                    "pedidos_grupo": base_ped, "cerrados_candidatos": 0.50,
                    "difiere_reglas_llm": 0.10, "lecturas_no_unanimes": 0.0, "llm_agotado": 0.0,
                },
            },
        },
    }, sort_keys=False), encoding="utf-8")
    n_reglas = round(n_datos * (1.0 - pedidos) / pedidos)
    n_agot = round(n_datos * agotado)
    datos = [
        *[_item_dato("FIX SCR · metrica · regla", None) for _ in range(n_reglas)],
        *[
            _item_dato(
                GRUPO_INC, VERSION, cand=(i < n_datos // 2),
                difiere=(i < round(n_datos * 0.10)), agotado=(i < n_agot),
            )
            for i in range(n_datos)
        ],
    ]

    with Corrida("extraccion") as corrida:
        _escribir_router_doc(corrida.carpeta, doc_id, datos)
        bajas = vigilancia.evaluar_alarma_b(conexion, corrida)

    if espera_baja:
        assert len(bajas) == 1
        assert bajas[0].alarma == "B"
        assert texto_motivo in bajas[0].motivo
    else:
        assert bajas == []
        assert vigilancia.ultimas_bajas(conexion) == {}


def test_criterio_3_ventana_auditoria_150(conexion, repo):
    doc_dev = _doc_id("2023-03-15", CUIT)
    doc_hold = _doc_id("2024-03-15", HOLDOUT_CUIT)
    sembrar(fila_catalogo(doc_hold, cuit=HOLDOUT_CUIT, split="holdout"))
    (repo / "config/sistema/autonomia.yaml").write_text(yaml.safe_dump({
        "grupos": {GRUPO_INC: {"modo": "autonomous", "version": VERSION, "fecha": "2026-12-01",
                                "linea_base": LINEA_BASE}},
    }, sort_keys=False), encoding="utf-8")

    # 148 confirmar + 1 error en auditoria_azar = 149; más ruido de otro motivo, versión y holdout.
    for i in range(148):
        ts = f"2026-12-01T10:00:{i:02d}" if i < 60 else f"2026-12-01T10:01:{i - 60:02d}"
        _insertar_decision(conexion, doc_dev, f"k-{i}", "confirmar", "auditoria_azar", revisado_en=ts)
    _insertar_decision(conexion, doc_dev, "k-err", "corregir", "auditoria_azar",
                       revisado_en="2026-12-01T09:00:00")
    _insertar_decision(conexion, doc_dev, "cal-1", "no_esta", "candidato_en_calibracion")
    _insertar_decision(conexion, doc_dev, "otra-ver", "corregir", "auditoria_azar",
                       version=VERSION + "-vieja")
    _insertar_decision(conexion, doc_hold, "hold-1", "corregir", "auditoria_azar")

    with Corrida("extraccion") as corrida_149:
        assert vigilancia.evaluar_alarma_c(conexion, corrida_149) == []

    # Llega el 150 (sin error): la ventana queda en 150 con 1 error (cota > 2 %) -> baja por alarma C.
    _insertar_decision(conexion, doc_dev, "k-149", "confirmar", "auditoria_azar",
                       revisado_en="2026-12-01T10:05:00")
    with Corrida("extraccion") as corrida_150:
        bajas = vigilancia.evaluar_alarma_c(conexion, corrida_150)
    assert len(bajas) == 1
    assert bajas[0].alarma == "C" and "1/150" in bajas[0].motivo

    # Si llegan 150 confirmaciones posteriores al error viejo, el error sale de la ventana de 150.
    _insertar_decision(conexion, doc_dev, "k-150-nuevo", "confirmar", "auditoria_azar",
                       revisado_en="2026-12-01T10:06:00")
    vent = vigilancia.ventana_auditoria(conexion, GRUPO_INC, VERSION, 150)
    assert (vent.n, vent.errores) == (150, 0)


def test_criterio_4_efecto_bajada_y_yaml_intacto(conexion, repo):
    doc_id = _doc_id("2024-03-15", CUIT)
    semilla = "semilla-c4"
    while router.sorteado(semilla, doc_id, "metrica|ebitda|2023-12|12|fiscal_year|ARS|", 0.05):
        semilla += "x"
    yaml_ruta = repo / "config/sistema/autonomia.yaml"
    yaml_original = yaml.safe_dump({
        "semilla": semilla,
        "grupos": {GRUPO_INC: {"modo": "autonomous", "version": VERSION, "fecha": "2026-12-01",
                                "linea_base": LINEA_BASE}},
    }, sort_keys=False)
    yaml_ruta.write_text(yaml_original, encoding="utf-8")

    vigilancia.registrar_baja(conexion, vigilancia.NuevaBaja(
        GRUPO_INC, VERSION, "B", "alarma B: pedidos", "run-1", fecha="2026-12-01T12:00:00",
    ))

    m_llm = MetricObservation(
        metric="ebitda", label_original="EBITDA", value_raw="100", kind="currency", currency="ARS",
        scale="millones", period_end="2023-12", period_months=12, period_type="fiscal_year",
        revision=Revision(estado="pendiente", senales=["llm_propuesta_verificada", "coincide_reglas_llm"]),
        metodo_extraccion="regla", evidence=_evidencia(),
    )
    ext = ReportExtraction(
        report=ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2024-03-15",
                          evidence=_evidencia()),
        metrics=[m_llm],
    )
    doc_obj = Documento(doc_id.ljust(64, "0"), "c0nf1g", (), (_item(0, "EBITDA 100"),), ())
    conf = {
        "metrics[0]": {"tipo_dato": "metrica", "senales": ["coincide_reglas_llm"],
                       "cerrado_candidato": True, "faltantes": [], "incidencias": [], "puntaje": 0.9},
    }
    ctx_llm = {"metrics[0]": ContextoLLM("incidencia", "metricas", "EBITDA | 100", (), version=VERSION)}
    escribir.guardar(conexion, "run-2", doc_id, escribir.Paquete(ext, doc_obj, conf, contextos_llm=ctx_llm))

    pend = conexion.execute("SELECT motivo FROM pendiente WHERE doc_id = ?", (doc_id,)).fetchone()
    assert pend["motivo"] == "candidato_en_calibracion"
    assert conexion.execute("SELECT COUNT(*) FROM hecho WHERE doc_id = ?", (doc_id,)).fetchone()[0] == 0
    assert yaml_ruta.read_text(encoding="utf-8") == yaml_original

    # La bajada sobrevive al reproceso del informe y el trigger rechaza UPDATE/DELETE.
    escribir.guardar(conexion, "run-3", doc_id, escribir.Paquete(ext, doc_obj, conf, contextos_llm=ctx_llm))
    assert (GRUPO_INC, VERSION) in vigilancia.ultimas_bajas(conexion)
    with pytest.raises(sqlite3.IntegrityError, match="solo de alta"):
        conexion.execute("UPDATE autonomia_baja SET motivo = 'x'")
    with pytest.raises(sqlite3.IntegrityError, match="solo de alta"):
        conexion.execute("DELETE FROM autonomia_baja")


def test_criterio_5_volver_a_soltar_con_fecha_posterior(conexion, repo):
    doc_id = _doc_id("2024-03-15", CUIT)
    semilla = "semilla-c5"
    clave = _clave_no_sorteada(semilla, doc_id)
    entrada = router.EntradaDato(
        doc_id=doc_id, clave=clave, tipo_dato="metrica", calificadora="FIX SCR", metodo="regla",
        origen_llm="incidencia", version=VERSION, pendiente_extraccion=True, incompleto=False,
        duplicado=False, incidencias_severidad=(), cerrado_candidato=True,
    )
    vigilancia.registrar_baja(conexion, vigilancia.NuevaBaja(
        GRUPO_INC, VERSION, "C", "alarma C: 1/150", "run-1", fecha="2026-12-01T12:00:00",
    ))
    bajas = router.fechas_baja(conexion)

    cfg_antes = router.ConfigAutonomia(
        semilla=semilla,
        grupos={GRUPO_INC: router.ConfigGrupo(modo="autonomous", version=VERSION, fecha="2026-12-01",
                                                   linea_base=LINEA_BASE)},
    )
    assert router.decidir(entrada, "aprobado", cfg_antes, bajas).motivo == "candidato_en_calibracion"

    cfg_despues = router.ConfigAutonomia(
        semilla=semilla,
        grupos={GRUPO_INC: router.ConfigGrupo(modo="autonomous", version=VERSION, fecha="2026-12-02",
                                                   linea_base=LINEA_BASE)},
    )
    assert (router.decidir(entrada, "aprobado", cfg_despues, bajas).decision == "aprobar")

    # Errores previos al re-soltar (2026-12-02) no disparan alarma C hasta juntar 150 nuevas.
    for i in range(149):
        _insertar_decision(conexion, doc_id, f"old-{i}", "confirmar", "auditoria_azar",
                           revisado_en="2026-12-01T10:00:00")
    _insertar_decision(conexion, doc_id, "old-err", "corregir", "auditoria_azar",
                       revisado_en="2026-12-01T11:00:00")
    with Corrida("extraccion") as corrida:
        assert vigilancia.evaluar_alarma_c(conexion, corrida, cfg_despues) == []


def test_criterio_6_reporte_autonomia(conexion, repo):
    doc_id = _doc_id("2024-03-15", CUIT)
    (repo / "config/sistema/autonomia.yaml").write_text(yaml.safe_dump({
        "grupos": {
            GRUPO_INC: {
                "modo": "autonomous", "version": VERSION, "fecha": "2026-12-01", "linea_base": LINEA_BASE,
            },
        },
    }, sort_keys=False), encoding="utf-8")
    vigilancia.registrar_baja(conexion, vigilancia.NuevaBaja(
        GRUPO_INC, VERSION, "B", "alarma B (n=30): pedidos 50.0% (base 20.0%, ref 20.0%)",
        "20261201-run-baja", fecha="2026-12-01T14:00:00",
    ))
    _escribir_router_doc(repo / "runs/20261201-run-baja", doc_id, [
        *([_item_dato("FIX SCR · metrica · regla", None)] * 30),
        *([_item_dato(GRUPO_INC, VERSION, cand=True)] * 30),
    ])

    res = CliRunner().invoke(cli.app, ["autonomia"])
    assert res.exit_code == 0, res.output
    assert GRUPO_INC in res.output
    assert "yaml=autonomous" in res.output
    assert "efectivo=calibration" in res.output
    assert "alarma B" in res.output
    assert "base 20.0%" in res.output
    assert "ventana=0/150" in res.output
    assert "para volver a soltar: `fecha` posterior a 2026-12-01T14:00:00" in res.output


def test_sin_linea_base_completa_el_grupo_no_queda_suelto(conexion, repo):
    doc_id = _doc_id("2024-03-15", CUIT)
    semilla = "semilla-lb"
    clave = _clave_no_sorteada(semilla, doc_id)
    entrada = router.EntradaDato(
        doc_id=doc_id, clave=clave, tipo_dato="metrica", calificadora="FIX SCR", metodo="regla",
        origen_llm="incidencia", version=VERSION, pendiente_extraccion=True, incompleto=False,
        duplicado=False, incidencias_severidad=(), cerrado_candidato=True,
    )
    incompleta = {k: v for k, v in LINEA_BASE.items() if k != "llm_agotado"}
    cfg = router.ConfigAutonomia(semilla=semilla, grupos={GRUPO_INC: router.ConfigGrupo(
        modo="autonomous", version=VERSION, fecha="2026-12-01", linea_base=incompleta)})

    assert router.decidir(entrada, "aprobado", cfg).motivo == "candidato_en_calibracion"
    with Corrida("extraccion") as corrida:  # sin freno no hay alarmas: no es un grupo suelto
        _escribir_router_doc(corrida.carpeta, doc_id, [_item_dato(GRUPO_INC, VERSION, agotado=True)] * 40)
        assert vigilancia.evaluar_alarma_b(conexion, corrida, cfg) == []

    estado = next(e for e in vigilancia.resumen_autonomia(conexion, cfg) if e.gate.grupo == GRUPO_INC)
    assert (estado.modo_yaml, estado.modo_efectivo, estado.faltan_base) == (
        "autonomous", "calibration", ("llm_agotado",))
    assert "falta llm_agotado" in "\n".join(vigilancia.formatear_estado(estado))


def test_linea_base_y_alarma_b_suman_la_variante_sin_respuesta(conexion, repo):
    doc_id = _doc_id("2024-03-15", CUIT)
    sin_resp = VERSION.rsplit("|respondio ", 1)[0] + "|respondio -"
    datos = [*([_item_dato("FIX SCR · metrica · regla", None)] * 40),
             *([_item_dato(GRUPO_INC, VERSION, cand=True)] * 30)]
    nulos = [_item_nulo(GRUPO_INC, sin_resp, "llm_agotado")] * 10
    _escribir_router_doc(repo / "runs/20261201-calibracion", doc_id, datos, nulos)

    # En calibration, la línea de base que muestra `autonomia` ya suma los agotados sin respuesta.
    cfg_cal = router.ConfigAutonomia(grupos={GRUPO_INC: router.ConfigGrupo(version=VERSION)})
    estado = next(e for e in vigilancia.resumen_autonomia(conexion, cfg_cal)
                  if (e.gate.grupo, e.gate.version) == (GRUPO_INC, VERSION))
    ind = estado.indicadores
    assert (ind.n, ind.llm_agotado, ind.pedidos_grupo) == (40, pytest.approx(0.25), pytest.approx(40 / 80))

    # Copiada al yaml, la misma corrida no saca al grupo de su banda.
    base = {campo: getattr(ind, campo) for campo, _ in vigilancia.INDICADORES}
    cfg = router.ConfigAutonomia(grupos={GRUPO_INC: router.ConfigGrupo(
        modo="autonomous", version=VERSION, fecha="2026-12-01", linea_base=base)})
    with Corrida("extraccion") as corrida:
        _escribir_router_doc(corrida.carpeta, doc_id, datos, nulos)
        assert vigilancia.evaluar_alarma_b(conexion, corrida, cfg) == []


def test_fechas_sin_hora_y_con_zona(conexion, repo):
    from datetime import datetime

    assert router.baja_vigente("2026-12-05", "2026-12-05T10:00:00")  # sin hora: sus 00:00
    local_11 = datetime(2026, 12, 5, 11, 0).astimezone().isoformat()  # con zona: se compara en hora local
    assert not router.baja_vigente(local_11, "2026-12-05T10:00:00")

    # Re-soltado con fecha con zona: la ventana cuenta desde esa hora local, no desde el texto.
    doc_id = _doc_id("2024-03-15", CUIT)
    vigilancia.registrar_baja(conexion, vigilancia.NuevaBaja(
        GRUPO_INC, VERSION, "C", "alarma C", "run-1", fecha="2026-12-05T10:00:00"))
    _insertar_decision(conexion, doc_id, "antes", "corregir", "auditoria_azar",
                       revisado_en="2026-12-05T10:30:00")
    _insertar_decision(conexion, doc_id, "despues", "confirmar", "auditoria_azar",
                       revisado_en="2026-12-05T11:30:00")
    cfg = router.ConfigAutonomia(grupos={GRUPO_INC: router.ConfigGrupo(
        modo="autonomous", version=VERSION, fecha=local_11, linea_base=LINEA_BASE)})
    estado = next(e for e in vigilancia.resumen_autonomia(conexion, cfg) if e.gate.grupo == GRUPO_INC)
    assert (estado.modo_efectivo, estado.ventana.n, estado.ventana.errores) == ("autonomous", 1, 0)
