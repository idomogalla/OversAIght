"""PDF text extraction for the first searchable-PDF MVP."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader

MAX_PDF_PAGES = 80
MAX_PDF_CHARACTERS = 120_000


class PDFExtractionError(ValueError):
    """Raised when a PDF cannot be converted to usable text."""


def extract_pdf_text(pdf_path: str | Path) -> str:
    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"No existe el archivo PDF: {path}")
    if path.suffix.lower() != ".pdf":
        raise PDFExtractionError("El archivo de entrada debe tener extensión .pdf.")

    try:
        reader = PdfReader(str(path), strict=False)
    except Exception as exc:
        raise PDFExtractionError(f"No se pudo abrir el PDF: {path.name}") from exc

    if reader.is_encrypted:
        raise PDFExtractionError("El MVP no admite PDF cifrados.")
    if not reader.pages:
        raise PDFExtractionError("El PDF no contiene páginas.")
    if len(reader.pages) > MAX_PDF_PAGES:
        raise PDFExtractionError(
            f"El PDF tiene {len(reader.pages)} páginas; el límite del MVP es "
            f"{MAX_PDF_PAGES}."
        )

    page_blocks: list[str] = []
    character_count = 0
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception as exc:
            raise PDFExtractionError(
                f"No se pudo extraer el texto de la página {page_number}."
            ) from exc

        page_text = page_text.strip()
        if page_text:
            block = f"[PÁGINA {page_number}]\n{page_text}"
            character_count += len(block)
            if character_count > MAX_PDF_CHARACTERS:
                raise PDFExtractionError(
                    "El texto del PDF supera el límite de "
                    f"{MAX_PDF_CHARACTERS} caracteres; no se truncó."
                )
            page_blocks.append(block)

    if not page_blocks:
        raise PDFExtractionError(
            "No se encontró texto extraíble. Este MVP todavía no aplica OCR."
        )

    return "\n\n".join(page_blocks)
