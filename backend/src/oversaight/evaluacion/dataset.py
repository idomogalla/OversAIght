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
- **Factores:** un informe con factores y todas sus `region` vacías es un error que nombra el informe.
"""
import csv
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from oversaight import rutas
from oversaight.numbers import parse_value

OBJETO = {"EMISOR_LP": "issuer_long_term", "EMISOR_CP": "issuer_short_term",
          "INSTRUMENTO_DEUDA": "debt_instrument", "ACCIONES": "equity", "OTRO": "other"}
AMBITO = {"local": "local", "extranjera": "foreign", "no_declarado": "unspecified"}
TIPO_PERIODO = {"ANUAL": "fiscal_year", "PARCIAL": "interim", "LTM": "ltm"}
DATOS = {"issuer_name": "emisor", "agency": "calificadora", "report_date": "fecha_informe",
         "report_type": "tipo_informe"}
ATRIBUTOS_NOTA = ("perspectiva", "rating_watch", "accion", "rating_anterior", "perspectiva_anterior")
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


def _filas(nombre: str) -> list[dict]:
    ruta = carpeta() / nombre
    if not ruta.is_file():  # no está en git: se copia desde el Drive del grupo
        raise FileNotFoundError(f"falta {ruta}: copiá los CSV del ground truth del sistema desde el Drive "
                                f"del grupo a {carpeta()}")
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        return list(csv.DictReader(archivo))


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


def _factor(fila: dict) -> Factor:
    return Factor(fila["clase"], fila["categoria"], fila["polaridad"], fila["cita"], fila["region"].strip())


def _informe(fila: dict, doc_id: str, split: str) -> Informe:
    for columna in ("alcance_metricas", "alcance_ratings", "alcance_factores"):
        if fila.get(columna, "").strip() not in {"*", ""}:
            raise ValueError(f"{fila['doc_id']}: {columna} con lista; lo pedido es estándar (`*` o vacío)")
    return Informe(doc_id, split, {campo: fila[columna] for campo, columna in DATOS.items() if fila[columna]})


def _informes(agencias: set[str]) -> tuple[dict[str, Informe], Counter[str]]:
    """Los informes `dev` y `test` de las calificadoras con perfil, por `doc_id` del ground truth, y cuántos
    de `dev` y de `test` quedaron afuera por calificadora sin perfil. Toda fila tiene que estar en el
    catálogo."""
    particion, informes, sin_perfil = _particion(), {}, Counter()
    for fila in _filas("gt_informes.csv"):
        if fila["sha256"] not in particion:
            raise ValueError(f"{fila['doc_id']} del ground truth no está en el catálogo (sha256)")
        doc_id, split = particion[fila["sha256"]]
        if split not in SPLITS:  # el holdout (o lo que no sea dev ni test) no se lee
            continue
        if fila["calificadora"] not in agencias:
            sin_perfil[split] += 1
            continue
        informes[fila["doc_id"]] = _informe(fila, doc_id, split)
    return informes, sin_perfil


def cargar(agencias: set[str]) -> tuple[list[Informe], Counter[str]]:
    """Los informes anotados que se miden (celdas solo en ARS o sin moneda) y cuántos quedaron afuera por
    calificadora sin perfil, por partición; `agencias` son las calificadoras de los perfiles del sistema."""
    informes, sin_perfil = _informes(agencias)
    for fila in _filas("gt_observaciones.csv"):
        if fila["doc_id"] in informes and fila["moneda"] in {"", "ARS"}:
            _agregar_celda(informes[fila["doc_id"]], fila)
    for nombre, leer, lista in (("gt_ratings.csv", _nota, "notas"), ("gt_factores.csv", _factor, "factores")):
        for fila in _filas(nombre):
            if fila["doc_id"] in informes:
                getattr(informes[fila["doc_id"]], lista).append(leer(fila))
    for gt_id, informe in informes.items():
        if informe.factores and not any(factor.region for factor in informe.factores):
            raise ValueError(f"{gt_id}: tiene factores y todas sus region están vacías")
    return list(informes.values()), sin_perfil
