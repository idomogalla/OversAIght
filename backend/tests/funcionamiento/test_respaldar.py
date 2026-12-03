"""Respaldo y regeneración por la CLI con bases temporales y lectores reales."""
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from base_falsa import fila_catalogo, sembrar
from typer.testing import CliRunner

from oversaight import base, rutas
from oversaight.cli import app


def _respaldar(*argumentos):
    salida = CliRunner().invoke(app, ["respaldar", *argumentos])
    assert salida.exit_code == 0, (salida.output, salida.exception)


def _marca(ruta, fin):
    carpeta = ruta.with_name(ruta.name + ".cierres")
    carpeta.mkdir(parents=True)
    marca = json.dumps({"ejecucion_id": "corrida", "fin": fin})
    (carpeta / "corrida.fin").write_text(marca, encoding="utf-8")


def test_rota_las_siete_copias_completas_y_conserva_la_inicial(repo, monkeypatch):
    carpeta = repo / "respaldos"
    monkeypatch.setenv("OVERSAIGHT_RESPALDOS", str(carpeta))
    sembrar(fila_catalogo("informe"))
    _respaldar("--inicial")
    inicial = carpeta / "oversaight-inicial.sqlite"
    primera = inicial.read_bytes()
    for numero in range(9):
        with closing(base.escritura()) as con:
            version = base.version(con)
            con.execute("INSERT INTO cnv_salteada VALUES (?, 'duplicado', '2026-12-02')", (str(numero),))
        _respaldar()
    _respaldar("--inicial")
    assert inicial.read_bytes() == primera
    copias = sorted(p for p in carpeta.iterdir() if p.suffix == ".sqlite" and p != inicial)
    assert len(copias) == 7
    for cantidad, archivo in enumerate(copias, 3):
        with closing(base.lectura(archivo)) as con:
            assert base.version(con) == version
            assert con.execute("SELECT count(*) FROM cnv_salteada").fetchone()[0] == cantidad


def test_regenera_desde_un_respaldo_nuevo_con_lector_y_cierres(repo, monkeypatch):
    pruebas = repo / "testing" / "pruebas.sqlite"
    monkeypatch.setenv("OVERSAIGHT_BASE_PRUEBAS", str(pruebas))
    sembrar(fila_catalogo("origen"))
    with closing(base.escritura()) as con:
        con.execute("INSERT INTO ejecucion (ejecucion_id,comando,inicio) VALUES ('corrida','extraer','hoy')")
    _respaldar("--pruebas")
    with closing(base.escritura(pruebas)) as con:
        con.execute("UPDATE catalogo SET razon_social = 'Solo testing'")
    _marca(rutas.base(), "fin de producción")
    _marca(pruebas, "fin de testing")
    consulta = "SELECT razon_social, fin FROM catalogo CROSS JOIN ejecucion"
    with closing(base.lectura(pruebas)) as anterior:
        anterior.execute("BEGIN")
        assert tuple(anterior.execute(consulta).fetchone()) == ("Solo testing", None)
        _respaldar("--pruebas")
        assert tuple(anterior.execute(consulta).fetchone()) == ("Solo testing", None)
        with closing(base.escritura(pruebas)) as nueva:
            assert tuple(nueva.execute(consulta).fetchone()) == (None, "fin de producción")
            assert nueva.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        anterior.execute("COMMIT")
        assert tuple(anterior.execute(consulta).fetchone()) == (None, "fin de producción")
    assert not list(pruebas.with_name(pruebas.name + ".cierres").glob("*.fin"))


@pytest.mark.parametrize("alias", ["inicial", "diario", "produccion", "wal_inverso", "antes"])
def test_rechaza_destinos_que_comparten_datos_protegidos(repo, monkeypatch, alias):
    carpeta = repo / "respaldos"
    monkeypatch.setenv("OVERSAIGHT_RESPALDOS", str(carpeta))
    if alias == "wal_inverso":
        monkeypatch.setenv("OVERSAIGHT_BASE", str(repo / "testing.sqlite-wal"))
    sembrar(fila_catalogo("origen"))
    _respaldar("--inicial")
    inicial = carpeta / "oversaight-inicial.sqlite"
    contenido = inicial.read_bytes()
    pruebas = repo / "testing.sqlite"
    if alias == "diario":
        pruebas = carpeta / "oversaight-20000101-000000-000000.sqlite"
        base.copiar(pruebas)
    elif alias == "antes":
        pruebas = rutas.base().with_name(rutas.base().name + ".antes-v18")
    elif alias != "wal_inverso":
        os.link(inicial if alias == "inicial" else rutas.base(), pruebas)
    monkeypatch.setenv("OVERSAIGHT_BASE_PRUEBAS", str(pruebas))
    salida = CliRunner().invoke(app, ["respaldar", "--pruebas"])
    assert salida.exit_code == 1 and rutas.base().is_file()
    assert inicial.read_bytes() == contenido
    if alias == "diario":  # sin --pruebas, una Testing mal configurada no frena el respaldo de producción
        _respaldar()


def test_copia_sin_bloquear_produccion_y_con_los_fines_tardios(repo, monkeypatch):
    pruebas = repo / "testing.sqlite"
    monkeypatch.setenv("OVERSAIGHT_BASE_PRUEBAS", str(pruebas))
    sembrar(fila_catalogo("origen"))
    with closing(base.escritura()) as con:
        con.execute("INSERT INTO ejecucion (ejecucion_id,comando,inicio) VALUES ('corrida','extraer','hoy')")
    copiar = base.copiar

    def copiar_y_escribir(destino, ruta=None):
        copiar(destino, ruta)
        if ruta == rutas.base().resolve():  # una revisión y un cierre llegan con la copia ya tomada
            with closing(sqlite3.connect(rutas.base(), timeout=0, autocommit=True)) as con:
                con.execute("UPDATE ejecucion SET fin = 'tarde' WHERE fin IS NULL")

    monkeypatch.setattr(base, "copiar", copiar_y_escribir)
    _respaldar("--pruebas")
    for archivo in (*rutas.diarios(rutas.respaldos()), pruebas):
        with closing(base.lectura(archivo)) as con:
            assert con.execute("SELECT fin FROM ejecucion").fetchone()[0] == "tarde"


@pytest.mark.parametrize("dano", ["wal_ajeno", "ilegible"])
def test_regenera_testing_rota_o_con_wal_ajeno(repo, monkeypatch, dano):
    pruebas = repo / "testing.sqlite"
    monkeypatch.setenv("OVERSAIGHT_BASE_PRUEBAS", str(pruebas))
    sembrar(fila_catalogo("origen"))
    _marca(pruebas, "fin de testing")
    base.regenerar_pruebas()
    if dano == "ilegible":
        pruebas.write_bytes(b"no es una base" * 1000)
    else:  # el WAL sin aplicar de otra base, que SQLite reproduciría sobre la copia nueva
        ajena = repo / "ajena.sqlite"
        with closing(sqlite3.connect(ajena, autocommit=True)) as con:
            con.execute("PRAGMA journal_mode = WAL")
            con.execute("PRAGMA wal_autocheckpoint = 0")
            con.execute("CREATE TABLE ajena (x)")
            con.execute("INSERT INTO ajena VALUES (1)")
            wal = Path(f"{ajena}-wal").read_bytes()
        pruebas.unlink()
        Path(f"{pruebas}-wal").write_bytes(wal)
    base.regenerar_pruebas()
    with closing(base.escritura(pruebas)) as con:
        assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert con.execute("SELECT doc_id FROM catalogo").fetchone()[0] == "origen"
    assert [p.name for p in repo.iterdir() if p.name.startswith("testing")] == ["testing.sqlite"]
