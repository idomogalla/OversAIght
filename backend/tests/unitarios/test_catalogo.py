"""Migración con informes previos y respaldo completo del catálogo."""
import csv
import sqlite3
from contextlib import closing

import pytest

from oversaight import base
from oversaight.base import escribir, leer, respaldo

CAMPOS = ["doc_id", "file_name", "sha256", "issuer", "cuit", "agency", "report_date", "source", "split"]
FILA = ["a", "a.pdf", "hash-a", "Emisor", "", "Agencia", "2025-01-01", "url1 url2", "holdout"]
INFORME = """INSERT INTO informe (doc_id,sha256,incorporado_en,estado,run_id,config_hash)
             VALUES (?,?,'hoy','aprobado','r','c')"""


def _respaldo(repo, filas):
    carpeta = repo / "data/corpus"
    carpeta.mkdir(parents=True)
    with (carpeta / "manifest.csv").open("w", newline="", encoding="utf-8") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(CAMPOS)
        escritor.writerows(filas)
    (carpeta / "cnv_salteadas.csv").write_text(
        "url,motivo,fecha\nurl3,sin PDF,2025-01-01\n", encoding="utf-8")


def _estado():
    with closing(base.lectura()) as con:
        return [list(map(tuple, con.execute(sql))) for sql in (
            "SELECT * FROM catalogo ORDER BY doc_id", "SELECT * FROM cnv_salteada ORDER BY url")]


def test_respaldo_restaura_las_dos_tablas_y_rechaza_segunda_carga(repo, monkeypatch):
    _respaldo(repo, [FILA])
    conteos = {"informes": 1, "salteadas": 1, "holdout": 1}
    assert respaldo.importar() == conteos
    antes = _estado()
    assert antes == [[("a", "a.pdf", "hash-a", "Emisor", None, "Agencia", "2025-01-01", "holdout",
                       '["url1", "url2"]')], [("url3", "sin PDF", "2025-01-01")]]
    with pytest.raises(ValueError, match="ya tiene filas"):
        respaldo.importar()
    with closing(base.escritura()) as con:  # otra descarga ya salteó la misma URL
        escribir.salteada(con, "url3", "otro motivo", "2025-02-01")
    assert _estado() == antes
    assert respaldo.exportar() == conteos
    monkeypatch.setenv("OVERSAIGHT_BASE", str(repo / "restaurada.sqlite"))
    assert respaldo.importar() == conteos and _estado() == antes


def test_sin_csv_de_salteadas_carga_el_catalogo_sin_salteadas(repo):
    _respaldo(repo, [FILA])
    (repo / "data/corpus/cnv_salteadas.csv").unlink()
    assert respaldo.importar() == {"informes": 1, "salteadas": 0, "holdout": 1}


@pytest.mark.parametrize("columna", ["doc_id", "file_name", "sha256", "split"])
def test_csv_invalido_deshace_la_carga(repo, columna):
    fila = ["b", "b.pdf", "hash-b", *FILA[3:]]
    indice = CAMPOS.index(columna)
    fila[indice] = "invalida" if columna == "split" else FILA[indice]
    _respaldo(repo, [FILA, fila])
    with pytest.raises(ValueError):
        respaldo.importar()
    assert _estado() == [[], []]


def test_restaurar_deshace_ambos_csv_si_la_migracion_detecta_una_clave_huerfana(repo):
    _respaldo(repo, [FILA])
    with closing(base.escritura()) as con:
        base.migrar(con, hasta=14)
        con.execute(INFORME, ("a", "hash-a"))
        con.execute("PRAGMA foreign_keys = OFF")
        con.execute("UPDATE informe SET cuit = 'sin emisor'")
    with pytest.raises(base.CatalogoError, match="huérfanas.*a → emisor"):
        respaldo.importar()
    assert _estado() == [[], []]
    with closing(base.escritura()) as con:
        assert base.version(con) == 15
        con.execute("UPDATE informe SET cuit = NULL")
    assert respaldo.importar() == {"informes": 1, "salteadas": 1, "holdout": 1}


def test_buscar_excluye_el_holdout_antes_de_ordenar_y_limitar(repo, monkeypatch):
    _respaldo(repo, [FILA, ["b", "b.pdf", "hash-b", *FILA[3:-1], "produccion"]])
    respaldo.importar()
    with closing(base.escritura()) as con:
        con.executemany(INFORME, [("a", "hash-a"), ("b", "hash-b")])
        con.execute("INSERT INTO emisor(cuit) VALUES ('emisor')")
        con.execute("UPDATE informe SET cuit = 'emisor', fecha_publicacion = '2025-01-01'")
        con.executemany("""INSERT INTO fragmento (doc_id,orden,texto,bloque_refs)
                           VALUES (?,?,?,'[]')""",
                        [("a", i, "riesgo riesgo riesgo") for i in range(11)]
                        + [("b", 1, "un riesgo financiero leve")])
        assert [f["doc_id"] for f in leer.buscar(con, "riesgo", "emisor", "2025-02-01")] == ["b"]
        monkeypatch.setenv("OVERSAIGHT_ENTORNO", "produccion")
        assert [f["doc_id"] for f in leer.buscar(con, "riesgo", "emisor", "2025-02-01")] == ["a"] * 10


def test_migrar_conserva_las_hijas_y_las_vistas_y_rechaza_huerfanos(repo):
    with closing(base.escritura()) as con:
        base.migrar(con, hasta=14)
        con.execute(INFORME, ("a", "hash-a"))
        con.executescript("""
            INSERT INTO hecho (doc_id,clave,concepto,etiqueta_original,valor_literal,tipo,origen,
                               estado_revision,pagina,cita,evidencia)
              VALUES ('a','ventas','ventas','Ventas','8','currency','extracted','automatico',
                      1,'Ventas 8','[]');
            INSERT INTO nota (doc_id,clave,alcance_moneda,nota,accion,estado_revision,pagina,cita,evidencia)
              VALUES ('a','emisor','local','AAA','assigned','automatico',1,'AAA','[]');
            INSERT INTO factor (doc_id,clave,tipo,categoria,polaridad,enunciado,origen,
                                estado_revision,pagina,cita,evidencia)
              VALUES ('a','factor','rating_driver','otra','positive','Mejora','extracted','automatico',
                      1,'Mejora','[]');
            INSERT INTO pendiente (doc_id,clave,tipo_dato,ruta,dato,senales,run_id)
              VALUES ('a','otro','metrica','metrics[1]','{}','[]','r');
            INSERT INTO decision (doc_id,clave,decision,revisor,revisado_en)
              VALUES ('a','ventas','confirmar','revisor','hoy');
            INSERT INTO monitoreo (doc_id,run_id,motivo,modelo,comparaciones)
              VALUES ('a','r','downgrade','falso','[{"notches":1}]');
            INSERT INTO fragmento (doc_id,orden,texto,bloque_refs) VALUES ('a',1,'contenido','[]');
        """)
        vistas = [f[0] for f in con.execute("SELECT name FROM sqlite_schema WHERE type='view'")]
        objetos = vistas + ["informe", "hecho", "nota", "factor", "pendiente",
                            "fragmento", "decision", "monitoreo"]
        antes = [con.execute(f"SELECT * FROM {nombre}").fetchall() for nombre in objetos]
        with pytest.raises(ValueError, match="cargar --catalogo"):
            base.migrar(con)
        assert base.version(con) == 15
        con.execute("INSERT INTO catalogo(doc_id,archivo,sha256,split) VALUES ('b','b.pdf','hash-b','dev')")
        with pytest.raises(ValueError, match="catálogo"):
            base.migrar(con)
        assert base.version(con) == 15 and con.execute("PRAGMA foreign_keys").fetchone()[0]
        con.execute("INSERT INTO catalogo(doc_id,archivo,sha256,split) VALUES ('a','a.pdf','hash-a','dev')")
        assert base.migrar(con) == 16
        assert [con.execute(f"SELECT * FROM {nombre}").fetchall() for nombre in objetos] == antes
        assert con.execute("SELECT count(*) FROM fragmento_fts('contenido')").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            con.execute(INFORME, ("ausente", "hash-c"))
