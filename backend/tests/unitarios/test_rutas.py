"""Criterio 5: una ruta de entrada fuera de data/, artifacts/ o runs/ se rechaza con un error claro."""
import pytest

from oversaight import rutas


def test_ruta_fuera_de_las_carpetas_permitidas_se_rechaza(repo):
    afuera = repo / "data" / ".." / "secretos" / "clave.pdf"
    with pytest.raises(ValueError, match=r"clave\.pdf.*fuera de"):
        rutas.ruta_de_entrada(afuera)

    adentro = repo / "data" / "corpus" / "pdf" / "informe.pdf"
    assert rutas.ruta_de_entrada(adentro) == adentro.resolve()
