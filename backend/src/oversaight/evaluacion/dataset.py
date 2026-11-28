"""Ground truth de los 126 informes anotados a mano (`data/experimentos/ground_truth/`), como referencia del
evaluador, y la partición del catálogo del sistema.

Se leen `gt_informes.csv` (datos del informe y alcance), `gt_observaciones.csv` (celdas de los indicadores) y
`gt_ratings.csv` (notas); los factores y los eventos no se miden todavía. Formato en
`backend/experimentos/GUIA_GROUND_TRUTH.md`.

- **Cruce con el sistema:** el `doc_id` del ground truth no lleva el CUIT y el del catálogo sí; se cruzan por
  `sha256`, y el informe toma el `doc_id` y el `split` del catálogo (`data/corpus/manifest.csv`).
- **Alcance:** `*` es todo; una lista con `;` es solo eso; vacío es nada.
- **Celdas:** `valor` si está (punto decimal); si no, la lectura de `valor_literal`. La precisión es la
  cantidad de decimales impresa. Una celda `NA` o `-` no se puntúa y se guarda aparte, para no puntuar lo
  extraído sobre ella.
"""
import csv
from dataclasses import dataclass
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

Clave = tuple[str, str, int, str]


@dataclass(frozen=True)
class Celda:
    """Un indicador anotado en un período: valor, cota («>», «<»), decimales impresos y escala."""

    clave: Clave
    valor: Decimal
    cota: str | None
    decimales: int
    escala: str | None


@dataclass(frozen=True)
class Nota:
    """Una nota anotada: instrumento, tipo y ámbito en el vocabulario del sistema."""

    instrumento: str
    tipo: str
    ambito: str
    nota: str


@dataclass
class Informe:
    """Lo anotado de un informe, con el `doc_id` y el `split` del catálogo del sistema."""

    doc_id: str
    split: str
    alcance_metricas: frozenset[str] | None
    alcance_notas: frozenset[tuple[str, str | None]] | None
    datos: dict[str, str]
    celdas: list[Celda]
    sin_dato: set[Clave]
    notas: list[Nota]


def carpeta() -> Path:
    """Carpeta del ground truth."""
    return rutas.ruta_de_entrada(rutas.RAIZ / "data/experimentos/ground_truth")


def _filas(nombre: str) -> list[dict]:
    with (carpeta() / nombre).open(encoding="utf-8-sig", newline="") as archivo:
        return list(csv.DictReader(archivo))


def _alcance(texto: str) -> frozenset[str] | None:
    return None if texto.strip() == "*" else frozenset(p.strip() for p in texto.split(";") if p.strip())


def _alcance_notas(texto: str) -> frozenset[tuple[str, str | None]] | None:
    partes = _alcance(texto)
    if partes is None:
        return None
    pares = (parte.partition(":") for parte in partes)
    return frozenset((OBJETO[objeto], AMBITO[ambito] if ambito else None) for objeto, _, ambito in pares)


def _particion() -> dict[str, tuple[str, str]]:
    """`sha256` → (`doc_id`, `split`) del catálogo del sistema."""
    with (rutas.RAIZ / "data/corpus/manifest.csv").open(encoding="utf-8", newline="") as archivo:
        return {fila["sha256"]: (fila["doc_id"], fila["split"]) for fila in csv.DictReader(archivo)}


def _agregar_celda(informe: Informe, fila: dict) -> None:
    clave = (fila["indicador"], fila["fecha_cierre"], int(fila["meses"]), TIPO_PERIODO[fila["tipo_periodo"]])
    lectura = parse_value(fila["valor_literal"])
    if lectura.missing:
        informe.sin_dato.add(clave)
        return
    if fila["valor"]:
        valor, decimales = Decimal(fila["valor"]), len(fila["valor"].partition(".")[2])
    else:
        valor, decimales = lectura.value, len(fila["valor_literal"].partition(",")[2].rstrip("xX%) "))
    informe.celdas.append(Celda(clave, valor, lectura.qualifier, decimales, fila["escala"] or None))


def _informe(fila: dict, particion: dict[str, tuple[str, str]]) -> Informe:
    if fila["sha256"] not in particion:
        raise ValueError(f"{fila['doc_id']} del ground truth no está en el catálogo (sha256)")
    doc_id, split = particion[fila["sha256"]]
    return Informe(doc_id, split, _alcance(fila["alcance_metricas"]), _alcance_notas(fila["alcance_ratings"]),
                   {campo: fila[columna] for campo, columna in DATOS.items() if fila[columna]}, [], set(), [])


def cargar() -> list[Informe]:
    """Los informes anotados, con sus celdas (solo en ARS o sin moneda) y notas dentro del alcance."""
    particion = _particion()
    informes = {fila["doc_id"]: _informe(fila, particion) for fila in _filas("gt_informes.csv")}
    for fila in _filas("gt_observaciones.csv"):
        informe = informes[fila["doc_id"]]
        alcance = informe.alcance_metricas
        if fila["moneda"] in {"", "ARS"} and (alcance is None or fila["indicador"] in alcance):
            _agregar_celda(informe, fila)
    for fila in _filas("gt_ratings.csv"):
        tipo, ambito = OBJETO[fila["objeto"]], AMBITO[fila["ambito_moneda"]]
        nota = Nota(fila["instrumento"], tipo, ambito, fila["rating"])
        if en_alcance(informes[fila["doc_id"]].alcance_notas, nota.tipo, nota.ambito):
            informes[fila["doc_id"]].notas.append(nota)
    return list(informes.values())


def en_alcance(alcance: frozenset[tuple[str, str | None]] | None, tipo: str | None, ambito: str) -> bool:
    """Si una nota de ese tipo y ámbito entra en el alcance de notas (`unspecified` va con cualquiera)."""
    if alcance is None:
        return True
    return any(t == tipo and (a is None or ambito in {a, "unspecified"}) for t, a in alcance)
