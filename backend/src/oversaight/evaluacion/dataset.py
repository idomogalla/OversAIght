"""Ground truth del sistema (`data/sistema/ground_truth/`, fuera de git: se copia desde el Drive del grupo),
como referencia del evaluador, y la partición del catálogo del sistema: los 250 informes del piloto de D01b y
los de FIX y Moody's de los 126 anotados a mano (los `test` y los `dev` que no estaban en el piloto).

Se leen `gt_informes.csv` (datos del informe y alcance), `gt_observaciones.csv` (celdas de los indicadores),
`gt_ratings.csv` (notas y sus atributos) y `gt_factores.csv`; los eventos no se miden. Formato en
`backend/experimentos/GUIA_GROUND_TRUTH.md`.

- **Cruce con el sistema:** el ground truth se cruza con el catálogo por `sha256`, y el informe toma el
  `doc_id` y el `split` del catálogo (`data/corpus/manifest.csv`). Una fila cuyo `sha256` no está en el
  catálogo, con perfil o sin él, es un error que nombra el informe. Solo entran `dev` y `test`: las filas del
  `holdout` no se leen.
- **Lo pedido es estándar:** el alcance es `*` o vacío y no recorta nada (vacío = el informe no publica ese
  dato, y lo extraído ahí es inexistente). Una lista de ids o de objetos es un error que nombra el informe.
- **Calificadora sin perfil:** el informe no entra y se cuenta aparte, por partición (`dev` o `test`).
- **Celdas:** `valor` si está (punto decimal); si no, la lectura de `valor_literal`. La precisión es la
  cantidad de decimales impresa en `valor_literal` (`2,0x` se anota con `valor` 2 y tiene un decimal). Una
  celda `NA` o `-` no se puntúa y se guarda aparte, para no puntuar lo extraído sobre ella.
- **Factores:** cada fila de `gt_factores.csv` se valida al cargar (`doc_id` en `gt_informes.csv`, clase,
  categoría del catálogo, polaridad coherente con la clase, página entera ≥ 1, `cita` y `region` no vacías);
  una fila inválida hace fallar a `evaluar` con `gt_factores.csv:<línea>: <motivo>`. Las filas cuyo `doc_id`
  pertenece al `holdout` se saltean sin leer.
"""
import csv
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from oversaight import rutas
from oversaight.catalog import FACTOR_CATEGORIES
from oversaight.numbers import parse_value

OBJETO = {"EMISOR_LP": "issuer_long_term", "EMISOR_CP": "issuer_short_term",
          "INSTRUMENTO_DEUDA": "debt_instrument", "ACCIONES": "equity", "OTRO": "other"}
AMBITO = {"local": "local", "extranjera": "foreign", "no_declarado": "unspecified"}
TIPO_PERIODO = {"ANUAL": "fiscal_year", "PARCIAL": "interim", "LTM": "ltm"}
DATOS = {"issuer_name": "emisor", "agency": "calificadora", "report_date": "fecha_informe",
         "report_type": "tipo_informe"}
ATRIBUTOS_NOTA = ("perspectiva", "rating_watch", "accion", "rating_anterior", "perspectiva_anterior")
CLASES_FACTOR = {"factor_calificacion", "condicion_suba", "condicion_baja"}
POLARIDADES_FACTOR = {"positiva", "negativa", "mixta"}
SPLITS = ("dev", "test")

Clave = tuple[str, str, int, str]


@dataclass(frozen=True)
class Celda:
    """Un indicador anotado en un período: valor, cota («>», «<»), decimales impresos, escala y, en los
    períodos `PARCIAL`, si está anualizado."""

    clave: Clave
    valor: Decimal
    cota: str | None
    decimales: int
    escala: str | None
    anualizado: bool | None = None


@dataclass(frozen=True)
class Nota:
    """Una nota anotada: instrumento, tipo y ámbito en el vocabulario del sistema, y sus cinco atributos tal
    como los anota el ground truth (vacío = `None`)."""

    instrumento: str
    tipo: str
    ambito: str
    nota: str
    atributos: dict[str, str | None] = field(default_factory=dict)


@dataclass(frozen=True)
class Factor:
    """Un factor anotado: clase, categoría y polaridad del ground truth, su cita y el párrafo (`region`)."""

    clase: str
    categoria: str
    polaridad: str
    cita: str
    region: str


@dataclass
class Informe:
    """Lo anotado de un informe, con el `doc_id` y el `split` del catálogo del sistema."""

    doc_id: str
    split: str
    datos: dict[str, str]
    celdas: list[Celda] = field(default_factory=list)
    sin_dato: set[Clave] = field(default_factory=set)
    notas: list[Nota] = field(default_factory=list)
    factores: list[Factor] = field(default_factory=list)


def carpeta() -> Path:
    """Carpeta del ground truth."""
    return rutas.ruta_de_entrada(rutas.RAIZ / "data/sistema/ground_truth")


def _filas_numeradas(nombre: str) -> list[tuple[int, dict]]:
    """Las filas con la línea del archivo en que empiezan (un campo entre comillas puede ocupar varias)."""
    ruta = carpeta() / nombre
    if not ruta.is_file():  # no está en git: se copia desde el Drive del grupo
        raise FileNotFoundError(f"falta {ruta}: copiá los CSV del ground truth del sistema desde el Drive "
                                f"del grupo a {carpeta()}")
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        filas = []
        for fila in lector:  # las líneas en blanco no son filas: se cuenta hacia atrás desde el final
            saltos = sum(valor.count("\n") for valor in fila.values() if isinstance(valor, str))
            filas.append((lector.line_num - saltos, fila))
        return filas


def _filas(nombre: str) -> list[dict]:
    return [fila for _, fila in _filas_numeradas(nombre)]


def _particion() -> dict[str, tuple[str, str]]:
    """`sha256` → (`doc_id`, `split`) del catálogo del sistema."""
    with (rutas.RAIZ / "data/corpus/manifest.csv").open(encoding="utf-8", newline="") as archivo:
        return {fila["sha256"]: (fila["doc_id"], fila["split"]) for fila in csv.DictReader(archivo)}


def _vacio(texto: str) -> str | None:
    return texto.strip() or None


def _agregar_celda(informe: Informe, fila: dict) -> None:
    clave = (fila["indicador"], fila["fecha_cierre"], int(fila["meses"]), TIPO_PERIODO[fila["tipo_periodo"]])
    lectura = parse_value(fila["valor_literal"])
    if lectura.missing:
        informe.sin_dato.add(clave)
        return
    valor = Decimal(fila["valor"]) if fila["valor"] else lectura.value
    decimales = len(fila["valor_literal"].partition(",")[2].rstrip("xX%) "))
    anualizado = {"true": True, "false": False}.get(fila["anualizado"].strip().lower())
    escala = fila["escala"] or None
    informe.celdas.append(Celda(clave, valor, lectura.qualifier, decimales, escala, anualizado))


def _nota(fila: dict) -> Nota:
    atributos = {atributo: _vacio(fila[atributo]) for atributo in ATRIBUTOS_NOTA}
    return Nota(fila["instrumento"], OBJETO[fila["objeto"]], AMBITO[fila["ambito_moneda"]], fila["rating"],
                atributos)


def _campo(fila: dict, nombre: str) -> str:
    return (fila.get(nombre) or "").strip()


def _motivo_factor(fila: dict, gt_ids: set[str]) -> str | None:
    """Motivo de rechazo de una fila de `gt_factores.csv`, o `None` si es válida."""
    doc_id, clase, categoria = _campo(fila, "doc_id"), _campo(fila, "clase"), _campo(fila, "categoria")
    polaridad, pagina = _campo(fila, "polaridad"), _campo(fila, "pagina")
    reglas = [
        (doc_id not in gt_ids, f"doc_id {doc_id!r} no está en gt_informes.csv"),
        (clase not in CLASES_FACTOR, f"clase inválida {clase!r}"),
        (categoria not in FACTOR_CATEGORIES, f"categoría inválida {categoria!r}"),
        (polaridad not in POLARIDADES_FACTOR, f"polaridad inválida {polaridad!r}"),
        (clase == "condicion_suba" and polaridad != "positiva",
         "condicion_suba debe tener polaridad positiva"),
        (clase == "condicion_baja" and polaridad != "negativa",
         "condicion_baja debe tener polaridad negativa"),
        (not (pagina.isascii() and pagina.isdigit()) or int(pagina) < 1, f"pagina inválida {pagina!r}"),
        (not _campo(fila, "cita"), "cita vacía"),
        (not _campo(fila, "region"), "region vacía"),
    ]
    return next((motivo for falla, motivo in reglas if falla), None)


def _factor(fila: dict, linea: int, gt_ids: set[str]) -> Factor:
    motivo = _motivo_factor(fila, gt_ids)
    if motivo is not None:
        raise ValueError(f"gt_factores.csv:{linea}: {motivo}")
    return Factor(fila["clase"].strip(), fila["categoria"].strip(), fila["polaridad"].strip(),
                  fila["cita"].strip(), fila["region"].strip())


def _informe(fila: dict, doc_id: str, split: str) -> Informe:
    for columna in ("alcance_metricas", "alcance_ratings", "alcance_factores"):
        if fila.get(columna, "").strip() not in {"*", ""}:
            raise ValueError(f"{fila['doc_id']}: {columna} con lista; lo pedido es estándar (`*` o vacío)")
    return Informe(doc_id, split, {campo: fila[columna] for campo, columna in DATOS.items() if fila[columna]})


def _informes(agencias: set[str]) -> tuple[dict[str, Informe], Counter[str], set[str], set[str]]:
    """Los informes `dev` y `test` de las calificadoras con perfil, cuántos quedaron afuera por calificadora
    sin perfil, todos los `doc_id` de `gt_informes.csv` y los que pertenecen al `holdout`."""
    particion, informes, sin_perfil, todos, holdout = _particion(), {}, Counter(), set(), set()
    for fila in _filas("gt_informes.csv"):
        if fila["sha256"] not in particion:
            raise ValueError(f"{fila['doc_id']} del ground truth no está en el catálogo (sha256)")
        doc_id, split = particion[fila["sha256"]]
        todos.add(fila["doc_id"])
        if split not in SPLITS:  # el holdout (o lo que no sea dev ni test) no se lee
            holdout.add(fila["doc_id"])
            continue
        if fila["calificadora"] not in agencias:
            sin_perfil[split] += 1
            continue
        informes[fila["doc_id"]] = _informe(fila, doc_id, split)
    return informes, sin_perfil, todos, holdout


def cargar(agencias: set[str]) -> tuple[list[Informe], Counter[str]]:
    """Los informes anotados que se miden (celdas solo en ARS o sin moneda) y cuántos quedaron afuera por
    calificadora sin perfil, por partición; `agencias` son las calificadoras de los perfiles del sistema."""
    informes, sin_perfil, todos, holdout = _informes(agencias)
    for fila in _filas("gt_observaciones.csv"):
        if fila["doc_id"] in informes and fila["moneda"] in {"", "ARS"}:
            _agregar_celda(informes[fila["doc_id"]], fila)
    for fila in _filas("gt_ratings.csv"):
        if fila["doc_id"] in informes:
            informes[fila["doc_id"]].notas.append(_nota(fila))
    for linea, fila in _filas_numeradas("gt_factores.csv"):
        doc_id = _campo(fila, "doc_id")
        if doc_id in holdout:  # el holdout no se lee
            continue
        factor = _factor(fila, linea, todos)
        if doc_id in informes:
            informes[doc_id].factores.append(factor)
    return list(informes.values()), sin_perfil
