"""La documentación que lee el agente nombra rutas y comandos que existen, y lo que lee en cada sesión
(`AGENTS.md`, la memoria y el estado de las specs) no crece sin tope."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Una ruta nombrada en un documento existe si existe desde su carpeta o desde alguna de estas bases.
BASES = [
    ROOT, ROOT / "backend", ROOT / "backend/experimentos",
    ROOT / "backend/experimentos/src/oversaight_experimentos", ROOT / "backend/src/oversaight",
]
DOCS = [
    "AGENTS.md", "CLAUDE.md", "ARCHITECTURE.md", "README.md", "SPECS.md", "specs/README.md",
    "docs/memoria.md", "docs/abierto.md", "specs/CHANGELOG.md",
    "backend/experimentos/AGENTS.md", "backend/src/oversaight/AGENTS.md",
]
MEMORIA = ROOT / "docs/memoria.md"
TOPE_MEMORIA = 60
# En bytes, además de líneas: un tope por líneas se esquiva con líneas largas.
TOPE_MEMORIA_BYTES = 4096
SECCIONES_MEMORIA = ["No repetir"]
# Índices que se cargan en cada sesión: lo nuevo reemplaza texto o va a un documento enlazado.
TOPES_INDICE = {
    "AGENTS.md": 4500, "backend/experimentos/AGENTS.md": 2000, "backend/src/oversaight/AGENTS.md": 2500,
}
ESTADO_SPECS = ROOT / "specs/CHANGELOG.md"
HISTORIAL_SPECS = ROOT / "specs/historial.md"
TOPE_DESVIO = 160
# Una spec que no entra son dos. Las escritas antes del tope quedan exentas hasta cerrarse; no se suma otra,
# salvo la que decide la persona.
TOPE_SPEC_LINEAS = 150
TOPE_SPEC_CRITERIOS = 8
SPECS_EXENTAS = {
    "12b-D0m-evaluacion-monitoreo.md",
    "08-D03-router.md", "09-D07-base-datos.md",
    "09e-D0q-carga-inicial.md",  # la persona, 2026-12-03: la bitácora de la carga la pasa del tope
}

# Locales y fuera de git: en CI no están, no se comprueban.
LOCALES = {"data", "runs", "artifacts"}
# Nombradas a propósito como ausentes, prohibidas o generadas por una corrida.
AUSENTES = {
    "workflow/", ".claude/settings.local.json",
    "reports/evaluacion.md",
}
SUFIJOS = {".md", ".py", ".toml", ".yml", ".yaml", ".json", ".csv", ".lock"}
SIN_SUFIJO = {"Dockerfile"}

CODIGO = re.compile(r"`([^`\n]+)`")
ENLACE = re.compile(r"\]\(([^)#\s]+)")
SUBCOMANDO_EXP = re.compile(r"(?:run |`)oversaight-exp\s+([a-z_][a-z0-9_-]*)")
SUBCOMANDO_SISTEMA = re.compile(r"(?:run |`)oversaight\s+([a-z_][a-z0-9_-]*)")


def _es_ruta(texto):
    if re.search(r"[\s<>*…$=:|]", texto) or texto.startswith(("/", "-", "http")):
        return False
    return "/" in texto or Path(texto).suffix in SUFIJOS or texto in SIN_SUFIJO


def _existe(ruta, carpeta_doc):
    if ruta in AUSENTES or Path(ruta).parts[0] in LOCALES:
        return True
    return any((base / ruta).exists() for base in (carpeta_doc, *BASES))


def _rutas_rotas(texto, carpeta_doc):
    """Devuelve (línea, ruta) de cada ruta en código en línea o enlace relativo que no existe."""
    en_bloque = False
    for numero, linea in enumerate(texto.splitlines(), 1):
        if linea.lstrip().startswith("```"):
            en_bloque = not en_bloque
            continue
        if en_bloque:
            continue
        candidatas = [c for c in CODIGO.findall(linea) if _es_ruta(c)]
        candidatas += [e for e in ENLACE.findall(linea) if not e.startswith(("http", "mailto:"))]
        for ruta in dict.fromkeys(candidatas):
            if not _existe(ruta, carpeta_doc):
                yield numero, ruta


def _menciones(patron, texto):
    for numero, linea in enumerate(texto.splitlines(), 1):
        for nombre in patron.findall(linea):
            yield numero, nombre


def _subcomandos(app):
    from typer.main import get_command

    nombres = set(get_command(app).commands)
    assert nombres, "la CLI no define subcomandos: actualizá este test"
    return nombres


def _subcomandos_cli():
    from oversaight_experimentos import cli

    return _subcomandos(cli.app)


def _subcomandos_sistema():
    from oversaight import cli

    return _subcomandos(cli.app)


def _documentos():
    for nombre in DOCS:
        ruta = ROOT / nombre
        assert ruta.is_file(), f"Falta {nombre}: restauralo o sacalo de DOCS en backend/tests/test_docs.py"
        yield nombre, ruta, ruta.read_text(encoding="utf-8")


def test_rutas_de_la_documentacion_existen():
    errores = [
        f"{nombre}:{linea}: `{ruta}` no existe; corregí la ruta o borrá la mención"
        for nombre, archivo, texto in _documentos()
        for linea, ruta in _rutas_rotas(texto, archivo.parent)
    ]
    assert not errores, "Rutas que la documentación nombra y no existen:\n" + "\n".join(errores)


def test_subcomandos_de_la_documentacion_existen():
    validos, sistema = _subcomandos_cli(), _subcomandos_sistema()
    errores = [
        f"{nombre}:{linea}: `oversaight-exp {sub}` no existe en la CLI de experimentos ({sorted(validos)}); "
        "actualizá el texto"
        for nombre, _, texto in _documentos()
        for linea, sub in _menciones(SUBCOMANDO_EXP, texto) if sub not in validos
    ] + [
        f"{nombre}:{linea}: `oversaight {sub}` no existe en la CLI del sistema ({sorted(sistema)}); "
        "actualizá el texto"
        for nombre, _, texto in _documentos()
        for linea, sub in _menciones(SUBCOMANDO_SISTEMA, texto) if sub not in sistema
    ]
    assert not errores, "Subcomandos documentados que la CLI no tiene:\n" + "\n".join(errores)


def _comprobar_memoria(texto):
    lineas = texto.splitlines()
    assert len(texto.encode("utf-8")) <= TOPE_MEMORIA_BYTES, (
        f"docs/memoria.md pesa más de {TOPE_MEMORIA_BYTES} bytes: borrá entradas resueltas o las que ya "
        "cubre un test antes de sumar otra"
    )
    assert len(lineas) <= TOPE_MEMORIA, (
        f"docs/memoria.md tiene {len(lineas)} líneas y el tope es {TOPE_MEMORIA}: borrá entradas resueltas "
        "o las que ya cubre un test antes de sumar otra"
    )
    secciones = [linea[3:].strip() for linea in lineas if linea.startswith("## ")]
    assert secciones == SECCIONES_MEMORIA, (
        f"docs/memoria.md tiene las secciones {secciones}: dejá solo {SECCIONES_MEMORIA}, en ese orden"
    )


def test_memoria_corta_y_con_sus_secciones():
    assert MEMORIA.is_file(), "Falta docs/memoria.md: restauralo con la sección «No repetir»"
    _comprobar_memoria(MEMORIA.read_text(encoding="utf-8"))


def test_indices_de_agentes_cortos():
    errores = [
        f"{nombre} pesa {peso} bytes y el tope es {tope}: es un índice; lo nuevo reemplaza texto o va a un "
        "documento enlazado"
        for nombre, tope in TOPES_INDICE.items()
        if (peso := len((ROOT / nombre).read_bytes().replace(b"\r\n", b"\n"))) > tope  # igual con autocrlf
    ]
    assert not errores, "\n".join(errores)


def _criterios(texto):
    seccion = next((s for s in re.split(r"^## ", texto, flags=re.MULTILINE) if s.startswith("Criterios")), "")
    return len(re.findall(r"^\d+\. ", seccion, flags=re.MULTILINE))


def test_specs_cortas():
    errores = []
    for ruta in sorted((ROOT / "specs").glob("[0-9]*.md")):
        if ruta.name in SPECS_EXENTAS:
            continue
        texto = ruta.read_text(encoding="utf-8")
        lineas, criterios = len(texto.splitlines()), _criterios(texto)
        if lineas > TOPE_SPEC_LINEAS or criterios > TOPE_SPEC_CRITERIOS:
            errores.append(f"specs/{ruta.name}: {lineas} líneas y {criterios} criterios; el tope es "
                           f"{TOPE_SPEC_LINEAS} y {TOPE_SPEC_CRITERIOS}: partila en dos specs")
    assert not errores, "\n".join(errores)


def _filas_de_estado(texto):
    for linea in texto.splitlines():
        if linea.startswith("| ") and not linea.startswith(("| Orden", "|---")):
            celdas = [celda.strip() for celda in linea.strip().strip("|").split("|")]
            yield celdas[0], celdas[1], celdas[2], "|".join(celdas[4:]).strip()


def test_estado_de_las_specs_corto_y_con_su_historial():
    historial = HISTORIAL_SPECS.read_text(encoding="utf-8").splitlines()
    errores = []
    for orden, spec, estado, desvio in _filas_de_estado(ESTADO_SPECS.read_text(encoding="utf-8")):
        if len(desvio) > TOPE_DESVIO:
            errores.append(f"{orden} · {spec}: la última columna tiene {len(desvio)} caracteres y el tope es "
                           f"{TOPE_DESVIO}; el detalle va a specs/historial.md")
        if estado == "cerrada" and f"## {orden} · {spec}" not in historial:
            errores.append(f"{orden} · {spec} está cerrada y falta «## {orden} · {spec}» en "
                           "specs/historial.md")
    assert not errores, "\n".join(errores)
