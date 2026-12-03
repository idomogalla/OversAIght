"""Criterios 1 a 3 de D0o: `base.migrar` copia la base antes de aplicar migraciones pendientes, deja solo la
copia previa y, si la copia falla, no migra."""
from contextlib import closing
from pathlib import Path

import pytest
from base_falsa import fila_catalogo

from oversaight import base
from oversaight.base import escribir


def _base_en_v15(ruta):
    """Una base con catálogo en la versión 15: la 16 queda pendiente. Desde una base vacía no se copia."""
    conexion = base.escritura(ruta)
    base.migrar(conexion, hasta=15)
    escribir.alta_catalogo(conexion, fila_catalogo("DOC"))
    return conexion


def _sobrantes(ruta):
    """Las copias y los temporales a medias que quedaron junto a la base."""
    return sorted(p.name for p in ruta.parent.glob(f"{ruta.name}.*"))


def test_migrar_una_base_atrasada_deja_solo_la_copia_previa_y_la_base_migrada(repo):
    ruta = repo / "base.sqlite"
    conexion = _base_en_v15(ruta)
    (repo / "base.sqlite.antes-v3").write_bytes(b"copia de una migracion anterior")

    with closing(base.lectura(ruta)) as observador:
        # Otro migrador ve cuál sería su versión de partida mientras el primero atraviesa la v17.
        visibles = []
        conexion.set_trace_callback(lambda sql: visibles.append(base.version(observador))
                                    if "PRAGMA user_version = 17" in sql else None)
        assert base.migrar(conexion) > 15
        conexion.set_trace_callback(None)
    assert visibles == [15]

    assert _sobrantes(ruta) == ["base.sqlite.antes-v15"]
    with closing(base.lectura(repo / "base.sqlite.antes-v15")) as copia:
        assert base.version(copia) == 15
        assert [tuple(f) for f in copia.execute("SELECT doc_id FROM catalogo")] == [("DOC",)]
    conexion.close()


def test_migrar_una_base_al_dia_o_vacia_no_copia_nada(repo):
    vacia = repo / "vacia.sqlite"
    with closing(base.escritura(vacia)) as conexion:
        base.migrar(conexion, hasta=15)
    assert _sobrantes(vacia) == []

    ruta = repo / "base.sqlite"
    with closing(_base_en_v15(ruta)) as conexion:
        base.migrar(conexion)
        (repo / "base.sqlite.antes-v15").unlink()
        base.migrar(conexion)
    assert _sobrantes(ruta) == []


@pytest.mark.parametrize("etapa", ["copiar", "publicar"])
def test_si_la_copia_falla_la_base_queda_sin_migrar_y_sale_el_error(repo, monkeypatch, etapa):
    ruta = repo / "base.sqlite"
    conexion = _base_en_v15(ruta)

    def copia_rota(destino, origen=None):
        destino.write_bytes(b"a medias")
        raise OSError("disco lleno")

    def publicacion_rota(parcial, destino):
        assert parcial.stat().st_size > 0
        raise OSError("disco lleno")

    if etapa == "copiar":
        monkeypatch.setattr(base, "copiar", copia_rota)
    else:
        monkeypatch.setattr(Path, "replace", publicacion_rota)
    with pytest.raises(OSError, match="disco lleno"):
        base.migrar(conexion)

    assert base.version(conexion) == 15
    assert _sobrantes(ruta) == []
    conexion.close()
