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
    if partes[0] == "reports":
        return not (len(partes) == 4 and partes[1] == "experimentos" and partes[-1] == "README.md")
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


def _tabla_arquitectura(texto, titulo, encabezado):
    secciones = re.split(r"^## ", texto, flags=re.MULTILINE)
    seccion = next((s for s in secciones if s and s.splitlines()[0] == titulo), None)
    assert seccion is not None, f"ARCHITECTURE.md: restaurá la sección {titulo}"
    filas = [
        [celda.strip() for celda in linea.strip().strip("|").split("|")]
        for linea in seccion.splitlines() if linea.startswith("|")
    ]
    assert len(filas) >= 2 and filas[0] == encabezado, (
        f"ARCHITECTURE.md: restaurá las columnas {encabezado} de {titulo}"
    )
    assert all(re.fullmatch(r":?-+:?", celda) for celda in filas[1]), (
        f"ARCHITECTURE.md: corregí el separador de la tabla {titulo}"
    )
    assert all(len(fila) == len(encabezado) and all(fila) for fila in filas[2:]), (
        f"ARCHITECTURE.md: completá las filas de {titulo}"
    )
    return filas[2:]


def _capas_documentadas(texto, modulos):
    capas = {}
    for capa, modulo, _ in _tabla_arquitectura(texto, "Módulos", ["Capa", "Módulo", "Responsabilidad"]):
        assert re.fullmatch(r"[0-7]", capa), f"Capa inválida para {modulo}: usá un número de 0 a 7"
        modulo = modulo.strip("`")
        assert modulo not in capas, f"Módulo duplicado: {modulo}; dejá una sola capa en ARCHITECTURE.md"
        capas[modulo] = int(capa)
    faltantes, sobrantes = modulos - capas.keys(), capas.keys() - modulos
    assert not faltantes and not sobrantes, (
        "Corregí la cobertura de ARCHITECTURE.md: "
        f"sin capa={sorted(faltantes)}, inexistentes={sorted(sobrantes)}"
    )
    excepciones = set()
    for origen, destino, _ in _tabla_arquitectura(texto, "Excepciones", ["Origen", "Destino", "Motivo"]):
        pareja = (origen.strip("`"), destino.strip("`"))
        assert pareja not in excepciones, f"Excepción duplicada: {pareja}; eliminá la repetición"
        assert all(modulo in capas for modulo in pareja), (
            f"Excepción con módulo inexistente: {pareja}; corregí ARCHITECTURE.md"
        )
        assert capas[pareja[0]] < capas[pareja[1]], (
            f"Excepción innecesaria: {pareja}; retirala de ARCHITECTURE.md"
        )
        excepciones.add(pareja)
    return capas, excepciones


def _importaciones_internas(texto, modulo, modulos):
    """Resuelve módulos y símbolos sin ejecutar código, también dentro de funciones."""
    nombres = {
        "oversaight_agent" + ("." + nombre if nombre else ""): original
        for original in modulos
        for nombre in [original.removesuffix(".__init__") if original != "__init__" else ""]
    }
    paquete = "oversaight_agent"
    partes = modulo.split(".")[:-1]
    if partes:
        paquete += "." + ".".join(partes)
    for nodo in ast.walk(ast.parse(texto)):
        destinos = set()
        if isinstance(nodo, ast.Import):
            destinos.update(alias.name for alias in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            if nodo.level:
                base = paquete.split(".")
                assert nodo.level <= len(base), f"{modulo}:{nodo.lineno}: corregí la importación relativa"
                base = base[:len(base) - nodo.level + 1]
                nombre = ".".join(base + ([nodo.module] if nodo.module else []))
            else:
                nombre = nodo.module or ""
            destinos.add(nombre)
            destinos.update(f"{nombre}.{alias.name}" for alias in nodo.names
                            if f"{nombre}.{alias.name}" in nombres)
        for destino in sorted(destinos):
            if destino == "oversaight_agent" or destino.startswith("oversaight_agent."):
                assert destino in nombres, (
                    f"{modulo}:{nodo.lineno}: módulo interno inexistente {destino}; corregí la importación"
                )
                yield nombres[destino], nodo.lineno


def _comprobar_capas(fuentes, texto):
    capas, excepciones = _capas_documentadas(texto, set(fuentes))
    utilizadas, errores = set(), []
    for origen, ruta in fuentes.items():
        for destino, linea in _importaciones_internas(ruta.read_text(encoding="utf-8"), origen, fuentes):
            if capas[destino] <= capas[origen]:
                continue
            if (origen, destino) in excepciones:
                utilizadas.add((origen, destino))
            else:
                errores.append(
                    f"{ruta}:{linea}: {origen} (capa {capas[origen]}) importa "
                    f"{destino} (capa {capas[destino]}); usá una capa anterior o documentá "
                    "la excepción con su motivo en ARCHITECTURE.md"
                )
    assert not errores, "Importaciones contra las capas:\n" + "\n".join(errores)
    assert utilizadas == excepciones, (
        f"Excepciones obsoletas: {sorted(excepciones - utilizadas)}; retiralas de ARCHITECTURE.md"
    )


def test_capas_arquitectura():
    documento = ROOT / "ARCHITECTURE.md"
    assert documento.is_file(), "Falta ARCHITECTURE.md: restaurá el mapa de capas y excepciones"
    fuentes = {".".join(ruta.relative_to(SRC).with_suffix("").parts): ruta for ruta in _fuentes()}
    _comprobar_capas(fuentes, documento.read_text(encoding="utf-8"))


@pytest.mark.parametrize("texto,modulo,esperados", [
    ("import oversaight_agent.store as historial", "agent", {"store"}),
    ("from oversaight_agent.store import Store as Historial", "agent", {"store"}),
    ("from oversaight_agent import store as historial", "agent", {"__init__", "store"}),
    ("from .store import Store", "agent", {"store"}),
    ("from . import store", "agent", {"__init__", "store"}),
    ("from .. import store", "evaluation.score", {"__init__", "store"}),
    ("from ..store import Store", "evaluation.__init__", {"store"}),
    ("from . import score", "evaluation.__init__", {"evaluation.__init__", "evaluation.score"}),
    ("from oversaight_agent.evaluation import score", "agent", {"evaluation.__init__", "evaluation.score"}),
    ("def consulta():\n    from .store import Store", "agent", {"store"}),
    ("from .store import *", "agent", {"store"}),
    ('texto = "import oversaight_agent.store"\n# from .store import Store\nimport pathlib', "agent", set()),
])
def test_resolucion_importaciones_capas(texto, modulo, esperados):
    modulos = {"__init__", "agent", "store", "evaluation.__init__", "evaluation.score"}
    resultados = list(_importaciones_internas(texto, modulo, modulos))
    assert {destino for destino, _ in resultados} == esperados
    assert all(linea == (2 if texto.startswith("def ") else 1) for _, linea in resultados)


def _mapa_sintetico(filas="", excepciones=""):
    return (
        "## Módulos\n| Capa | Módulo | Responsabilidad |\n|---|---|---|\n"
        "| 0 | `__init__` | Exportaciones |\n"
        "| 3 | `agent` | Extrae |\n| 5 | `store` | Persiste |\n" + filas
        + "## Excepciones\n| Origen | Destino | Motivo |\n|---|---|---|\n" + excepciones
    )


@pytest.mark.parametrize("filas,excepciones,modulos,mensaje", [
    ("", "", {"__init__", "agent", "store", "nuevo"}, "sin capa=.*nuevo"),
    ("", "", {"__init__", "agent"}, "inexistentes=.*store"),
    ("| 4 | `agent` | Repetido |\n", "", {"__init__", "agent", "store"}, "Módulo duplicado"),
    ("| 8 | `nuevo` | Inválido |\n", "", {"__init__", "agent", "store", "nuevo"}, "Capa inválida"),
    ("", "| `agent` | `ausente` | Error |\n", {"__init__", "agent", "store"}, "módulo inexistente"),
    ("", "| `store` | `agent` | Error |\n", {"__init__", "agent", "store"}, "Excepción innecesaria"),
    ("", "| `agent` | `agent` | Error |\n", {"__init__", "agent", "store"}, "Excepción innecesaria"),
    ("", "| `agent` | `store` | Uno |\n| `agent` | `store` | Dos |\n",
     {"__init__", "agent", "store"}, "Excepción duplicada"),
])
def test_mapa_capas_invalido(filas, excepciones, modulos, mensaje):
    with pytest.raises(AssertionError, match=mensaje):
        _capas_documentadas(_mapa_sintetico(filas, excepciones), modulos)


def test_control_capas_en_fuentes_temporales(tmp_path):
    fuentes = {nombre: tmp_path / f"{nombre}.py" for nombre in ["__init__", "agent", "store"]}
    for ruta in fuentes.values():
        ruta.write_text("", encoding="utf-8")
    fuentes["store"].write_text("from oversaight_agent.agent import extraer", encoding="utf-8")
    _comprobar_capas(fuentes, _mapa_sintetico())  # Capa anterior.
    fuentes["agent"].write_text("from .agent import extraer", encoding="utf-8")
    _comprobar_capas(fuentes, _mapa_sintetico())  # Misma capa.
    fuentes["agent"].write_text("def consulta():\n    from .store import Store", encoding="utf-8")
    with pytest.raises(AssertionError, match=r"agent.py:2: agent \(capa 3\).*store \(capa 5\)"):
        _comprobar_capas(fuentes, _mapa_sintetico())
    mapa = _mapa_sintetico(excepciones="| `agent` | `store` | Consulta historial |\n")
    _comprobar_capas(fuentes, mapa)
    fuentes["agent"].write_text("", encoding="utf-8")
    with pytest.raises(AssertionError, match="Excepciones obsoletas"):
        _comprobar_capas(fuentes, mapa)


def test_importacion_interna_inexistente():
    with pytest.raises(AssertionError, match="módulo interno inexistente"):
        list(_importaciones_internas("from .ausente import dato", "agent", {"agent"}))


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
    ("reports/evaluacion.md", True), ("reports/e1_ingesta.md", True),
    ("reports/experimentos/README.md", True),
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
