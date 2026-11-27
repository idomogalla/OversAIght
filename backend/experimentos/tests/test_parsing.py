"""Elección del pdftotext de poppler. Sin binarios reales."""

import logging

import pytest

from oversaight_experimentos import parsing

XPDF = "pdftotext version 4.00\nCopyright 1996-2017 Glyph & Cog, LLC\n"
POPPLER = "pdftotext version 24.04.0\nCopyright 2005-2024 The Poppler Developers - http://poppler.freedesktop.org\n"


@pytest.fixture(autouse=True)
def _cache_limpia():
    parsing._pdftotext_poppler.cache_clear()
    yield
    parsing._pdftotext_poppler.cache_clear()


def _path_falso(monkeypatch, versiones: dict[str, str]) -> None:
    """Un pdftotext por directorio, con la salida de -v dada; el orden del dict es el del PATH."""
    monkeypatch.setattr(parsing.os, "get_exec_path", lambda: list(versiones))
    monkeypatch.setattr(parsing.shutil, "which", lambda nombre, path=None: f"{path}/pdftotext.exe")
    monkeypatch.setattr(parsing, "_version_pdftotext", lambda ruta: versiones[ruta.rsplit("/", 1)[0]])


def test_poppler_despues_de_xpdf_se_usa(monkeypatch):
    _path_falso(monkeypatch, {"git/bin": XPDF, "miktex/bin": POPPLER})
    assert parsing.available_backends()[0] == "pdftotext"
    assert parsing._pdftotext_poppler() == "miktex/bin/pdftotext.exe"


def test_solo_xpdf_se_descarta_con_aviso(monkeypatch, caplog):
    _path_falso(monkeypatch, {"git/bin": XPDF})
    with caplog.at_level(logging.WARNING, logger="oversaight_experimentos.parsing"):
        assert "pdftotext" not in parsing.available_backends()
    avisos = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any("git/bin/pdftotext.exe" in aviso for aviso in avisos)


def test_pdftotext_pedido_sin_poppler_falla(monkeypatch, tmp_path):
    _path_falso(monkeypatch, {"git/bin": XPDF})
    pdf = tmp_path / "informe.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    with pytest.raises(parsing.ParsingError, match="poppler"):
        parsing.parse_pdf(pdf, backend="pdftotext")
