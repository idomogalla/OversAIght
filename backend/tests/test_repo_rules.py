"""Reglas del repositorio: inspección estática, sin red ni modificaciones."""

import ast
import csv
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend/src/oversaight_agent"
MANIFEST = ROOT / "data/corpus/manifest.csv"
CUIT = re.compile(r"(?<![0-9])[0-9]{11}(?![0-9])")


def _fuentes():
    assert SRC.is_dir(), f"Falta {SRC}: restaurá el paquete antes de ejecutar las reglas"
    return sorted(SRC.rglob("*.py"))


def _importa_openai(texto):
    for nodo in ast.walk(ast.parse(texto)):
        if isinstance(nodo, ast.Import):
            nombres = [alias.name for alias in nodo.names]
        elif isinstance(nodo, ast.ImportFrom) and not nodo.level:
            nombres = [nodo.module or ""]
        else:
            continue
        if any(nombre.split(".")[0] == "openai" for nombre in nombres):
            yield nodo.lineno


def test_solo_llm_importa_openai():
    errores = [
        f"{ruta.relative_to(ROOT)}:{linea}: las llamadas al modelo van por llm.py"
        for ruta in _fuentes() if ruta != SRC / "llm.py"
        for linea in _importa_openai(ruta.read_text(encoding="utf-8"))
    ]
    assert not errores, "Importaciones de openai prohibidas:\n" + "\n".join(errores)


def test_solo_evaluation_menciona_ground_truth():
    errores = [
        f"{ruta.relative_to(ROOT)}:{numero}: mové la referencia a evaluation/ o scripts/"
        for ruta in _fuentes() if ruta.relative_to(SRC).parts[0] != "evaluation"
        for numero, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1)
        if "ground_truth" in linea
    ]
    assert not errores, "Menciones de ground_truth prohibidas:\n" + "\n".join(errores)


def test_sin_cuit_concretos():
    errores = [
        f"{ruta.relative_to(ROOT)}:{numero}: reemplazá el CUIT por configuración o fixtures"
        for ruta in _fuentes()
        for numero, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1)
        if CUIT.search(linea)
    ]
    assert not errores, "CUIT concretos en el paquete:\n" + "\n".join(errores)


def _doc_ids(manifiesto):
    if not manifiesto.is_file():
        pytest.skip("Falta data/corpus/manifest.csv local: solo se saltea el control de doc_id")
    with manifiesto.open(encoding="utf-8", newline="") as archivo:
        lector = csv.DictReader(archivo)
        assert lector.fieldnames and "doc_id" in lector.fieldnames, (
            "El manifiesto no tiene columna doc_id: restaurá el encabezado del CSV"
        )
        return {fila["doc_id"].strip() for fila in lector if fila.get("doc_id", "").strip()}


def test_sin_doc_ids_concretos():
    identificadores = _doc_ids(MANIFEST)
    errores = [
        f"{ruta.relative_to(ROOT)}:{numero}: mové el doc_id a configuración o fixtures"
        for ruta in _fuentes()
        for numero, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1)
        if any(identificador in linea for identificador in identificadores)
    ]
    assert not errores, "Identificadores del corpus en el paquete:\n" + "\n".join(errores)


def _ruta_prohibida(nombre):
    ruta = Path(nombre)
    partes = ruta.parts
    if ruta.suffix.lower() in {".pdf", ".sqlite"} or ruta.name.lower() == ".env":
        return True
    if any(parte in {".conversation", ".agents", ".replit"} for parte in partes):
        return True
    if partes[0] in {"data", "runs", "artifacts"}:
        return True
    if partes[:2] in {("reports", "tablas"), ("reports", "figs")}:
        return True
    if partes[:2] == ("reports", "experimentos"):
        return len(partes) != 4 or partes[-1] != "README.md"
    return False


def test_archivos_versionados():
    resultado = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=False,
    )
    assert resultado.returncode == 0, "No se pudo consultar Git: ejecutá los tests en un checkout con git"
    nombres = resultado.stdout.decode("utf-8").split("\0")
    errores = [nombre for nombre in nombres if nombre and _ruta_prohibida(nombre)]
    assert not errores, (
        "Archivos prohibidos versionados: retiralos con git rm --cached (directorios: -r), "
        "conservá las copias locales y mantené .gitignore:\n" + "\n".join(errores)
    )


def _dependencias(datos):
    proyecto = datos.get("project", {})
    yield from proyecto.get("dependencies", [])
    for grupo in proyecto.get("optional-dependencies", {}).values():
        yield from grupo
    for grupo in datos.get("dependency-groups", {}).values():
        yield from (entrada for entrada in grupo if isinstance(entrada, str))
    yield from datos.get("build-system", {}).get("requires", [])


def _tiene_cota(dependencia):
    requisito = dependencia.split(";", 1)[0]
    if "@" in requisito:
        return False
    return bool(re.search(r"(?:===|==|~=|>=|<=|(?<!!)[<>])\s*[0-9]", requisito))


def test_dependencias_con_version():
    datos = tomllib.loads((ROOT / "backend/pyproject.toml").read_text(encoding="utf-8"))
    errores = [dependencia for dependencia in _dependencias(datos) if not _tiene_cota(dependencia)]
    assert not errores, (
        "Dependencias sin cota: agregá una versión con uv add --project backend "
        "(desarrollo: --dev; construcción: editá build-system.requires): " + repr(errores)
    )


@pytest.mark.skip(reason="Pendiente A13: definir capas y completar su comprobación")
def test_capas_arquitectura():
    """A13 debe reemplazar este marcador por la comprobación real de importaciones."""


@pytest.mark.parametrize("texto", [
    "import openai", "import openai.types as tipos", "from openai import OpenAI",
    "def modelo():\n    from openai.types import chat",
])
def test_detector_importaciones(texto):
    assert list(_importa_openai(texto))


def test_detector_importaciones_no_confunde_texto():
    assert not list(_importa_openai('mensaje = "import openai"\nfrom .openai import ejemplo'))


def test_detector_cuit_junto_a_guion_bajo():
    assert CUIT.search("30123456789_fecha.pdf")
    assert not CUIT.search("123456789012")


def test_manifiesto_opcional(tmp_path):
    with pytest.raises(pytest.skip.Exception, match="solo se saltea"):
        _doc_ids(tmp_path / "ausente.csv")
    assert CUIT.search("30123456789_fecha.pdf")
    manifiesto = tmp_path / "manifest.csv"
    manifiesto.write_text('doc_id,issuer\ninforme_sintetico,"Emisor, SA"\n', encoding="utf-8")
    assert _doc_ids(manifiesto) == {"informe_sintetico"}


@pytest.mark.parametrize("ruta,prohibida", [
    ("data/corpus/manifest.csv", True), ("informe.PDF", True), ("backend/.env", True),
    ("base.sqlite", True), (".agents/agente.md", True), (".replit", True),
    ("runs/salida.json", True), ("artifacts/texto.txt", True), ("reports/figs/a.png", True),
    ("reports/experimentos/exp/README.md", False),
    ("reports/experimentos/exp/detalle.md", True), ("backend/uv.lock", False),
])
def test_detector_rutas(ruta, prohibida):
    assert _ruta_prohibida(ruta) is prohibida


@pytest.mark.parametrize("dependencia,acotada", [
    ("paquete>=1", True), ("paquete[extra]~=2.1; python_version >= '3.13'", True),
    ("paquete<3", True), ("paquete", False), ("paquete!=1", False),
    ("paquete; python_version >= '3.13'", False), ("paquete @ https://ejemplo.org/a", False),
])
def test_detector_cotas(dependencia, acotada):
    assert _tiene_cota(dependencia) is acotada


def test_rutas_cli_conservadas(tmp_path):
    from oversaight_agent import cli

    argumentos = cli.build_parser().parse_args(["score", "corrida"])
    assert argumentos.gt == cli.ROOT / "data/ground_truth/reports"
    assert argumentos.review_log == cli.ROOT / "data/ground_truth/review_log.csv"
    argumentos = cli.build_parser().parse_args([
        "score", "corrida", "--gt", str(tmp_path / "gt"),
        "--review-log", str(tmp_path / "revision.csv"),
    ])
    assert argumentos.gt == tmp_path / "gt"
    assert argumentos.review_log == tmp_path / "revision.csv"


def test_infracciones_en_fuentes_temporales(tmp_path, monkeypatch):
    monkeypatch.setitem(globals(), "ROOT", tmp_path)
    monkeypatch.setitem(globals(), "SRC", tmp_path)
    manifiesto = tmp_path / "manifest.csv"
    manifiesto.write_text("doc_id\ninforme_sintetico\n", encoding="utf-8")
    monkeypatch.setitem(globals(), "MANIFEST", manifiesto)
    router = tmp_path / "router.py"
    router.write_text(
        'import openai\n# ground_truth\n# 30123456789_fecha.pdf\n# informe_sintetico\n',
        encoding="utf-8",
    )
    for comprobar, mensaje in [
        (test_solo_llm_importa_openai, "llm.py"),
        (test_solo_evaluation_menciona_ground_truth, "evaluation/"),
        (test_sin_cuit_concretos, "fixtures"),
        (test_sin_doc_ids_concretos, "fixtures"),
    ]:
        with pytest.raises(AssertionError, match=mensaje):
            comprobar()
    router.unlink()
    evaluacion = tmp_path / "evaluation"
    evaluacion.mkdir()
    (evaluacion / "dataset.py").write_text("# ground_truth\n", encoding="utf-8")
    test_solo_evaluation_menciona_ground_truth()
