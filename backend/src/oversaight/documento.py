"""Lectura del `DoclingDocument` que dejó la ingesta: ítems y tablas, cada uno con su procedencia.

Es lo único que leen las etapas siguientes: nadie más abre `docling.json`. La procedencia de cada ítem es su
página, su `bloque_ref` (el `self_ref` de Docling), su `bbox` (l, t, r, b, con origen abajo a la izquierda,
como en el PDF), su capa (`body`, o `furniture` para encabezados y pies) y su `orden` de lectura, común a
ítems y tablas: así se sabe qué textos hay antes de una tabla. Las tablas partidas entre páginas se leen
unidas, según los grupos que decidió la ingesta y guardó en el manifest; cada celda trae su `bbox` si Docling
lo dio.

Si la ingesta dejó `tipografia.json`, se aplica en el formato de Docling antes de leer: cada título anotado
toma su `level`; un título partido en dos líneas se une en el primero (las líneas siguientes salen de los
hijos de su padre y no se leen; siguen en `texts`, así que ningún `self_ref` se mueve), y cada párrafo con
rótulo pasa a un `InlineGroup` con dos textos, el rótulo en negrita (nuevo, al final de `texts`: no mueve
ningún `self_ref`) y el resto del párrafo (el ítem original). Ese grupo se lee como un solo `Item`, con el
texto completo, el `bloque_ref` original y su `rotulo`.
"""
import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from docling_core.types.doc import (
    BoundingBox,
    ContentLayer,
    DocItem,
    DocItemLabel,
    DoclingDocument,
    InlineGroup,
    RefItem,
    SectionHeaderItem,
    TableItem,
    TextItem,
)
from docling_core.types.doc.common.formatting import Formatting

from oversaight import rutas

Bbox = tuple[float, float, float, float]
TIPOGRAFIA = "tipografia.json"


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
    nivel: int = 1  # nivel del título (1 sección, 2 subsección); 1 en lo que no es título
    rotulo: str | None = None  # rótulo en negrita al comienzo del párrafo, que también está en `texto`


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


def unir(partes: Sequence[Tabla]) -> Tabla:
    """Las partes de una tabla partida como una sola, igual que la unión de la ingesta: el `bloque_ref`, la
    capa y el orden son los de la primera, y las filas siguen numerándose."""
    filas: list[tuple[Celda, ...]] = []
    for parte in partes:
        desde = len(filas)
        filas += [tuple(replace(celda, fila=desde + i) for celda in fila)
                  for i, fila in enumerate(parte.filas)]
    primera = partes[0]
    return Tabla(primera.bloque_ref, tuple(filas), tuple(p for t in partes for p in t.paginas_por_fila),
                 tuple(p for t in partes for p in t.procedencia), primera.capa, primera.orden)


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


def _rotulo_de(doc: DoclingDocument, item: TextItem) -> TextItem | None:
    """El rótulo del párrafo: el primer hijo, en negrita, del `InlineGroup` donde el párrafo es el segundo."""
    grupo = item.parent.resolve(doc) if item.parent else None
    if not isinstance(grupo, InlineGroup) or len(grupo.children) != 2 or grupo.children[1] != item.get_ref():
        return None
    primero = grupo.children[0].resolve(doc)
    negrita = isinstance(primero, TextItem) and primero.formatting and primero.formatting.bold
    return primero if negrita else None


def _es_rotulo(doc: DoclingDocument, item: TextItem) -> bool:
    """Si el texto es el rótulo de un párrafo (se lee dentro de ese párrafo)."""
    grupo = item.parent.resolve(doc) if item.parent else None
    if not isinstance(grupo, InlineGroup) or len(grupo.children) != 2 or grupo.children[0] != item.get_ref():
        return False
    parrafo = grupo.children[1].resolve(doc)
    return isinstance(parrafo, TextItem) and _rotulo_de(doc, parrafo) is item


def items(doc: DoclingDocument) -> tuple[Item, ...]:
    """Los textos de todas las capas, en el orden de lectura de Docling; un rótulo va dentro de su párrafo."""
    resultado = []
    for orden, (item, _) in enumerate(doc.iterate_items(included_content_layers=set(ContentLayer))):
        if not isinstance(item, TextItem) or _es_rotulo(doc, item):
            continue
        pagina, bbox = _procedencia(doc, item)
        nivel = item.level if isinstance(item, SectionHeaderItem) else 1
        rotulo = _rotulo_de(doc, item)
        texto = rotulo.text + item.text if rotulo else item.text
        resultado.append(Item(texto, item.label.value, pagina, item.self_ref, bbox, item.content_layer.value,
                              orden, nivel, rotulo.text if rotulo else None))
    return tuple(resultado)


def _con_rotulo(doc: DoclingDocument, parrafo: TextItem, rotulo: str) -> None:
    """Pone el párrafo en un `InlineGroup`, en su lugar, detrás de un texto nuevo con el rótulo en negrita."""
    padre = parrafo.parent.resolve(doc)
    posicion = padre.children.index(parrafo.get_ref())
    grupo = doc.add_inline_group(parent=padre, content_layer=parrafo.content_layer)
    padre.children.pop()  # `add_inline_group` lo agregó al final del padre
    padre.children[posicion] = grupo.get_ref()
    doc.add_text(DocItemLabel.TEXT, rotulo, parent=grupo, prov=parrafo.prov[0] if parrafo.prov else None,
                 formatting=Formatting(bold=True), content_layer=parrafo.content_layer)
    parrafo.parent = grupo.get_ref()
    grupo.children.append(parrafo.get_ref())
    parrafo.text = parrafo.text[len(rotulo):]
    parrafo.orig = parrafo.orig[len(rotulo):] if parrafo.orig.startswith(rotulo) else parrafo.text


def _unir(doc: DoclingDocument, continuacion: TextItem, primero: TextItem) -> None:
    """Suma el texto de `continuacion` al de `primero` y la saca de los hijos de su padre."""
    primero.text = f"{primero.text} {continuacion.text}"
    primero.orig = f"{primero.orig} {continuacion.orig}"
    continuacion.parent.resolve(doc).children.remove(continuacion.get_ref())


def aplicar_tipografia(doc: DoclingDocument, tipografia: dict) -> None:
    """Aplica `tipografia.json` sobre `doc`: el nivel de cada título, los títulos partidos y los rótulos."""
    for ref, nivel in tipografia["niveles"].items():
        titulo = RefItem(cref=ref).resolve(doc)
        if isinstance(titulo, SectionHeaderItem):
            titulo.level = nivel
    for ref, primero in tipografia.get("continuaciones", {}).items():  # la versión 1 no la trae
        continuacion, titulo = RefItem(cref=ref).resolve(doc), RefItem(cref=primero).resolve(doc)
        if isinstance(continuacion, SectionHeaderItem) and isinstance(titulo, SectionHeaderItem):
            _unir(doc, continuacion, titulo)
    for ref, rotulo in tipografia["rotulos"].items():
        parrafo = RefItem(cref=ref).resolve(doc)
        if isinstance(parrafo, TextItem) and parrafo.text.startswith(rotulo):
            _con_rotulo(doc, parrafo, rotulo)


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
    if (carpeta / TIPOGRAFIA).is_file():
        aplicar_tipografia(doc, json.loads((carpeta / TIPOGRAFIA).read_text(encoding="utf-8")))
    return Documento(manifest["sha256"], manifest["config_hash"], tuple(manifest["paginas_ocr"]), items(doc),
                     tablas(doc, manifest["tablas"]))
