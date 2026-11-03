"""PDF → texto por página, preservando la disposición de las tablas.

Backends, en orden de preferencia:

1. ``pdftotext -layout`` (poppler-utils): conserva columnas alineadas, que es
   lo que necesitan tanto el LLM como el baseline determinístico para asociar
   cada valor con su encabezado de período.
2. ``pdfplumber``: puro Python; correcto para texto corrido.
3. ``pypdf``: el mismo extractor del MVP; separa palabras con espacios espurios
   («USD 9 3 MM») en los PDF de FIX, por eso queda último.

Docling (propuesto en el documento de arquitectura) se puede enchufar como un
backend más implementando ``extract_pages``; no se instala por defecto porque
arrastra torch y modelos de visión.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from oversaight_agent.numbers import fold, normalize_text

MAX_PAGES = 80


class ParsingError(RuntimeError):
    pass


@dataclass
class ParsedDocument:
    path: Path
    sha256: str
    pages: list[str]
    backend: str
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


def _pdftotext(path: Path) -> list[str]:
    result = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"],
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
    if shutil.which("pdftotext"):
        names.append("pdftotext")
    try:
        import pdfplumber  # noqa: F401

        names.append("pdfplumber")
    except ImportError:
        pass
    names.append("pypdf")
    return names


def parse_pdf(path: str | Path, backend: str | None = None) -> ParsedDocument:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    name = backend or available_backends()[0]
    try:
        raw_pages = BACKENDS[name](path)
    except Exception as exc:  # noqa: BLE001 - surface parser name
        raise ParsingError(f"{name} no pudo leer {path.name}: {exc}") from exc
    if len(raw_pages) > MAX_PAGES:
        raise ParsingError(f"{path.name}: {len(raw_pages)} páginas (límite {MAX_PAGES}).")
    pages = [normalize_text(p, collapse_spaces=False).rstrip() for p in raw_pages]
    if not any(p.strip() for p in pages):
        raise ParsingError(f"{path.name}: sin texto extraíble (¿PDF escaneado? requiere OCR).")
    return ParsedDocument(path=path, sha256=sha256_file(path), pages=pages, backend=name)
