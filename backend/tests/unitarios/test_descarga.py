"""`descarga`: lectura de las páginas de la CNV, nombre del PDF, calificadora y `doc_id`, sin red."""
from datetime import date

import pytest
from cnv_falsa import CUIT_A, CUIT_B, PDF, SitioFalso, guid, url

from oversaight import descarga


@pytest.fixture(autouse=True)
def sin_pausa(monkeypatch):
    monkeypatch.setattr(descarga, "PAUSA_S", 0)


def test_presentaciones_paginadas_una_por_url_hasta_desde(monkeypatch):
    monkeypatch.setattr(descarga, "POR_PAGINA", 2)
    filas = [("13/11/2025", "FIX", url(1), CUIT_A, "Uno SA"), ("13/11/2025", "FIX", url(1), CUIT_A, "Uno SA"),
             ("5/8/2025", "Moody´s", url(2), CUIT_B, "Dos SA"), ("1/8/2025", "FIX", url(3), CUIT_B, "Dos SA")]
    sitio = SitioFalso(filas, {})
    assert [p.url for p in descarga.presentaciones(sitio, None)] == [url(1), url(2), url(3)]
    assert sitio.cuenta("/ResultadosBusquedaGlobal") == 3
    desde = descarga.presentaciones(sitio, date(2025, 8, 5))
    assert [(p.fecha, p.calificadora, p.url) for p in desde] == [
        (date(2025, 11, 13), "FIX", url(1)), (date(2025, 8, 5), "Moody´s", url(2))]


def test_cuit_razon_y_guid_de_la_presentacion_y_pdf_del_blob():
    sitio = SitioFalso([("1/1/2025", "FIX", url(1), CUIT_A, "Uno S.A.")], {guid(1): PDF})
    assert descarga.leer_presentacion(sitio, url(1)) == (CUIT_A, "Uno S.A.", guid(1))
    assert descarga.pdf(sitio, guid(1)) == PDF


def test_sin_cuit_o_sin_adjunto_devuelve_none():
    sitio = SitioFalso([("1/1/2025", "FIX", url(1), "", "Fideicomiso Financiero Uno")], {guid(1): PDF})
    assert descarga.leer_presentacion(sitio, url(1))[0] is None
    sin_adjunto = SitioFalso([("1/1/2025", "FIX", url(1), CUIT_A, "Uno")], {})
    assert descarga.leer_presentacion(sin_adjunto, url(1)) == (CUIT_A, "Uno", None)


def test_sin_razon_o_sin_pdf_lanza():
    sin_razon = SitioFalso([("1/1/2025", "FIX", url(1), CUIT_A, "")], {guid(1): PDF})
    with pytest.raises(ValueError, match="razón social"):
        descarga.leer_presentacion(sin_razon, url(1))
    with pytest.raises(ValueError, match="PDF"):
        descarga.pdf(SitioFalso([], {guid(1): b"<html>error</html>"}), guid(1))


@pytest.mark.parametrize(("nombre", "esperada"), [
    ("FIX SCR S.A. AGENTE DE CALIFICACIÓN DE RIESGO", ("FIX_SCR", "FIX")),
    ("MOODY´S LOCAL AR ACR S.A.", ("MOODYS_LOCAL_AR", "ML")),
    ("S&P GLOBAL RATINGS ARGENTINA SRL", ("SP_GLOBAL", "SP")),
    ("Universidad Nacional de Tres de Febrero", ("UNTREF_ACR_UP", "UNT")),
    ("Professional Rating Services Ag. Cal. Riesgo S.A.", ("PROFESSIONAL_RATING", "PRS")),
    ("Evaluadora Latinoamericana S.A.", ("EVALUADORA_LATAM", "EVA")),
    ("Calificadora Nueva SA", ("SIN_DETECTAR", "SD")),
])
def test_calificadora(nombre, esperada):
    assert descarga.calificadora(nombre) == esperada


def test_nombre_de_archivo_como_el_scraper_de_tt1():
    nombre = descarga.nombre_archivo(CUIT_A, "YPF Energía Eléctrica S.A.", date(2025, 2, 1))
    assert nombre == f"{CUIT_A}_2025-2-1_YPF_ENERGA_ELCTRICA_SA.pdf"


def test_doc_id_reutiliza_el_emisor_del_cuit(repo):
    manifest = repo / "data/corpus/manifest.csv"
    manifest.parent.mkdir(parents=True)
    filas = [f"{CUIT_A}-YPFEE-FIX-20240101,a.pdf,{CUIT_A},{url(8)} {url(9)}",
             f"{CUIT_B}-red_fix_2024-01-01,b.pdf,{CUIT_B},"]  # formato viejo: no da EMISOR
    manifest.write_text("doc_id,file_name,cuit,source\n" + "\n".join(filas) + "\n", encoding="utf-8")
    catalogo = descarga.Catalogo()
    p = descarga.Presentacion(date(2025, 3, 4), "Moody's", url(1))
    assert catalogo.doc_id(CUIT_A, "YPF Energía Eléctrica SA", p) == f"{CUIT_A}-YPFEE-ML-20250304"
    assert catalogo.doc_id(CUIT_B, "Red Surcos S.A.", p) == f"{CUIT_B}-RED-ML-20250304"
    assert catalogo.fuentes == {url(8), url(9)}
