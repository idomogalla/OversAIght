"""Respaldo del catálogo del sistema en los dos CSV de data/corpus/."""
import csv
import json
import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path
from tempfile import mkstemp

from oversaight import base, rutas
from oversaight.base import catalogo, escribir

# Encabezados que se conservan del manifest histórico, en el orden del respaldo.
COLUMNAS = {"doc_id": "doc_id", "file_name": "archivo", "sha256": "sha256", "issuer": "razon_social",
            "cuit": "cuit", "agency": "calificadora", "report_date": "fecha", "split": "split"}


def _conteos(con: sqlite3.Connection) -> dict:
    fila = con.execute("""SELECT count(*) AS informes, count(*) FILTER (WHERE split = 'holdout') AS holdout,
                          (SELECT count(*) FROM cnv_salteada) AS salteadas FROM catalogo""").fetchone()
    return dict(fila)


def _leer_csv(ruta: Path, necesarias: set[str]):
    try:
        entrada = ruta.open(encoding="utf-8-sig", newline="")
    except FileNotFoundError as error:
        raise base.CatalogoError(f"falta el archivo de respaldo {ruta}") from error
    with entrada as archivo:
        lector = csv.DictReader(archivo)
        if faltan := necesarias.difference(lector.fieldnames or ()):
            raise base.CatalogoError(f"{ruta.name}: faltan columnas {', '.join(sorted(faltan))}")
        yield from lector


def importar() -> dict:
    """Restaura los dos CSV juntos. Un error deja la carga disponible para reintentar."""
    carpeta = rutas.RAIZ / "data/corpus"
    with closing(base.escritura()) as con:
        base.migrar(con, hasta=base.VERSION_CATALOGO - 1)
        with base.migracion(con, base.MIGRACIONES / "0016_informe_catalogo.sql"):
            if con.execute("SELECT 1 FROM catalogo LIMIT 1").fetchone():
                raise base.CatalogoError("el catálogo ya tiene filas")
            try:
                for fila in _leer_csv(carpeta / "manifest.csv", {"doc_id", "file_name", "sha256", "split"}):
                    datos = {nombre: fila.get(col) or None for col, nombre in COLUMNAS.items()}
                    escribir.alta_catalogo(con, datos | {"fuentes": (fila.get("source") or "").split()})
                salteadas = carpeta / "cnv_salteadas.csv"  # nace con la primera salteada: puede faltar
                for fila in _leer_csv(salteadas, {"url", "motivo", "fecha"}) if salteadas.is_file() else ():
                    escribir.salteada(con, fila["url"], fila["motivo"], fila["fecha"])
            except sqlite3.IntegrityError as error:
                raise base.CatalogoError(f"respaldo del catálogo inválido: {error}") from error
            conteos = _conteos(con)
            if not conteos["informes"]:
                raise base.CatalogoError("manifest.csv está vacío: falta el catálogo para cargar --catalogo")
        base.migrar(con)
        return conteos


def _exportar_csv(ruta: Path, columnas, filas) -> None:
    """El temporal se crea junto al destino para que el reemplazo sea atómico."""
    fd, nombre = mkstemp(dir=ruta.parent)
    temporal = Path(nombre)
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as archivo:
            escritor = csv.writer(archivo, lineterminator="\n")
            escritor.writerow(columnas)
            escritor.writerows(filas)
        temporal.chmod(stat.S_IMODE(ruta.stat().st_mode) if ruta.exists() else 0o644)
        temporal.replace(ruta)
    finally:
        temporal.unlink(missing_ok=True)


def exportar() -> dict:
    """Exporta ambos CSV desde la misma instantánea de la base."""
    carpeta = rutas.RAIZ / "data/corpus"
    with closing(base.lectura()) as con:
        con.execute("BEGIN")
        catalogo.exigir(con)
        carpeta.mkdir(parents=True, exist_ok=True)
        filas = ((*[fila[col] for col in COLUMNAS.values()], " ".join(json.loads(fila["fuentes"])))
                 for fila in con.execute("SELECT * FROM catalogo ORDER BY rowid"))
        _exportar_csv(carpeta / "manifest.csv", [*COLUMNAS, "source"], filas)
        _exportar_csv(carpeta / "cnv_salteadas.csv", ("url", "motivo", "fecha"),
                      con.execute("SELECT url, motivo, fecha FROM cnv_salteada ORDER BY rowid"))
        return _conteos(con)
