"""Test de funcionamiento de D02 (criterio 8): extraer -> completar -> cargar -> evaluar con confianza."""
import json
import shutil
from contextlib import closing

from completado_falso import LLMSegunPedido, config
from documentos_falsos import moodys_portada, pdf_vacio
from typer.testing import CliRunner

from oversaight import base, cli, rutas
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt
from oversaight.ingesta.conversion import Conversion

CONFIG_REAL = rutas.RAIZ / "config/sistema"
PERIODO = {"periodo": "31/12/23 12 Meses", "cierre": "2023-12", "meses": 12, "tipo_periodo": "fiscal_year"}
DEUDA = {
    "metrica": "deuda_neta_ebitda", "rotulo": "Deuda Total/EBITDA", **PERIODO,
    "valor": "0,8x", "escala": None, "moneda": None, "cita": "Deuda Total/EBITDA | 0,8x",
}
RESPUESTAS = {
    "metricas": lambda _: {"valores": [DEUDA]},
    "atributos": lambda _: {"atributos": []},
    "notas": lambda _: {"notas": []},
    "informe": lambda _: {"emisor": None, "cita_emisor": None, "fecha": None, "cita_fecha": None},
    "factores": lambda _: {"factores": [{
        "tipo": "rating_driver", "categoria": "posicion_competitiva", "polaridad": "positive",
        "enunciado": "Posición competitiva sólida",
        "cita": "La calificación refleja la posición competitiva de la compañía",
    }]},
}


def test_criterio_8_funcionamiento_confianza_punta_a_punta(repo, monkeypatch):
    doc_id = "30500000003-EMISOR-ML-20240410"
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

    monkeypatch.setattr(cli, "convertir", lambda pdf, _: Conversion(moodys_portada(), (), "cpu", "falso", ()))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert CliRunner().invoke(cli.app, ["ingestar", "--all"]).exit_code == 0
    assert CliRunner().invoke(cli.app, ["extraer", "--all"]).exit_code == 0

    corrida_ext = max(rutas.carpeta_corridas().glob("*-extraccion-*"), key=lambda c: c.stat().st_mtime_ns)
    conf_ext = json.loads((corrida_ext / f"confianza/{doc_id}.json").read_text(encoding="utf-8"))
    assert conf_ext["datos"]
    assert any("alias_exacto" in d["senales"] for d in conf_ext["datos"].values())

    falso = LLMSegunPedido(respuestas=RESPUESTAS)
    ctx = Contexto(config(espera_s=0), cargar_prompt(), lambda _: falso, cargar_prompt(PROMPT_FACTORES))
    monkeypatch.setattr(cli.completado, "contexto", lambda: ctx)
    assert CliRunner().invoke(cli.app, ["completar", "--all"]).exit_code == 0

    corrida_comp = max(rutas.carpeta_corridas().glob("*-completado-*"), key=lambda c: c.stat().st_mtime_ns)
    conf_comp = json.loads((corrida_comp / f"confianza/{doc_id}.json").read_text(encoding="utf-8"))
    factores_conf = [d for r, d in conf_comp["datos"].items() if r.startswith("factors[")]
    assert len(factores_conf) == 1
    assert "lecturas_unanimes" in factores_conf[0]["senales"]
    assert factores_conf[0]["cerrado_candidato"] is True
    assert 0.0 <= factores_conf[0]["puntaje"] <= 1.0

    with closing(base.lectura()) as con:
        fila = con.execute(
            "SELECT confianza, cerrado_candidato, puntaje FROM pendiente WHERE tipo_dato = 'factor'",
        ).fetchone()
        assert fila is not None
        assert "lecturas_unanimes" in json.loads(fila["confianza"])["senales"]
        assert fila["cerrado_candidato"] == 1
        assert 0.0 <= fila["puntaje"] <= 1.0
