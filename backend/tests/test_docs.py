"""La documentación que lee el agente nombra rutas y comandos que existen, y la memoria no crece sin tope."""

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
    "docs/memoria.md",
]
MEMORIA = ROOT / "docs/memoria.md"
TOPE_MEMORIA = 60
SECCIONES_MEMORIA = ["No repetir", "Abierto"]

# Locales y fuera de git: en CI no están, no se comprueban.
LOCALES = {"data", "runs", "artifacts"}
# Nombradas a propósito como ausentes, prohibidas o generadas por una corrida.
AUSENTES = {
    "frontend/", "workflow/", ".claude/settings.local.json",
    "reports/evaluacion.md",
}
# Rutas que se mudaron: la config y los artefactos de experimentos van en su carpeta `experimentos/`, y los
# del sistema, en `artifacts/ingesta/<doc_id>/`. Se buscan en todo el texto, también en `artifacts/` (que
# `LOCALES` no comprueba) y en las fichas, porque con ellas se repite un experimento.
MOVIDAS = re.compile(
    r"(?<![\w./-])(config/(?:docling|escalas|precios)\.yaml|config/perfiles\b|artifacts/sistema\b)")
CON_RUTAS_MOVIDAS = [*DOCS, "backend/experimentos/README.md"]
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


def test_ningun_documento_nombra_una_ruta_movida():
    archivos = [ROOT / nombre for nombre in CON_RUTAS_MOVIDAS]
    archivos += sorted((ROOT / "reports/experimentos").glob("*/README.md"))
    errores = [
        f"{archivo.relative_to(ROOT).as_posix()}:{linea}: `{ruta}` se mudó; usá la ruta nueva "
        "(config/experimentos/…, artifacts/experimentos/ingesta/ o artifacts/ingesta/<doc_id>/)"
        for archivo in archivos
        for linea, ruta in _menciones(MOVIDAS, archivo.read_text(encoding="utf-8"))
    ]
    assert not errores, "Rutas movidas que siguen nombradas:\n" + "\n".join(errores)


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
    assert len(lineas) <= TOPE_MEMORIA, (
        f"docs/memoria.md tiene {len(lineas)} líneas y el tope es {TOPE_MEMORIA}: borrá entradas resueltas "
        "o las que ya cubre un test antes de sumar otra"
    )
    secciones = [linea[3:].strip() for linea in lineas if linea.startswith("## ")]
    assert secciones == SECCIONES_MEMORIA, (
        f"docs/memoria.md tiene las secciones {secciones}: dejá solo {SECCIONES_MEMORIA}, en ese orden"
    )


def test_memoria_corta_y_con_sus_secciones():
    assert MEMORIA.is_file(), "Falta docs/memoria.md: restauralo con las secciones «No repetir» y «Abierto»"
    _comprobar_memoria(MEMORIA.read_text(encoding="utf-8"))
