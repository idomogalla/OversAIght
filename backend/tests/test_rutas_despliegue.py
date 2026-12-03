"""El deploy del servidor: el servicio `catalogo` migra la base antes de la web (D0l) y, desde D0o, el deploy
actualiza el código y nunca los datos (criterio 4 de D0o)."""
import runpy
import subprocess
import sys
from contextlib import closing
from shutil import copyfile

import pytest
import yaml
from test_repo_rules import ROOT

from oversaight import base, registro, rutas

DEPLOY = ROOT / "deploy"


@pytest.mark.parametrize("referencia", ["rama", "empaquetada", "desacoplada", "argumento"])
def test_la_imagen_conserva_el_commit_sin_git_en_ejecucion(tmp_path, monkeypatch, referencia):
    clon, imagen = tmp_path / "clon", tmp_path / "imagen"
    (clon / "deploy").mkdir(parents=True)
    imagen.mkdir()
    script = clon / "deploy/commit_imagen.py"
    copyfile(DEPLOY / script.name, script)
    git = ["git", "-C", str(clon)]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    identidad = ["-c", "user.name=Prueba", "-c", "user.email=prueba@localhost", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, *identidad, "commit", "-q", "--allow-empty", "-m", "prueba"], check=True)
    esperado = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    monkeypatch.delenv("OVERSAIGHT_COMMIT", raising=False)
    if referencia == "empaquetada":
        subprocess.run([*git, "pack-refs", "--all"], check=True)
    elif referencia == "desacoplada":
        subprocess.run([*git, "checkout", "-q", "--detach"], check=True)
    elif referencia == "argumento":
        (clon / ".git").rename(clon / "git-fuera-del-contexto")
        monkeypatch.setenv("OVERSAIGHT_COMMIT", esperado)
    with (imagen / "COMMIT_IMAGEN").open("w", encoding="utf-8") as destino:
        subprocess.run([sys.executable, str(script)], stdout=destino, check=True)
    monkeypatch.delenv("OVERSAIGHT_COMMIT", raising=False)
    monkeypatch.setattr(rutas, "RAIZ", imagen)
    assert registro.commit() == esperado
    if referencia == "rama":
        monkeypatch.setenv("OVERSAIGHT_COMMIT", "0" * len(esperado))
        rechazo = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
        assert rechazo.returncode != 0 and "no coincide" in rechazo.stderr


def test_el_deploy_no_reextrae_ni_tiene_las_listas_de_rutas():
    script = (DEPLOY / "desplegar.sh").read_text(encoding="utf-8")
    assert "extraer" not in script, "desplegar.sh no reextrae: reextraer es manual (deploy/README.md)"
    assert not list(DEPLOY.glob("rutas-*.txt")), "las listas de rutas de deploy/ se borraron en D0o"


def test_cada_copy_del_dockerfile_esta_en_el_contexto():
    """`.dockerignore` deja afuera todo lo que no habilita: un `COPY` sin su `!` rompe el build en el
    servidor, y el CI no construye la imagen (pasó con `.streamlit`, en la carga de 09e)."""
    habilitados = {linea[1:].removesuffix("/**") for linea in
                   (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines() if linea.startswith("!")}
    for linea in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines():
        partes = linea.split()
        if partes[:1] == ["COPY"] and not partes[1].startswith("--from"):
            for origen in partes[1:-1]:
                assert origen in habilitados, f"agregá !{origen} (o !{origen}/**) a .dockerignore"


def test_los_contenedores_usan_la_hora_de_argentina():
    """Sin `TZ`, el contenedor corre en UTC y las horas sin zona (corridas, respaldos, la sesión de la web)
    quedan 3 h adelantadas respecto de la carga hecha en la PC."""
    servicios = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]
    zonas = {servicios[nombre]["environment"]["TZ"] for nombre in ("catalogo", "ui", "tareas")}
    assert zonas == {"<-03>3"}
    if sys.platform != "win32":  # el formato POSIX lo interpreta la libc de Linux, sin archivos de zona
        codigo = "from datetime import datetime; print(datetime.now().astimezone().utcoffset())"
        salida = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, check=True,
                                env={"TZ": zonas.pop()}).stdout.strip()
        assert salida == "-1 day, 21:00:00"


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
        assert base.version(con) == max(int(m.name[:4]) for m in base.MIGRACIONES.glob("[0-9]*.sql"))
        assert con.execute("SELECT doc_id FROM catalogo").fetchone()[0] == "ejemplo"


def test_d08a_criterio_6_la_web_escribe_en_data_y_recibe_la_clave_del_llm():
    ui = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]["ui"]
    [data] = [v for v in ui["volumes"] if "/data:/app/data" in v]
    assert not data.endswith(":ro"), "el flujo en vivo descarga y escribe en data/"
    assert ui["environment"]["OPENROUTER_API_KEY"] == "${OPENROUTER_API_KEY:-}"
