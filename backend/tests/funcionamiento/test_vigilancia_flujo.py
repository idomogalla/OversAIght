"""Test de funcionamiento de D03b (criterio 7): alarma B con LLM falso y efecto en bandeja."""
import json
import shutil
from contextlib import closing

import yaml
from base_falsa import CUIT
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _ev
from base_falsa import item as _item
from completado_falso import LLMSegunPedido, config
from documentos_falsos import fix_con_tabla, pdf_vacio
from typer.testing import CliRunner

from oversaight import base, cli, revision, router, rutas, vigilancia
from oversaight.base import escribir
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt
from oversaight.confianza import ContextoLLM
from oversaight.documento import Documento
from oversaight.ingesta.conversion import Conversion
from oversaight.schema import MetricObservation, ReportExtraction, ReportInfo, Revision

CONFIG_REAL = rutas.RAIZ / "config/sistema"
GRUPO = "FIX SCR · metrica · null"
COLS = ["Resumen Financiero (millones de ARS)", "dic-23", "dic-22", "dic-21", "dic-20", "dic-19"]
FILAS_BUENAS = [
    "Ventas", "EBITDA", "Margen EBITDA", "Deuda Total", "Deuda Neta",
    "Deuda Total/EBITDA", "Deuda Neta/EBITDA", "Caja", "Patrimonio Neto", "Total Activos",
]
FILAS_NULAS = ["Flujo de Caja Operativo", "Flujo de Fondos Libre"]

RESPUESTAS_NULL = {
    "metricas": lambda _: {"valores": []},
    "atributos": lambda _: {"atributos": []},
    "notas": lambda _: {"notas": []},
    "informe": lambda _: {"emisor": None, "cita_emisor": None, "fecha": None, "cita_fecha": None},
    "factores": lambda _: {"factores": []},
}


def _tabla_doc(buenas: list[str], nulas: list[str]):
    filas = [COLS]
    for nombre in buenas:
        val = "15,0%" if "Margen" in nombre else ("1,5x" if "EBITDA" in nombre and "/" in nombre else "100")
        filas.append([nombre, val, val, val, val, val])
    for nombre in nulas:
        filas.append([nombre, "-", "-", "-", "-", "-"])
    return fix_con_tabla(filas)


def _preparar_repo(repo, docs: dict) -> None:
    (repo / "data/corpus/pdf").mkdir(parents=True)
    filas_cat = ["doc_id,file_name,cuit,split"]
    for doc_id in docs:
        (repo / f"data/corpus/pdf/{doc_id}.pdf").write_bytes(pdf_vacio(doc_id))
        filas_cat.append(f"{doc_id},{doc_id}.pdf,{CUIT},dev")
    (repo / "data/corpus/manifest.csv").write_text("\n".join(filas_cat) + "\n", encoding="utf-8")
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copytree(CONFIG_REAL / "agentes", repo / "config/sistema/agentes")
    for archivo in ("escalas.yaml", "secciones.yaml", "precios.yaml", "confianza.yaml"):
        shutil.copy(CONFIG_REAL / archivo, repo / f"config/sistema/{archivo}")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")


def _version_metricas(ctx: Contexto, perfil_hash: str, modelo: str) -> str:
    c = ctx.config
    base_v = (
        f"{c.proveedor}:{c.modelo}|destino {','.join(c.proveedor_destino)}|esfuerzo "
        f"{c.reasoning_effort}|seed {c.seed}|lecturas {c.lecturas}|prompt {ctx.prompt.version}"
    )
    return router.version_dato(base_v, perfil_hash, modelo)


def _corridas_completado():
    return sorted(rutas.carpeta_corridas().glob("*-completado-*"), key=lambda p: p.stat().st_mtime_ns)


def test_criterio_7_alarma_b_en_segunda_corrida_y_efecto(repo, monkeypatch):
    docs_r1 = {
        _doc_id("2024-01-10"): lambda: _tabla_doc(FILAS_BUENAS, FILAS_NULAS),
        _doc_id("2024-02-10"): lambda: _tabla_doc(FILAS_BUENAS, FILAS_NULAS),
        _doc_id("2024-03-10"): lambda: _tabla_doc(FILAS_BUENAS, FILAS_NULAS),
    }
    docs_r2 = {
        _doc_id("2024-04-10"): lambda: _tabla_doc(FILAS_BUENAS[:2], FILAS_BUENAS[2:7] + FILAS_NULAS),
        _doc_id("2024-05-10"): lambda: _tabla_doc(FILAS_BUENAS[:2], FILAS_BUENAS[2:7] + FILAS_NULAS),
    }
    doc_r3 = _doc_id("2024-06-10")
    todos_docs = {**docs_r1, **docs_r2, doc_r3: lambda: _tabla_doc(FILAS_BUENAS[:2], FILAS_NULAS)}
    _preparar_repo(repo, todos_docs)

    monkeypatch.setattr(cli, "convertir",
                        lambda pdf, _: Conversion(todos_docs[pdf.stem](), (), "cpu", "falso", ()))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    falso = LLMSegunPedido(respuestas=RESPUESTAS_NULL)
    ctx = Contexto(config(espera_s=0), cargar_prompt(), lambda _: falso, cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: ctx)

    from oversaight.completado.informe import perfil_hash

    version = _version_metricas(ctx, perfil_hash("FIX_SCR"), "openai/gpt-6-luna-20261101")
    yaml_cfg = yaml.safe_dump({
        "grupos": {
            GRUPO: {
                "modo": "autonomous", "version": version, "fecha": "2026-12-01",
                "linea_base": {"pedidos_grupo": 0.20, "cerrados_candidatos": 0.0, "difiere_reglas_llm": 0.0,
                               "lecturas_no_unanimes": 0.0, "llm_agotado": 0.0},
            },
        },
    }, sort_keys=False)
    rutas.config_autonomia().write_text(yaml_cfg, encoding="utf-8")

    # Corrida 1: ~20 % de null, dentro de la banda -> sin bajada.
    args_r1 = [arg for doc in docs_r1 for arg in ("--doc", doc)]
    res_1 = CliRunner().invoke(cli.app, ["completar", *args_r1])
    assert res_1.exit_code == 0, res_1.output
    with closing(base.lectura()) as con:
        assert vigilancia.ultimas_bajas(con) == {}

    # Corrida 2: sube el % de null (> 40 % con n >= 30) -> registra la bajada en eventos.jsonl y en la base.
    args_r2 = [arg for doc in docs_r2 for arg in ("--doc", doc)]
    res_2 = CliRunner().invoke(cli.app, ["completar", *args_r2])
    assert res_2.exit_code == 0, res_2.output

    corrida_2 = _corridas_completado()[-1]
    eventos_2 = [
        json.loads(line) for line in (corrida_2 / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    ev_baja = [e for e in eventos_2 if e["etapa"] == "vigilancia" and e["evento"] == "baja"]
    assert len(ev_baja) == 1
    assert ev_baja[0]["alarma"] == "B" and ev_baja[0]["grupo"] == GRUPO
    assert "pedidos" in ev_baja[0]["motivo"]
    assert rutas.config_autonomia().read_text(encoding="utf-8") == yaml_cfg

    with closing(base.lectura()) as con:
        bajas = vigilancia.ultimas_bajas(con)
        assert (GRUPO, version) in bajas
        assert bajas[(GRUPO, version)].alarma == "B"

    # Corrida siguiente: reparte con `escribir.guardar`, que lee las bajas de la base, un candidato del grupo
    # (el LLM falso de esta fixture solo confirma `null`, así que por la CLI no hay candidatos que mirar).
    with closing(base.escritura()) as con:
        m_cand = MetricObservation(
            metric="ebitda", label_original="EBITDA", value_raw="100", kind="currency", currency="ARS",
            scale="millones", period_end="2023-12", period_months=12, period_type="fiscal_year",
            revision=Revision(estado="pendiente", senales=["llm_propuesta_verificada"]),
            metodo_extraccion="llm", evidence=_ev(),
        )
        ext = ReportExtraction(
            report=ReportInfo(issuer_name="Emisor SA", agency="FIX SCR", report_date="2024-06-10",
                              evidence=_ev()),
            metrics=[m_cand],
        )
        doc_obj = Documento(doc_r3.ljust(64, "0"), "c0nf1g", (), (_item(0, "EBITDA 100"),), ())
        conf = {
            "metrics[0]": {"tipo_dato": "metrica", "senales": ["lecturas_unanimes"],
                           "cerrado_candidato": True, "faltantes": [], "incidencias": [], "puntaje": 0.9},
        }
        ctx_llm = {"metrics[0]": ContextoLLM("null", "metricas", "EBITDA | 100", (), version=version)}
        escribir.guardar(con, "run-siguiente", doc_r3,
                         escribir.Paquete(ext, doc_obj, conf, contextos_llm=ctx_llm))

    with closing(base.lectura()) as con:
        pend = [p for p in revision.listar_pendientes(con) if p["doc_id"] == doc_r3]
        assert len(pend) == 1 and pend[0]["motivo"] == "candidato_en_calibracion"
        assert con.execute("SELECT COUNT(*) FROM hecho WHERE doc_id = ?", (doc_r3,)).fetchone()[0] == 0
