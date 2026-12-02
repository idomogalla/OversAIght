"""El deploy del servidor: el servicio `catalogo` migra la base antes de la web (D0l) y, desde D0n, el deploy
actualiza el código y nunca los datos (criterio 4 de D0n)."""
import runpy
from contextlib import closing

import pytest
import yaml
from test_repo_rules import ROOT

from oversaight import base

DEPLOY = ROOT / "deploy"


def test_el_deploy_no_reextrae_ni_tiene_las_listas_de_rutas():
    script = (DEPLOY / "desplegar.sh").read_text(encoding="utf-8")
    assert "extraer" not in script, "desplegar.sh no reextrae: reextraer es manual (deploy/README.md)"
    assert not list(DEPLOY.glob("rutas-*.txt")), "las listas de rutas de deploy/ se borraron en D0n"


def test_deploy_prepara_catalogo_antes_de_arrancar_ui(repo):
    servicios = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]
    assert servicios["ui"]["depends_on"]["catalogo"]["condition"] == "service_completed_successfully"
    for nombre in ("ui", "tareas"):
        assert servicios[nombre]["environment"]["OVERSAIGHT_ENTORNO"] == "produccion"
    script = DEPLOY / servicios["catalogo"]["command"][-1].rsplit("/", 1)[1]
    with closing(base.escritura()) as con:
        base.migrar(con, hasta=14)
    corpus = repo / "data/corpus"
    corpus.mkdir(parents=True)
    (corpus / "manifest.csv").write_text(
        "doc_id,file_name,sha256,issuer,cuit,agency,report_date,split,source\n"
        "ejemplo,informe.pdf,abc,,,,,invalido,\n", encoding="utf-8")
    (corpus / "cnv_salteadas.csv").write_text("url,motivo,fecha\n", encoding="utf-8")
    with pytest.raises(SystemExit) as fallo:
        runpy.run_path(str(script), run_name="__main__")
    assert fallo.value.code == 1
    manifest = corpus / "manifest.csv"
    corregido = manifest.read_text(encoding="utf-8").replace("invalido", "produccion")
    manifest.write_text(corregido, encoding="utf-8")
    runpy.run_path(str(script), run_name="__main__")
    (corpus / "manifest.csv").unlink()
    runpy.run_path(str(script), run_name="__main__")
    with closing(base.lectura()) as con:
        assert base.version(con) == base.VERSION_METRICAS
        assert con.execute("SELECT doc_id FROM catalogo").fetchone()[0] == "ejemplo"
