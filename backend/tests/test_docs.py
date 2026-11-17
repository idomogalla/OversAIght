"""La documentación que lee el agente nombra rutas y comandos que existen, y la memoria no crece sin tope."""

import argparse
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "backend/src/oversaight_agent"
DOCS = ["AGENTS.md", "CLAUDE.md", "ARCHITECTURE.md", "README.md", "specs/README.md", "docs/memoria.md"]
MEMORIA = ROOT / "docs/memoria.md"
TOPE_MEMORIA = 60
SECCIONES_MEMORIA = ["No repetir", "Abierto"]

# Locales y fuera de git: en CI no están, no se comprueban.
LOCALES = {"data", "runs", "artifacts"}
# Nombradas a propósito como ausentes, prohibidas o generadas por una corrida.
AUSENTES = {
    "frontend/", "workflow/", ".conversation/", ".agents/", ".claude/settings.local.json",
    "reports/evaluacion.md",
}
SUFIJOS = {".md", ".py", ".toml", ".yml", ".yaml", ".json", ".csv", ".lock"}
SIN_SUFIJO = {"Makefile", "Dockerfile"}

CODIGO = re.compile(r"`([^`\n]+)`")
ENLACE = re.compile(r"\]\(([^)#\s]+)")
SUBCOMANDO = re.compile(r"(?:backend |`)oversaight\s+([a-z_][a-z0-9_-]*)")
OBJETIVO = re.compile(r"`make ([a-z0-9][a-z0-9_-]*)")


def _es_ruta(texto):
    if re.search(r"[\s<>*…$=:|]", texto) or texto.startswith(("/", "-", "http")):
        return False
    return "/" in texto or Path(texto).suffix in SUFIJOS or texto in SIN_SUFIJO


def _existe(ruta, carpeta_doc):
    if ruta in AUSENTES or Path(ruta).parts[0] in LOCALES:
        return True
    return any((base / ruta).exists() for base in (carpeta_doc, ROOT, ROOT / "backend", SRC))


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


def _subcomandos_cli():
    from oversaight_agent import cli

    acciones = [a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction)]
    assert acciones, "cli.build_parser() ya no define subcomandos: actualizá este test"
    return set(acciones[0].choices)


def _objetivos_make():
    texto = (ROOT / "Makefile").read_text(encoding="utf-8")
    return set(re.findall(r"^([a-z0-9][a-z0-9_-]*):", texto, flags=re.MULTILINE))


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
    validos = _subcomandos_cli()
    errores = [
        f"{nombre}:{linea}: `oversaight {sub}` no existe en cli.py ({sorted(validos)}); actualizá el texto"
        for nombre, _, texto in _documentos()
        for linea, sub in _menciones(SUBCOMANDO, texto) if sub not in validos
    ]
    assert not errores, "Subcomandos documentados que la CLI no tiene:\n" + "\n".join(errores)


def test_objetivos_make_de_la_documentacion_existen():
    validos = _objetivos_make()
    errores = [
        f"{nombre}:{linea}: `make {objetivo}` no está en el Makefile; actualizá el texto o el Makefile"
        for nombre, _, texto in _documentos()
        for linea, objetivo in _menciones(OBJETIVO, texto) if objetivo not in validos
    ]
    assert not errores, "Objetivos de make documentados que no existen:\n" + "\n".join(errores)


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


@pytest.mark.parametrize("texto,es_ruta", [
    ("backend/tests/", True), ("llm.py", True), ("Makefile", True), ("uv.lock", True),
    ("uv run --directory backend pytest -q", False), ("data/…", False), ("<paquete>", False),
    ("/clear", False), ("--project", False), ("schema", False), ("evaluation.dataset", False),
    ("GIT_CONFIG_*", False), ("qwen2.5:14b", False), (".replit", False),
])
def test_detector_de_rutas(texto, es_ruta):
    assert _es_ruta(texto) is es_ruta


def test_rutas_rotas_en_texto_sintetico():
    texto = (
        "Ver `AGENTS.md`, `llm.py`, `uv.lock` y [guía](data/ground_truth/GUIA.md).\n"
        "No existe `backend/ausente.py` ni [esto](docs/ausente.md); `frontend/` todavía no.\n"
        "```\n`backend/tampoco.py`\n```\n"
        "Enlace externo: [uv](https://docs.astral.sh/uv/).\n"
    )
    assert list(_rutas_rotas(texto, ROOT)) == [(2, "backend/ausente.py"), (2, "docs/ausente.md")]


def test_menciones_en_texto_sintetico():
    texto = (
        "`oversaight predict` y `uv run --project backend oversaight score runs/x`\n"
        "docker run oversaight uv run --project backend oversaight inventado\n"
        "El comando `oversaight` (`make b2`, `make inventado X=1`) y `make`.\n"
    )
    assert list(_menciones(SUBCOMANDO, texto)) == [(1, "predict"), (1, "score"), (2, "inventado")]
    assert list(_menciones(OBJETIVO, texto)) == [(3, "b2"), (3, "inventado")]
    assert {"ingest", "predict", "score"} <= _subcomandos_cli()
    assert {"test", "b2", "clean-runs"} <= _objetivos_make()


def test_memoria_invalida():
    base = "# Memoria\n\n## No repetir\n\n## Abierto\n"
    _comprobar_memoria(base)
    with pytest.raises(AssertionError, match="tope es 60"):
        _comprobar_memoria(base + "- entrada\n" * TOPE_MEMORIA)
    with pytest.raises(AssertionError, match="dejá solo"):
        _comprobar_memoria(base + "## Historial\n")
