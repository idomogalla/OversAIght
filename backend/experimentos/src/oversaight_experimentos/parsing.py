"""PDF → texto por página, preservando la disposición de las tablas.

Backends, en orden de preferencia:

1. ``pdftotext -layout`` (poppler-utils): conserva columnas alineadas, que es
   lo que necesitan tanto el LLM como el baseline determinístico para asociar
   cada valor con su encabezado de período. Se busca el de poppler en todo el
   PATH; el ``pdftotext`` de xpdf se ignora (da otro texto en las tablas) y
   queda un aviso en el log. Sin poppler, se sigue con el backend siguiente.
2. ``pdfplumber``: puro Python; correcto para texto corrido.
3. ``pypdf``: el mismo extractor del MVP; separa palabras con espacios espurios
   («USD 9 3 MM») en los PDF de FIX, por eso queda último.

Backend ``docling``: no convierte. Lee los artefactos que dejó ``ingesta`` en
``artifacts/experimentos/ingesta/<doc_id>/`` (el documento se ubica por el sha256 del PDF):
texto por página de ``pages/pNN.md``, tablas de ``docling.json`` unidas entre páginas como en
``tables_index.json`` (``TablaParseada.paginas_por_fila``) e ítems de ``items.jsonl``; el texto y los ítems
quedan sin unir. No es el default ni entra en ``available_backends``; si el PDF
no se ingirió, ``parse_pdf`` falla con ``ParsingError``.
"""

from __future__ import annotations

import functools
import hashlib
import html
import json
import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from oversaight_experimentos import rutas
from oversaight_experimentos.numbers import fold, normalize_text

MAX_PAGES = 80
_logger = logging.getLogger(__name__)


class ParsingError(RuntimeError):
    pass


@dataclass(frozen=True)
class CeldaParseada:
    texto: str
    fila: int
    columna: int
    encabezado_fila: bool
    encabezado_columna: bool
    copia: bool = False  # la posición repite una celda combinada que empieza antes (arriba o a la izquierda)
    abarca: int = 1  # columnas que ocupa la celda


@dataclass
class TablaParseada:
    pagina: int | None  # la del primer fragmento
    bloque_ref: str  # el del primer fragmento
    celdas: list[list[CeldaParseada]]  # grilla filas × columnas; una celda combinada se repite
    paginas_por_fila: list[int | None] = field(default_factory=list)  # página de origen de cada fila


@dataclass(frozen=True)
class ItemParseado:
    texto: str | None  # las tablas traen su HTML
    etiqueta: str
    pagina: int | None
    bloque_ref: str
    bbox: tuple[float, float, float, float] | None  # (l, t, r, b) de Docling, origen abajo a la izquierda


@dataclass
class ParsedDocument:
    path: Path
    sha256: str
    pages: list[str]
    backend: str
    tablas: list[TablaParseada] = field(default_factory=list)  # solo backend docling
    items: list[ItemParseado] = field(default_factory=list)  # solo backend docling
    config_hash: str | None = None  # solo backend docling: el del manifest de la ingesta usada
    _folded: list[str] = field(default_factory=list, repr=False)

    @property
    def n_pages(self) -> int:
        return len(self.pages)

    def folded(self, page: int) -> str:
        if not self._folded:
            self._folded = [fold(p) for p in self.pages]
        return self._folded[page - 1]

    def text_with_markers(self, pages: list[int] | None = None, compact: bool = True) -> str:
        """Pages joined with «[PÁGINA n]» markers.

        ``compact`` collapses runs of 3+ spaces to two and drops blank lines:
        columns stay separated but the prompt is ~40% shorter.
        """

        selected = pages or list(range(1, self.n_pages + 1))
        blocks = []
        for p in selected:
            if not 1 <= p <= self.n_pages:
                continue
            text = self.pages[p - 1]
            if compact:
                text = "\n".join(
                    re.sub(r" {3,}", "  ", ln).rstrip()
                    for ln in text.splitlines()
                    if ln.strip()
                )
            blocks.append(f"[PÁGINA {p}]\n{text}")
        return "\n\n".join(blocks)

    def outline(self, max_lines: int = 4) -> str:
        """First non-empty lines of each page plus detected headings."""

        out = []
        for i, page in enumerate(self.pages, start=1):
            lines = [ln.strip() for ln in page.splitlines() if ln.strip()]
            headings = [
                ln for ln in lines
                if ln.lower().startswith(("anexo", "resumen financiero", "información complementaria",
                                          "factores", "sensibilidad", "fortalezas", "debilidades"))
            ]  # fmt: skip
            head = " | ".join(lines[:max_lines])
            extra = f" || secciones: {'; '.join(headings[:6])}" if headings else ""
            out.append(f"p{i}: {head[:220]}{extra}")
        return "\n".join(out)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _version_pdftotext(ruta: str) -> str:
    """Salida de ``<ruta> -v`` (stdout + stderr): poppler la escribe en stderr."""
    result = subprocess.run([ruta, "-v"], capture_output=True, timeout=30)
    return (result.stdout + result.stderr).decode("utf-8", errors="replace")


@functools.cache
def _pdftotext_poppler() -> str | None:
    """Ruta del primer ``pdftotext`` de poppler en el PATH; los de xpdf se descartan con un aviso."""
    vistas = set()
    for directorio in os.get_exec_path():
        ruta = shutil.which("pdftotext", path=directorio)
        if not ruta or os.path.normcase(ruta) in vistas:
            continue
        vistas.add(os.path.normcase(ruta))
        version = _version_pdftotext(ruta)
        if "poppler" in version.lower():
            return ruta
        primera_linea = version.strip().splitlines()[0] if version.strip() else ""
        _logger.warning("se ignora %s: no es el pdftotext de poppler (%s)", ruta, primera_linea)
    _logger.warning("no hay un pdftotext de poppler en el PATH: se usa el backend siguiente "
                    "(comprobalo con `pdftotext -v`)")
    return None


def _pdftotext(path: Path) -> list[str]:
    result = subprocess.run(
        [_pdftotext_poppler(), "-layout", "-enc", "UTF-8", str(path), "-"],
        capture_output=True,
        check=True,
        timeout=120,
    )
    text = result.stdout.decode("utf-8", errors="replace")
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    return pages


def _pdfplumber(path: Path) -> list[str]:
    import pdfplumber  # optional dependency

    with pdfplumber.open(str(path)) as pdf:
        return [(p.extract_text(layout=True) or "") for p in pdf.pages]


def _pypdf(path: Path) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(str(path), strict=False)
    return [(p.extract_text() or "") for p in reader.pages]


BACKENDS = {"pdftotext": _pdftotext, "pdfplumber": _pdfplumber, "pypdf": _pypdf}


def available_backends() -> list[str]:
    names = []
    if _pdftotext_poppler():
        names.append("pdftotext")
    try:
        import pdfplumber  # noqa: F401

        names.append("pdfplumber")
    except ImportError:
        pass
    names.append("pypdf")
    return names


def _carpeta_ingerida(path: Path, sha256: str) -> tuple[Path, dict]:
    """Carpeta y manifest de la ingesta OK de ese PDF (mismo sha256), sin convertir."""
    ingesta = rutas.carpeta_artefactos() / "ingesta"
    for manifest_path in sorted(ingesta.glob("*/manifest.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("estado") == "OK" and manifest.get("sha256") == sha256:
            return manifest_path.parent, manifest
    raise ParsingError(
        f"{path.name} no fue ingerido con Docling: no hay un manifest OK con sha256 {sha256} en {ingesta}. "
        "Corré la ingesta de ese documento o copiá artifacts/experimentos/ingesta/ "
        "desde la carpeta compartida.")


def _desescapar(markdown: str) -> str:
    """Deshace los escapes del markdown de Docling («&amp;», «&lt;», «\\_») para que las citas coincidan."""
    return html.unescape(markdown.replace("\\_", "_"))


def _paginas_docling(carpeta: Path, n: int) -> list[str]:
    paginas = []
    for i in range(1, n + 1):
        archivo = carpeta / "pages" / f"p{i:02d}.md"
        paginas.append(_desescapar(archivo.read_text(encoding="utf-8")) if archivo.exists() else "")
    return paginas


def _tablas_docling(carpeta: Path) -> list[TablaParseada]:
    """Tablas de ``docling.json``, unidas como en ``tables_index.json`` si el índice existe.

    Las entradas del índice siguen el orden de ``docling.json`` y cada una consume ``fragmentos`` tablas
    consecutivas. El ``self_ref`` del índice no sirve para ubicarlas: al borrar las continuaciones, Docling
    renumera las referencias del documento unido.
    """
    doc = json.loads((carpeta / "docling.json").read_text(encoding="utf-8"))
    crudas = doc.get("tables", [])
    indice = carpeta / "tables_index.json"
    largos = ([t["fragmentos"] for t in json.loads(indice.read_text(encoding="utf-8"))] if indice.exists()
              else [1] * len(crudas))
    inicios = [sum(largos[:k]) for k in range(len(largos))]
    tablas = []
    for inicio, fragmentos in zip(inicios, largos, strict=True):
        celdas: list[list[CeldaParseada]] = []
        paginas: list[int | None] = []
        for tabla in crudas[inicio:inicio + fragmentos]:
            prov = tabla.get("prov") or []
            grilla = tabla["data"].get("grid", [])
            for i, fila in enumerate(grilla):
                n = len(celdas)
                celdas.append([CeldaParseada(
                    texto=c["text"], fila=n, columna=j,
                    encabezado_fila=c.get("row_header", False),
                    encabezado_columna=c.get("column_header", False),
                    copia=(c.get("start_row_offset_idx", i), c.get("start_col_offset_idx", j)) != (i, j),
                    abarca=c.get("col_span", 1))
                    for j, c in enumerate(fila)])
                paginas.append(prov[0]["page_no"] if prov else None)
        primera = crudas[inicio]
        prov = primera.get("prov") or []
        tablas.append(TablaParseada(pagina=prov[0]["page_no"] if prov else None,
                                    bloque_ref=primera["self_ref"], celdas=celdas, paginas_por_fila=paginas))
    return tablas


def _items_docling(carpeta: Path) -> list[ItemParseado]:
    items = []
    for linea in (carpeta / "items.jsonl").read_text(encoding="utf-8").splitlines():
        fila = json.loads(linea)
        bbox = fila.get("bbox")
        items.append(ItemParseado(texto=fila.get("texto"), etiqueta=fila["label"], pagina=fila.get("pagina"),
                                  bloque_ref=fila["self_ref"],
                                  bbox=(bbox["l"], bbox["t"], bbox["r"], bbox["b"]) if bbox else None))
    return items


def parse_pdf(path: str | Path, backend: str | None = None) -> ParsedDocument:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    name = backend or available_backends()[0]
    if name == "pdftotext" and _pdftotext_poppler() is None:
        raise ParsingError("no hay un pdftotext de poppler en el PATH (el de xpdf se ignora): "
                           "instalá poppler y comprobá con `pdftotext -v` que diga «Poppler».")
    sha256 = sha256_file(path)
    tablas: list[TablaParseada] = []
    items: list[ItemParseado] = []
    config_hash = None
    if name == "docling":
        carpeta, manifest = _carpeta_ingerida(path, sha256)
        raw_pages = _paginas_docling(carpeta, manifest["paginas"])
        tablas, items = _tablas_docling(carpeta), _items_docling(carpeta)
        config_hash = manifest.get("config_hash")
    else:
        try:
            raw_pages = BACKENDS[name](path)
        except Exception as exc:  # noqa: BLE001 - surface parser name
            raise ParsingError(f"{name} no pudo leer {path.name}: {exc}") from exc
    if len(raw_pages) > MAX_PAGES:
        raise ParsingError(f"{path.name}: {len(raw_pages)} páginas (límite {MAX_PAGES}).")
    pages = [normalize_text(p, collapse_spaces=False).rstrip() for p in raw_pages]
    if not any(p.strip() for p in pages):
        raise ParsingError(f"{path.name}: sin texto extraíble (¿PDF escaneado? requiere OCR).")
    return ParsedDocument(path=path, sha256=sha256, pages=pages, backend=name, tablas=tablas, items=items,
                          config_hash=config_hash)
