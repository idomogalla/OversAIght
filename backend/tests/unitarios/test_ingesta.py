"""Criterio 1: un artefacto se reutiliza solo si coinciden el PDF, la configuración y la versión."""
from documentos_falsos import CONFIG, ConvertidorFalso, moodys_portada

from oversaight import ingesta
from oversaight.registro import Corrida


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


def test_otra_configuracion_reconvierte(repo, pdf):
    otra = {**CONFIG, "table_structure_mode": "FAST"}
    llamadas, primera, segunda = _ingestar_dos_veces(repo, pdf, segunda_config=otra)
    assert llamadas == 2
    assert primera != segunda
    assert (primera / "manifest.json").is_file()
    assert (segunda / "manifest.json").is_file()


def test_otra_version_de_ingesta_reconvierte(repo, pdf, monkeypatch):
    def subir_version():
        monkeypatch.setattr(ingesta, "VERSION_INGESTA", ingesta.VERSION_INGESTA + 1)

    llamadas, primera, segunda = _ingestar_dos_veces(repo, pdf, antes_de_la_segunda=subir_version)
    assert llamadas == 2
    assert primera != segunda
