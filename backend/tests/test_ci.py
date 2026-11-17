"""Comprueba los skips con ejecuciones aisladas, sin depender de data/ local."""

from pathlib import Path

import pytest


def _preparar(pytester, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    fuente = Path(__file__).with_name("conftest.py").read_text(encoding="utf-8")
    pytester.makeconftest(fuente + '\nROOT = Path(__file__).parent\n'
                         'CORPUS = ROOT / "data/corpus/pdf"\n'
                         'GT_DIR = ROOT / "data/ground_truth"\n'
                         'MANIFEST = ROOT / "data/corpus/manifest.csv"\n')
    pytester.makeini('[pytest]\nmarkers = corpus: requiere PDF\n')


@pytest.mark.parametrize("en_ci", [False, True])
def test_corpus_con_pdf(pytester, monkeypatch, en_ci):
    _preparar(pytester, monkeypatch)
    if en_ci:
        monkeypatch.setenv("CI", "true")
    pdf = pytester.path / "data/corpus/pdf"
    pdf.mkdir(parents=True)
    (pdf / "sintetico.pdf").write_bytes(b"%PDF-1.4")
    pytester.makepyfile('import pytest\n@pytest.mark.corpus\ndef test_pdf():\n    assert True\n')
    resultado = pytester.runpytest_subprocess("-q", "-rs")
    resultado.assert_outcomes(passed=int(not en_ci), skipped=int(en_ci))
    if en_ci:
        resultado.stdout.fnmatch_lines(["*tests corpus deshabilitados en CI*"])


def test_sin_datos_solo_saltean_dependientes(pytester, monkeypatch):
    _preparar(pytester, monkeypatch)
    pytester.makepyfile('''
        import pytest
        def test_gt(gt): pass
        def test_manifest(manifest): pass
        @pytest.mark.corpus
        def test_pdf(): pass
        def test_independiente(): assert True
    ''')
    resultado = pytester.runpytest_subprocess("-q", "-rs")
    resultado.assert_outcomes(passed=1, skipped=3)
    resultado.stdout.fnmatch_lines([
        "*data/ground_truth*", "*data/corpus/manifest.csv*", "*data/corpus/pdf*",
    ])


@pytest.mark.parametrize("recurso", ["gt", "manifest"])
def test_datos_presentes_malformados_fallan(pytester, monkeypatch, recurso):
    _preparar(pytester, monkeypatch)
    if recurso == "gt":
        archivo = pytester.path / "data/ground_truth/gt_informes.csv"
        contenido = "columna_incorrecta\nvalor\n"
    else:
        archivo = pytester.path / "data/corpus/manifest.csv"
        contenido = "columna_incorrecta\nvalor\n"
    archivo.parent.mkdir(parents=True)
    archivo.write_text(contenido, encoding="utf-8")
    pytester.makepyfile(f"def test_recurso({recurso}): pass")
    pytester.runpytest_subprocess("-q").assert_outcomes(errors=1)


def test_manifiesto_disponible_sin_ground_truth(pytester, monkeypatch):
    _preparar(pytester, monkeypatch)
    archivo = pytester.path / "data/corpus/manifest.csv"
    archivo.parent.mkdir(parents=True)
    archivo.write_text(
        "doc_id,file_name,sha256,issuer,agency,report_date,split\n"
        "sintetico,x.pdf,hash,Emisor,FIX,2025-01-01,dev\n", encoding="utf-8",
    )
    pytester.makepyfile('''
        def test_manifest(manifest): assert manifest[0].doc_id == "sintetico"
        def test_gt(gt): pass
    ''')
    pytester.runpytest_subprocess("-q").assert_outcomes(passed=1, skipped=1)
