"""Reglas del repositorio: inspección estática, sin red ni modificaciones.

Cada regla es una función que recibe una carpeta y devuelve sus errores: los tests la aplican a los dos
paquetes y, con archivos malos y buenos en `tmp_path`, comprueban que la regla detecta lo que dice.
"""

import ast
import csv
import io
import re
import subprocess
import tokenize
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENTOS = ROOT / "backend/experimentos"
SISTEMA = ROOT / "backend/src/oversaight"
PAQUETES = {
    "oversaight_experimentos": EXPERIMENTOS / "src/oversaight_experimentos",
    "oversaight": SISTEMA,
}
# Sufijo de los títulos de ARCHITECTURE.md («## Módulos · experimentos», «## Excepciones · oversaight»).
TITULOS = {"oversaight_experimentos": "experimentos", "oversaight": "oversaight"}
PYPROJECTS = [ROOT / "pyproject.toml", EXPERIMENTOS / "pyproject.toml"]
MANIFEST = ROOT / "data/corpus/manifest.csv"
CUIT = re.compile(r"(?<![0-9])[0-9]{11}(?![0-9])")
TODO = re.compile(r"\bTODO\b")
CITA_FIJA = re.compile(r"\(sin (?:evidencia|cita)", re.IGNORECASE)
TYPE_IGNORE = re.compile(r"type:\s*ignore(?:\[[^\]]*\])?(.*)")
TOPE_ARCHIVO = 250
TOPE_FUNCION = 40


def _fuentes(carpeta):
    assert carpeta.is_dir(), f"Falta {carpeta}: restaurá el paquete antes de ejecutar las reglas"
    return sorted(carpeta.rglob("*.py"))


def _nombre(ruta):
    return ruta.relative_to(ROOT) if ruta.is_relative_to(ROOT) else ruta


def _lineas(carpeta):
    for ruta in _fuentes(carpeta):
        for numero, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
            yield ruta, numero, linea


def _importados(texto):
    """(línea, módulo) de cada import absoluto, también dentro de funciones."""
    for nodo in ast.walk(ast.parse(texto)):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                yield nodo.lineno, alias.name
        elif isinstance(nodo, ast.ImportFrom) and not nodo.level:
            yield nodo.lineno, nodo.module or ""


def _es_de(modulo, paquete):
    """Nombre exacto o prefijo con punto: `oversaight_experimentos` no es parte de `oversaight`."""
    return modulo == paquete or modulo.startswith(paquete + ".")


def _comentarios(texto):
    for token in tokenize.generate_tokens(io.StringIO(texto).readline):
        if token.type == tokenize.COMMENT:
            yield token.start[0], token.string


# Reglas de los dos paquetes.

SDK_LLM = ("openai", "langchain_openai")  # los clientes del proveedor del LLM


def errores_openai(carpeta):
    return [
        f"{_nombre(ruta)}:{linea}: las llamadas al modelo van por llm.py"
        for ruta in _fuentes(carpeta) if ruta.name != "llm.py"
        for linea, modulo in _importados(ruta.read_text(encoding="utf-8"))
        if any(_es_de(modulo, sdk) for sdk in SDK_LLM)
    ]


def errores_ground_truth(carpeta, permitidas):
    """Menciones del ground truth fuera de las subcarpetas `permitidas` del paquete."""
    return [
        f"{_nombre(ruta)}:{numero}: solo {sorted(permitidas) or 'ningún módulo'} lee el ground truth"
        for ruta, numero, linea in _lineas(carpeta)
        if "ground_truth" in linea and ruta.relative_to(carpeta).parts[0] not in permitidas
    ]


def errores_cuit(carpeta):
    return [
        f"{_nombre(ruta)}:{numero}: reemplazá el CUIT por configuración o fixtures"
        for ruta, numero, linea in _lineas(carpeta) if CUIT.search(linea)
    ]


def errores_doc_ids(carpeta, identificadores):
    return [
        f"{_nombre(ruta)}:{numero}: mové el doc_id a configuración o fixtures"
        for ruta, numero, linea in _lineas(carpeta)
        if any(identificador in linea for identificador in identificadores)
    ]


def _errores_importa(rutas, paquete):
    return [
        f"{_nombre(ruta)}:{linea}: no importes {modulo}"
        for ruta in rutas
        for linea, modulo in _importados(ruta.read_text(encoding="utf-8")) if _es_de(modulo, paquete)
    ]


def errores_importa(carpeta, paquete):
    """Imports de `paquete` en los archivos de la carpeta."""
    return _errores_importa(_fuentes(carpeta), paquete)


# Reglas solo del paquete del sistema.

def errores_largo_archivo(carpeta):
    errores = []
    for ruta in _fuentes(carpeta):
        lineas = len(ruta.read_text(encoding="utf-8").splitlines())
        if lineas > TOPE_ARCHIVO:
            errores.append(f"{_nombre(ruta)}: {lineas} líneas; el tope es {TOPE_ARCHIVO}: dividí el módulo")
    return errores


def _funciones(arbol):
    return [n for n in ast.walk(arbol) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]


def errores_largo_funcion(carpeta):
    return [
        f"{_nombre(ruta)}:{funcion.lineno}: {funcion.name} tiene {largo} líneas; el tope es {TOPE_FUNCION}"
        for ruta in _fuentes(carpeta)
        for funcion in _funciones(ast.parse(ruta.read_text(encoding="utf-8")))
        if (largo := funcion.end_lineno - funcion.lineno + 1) > TOPE_FUNCION
    ]


def errores_docstring(carpeta):
    errores = []
    for ruta in _fuentes(carpeta):
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        if ast.get_docstring(arbol) is None:
            errores.append(f"{_nombre(ruta)}: el módulo no tiene docstring")
        errores += [
            f"{_nombre(ruta)}:{funcion.lineno}: {funcion.name} es pública y no tiene docstring"
            for funcion in _funciones(arbol)
            if not funcion.name.startswith("_") and ast.get_docstring(funcion) is None
        ]
    return errores


def errores_except_pass(carpeta):
    return [
        f"{_nombre(ruta)}:{nodo.lineno}: un except que solo hace pass esconde el fallo"
        for ruta in _fuentes(carpeta)
        for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8")))
        if isinstance(nodo, ast.ExceptHandler) and len(nodo.body) == 1 and isinstance(nodo.body[0], ast.Pass)
    ]


def errores_type_ignore(carpeta):
    """`# type: ignore` sin un `# motivo` a continuación."""
    errores = []
    for ruta in _fuentes(carpeta):
        for linea, comentario in _comentarios(ruta.read_text(encoding="utf-8")):
            ignorado = TYPE_IGNORE.search(comentario)
            if ignorado and not re.match(r"\s*#\s*\S", ignorado.group(1)):
                errores.append(f"{_nombre(ruta)}:{linea}: escribí el motivo del type: ignore")
    return errores


def errores_todo(carpeta):
    return [
        f"{_nombre(ruta)}:{numero}: un TODO va a «Abierto» de docs/memoria.md, no al código"
        for ruta, numero, linea in _lineas(carpeta) if TODO.search(linea)
    ]


def errores_cita_fija(carpeta):
    return [
        f"{_nombre(ruta)}:{nodo.lineno}: un dato sin evidencia es null, no una cita fija"
        for ruta in _fuentes(carpeta)
        for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8")))
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) and CITA_FIJA.search(nodo.value)
    ]


def errores_import_experimentos(carpeta):
    return errores_importa(carpeta, "oversaight_experimentos")


REGLAS_SISTEMA = [
    errores_largo_archivo, errores_largo_funcion, errores_docstring, errores_except_pass,
    errores_type_ignore, errores_todo, errores_cita_fija, errores_import_experimentos,
]


# Las reglas sobre el repo.

@pytest.mark.parametrize("paquete", PAQUETES)
def test_solo_llm_importa_openai(paquete):
    errores = errores_openai(PAQUETES[paquete])
    assert not errores, "Importaciones de openai prohibidas:\n" + "\n".join(errores)


@pytest.mark.parametrize(("paquete", "permitidas"), [("oversaight_experimentos", {"evaluation"}),
                                                    ("oversaight", {"evaluacion"})])
def test_quien_lee_el_ground_truth(paquete, permitidas):
    # En experimentos también lo leen sus scripts, fuera del paquete. En el sistema, solo el evaluador.
    errores = errores_ground_truth(PAQUETES[paquete], permitidas)
    assert not errores, "Menciones de ground_truth prohibidas:\n" + "\n".join(errores)


@pytest.mark.parametrize("paquete", PAQUETES)
def test_sin_cuit_concretos(paquete):
    errores = errores_cuit(PAQUETES[paquete])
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


@pytest.mark.parametrize("paquete", PAQUETES)
def test_sin_doc_ids_concretos(paquete):
    errores = errores_doc_ids(PAQUETES[paquete], _doc_ids(MANIFEST))
    assert not errores, "Identificadores del corpus en el paquete:\n" + "\n".join(errores)


def test_reglas_del_paquete_nuevo():
    errores = [error for regla in REGLAS_SISTEMA for error in regla(SISTEMA)]
    assert not errores, "El paquete del sistema rompe sus reglas:\n" + "\n".join(errores)


def test_imports_cruzados():
    # Los dos tests de reglas importan la CLI de experimentos a propósito: cubren los dos paquetes.
    sistema = [
        ruta for ruta in sorted((ROOT / "backend/tests").rglob("*.py"))
        if ruta.name not in {"test_repo_rules.py", "test_docs.py"}
    ]
    errores = errores_importa(EXPERIMENTOS / "tests", "oversaight") + _errores_importa(
        sistema, "oversaight_experimentos",
    )
    assert not errores, "Imports cruzados entre experimentos y el sistema:\n" + "\n".join(errores)


# Cada regla detecta lo que dice: un archivo malo falla y uno bueno pasa.

def _funcion(lineas):
    """Una función de `lineas` líneas en total."""
    return 'def f():\n    """Doc."""\n' + "    x = 1\n" * (lineas - 3) + "    return x\n"


CASOS = {
    "más de 250 líneas": (errores_largo_archivo, "x = 1\n" * 251, "x = 1\n" * 250),
    "función de más de 40 líneas": (errores_largo_funcion, _funcion(41), _funcion(40)),
    "módulo sin docstring": (errores_docstring, "X = 1\n", '"""Doc."""\nX = 1\n'),
    "función pública sin docstring": (
        errores_docstring, '"""Doc."""\ndef f():\n    return 1\n',
        '"""Doc."""\ndef f():\n    """Doc."""\n    return 1\n',
    ),
    "except que solo hace pass": (
        errores_except_pass, "try:\n    x = 1\nexcept ValueError:\n    pass\n",
        "try:\n    x = 1\nexcept ValueError:\n    x = None\n",
    ),
    "type: ignore sin motivo": (
        errores_type_ignore, "x = f()  # type: ignore[arg-type]\n",
        "x = f()  # type: ignore[arg-type]  # la librería no declara el tipo\n",
    ),
    "TODO": (errores_todo, "x = 1  # TODO: revisar\n", "x = 1  # revisado\n"),
    "cita fija sin evidencia": (errores_cita_fija, 'CITA = "(sin evidencia)"\n', "CITA = None\n"),
    "import de experimentos en el sistema": (
        errores_import_experimentos, "from oversaight_experimentos.cli import main\n",
        "from oversaight.cli import main\n",
    ),
    "openai fuera de llm.py": (errores_openai, "import openai\n", "import json\n"),
    "langchain_openai fuera de llm.py": (  # criterio 10 de D0h
        errores_openai, "from langchain_openai import ChatOpenAI\n", "from langchain_core import tools\n",
    ),
    "CUIT en el paquete nuevo": (errores_cuit, 'CUIT = "30123456789"\n', 'TELEFONO = "3012345678"\n'),
}


@pytest.mark.parametrize("caso", CASOS)
def test_cada_regla_detecta_su_caso(caso, tmp_path):
    regla, malo, bueno = CASOS[caso]
    for nombre, texto in [("malo", malo), ("bueno", bueno)]:
        (tmp_path / nombre).mkdir()
        (tmp_path / nombre / "modulo.py").write_text(texto, encoding="utf-8")
    assert regla(tmp_path / "malo"), f"{caso}: la regla no detecta el archivo malo"
    assert not regla(tmp_path / "bueno"), f"{caso}: la regla marca el archivo bueno"


def test_imports_cruzados_detectan_su_caso(tmp_path):
    # Un test de experimentos no importa el sistema; `oversaight_experimentos` no cuenta como `oversaight`.
    (tmp_path / "malo").mkdir()
    (tmp_path / "malo/test_x.py").write_text("from oversaight.algo import f\n", encoding="utf-8")
    (tmp_path / "bueno").mkdir()
    (tmp_path / "bueno/test_x.py").write_text(
        "from oversaight_experimentos.cli import main\n", encoding="utf-8",
    )
    assert errores_importa(tmp_path / "malo", "oversaight")
    assert not errores_importa(tmp_path / "bueno", "oversaight")


# Archivos, dependencias, capas y CLI.

def _ruta_prohibida(nombre):
    ruta = Path(nombre)
    partes = ruta.parts
    if ruta.suffix.lower() in {".pdf", ".sqlite"} or ruta.name.lower() == ".env":
        return True
    if partes[:3] == ("data", "sistema", "ground_truth") and len(partes) == 4:
        return ruta.name not in {
            "gt_informes.csv", "gt_observaciones.csv", "gt_ratings.csv", "gt_factores.csv",
            "manifiesto_seleccion.csv", "registro_validacion.csv",
        }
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


def test_git_permite_solo_la_entrega_final_del_ground_truth_del_sistema():
    carpeta = "data/sistema/ground_truth/"
    permitidos = {
        carpeta + nombre for nombre in (
            "gt_informes.csv", "gt_observaciones.csv", "gt_ratings.csv", "gt_factores.csv",
            "manifiesto_seleccion.csv", "registro_validacion.csv",
        )
    }
    ignorados = {
        carpeta + "lectura_a.json", carpeta + "original.pdf", "data/corpus/manifest.csv",
        "data/sistema/ground_truth_trabajo/manifiesto_seleccion.csv",
        "data/experimentos/ground_truth/gt_informes.csv",
    }
    rutas = permitidos | ignorados
    resultado = subprocess.run(
        ["git", "check-ignore", "--no-index", "-z", "--stdin"], cwd=ROOT,
        input=("\0".join(sorted(rutas)) + "\0").encode("utf-8"), capture_output=True, check=True,
    )
    assert set(resultado.stdout.decode("utf-8").rstrip("\0").split("\0")) == ignorados
    assert {ruta for ruta in rutas if _ruta_prohibida(ruta)} == ignorados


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


@pytest.mark.parametrize("pyproject", PYPROJECTS, ids=lambda ruta: str(ruta.relative_to(ROOT)))
def test_dependencias_con_version(pyproject):
    datos = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    errores = [dependencia for dependencia in _dependencias(datos) if not _tiene_cota(dependencia)]
    assert not errores, (
        "Dependencias sin cota: agregá una versión con uv add "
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


def _capas_documentadas(texto, modulos, sufijo):
    capas = {}
    for capa, modulo, _ in _tabla_arquitectura(texto, f"Módulos · {sufijo}",
                                               ["Capa", "Módulo", "Responsabilidad"]):
        assert re.fullmatch(r"[0-7]", capa), f"Capa inválida para {modulo}: usá un número de 0 a 7"
        modulo = modulo.strip("`")
        assert modulo not in capas, f"Módulo duplicado: {modulo}; dejá una sola capa en ARCHITECTURE.md"
        capas[modulo] = int(capa)
    faltantes, sobrantes = modulos - capas.keys(), capas.keys() - modulos
    assert not faltantes and not sobrantes, (
        f"Corregí la cobertura de «Módulos · {sufijo}» en ARCHITECTURE.md: "
        f"sin capa={sorted(faltantes)}, inexistentes={sorted(sobrantes)}"
    )
    excepciones = set()
    for origen, destino, _ in _tabla_arquitectura(texto, f"Excepciones · {sufijo}",
                                                  ["Origen", "Destino", "Motivo"]):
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


def _importaciones_internas(texto, modulo, modulos, paquete):
    """Resuelve módulos y símbolos de `paquete` sin ejecutar código, también dentro de funciones."""
    nombres = {
        paquete + ("." + nombre if nombre else ""): original
        for original in modulos
        for nombre in [original.removesuffix(".__init__") if original != "__init__" else ""]
    }
    base_relativa = paquete
    partes = modulo.split(".")[:-1]
    if partes:
        base_relativa += "." + ".".join(partes)
    for nodo in ast.walk(ast.parse(texto)):
        destinos = set()
        if isinstance(nodo, ast.Import):
            destinos.update(alias.name for alias in nodo.names)
        elif isinstance(nodo, ast.ImportFrom):
            if nodo.level:
                base = base_relativa.split(".")
                assert nodo.level <= len(base), f"{modulo}:{nodo.lineno}: corregí la importación relativa"
                base = base[:len(base) - nodo.level + 1]
                nombre = ".".join(base + ([nodo.module] if nodo.module else []))
            else:
                nombre = nodo.module or ""
            destinos.add(nombre)
            destinos.update(f"{nombre}.{alias.name}" for alias in nodo.names
                            if f"{nombre}.{alias.name}" in nombres)
        for destino in sorted(destinos):
            if _es_de(destino, paquete):
                assert destino in nombres, (
                    f"{modulo}:{nodo.lineno}: módulo interno inexistente {destino}; corregí la importación"
                )
                yield nombres[destino], nodo.lineno


def errores_capas(carpeta, paquete, texto):
    """Imports contra las capas de la tabla del paquete en ARCHITECTURE.md."""
    fuentes = {".".join(ruta.relative_to(carpeta).with_suffix("").parts): ruta for ruta in _fuentes(carpeta)}
    capas, excepciones = _capas_documentadas(texto, set(fuentes), TITULOS[paquete])
    utilizadas, errores = set(), []
    for origen, ruta in fuentes.items():
        internas = _importaciones_internas(ruta.read_text(encoding="utf-8"), origen, fuentes, paquete)
        for destino, linea in internas:
            if capas[destino] <= capas[origen]:
                continue
            if (origen, destino) in excepciones:
                utilizadas.add((origen, destino))
            else:
                errores.append(
                    f"{_nombre(ruta)}:{linea}: {origen} (capa {capas[origen]}) importa "
                    f"{destino} (capa {capas[destino]}); usá una capa anterior o documentá "
                    "la excepción con su motivo en ARCHITECTURE.md"
                )
    errores += [
        f"Excepción obsoleta {pareja}: retirala de ARCHITECTURE.md"
        for pareja in sorted(excepciones - utilizadas)
    ]
    return errores


@pytest.mark.parametrize("paquete", PAQUETES)
def test_capas_arquitectura(paquete):
    documento = ROOT / "ARCHITECTURE.md"
    assert documento.is_file(), "Falta ARCHITECTURE.md: restaurá el mapa de capas y excepciones"
    errores = errores_capas(PAQUETES[paquete], paquete, documento.read_text(encoding="utf-8"))
    assert not errores, "Importaciones contra las capas:\n" + "\n".join(errores)


def test_rutas_cli_conservadas(tmp_path):
    """Excepción anotada: prueba la CLI de experimentos, no una regla del repo.

    Se queda acá porque protege las rutas por defecto de `oversaight-exp score`, que reproducen las fichas.
    """
    from oversaight_experimentos import cli

    argumentos = cli.analizar(["score", "corrida"])
    assert argumentos.gt == cli.ROOT / "data/experimentos/ground_truth"
    assert argumentos.review_log == cli.ROOT / "data/experimentos/ground_truth/review_log.csv"
    argumentos = cli.analizar([
        "score", "corrida", "--gt", str(tmp_path / "gt"),
        "--review-log", str(tmp_path / "revision.csv"),
    ])
    assert argumentos.gt == tmp_path / "gt"
    assert argumentos.review_log == tmp_path / "revision.csv"
