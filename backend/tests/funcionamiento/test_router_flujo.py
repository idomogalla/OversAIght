"""Funcionamiento del router (D03, con la tabla de D07): extracción, completado, bandeja e historia."""
import json
import shutil
from contextlib import closing

import yaml
from base_falsa import doc_id as _doc_id
from base_falsa import evidencia as _ev
from base_falsa import fila_catalogo, sembrar
from base_falsa import item as _item
from completado_falso import LLMSegunPedido, config
from documentos_falsos import moodys_portada, pdf_vacio
from gt_falso import DEV, IDENTICA, evaluar
from typer.testing import CliRunner

from oversaight import base, cli, confianza, rutas
from oversaight.base import escribir, leer
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt
from oversaight.documento import Documento
from oversaight.ingesta.conversion import Conversion
from oversaight.schema import MetricObservation, ReportExtraction, ReportInfo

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
    sembrar(fila_catalogo(doc_id, cuit="30500000003"))
    shutil.copytree(CONFIG_REAL / "perfiles", repo / "config/sistema/perfiles")
    shutil.copytree(CONFIG_REAL / "agentes", repo / "config/sistema/agentes")
    for archivo in ("escalas.yaml", "secciones.yaml", "precios.yaml", "confianza.yaml"):
        shutil.copy(CONFIG_REAL / archivo, repo / f"config/sistema/{archivo}")
    (repo / "config/sistema/docling.yaml").write_text("umbral_caracteres_pagina: 50\n", encoding="utf-8")


def _extraer_y_completar(repo, monkeypatch, doc_id: str) -> None:
    _preparar_repo(repo, doc_id)
    monkeypatch.setattr(cli, "convertir", lambda pdf, _: Conversion(moodys_portada(), (), "cpu", "falso", ()))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0
    _completar(monkeypatch)


def _completar(monkeypatch) -> None:
    falso = LLMSegunPedido(respuestas=RESPUESTAS)
    ctx = Contexto(config(espera_s=0), cargar_prompt(), lambda _: falso, cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: ctx)
    res_comp = CliRunner().invoke(cli.app, ["completar", "--all"])
    assert res_comp.exit_code == 0, res_comp.output


def _bandeja(doc_id: str) -> list[tuple]:
    with closing(base.lectura()) as con:
        return sorted(tuple(f) for f in con.execute(
            "SELECT tipo_dato, ruta, motivo, metodo_extraccion FROM v_bandeja WHERE doc_id = ?", (doc_id,)))


def test_criterio_8_extraer_completar_y_leer_la_historia_de_una_metrica(repo, monkeypatch):
    """Criterios 5 y 8 de D07: lo del LLM va a revisión con `llm` aunque el yaml tenga grupos, y la historia
    de una métrica que completó el LLM conserva su UUID de las reglas a la vigente."""
    doc_id = "30500000003-EMISOR-ML-20240410"
    _extraer_y_completar(repo, monkeypatch, doc_id)

    corrida_comp = max(rutas.carpeta_corridas().glob("*-completado-*"), key=lambda c: c.stat().st_mtime_ns)
    salida_router = json.loads((corrida_comp / f"router/{doc_id}.json").read_text(encoding="utf-8"))
    assert salida_router["conteos"]["por_motivo"]["llm"] >= 2
    eventos = [
        json.loads(line) for line in (corrida_comp / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    ev_fin = next(e for e in eventos if e["etapa"] == "completado" and e["evento"] == "fin")
    assert "router_decisiones" in ev_fin and "router_motivos" in ev_fin
    # La salida del router y la bandeja dicen lo mismo.
    bandeja = _bandeja(doc_id)
    assert sorted((d["tipo_dato"], d["ruta"], d["motivo"]) for d in salida_router["datos"]
                  if d["decision"] != "aprobar") == [fila[:3] for fila in bandeja]
    del_llm = [fila for fila in bandeja if fila[3] == "llm"]
    assert del_llm and {motivo for _, _, motivo, _ in del_llm} <= {"llm", "llm_agotado"}
    assert ("factor", "factors+", "llm") in {(t, r[:8], m) for t, r, m, _ in del_llm}

    with closing(base.lectura()) as con:
        assert leer.hechos_de(con, doc_id)  # las lecturas limpias de las reglas, aprobadas
        [completada] = con.execute(
            """SELECT metrica_id FROM metrica WHERE doc_id = ? AND etapa = 'llm' AND ruta LIKE 'metrics[%'
               LIMIT 1""", (doc_id,)).fetchall()
        historia = leer.historia(con, "metrica", completada[0])
    assert [v["etapa"] for v in historia] == ["reglas", "ruteo", "llm", "ruteo"]
    assert [v["version"] for v in historia] == [1, 2, 3, 4]
    assert len({(v["metrica_id"], v["ruta"], v["pagina"], v["cita"]) for v in historia}) == 1
    assert (historia[-1]["ruteo"], historia[-1]["motivo"]) == ("revisar", "llm")

    # Con un grupo `autonomous` en el yaml, el router no lo consulta: lo del LLM sigue en revisión.
    rutas.config_autonomia().write_text(yaml.safe_dump({"grupos": {
        "Moody's Local AR · factor · null": {
            "modo": "autonomous", "version": "x",
            "linea_base": {"pedidos_grupo": 1.0, "cerrados_candidatos": 1.0, "difiere_reglas_llm": 0.0,
                           "lecturas_no_unanimes": 0.0, "llm_agotado": 0.0}}}}), encoding="utf-8")
    _completar(monkeypatch)
    assert _bandeja(doc_id) == bandeja

    # Evaluar en dev: la tabla por grupo incluye cota y si habilitaría.
    evaluar(repo, {DEV: IDENTICA}, split="dev", confianza={DEV: {
        "metrics[0]": {"tipo_dato": "metrica", "senales": ["clave_completa"], "cerrado_candidato": True,
                       "puntaje": 0.9},
    }})
    reporte = (repo / "runs/corrida-de-prueba/evaluacion/reporte.md").read_text(encoding="utf-8")
    assert "Cota 95 %" in reporte and "Habilitaría" in reporte


def test_un_dato_bloqueado_va_a_la_bandeja_y_no_a_las_lecturas(repo):
    doc_bloq = _doc_id("2023-03-15")
    _preparar_repo(repo, doc_bloq)
    ext_bloq = ReportExtraction(
        report=ReportInfo(issuer_name="Emisor", agency="FIX SCR", report_date="2023-03-15",
                          evidence=_ev(1, "Portada")),
        metrics=[MetricObservation(
            metric="ebitda", label_original="EBITDA", value_raw="999", kind="currency",
            currency="ARS", scale="millones", period_end="2023-12", period_months=12,
            period_type="fiscal_year", metodo_extraccion="regla", evidence=_ev(1, "cita ausente"),
        )],
    )
    doc_obj = Documento(doc_bloq.ljust(64, "0"), "c0nf1g", (), (_item(0, "Portada real del informe."),), ())
    conf_b = confianza.serializar(confianza.evaluar_informe(ext_bloq, doc_obj))
    with closing(base.escritura()) as con:
        escribir.guardar(con, "run-bloq", doc_bloq, escribir.Paquete(ext_bloq, doc_obj, conf_b))
        assert leer.hechos_de(con, doc_bloq) == []
    assert _bandeja(doc_bloq) == [("metrica", "metrics[0]", "bloqueado", "regla")]
