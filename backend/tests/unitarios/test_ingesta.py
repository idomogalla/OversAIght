"""Un artefacto se reutiliza solo si coinciden el PDF, la configuración y la versión, y vive en
`artifacts/ingesta/<doc_id>/<config_hash[:12]>/`."""
import hashlib
import json

import pytest
from documentos_falsos import CONFIG, ConvertidorFalso, moodys_portada, pdf_vacio

from oversaight import ingesta
from oversaight.registro import Corrida

OTRO_PDF = pdf_vacio("otro informe")


def _ingestar_dos_veces(repo, pdf, segunda_config=CONFIG, antes_de_la_segunda=lambda: None):
    convertir = ConvertidorFalso(moodys_portada)
    with Corrida("test") as corrida:
        primera = ingesta.Ingesta(CONFIG, corrida, convertir).documento("DOC", pdf)
        antes_de_la_segunda()
        segunda = ingesta.Ingesta(segunda_config, corrida, convertir).documento("DOC", pdf)
    return convertir.llamadas, primera, segunda


def test_misma_configuracion_no_reconvierte(repo, pdf):
    llamadas, primera, segunda = _ingestar_dos_veces(repo, pdf)
    assert llamadas == 1
    assert primera == segunda


def _huellas(carpeta):
    archivos = (ruta for ruta in carpeta.rglob("*") if ruta.is_file())
    return {ruta: hashlib.sha256(ruta.read_bytes()).hexdigest() for ruta in archivos}


def test_otra_configuracion_queda_al_lado_sin_tocar_la_primera(repo, pdf):
    otra = {**CONFIG, "table_structure_mode": "FAST"}
    esperada = repo / "artifacts/ingesta/DOC" / ingesta.hash_config(CONFIG)[:12]
    huellas = {}

    llamadas, primera, segunda = _ingestar_dos_veces(
        repo, pdf, segunda_config=otra, antes_de_la_segunda=lambda: huellas.update(_huellas(esperada)))

    assert llamadas == 2
    assert primera == esperada
    assert segunda == esperada.parent / ingesta.hash_config(otra)[:12]
    assert sorted(c.name for c in esperada.parent.iterdir()) == sorted([primera.name, segunda.name])
    assert huellas and _huellas(primera) == huellas


def test_mismo_doc_id_con_otro_pdf_reconvierte_en_la_misma_carpeta(repo, pdf):
    def cambiar_pdf():
        pdf.write_bytes(OTRO_PDF)

    llamadas, primera, segunda = _ingestar_dos_veces(repo, pdf, antes_de_la_segunda=cambiar_pdf)

    assert llamadas == 2
    assert primera == segunda
    manifest = json.loads((segunda / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["sha256"] == hashlib.sha256(OTRO_PDF).hexdigest()


# Se salen de la carpeta, o Windows los toma por otra (`DOC.` y `DOC ` son `DOC`; `C:` es una unidad; `NUL`,
# un dispositivo). La regla es la misma en los dos sistemas, así que todos se rechazan en cualquiera.
@pytest.mark.parametrize("doc_id", ["../FUERA", "DOC/../../FUERA", "..", "", "DOC\\FUERA", "C:FUERA",
                                    "DOC.", "DOC ", "...", " ", "nul", "COM1"])
def test_doc_id_que_no_es_una_carpeta_segura_se_rechaza(repo, pdf, doc_id):
    convertir = ConvertidorFalso(moodys_portada)

    with Corrida("test") as corrida, pytest.raises(ValueError, match="inválido: solo letras, dígitos"):
        ingesta.Ingesta(CONFIG, corrida, convertir).documento(doc_id, pdf)

    assert convertir.llamadas == 0
    assert not (repo / "artifacts").exists()


def test_otra_version_de_ingesta_reconvierte(repo, pdf, monkeypatch):
    def subir_version():
        monkeypatch.setattr(ingesta, "VERSION_INGESTA", ingesta.VERSION_INGESTA + 1)

    llamadas, primera, segunda = _ingestar_dos_veces(repo, pdf, antes_de_la_segunda=subir_version)
    assert llamadas == 2
    assert primera != segunda
