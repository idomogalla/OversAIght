"""`oversaight descargar` contra un sitio de la CNV falso: PDF y fila nuevos, sin repetir lo que ya está."""
import csv
import hashlib
import json
import shutil
from contextlib import closing

import pytest
from base_falsa import fila_catalogo, sembrar
from cnv_falsa import CUIT_A, CUIT_B, PDF, SitioFalso, guid, url
from typer.testing import CliRunner

from oversaight import base, cli, descarga
from oversaight.base import catalogo

VIEJO = f"{CUIT_A}_2024-1-10_UNO_SA.pdf"


@pytest.fixture
def corpus(repo, monkeypatch):
    """Catálogo con un informe viejo del emisor A, ya visto en la presentación 9, y su PDF."""
    carpeta = repo / "data/corpus/pdf"
    carpeta.mkdir(parents=True)
    (carpeta / VIEJO).write_bytes(b"%PDF viejo")
    sha256 = hashlib.sha256(b"%PDF viejo").hexdigest()
    sembrar(fila_catalogo(f"{CUIT_A}-UNO-FIX-20240110", archivo=VIEJO, sha256=sha256, razon_social="Uno",
                          cuit=CUIT_A, calificadora="FIX_SCR", fecha="2024-01-10", fuentes=[url(9)]))
    monkeypatch.setattr(descarga, "PAUSA_S", 0)
    return repo


def _sitio(monkeypatch, filas, pdfs):
    sitio = SitioFalso(filas + [("10/1/2024", "FIX", url(9), CUIT_A, "Uno SA")], pdfs)
    monkeypatch.setattr(descarga, "sesion", lambda: sitio)
    return sitio


def _descargar(*argumentos):
    return CliRunner().invoke(cli.app, ["descargar", *argumentos])


def _filas(repo):
    with (repo / "data/corpus/manifest.csv").open(encoding="utf-8", newline="") as archivo:
        return list(csv.DictReader(archivo))


def _fines(repo):
    """Eventos de fin y de error de la etapa `descarga` de la última corrida."""
    carpeta = max((repo / "runs").iterdir(), key=lambda c: c.stat().st_mtime_ns)
    lineas = (carpeta / "eventos.jsonl").read_text(encoding="utf-8").splitlines()
    return [e for e in map(json.loads, lineas) if e["etapa"] == "descarga" and e["evento"] != "inicio"]


def test_con_otra_base_no_regenera_el_respaldo_del_repo(corpus, monkeypatch):
    otra = corpus / "otra.sqlite"
    shutil.copy(corpus / "artifacts/base/oversaight.sqlite", otra)
    monkeypatch.setenv("OVERSAIGHT_BASE", str(otra))
    _sitio(monkeypatch, [("21/5/2026", "FIX SCR S.A.", url(1), CUIT_B, "Dos S.A.")], {guid(1): PDF})
    resultado = _descargar()
    assert resultado.exit_code == 0
    assert "no se regeneraron los CSV" in resultado.output
    assert not (corpus / "data/corpus/manifest.csv").exists()
    assert len(catalogo.filas()) == 2


def test_agrega_pdf_y_fila_y_no_repite(corpus, monkeypatch):
    sitio = _sitio(monkeypatch, [("21/5/2026", "FIX SCR S.A.", url(1), CUIT_B, "Dos S.A.")], {guid(1): PDF})
    assert _descargar().exit_code == 0
    nueva = _filas(corpus)[-1]
    assert nueva == {"doc_id": f"{CUIT_B}-DOS-FIX-20260521", "file_name": f"{CUIT_B}_2026-5-21_DOS_SA.pdf",
                     "sha256": hashlib.sha256(PDF).hexdigest(), "issuer": "Dos S.A.", "cuit": CUIT_B,
                     "agency": "FIX_SCR", "report_date": "2026-05-21", "split": "produccion",
                     "source": url(1)}
    assert (corpus / "data/corpus/pdf" / nueva["file_name"]).read_bytes() == PDF
    assert _descargar().exit_code == 0
    assert len(_filas(corpus)) == 2
    assert (sitio.cuenta("/DownloadBlob/"), sitio.cuenta("/publicview/")) == (1, 1)
    with closing(base.lectura()) as conexion:  # cada corrida de `descargar` queda en `ejecucion`
        ejecuciones = conexion.execute("SELECT comando, fin IS NOT NULL FROM ejecucion").fetchall()
    assert [tuple(f) for f in ejecuciones] == [("descargar", 1)] * 2


def test_particion_del_emisor_antes_del_corte_y_produccion_desde_el_corte(corpus, monkeypatch):
    filas = [("1/5/2026", "FIX", url(1), CUIT_A, "Uno SA"), ("30/4/2026", "FIX", url(2), CUIT_A, "Uno SA"),
             ("20/3/2026", "FIX", url(3), CUIT_B, "Dos S.A."),
             ("19/3/2026", "FIX", url(4), CUIT_B, "Dos S.A.")]
    pdfs = {guid(1): PDF, guid(2): b"%PDF dos", guid(3): b"%PDF tres", guid(4): b"%PDF 4"}
    _sitio(monkeypatch, filas, pdfs)
    assert _descargar().exit_code == 0
    assert [(fila["cuit"], fila["report_date"], fila["split"]) for fila in _filas(corpus)[1:]] == [
        (CUIT_A, "2026-05-01", "produccion"), (CUIT_A, "2026-04-30", "dev"),
        (CUIT_B, "2026-03-20", "produccion"), (CUIT_B, "2026-03-19", "produccion")]


def test_desde_deja_afuera_lo_anterior(corpus, monkeypatch):
    filas = [("21/5/2026", "FIX", url(1), CUIT_B, "Dos S.A."),
             ("3/5/2026", "FIX", url(2), CUIT_B, "Dos S.A.")]
    _sitio(monkeypatch, filas, {guid(1): PDF, guid(2): b"%PDF otro"})
    assert _descargar("--desde", "2026-05-04").exit_code == 0
    assert [fila["source"] for fila in _filas(corpus)[1:]] == [url(1)]


def test_saltea_con_aviso_y_marca_la_presentacion_como_vista(corpus, monkeypatch):
    filas = [("21/5/2026", "Moody´s", url(2), CUIT_B, "Dos S.A."),
             ("10/1/2024", "FIX", url(1), CUIT_A, "Uno SA")]
    sitio = _sitio(monkeypatch, filas, {guid(1): b"%PDF otro", guid(2): b"%PDF viejo"})
    assert _descargar().exit_code == 0
    viejo = f"{CUIT_A}-UNO-FIX-20240110"
    assert {e["doc_id"]: e["saltado"] for e in _fines(corpus)} == {
        guid(2): f"mismo sha256 que {viejo}", guid(1): f"mismo doc_id que {viejo}"}
    assert [fila["source"] for fila in _filas(corpus)] == [f"{url(9)} {url(2)} {url(1)}"]
    assert not (corpus / f"data/corpus/pdf/{CUIT_B}_2026-5-21_DOS_SA.pdf").exists()
    assert _descargar().exit_code == 0
    assert sitio.cuenta("/publicview/") == 2


def test_un_pdf_que_bajo_otra_base_se_reusa_si_es_el_mismo(corpus, monkeypatch):
    """La carpeta de PDF la comparten las bases: el mismo PDF suma la fila; otro con ese nombre se saltea."""
    carpeta = corpus / "data/corpus/pdf"
    (carpeta / f"{CUIT_B}_2026-5-21_DOS_SA.pdf").write_bytes(PDF)
    (carpeta / f"{CUIT_B}_2026-5-20_DOS_SA.pdf").write_bytes(b"%PDF de otro informe")
    filas = [("21/5/2026", "FIX", url(1), CUIT_B, "Dos S.A."),
             ("20/5/2026", "FIX", url(2), CUIT_B, "Dos S.A.")]
    _sitio(monkeypatch, filas, {guid(1): PDF, guid(2): b"%PDF otro"})
    assert _descargar().exit_code == 0
    assert [fila["file_name"] for fila in _filas(corpus)[1:]] == [f"{CUIT_B}_2026-5-21_DOS_SA.pdf"]
    assert [e["saltado"] for e in _fines(corpus) if "saltado" in e] == [
        f"ya hay otro PDF con ese nombre fuera del catálogo: {CUIT_B}_2026-5-20_DOS_SA.pdf"]
    assert (carpeta / f"{CUIT_B}_2026-5-20_DOS_SA.pdf").read_bytes() == b"%PDF de otro informe"


def test_otra_calificadora_el_mismo_dia_lleva_sufijo(corpus, monkeypatch):
    filas = [("21/5/2026", "FIX SCR", url(1), CUIT_B, "Dos S.A."),
             ("21/5/2026", "MOODY´S LOCAL AR", url(2), CUIT_B, "Dos S.A.")]
    _sitio(monkeypatch, filas, {guid(1): PDF, guid(2): b"%PDF otro"})
    assert _descargar().exit_code == 0
    assert [(fila["doc_id"], fila["file_name"]) for fila in _filas(corpus)[1:]] == [
        (f"{CUIT_B}-DOS-FIX-20260521", f"{CUIT_B}_2026-5-21_DOS_SA.pdf"),
        (f"{CUIT_B}-DOS-ML-20260521", f"{CUIT_B}_2026-5-21_DOS_SA_ML.pdf")]


def test_un_pdf_repetido_no_fija_el_nombre_de_un_emisor_nuevo(corpus, monkeypatch):
    filas = [("21/5/2026", "FIX", url(1), CUIT_B, "Anterior SA"),
             ("20/5/2026", "FIX", url(2), CUIT_B, "Actual SA")]
    _sitio(monkeypatch, filas, {guid(1): b"%PDF viejo", guid(2): PDF})
    assert _descargar().exit_code == 0
    assert _filas(corpus)[-1]["doc_id"] == f"{CUIT_B}-ACTUAL-FIX-20260520"


def test_saltea_un_doc_id_repetido_aunque_cambie_la_razon_social(corpus, monkeypatch):
    filas = [("21/5/2026", "FIX", url(1), CUIT_B, "Dos S.A."),
             ("21/5/2026", "FIX", url(2), CUIT_B, "DOS S A")]
    sitio = _sitio(monkeypatch, filas, {guid(1): PDF, guid(2): b"%PDF otro"})
    assert _descargar().exit_code == 0
    saltados = [e["saltado"] for e in _fines(corpus) if "saltado" in e]
    assert saltados == [f"mismo doc_id que {CUIT_B}-DOS-FIX-20260521"]
    assert [fila["source"] for fila in _filas(corpus)[1:]] == [f"{url(1)} {url(2)}"]
    assert sitio.cuenta("/DownloadBlob/") == 1


def test_saltea_sin_cuit_o_sin_adjunto_y_las_recuerda(corpus, monkeypatch):
    filas = [("21/5/2026", "FIX", url(1), "", "Fideicomiso Financiero Uno"),
             ("20/5/2026", "FIX", url(3), CUIT_B, "Dos S.A.")]
    sitio = _sitio(monkeypatch, filas, {guid(1): PDF})
    assert _descargar().exit_code == 0
    motivos = ["la presentación no trae el CUIT del emisor", "la presentación no trae el PDF adjunto"]
    assert [e["saltado"] for e in _fines(corpus)] == motivos
    with (corpus / "data/corpus/cnv_salteadas.csv").open(encoding="utf-8", newline="") as archivo:
        anotadas = [(fila["url"], fila["motivo"]) for fila in csv.DictReader(archivo)]
    assert anotadas == [(url(1), motivos[0]), (url(3), motivos[1])]
    assert _descargar().exit_code == 0
    assert sitio.cuenta("/publicview/") == 2  # la segunda corrida no las vuelve a abrir
    assert len(_filas(corpus)) == 1


def test_un_error_queda_en_eventos_y_sigue(corpus, monkeypatch):
    filas = [("22/5/2026", "FIX", url(2), CUIT_B, "Dos S.A."),
             ("21/5/2026", "FIX", url(1), CUIT_B, "Dos S.A.")]
    _sitio(monkeypatch, filas, {guid(2): PDF, guid(1): b"<html>error</html>"})
    assert _descargar().exit_code == 1
    errores = [(e["doc_id"], e["tipo"]) for e in _fines(corpus) if e["evento"] == "error"]
    assert errores == [(guid(1), "ValueError")]
    assert [fila["source"] for fila in _filas(corpus)[1:]] == [url(2)]
