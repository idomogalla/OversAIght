"""Test de funcionamiento de D03 (criterio 8): extracción, señales y router punta a punta."""
import json
import shutil
from contextlib import closing

import yaml
from completado_falso import MODELO_RESPONDIO, LLMSegunPedido, config
from documentos_falsos import moodys_portada, pdf_vacio
from gt_falso import DEV, IDENTICA, evaluar
from typer.testing import CliRunner

from oversaight import base, cli, revision, router, rutas
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt
from oversaight.ingesta.conversion import Conversion

CONFIG_REAL = rutas.RAIZ / "config/sistema"
PERIODO = {"periodo": "31/12/23 12 Meses", "cierre": "2023-12", "meses": 12, "tipo_periodo": "fiscal_year"}
DEUDA = {
    "metrica": "deuda_neta_ebitda", "rotulo": "Deuda Total/EBITDA", **PERIODO,
    "valor": "0,8x", "escala": None, "moneda": None, "cita": "Deuda Total/EBITDA | 0,8x",
}
FACTOR_OK = {
    "tipo": "rating_driver", "categoria": "posicion_competitiva", "polaridad": "positive",
    "enunciado": "Posición competitiva sólida",
    "cita": "La calificación refleja la posición competitiva de la compañía",
}
RESPUESTAS = {
    "metricas": lambda _: {"valores": [DEUDA]},
    "atributos": lambda _: {"atributos": []},
    "notas": lambda _: {"notas": []},
    "informe": lambda _: {"emisor": None, "cita_emisor": None, "fecha": None, "cita_fecha": None},
    "factores": lambda _: {"factores": [FACTOR_OK]},
}


def _preparar_repo(repo, doc_id: str) -> None:
    (repo / "data/corpus/pdf").mkdir(parents=True)
    (repo / f"data/corpus/pdf/{doc_id}.pdf").write_bytes(pdf_vacio(doc_id))
    (repo / "data/corpus/manifest.csv").write_text(
        f"doc_id,file_name,cuit,split\n{doc_id},{doc_id}.pdf,30500000003,dev\n",
        encoding="utf-8",
    )
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copytree(CONFIG_REAL / "agentes", repo / "config/sistema/agentes")
    for archivo in ("escalas.yaml", "secciones.yaml", "precios.yaml", "confianza.yaml"):
        shutil.copy(CONFIG_REAL / archivo, repo / f"config/sistema/{archivo}")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")


def test_criterio_8_funcionamiento_router_punta_a_punta(repo, monkeypatch):
    doc_id = "30500000003-EMISOR-ML-20240410"
    _preparar_repo(repo, doc_id)
    monkeypatch.setattr(cli, "convertir", lambda pdf, _: Conversion(moodys_portada(), (), "cpu", "falso", ()))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    falso = LLMSegunPedido(respuestas=RESPUESTAS)
    ctx = Contexto(config(espera_s=0), cargar_prompt(), lambda _: falso, cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: ctx)
    res_comp = CliRunner().invoke(cli.app, ["completar", "--all"])
    assert res_comp.exit_code == 0, res_comp.output

    corrida_comp = max(rutas.carpeta_corridas().glob("*-completado-*"), key=lambda c: c.stat().st_mtime_ns)
    salida_router = json.loads((corrida_comp / f"router/{doc_id}.json").read_text(encoding="utf-8"))
    assert salida_router["conteos"]["por_decision"]
    assert salida_router["conteos"]["por_motivo"]
    assert salida_router["nulos"]  # `null_confirmado` en notas/atributos/informe

    eventos = [
        json.loads(line) for line in (corrida_comp / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    ev_fin = next(e for e in eventos if e["etapa"] == "completado" and e["evento"] == "fin")
    assert "router_decisiones" in ev_fin and "router_motivos" in ev_fin

    # En calibration, el factor candidato va a `pendiente` y NO a `factor`.
    with closing(base.lectura()) as con:
        pend_fac = con.execute(
            "SELECT clave, motivo, grupo, version FROM v_pendiente_estado WHERE tipo_dato = 'factor'",
        ).fetchone()
        assert pend_fac is not None
        assert pend_fac["motivo"] == "candidato_en_calibracion"
        assert pend_fac["grupo"] == "Moody's Local AR · factor · null"
        assert MODELO_RESPONDIO in pend_fac["version"]
        assert con.execute("SELECT COUNT(*) FROM factor").fetchone()[0] == 0
        # Reglas limpias entraron al registro final y no a pendiente
        assert con.execute("SELECT COUNT(*) FROM hecho").fetchone()[0] > 0

    # Registrar decisión sobre el factor en `calibration` y correr `oversaight autonomia`
    with closing(base.escritura()) as con:
        revision.registrar_revision(con, revision.SolicitudRevision(
            doc_id=doc_id, clave=pend_fac["clave"], tipo_dato="factor", accion="confirmar", revisor="ana",
        ))
    res_auto = CliRunner().invoke(cli.app, ["autonomia"])
    assert res_auto.exit_code == 0, res_auto.output
    assert "Moody's Local AR · factor · null" in res_auto.output
    assert "calibration" in res_auto.output

    # Pasar el grupo de factores a `autonomous` (con semilla que no sortee esa clave) y reextraer:
    semilla = "semilla-auto"
    while router.sorteado(semilla, doc_id, pend_fac["clave"], 0.05):
        semilla += "x"
    rutas.config_autonomia().write_text(yaml.safe_dump({
        "semilla": semilla,
        "grupos": {
            pend_fac["grupo"]: {
                "modo": "autonomous", "version": pend_fac["version"],
                "linea_base": {"pedidos_grupo": 1.0, "cerrados_candidatos": 1.0, "difiere_reglas_llm": 0.0,
                               "lecturas_no_unanimes": 0.0, "llm_agotado": 0.0},
            },
        },
    }, sort_keys=False), encoding="utf-8")

    res_ext = CliRunner().invoke(cli.app, ["extraer", "--all", "--force"])
    assert res_ext.exit_code == 0, res_ext.output
    with closing(base.lectura()) as con:
        assert con.execute("SELECT COUNT(*) FROM factor").fetchone()[0] == 1
        assert con.execute("SELECT estado_revision FROM factor").fetchone()[0] == "automatico"
        assert con.execute("SELECT COUNT(*) FROM pendiente WHERE tipo_dato = 'factor'").fetchone()[0] == 0

    # Además un informe con dato bloqueado (`quote_not_found`): queda en `pendiente` y fuera de `v_*_vigente`.
    with closing(base.escritura()) as con:
        from base_falsa import doc_id as _doc_id
        from base_falsa import evidencia as _ev
        from base_falsa import item as _item

        from oversaight import confianza as _conf
        from oversaight.base import escribir
        from oversaight.documento import Documento
        from oversaight.schema import MetricObservation, ReportExtraction, ReportInfo

        doc_bloq = _doc_id("2023-03-15")
        cat = repo / "data/corpus/manifest.csv"
        cat.write_text(cat.read_text(encoding="utf-8") + f"{doc_bloq},{doc_bloq}.pdf,30500000003,dev\n",
                       encoding="utf-8")
        ext_bloq = ReportExtraction(
            report=ReportInfo(issuer_name="Emisor", agency="FIX SCR", report_date="2023-03-15",
                              evidence=_ev(1, "Portada")),
            metrics=[MetricObservation(
                metric="ebitda", label_original="EBITDA", value_raw="999", kind="currency",
                currency="ARS", scale="millones", period_end="2023-12", period_months=12,
                period_type="fiscal_year", metodo_extraccion="regla", evidence=_ev(1, "cita ausente"),
            )],
        )
        doc_obj = Documento(
            doc_bloq.ljust(64, "0"), "c0nf1g", (), (_item(0, "Portada real del informe."),), (),
        )
        conf_b = _conf.serializar(_conf.evaluar_informe(ext_bloq, doc_obj))
        escribir.guardar(con, "run-bloq", doc_bloq, escribir.Paquete(ext_bloq, doc_obj, conf_b))
        pend_b = con.execute(
            "SELECT motivo FROM v_pendiente_estado WHERE doc_id = ?", (doc_bloq,),
        ).fetchone()
        assert pend_b["motivo"] == "bloqueado"
        hechos_b = con.execute(
            "SELECT COUNT(*) FROM v_hecho_vigente WHERE doc_id = ?", (doc_bloq,),
        ).fetchone()[0]
        assert hechos_b == 0
        assert any(p["doc_id"] == doc_bloq for p in revision.listar_pendientes(con))

    # Evaluar en dev: la tabla por grupo incluye cota y si habilitaría.
    evaluar(repo, {DEV: IDENTICA}, split="dev", confianza={DEV: {
        "metrics[0]": {"tipo_dato": "metrica", "senales": ["clave_completa"], "cerrado_candidato": True,
                       "puntaje": 0.9},
    }})
    reporte = (repo / "runs/corrida-de-prueba/evaluacion/reporte.md").read_text(encoding="utf-8")
    assert "Cota 95 %" in reporte and "Habilitaría" in reporte


def test_staging_criterio_7_pendiente_consistente_con_el_router(repo, monkeypatch):
    doc_id = "30500000003-EMISOR-ML-20240410"
    _preparar_repo(repo, doc_id)
    monkeypatch.setattr(cli, "convertir", lambda pdf, _: Conversion(moodys_portada(), (), "cpu", "falso", ()))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0
    falso = LLMSegunPedido(respuestas=RESPUESTAS)
    ctx = Contexto(config(espera_s=0), cargar_prompt(), lambda _: falso, cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: ctx)
    assert CliRunner().invoke(cli.app, ["completar", "--all"]).exit_code == 0

    # Con la muestra de `null` al 100 %, todo `null_confirmado` de un dato entero va a revisión.
    rutas.config_autonomia().write_text("tasa_muestra_null: 1.0\n", encoding="utf-8")
    res = CliRunner().invoke(cli.app, ["extraer", "--all", "--force"])
    assert res.exit_code == 0, res.output

    corrida = max(rutas.carpeta_corridas().glob("*-extraccion-*"), key=lambda c: c.stat().st_mtime_ns)
    salida = json.loads((corrida / f"router/{doc_id}.json").read_text(encoding="utf-8"))
    esperado = sorted(
        [(d["clave"], d["motivo"]) for d in salida["datos"] if d["decision"] != "aprobar"]
        + [(n["clave"], n["motivo"]) for n in salida["nulos"]
           if n["decision"] == "revisar" and n["tipo"] in ("metricas", "notas", "factores")])
    with closing(base.escritura()) as con:
        filas = con.execute(
            "SELECT clave, tipo_dato, motivo, ruta FROM pendiente WHERE tipo_dato != 'informe'").fetchall()
        assert sorted((f["clave"], f["motivo"]) for f in filas) == esperado
        nulo = next(f for f in filas if f["ruta"].startswith("null:"))
        revision.registrar_revision(con, revision.SolicitudRevision(
            doc_id=doc_id, clave=nulo["clave"], tipo_dato=nulo["tipo_dato"], accion="no_esta", revisor="ana"))
        motivo = con.execute("SELECT motivo FROM decision WHERE clave = ?", (nulo["clave"],)).fetchone()[0]
    assert motivo == nulo["motivo"] == "muestra_null"
