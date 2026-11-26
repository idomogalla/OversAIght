"""Lectura del `DoclingDocument` que dejó la ingesta: ítems y tablas, cada uno con su procedencia.

Es lo único que leen las etapas siguientes: nadie más abre `docling.json`. La procedencia de cada ítem es su
página, su `bloque_ref` (el `self_ref` de Docling), su `bbox` (l, t, r, b, con origen abajo a la izquierda,
como en el PDF), su capa (`body`, o `furniture` para encabezados y pies) y su `orden` de lectura, común a
ítems y tablas: así se sabe qué textos hay antes de una tabla. Las tablas partidas entre páginas se leen
unidas, según los grupos que decidió la ingesta y guardó en el manifest; cada celda trae su `bbox` si Docling
lo dio.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from docling_core.types.doc import BoundingBox, ContentLayer, DocItem, DoclingDocument, TableItem, TextItem

from oversaight import rutas

Bbox = tuple[float, float, float, float]


@dataclass(frozen=True)
class Item:
    """Un texto del documento (párrafo, título, ítem de lista, nota, encabezado o pie)."""

    texto: str
    etiqueta: str
    pagina: int | None
    bloque_ref: str
    bbox: Bbox | None
    capa: str
    orden: int


@dataclass(frozen=True)
class Celda:
    """Una posición de la grilla; una celda combinada se repite en cada posición que ocupa."""

    texto: str
    fila: int
    columna: int
    encabezado_columna: bool
    encabezado_fila: bool
    bbox: Bbox | None


@dataclass(frozen=True)
class Tabla:
    """Una tabla, unida si Docling la partió: el `bloque_ref` es el del primer fragmento."""

    bloque_ref: str
    filas: tuple[tuple[Celda, ...], ...]
    paginas_por_fila: tuple[int | None, ...]
    procedencia: tuple[tuple[int, Bbox], ...]  # página y bbox de cada fragmento
    capa: str
    orden: int

    @property
    def pagina(self) -> int | None:
        """Página del primer fragmento."""
        return self.procedencia[0][0] if self.procedencia else None


@dataclass(frozen=True)
class Documento:
    """Lo que la ingesta dejó de un PDF."""

    sha256: str
    config_hash: str
    paginas_ocr: tuple[int, ...]  # páginas que dispararon el OCR; vacío si no hubo
    items: tuple[Item, ...]
    tablas: tuple[Tabla, ...]


def _caja(doc: DoclingDocument, pagina: int, bbox: BoundingBox) -> Bbox:
    caja = bbox.to_bottom_left_origin(doc.pages[pagina].size.height)
    return caja.l, caja.t, caja.r, caja.b


def _procedencia(doc: DoclingDocument, item: DocItem) -> tuple[int | None, Bbox | None]:
    if not item.prov:
        return None, None
    prov = item.prov[0]
    return prov.page_no, _caja(doc, prov.page_no, prov.bbox)


def _orden(doc: DoclingDocument) -> dict[str, int]:
    """Posición de cada ítem y tabla en el orden de lectura de Docling, en todas las capas."""
    recorrido = doc.iterate_items(included_content_layers=set(ContentLayer))
    return {item.self_ref: n for n, (item, _) in enumerate(recorrido)}


def items(doc: DoclingDocument) -> tuple[Item, ...]:
    """Los textos de todas las capas, en el orden de lectura de Docling."""
    resultado = []
    for orden, (item, _) in enumerate(doc.iterate_items(included_content_layers=set(ContentLayer))):
        if isinstance(item, TextItem):
            pagina, bbox = _procedencia(doc, item)
            resultado.append(Item(item.text, item.label.value, pagina, item.self_ref, bbox,
                                  item.content_layer.value, orden))
    return tuple(resultado)


def _filas(doc: DoclingDocument, fragmento: TableItem, desde: int) -> list[tuple[Celda, ...]]:
    """Filas del fragmento; en una continuación (`desde` > 0) ninguna celda es encabezado de columnas."""
    pagina = _procedencia(doc, fragmento)[0]
    return [tuple(Celda(c.text, desde + i, j, c.column_header and not desde, c.row_header,
                        _caja(doc, pagina, c.bbox) if c.bbox and pagina else None)
                  for j, c in enumerate(fila))
            for i, fila in enumerate(fragmento.data.grid)]


def tablas(doc: DoclingDocument, grupos: list[list[str]]) -> tuple[Tabla, ...]:
    """Una tabla por grupo de `self_ref`, con las filas de sus fragmentos y la página de cada fila."""
    por_ref = {tabla.self_ref: tabla for tabla in doc.tables}
    orden = _orden(doc)
    resultado = []
    for grupo in grupos:
        fragmentos = [por_ref[ref] for ref in grupo]
        filas: list[tuple[Celda, ...]] = []
        paginas: list[int | None] = []
        for fragmento in fragmentos:
            nuevas = _filas(doc, fragmento, len(filas))
            filas += nuevas
            paginas += [_procedencia(doc, fragmento)[0]] * len(nuevas)
        procedencia = tuple(_procedencia(doc, f) for f in fragmentos if f.prov)
        resultado.append(Tabla(grupo[0], tuple(filas), tuple(paginas), procedencia,
                               fragmentos[0].content_layer.value, orden[grupo[0]]))
    return tuple(resultado)


def leer(carpeta: Path) -> Documento:
    """Lee un artefacto de la ingesta del sistema: la carpeta que devolvió `Ingesta.documento`.

    La carpeta se pide a la ingesta, que la calcula con la configuración vigente; no se busca a mano, así no
    se lee un artefacto de otra configuración. Una carpeta que no sea `artifacts/ingesta/<doc_id>/<config>/`
    se rechaza.
    """
    carpeta = rutas.ruta_de_entrada(carpeta)
    if carpeta.parent.parent != rutas.carpeta_ingesta().resolve():
        raise ValueError(f"{carpeta} no es un artefacto de la ingesta del sistema ({carpeta.parent.parent})")
    manifest = json.loads((carpeta / "manifest.json").read_text(encoding="utf-8"))
    doc = DoclingDocument.load_from_json(carpeta / "docling.json")
    return Documento(manifest["sha256"], manifest["config_hash"], tuple(manifest["paginas_ocr"]), items(doc),
                     tablas(doc, manifest["tablas"]))
