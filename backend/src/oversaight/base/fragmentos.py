"""Fragmentos del texto narrativo de un informe, para la búsqueda: por sección, sin tablas ni descargo legal.

Se toman los ítems de la capa `body` en orden de lectura. Un título (`title` o `section_header`) abre una
sección: su texto queda como `seccion` de los fragmentos que siguen, con la categoría que le dan las reglas
de `secciones`. Un título falso no abre sección y su texto sigue en la sección anterior. Es falso si las
reglas lo dicen, si es el comienzo de un encabezado o pie del mismo informe o si se repite en
`REPETIDO_EN_PAGINAS` páginas o más. Cada texto va bajo el último título de su página o de la anterior
cuya franja horizontal se superpone con la suya (así la barra lateral de la portada no se queda con el texto
de la columna principal); si ninguno se superpone, o falta la caja, bajo el último. Desde el texto que abre el
descargo legal hasta el próximo título real no se guarda nada.

Los párrafos, ítems de lista y notas al pie se juntan hasta `MAXIMO` caracteres; una sección más larga se
parte en el límite de un ítem, nunca a mitad de uno. Las tablas no son ítems de texto y los pies de tabla
(`caption`) se dejan afuera.
"""
from collections import defaultdict
from dataclasses import dataclass, field

from oversaight.documento import Bbox, Documento, Item
from oversaight.numbers import fold
from oversaight.secciones import OTRA, Secciones

MAXIMO = 2000
REPETIDO_EN_PAGINAS = 3
TITULOS = {"title", "section_header"}
TEXTOS = {"text", "paragraph", "list_item", "footnote"}


@dataclass(frozen=True)
class _Titulo:
    texto: str
    categoria: str
    pagina: int | None
    bbox: Bbox | None


@dataclass
class Fragmento:
    """Un bloque de texto de una sección, con su categoría, las páginas y los `bloque_ref` de sus ítems."""

    seccion: str | None
    categoria: str
    items: list[Item] = field(default_factory=list)

    @property
    def texto(self) -> str:
        """El texto de los ítems, uno por línea."""
        return "\n".join(item.texto for item in self.items)

    @property
    def paginas(self) -> tuple[int | None, int | None]:
        """Primera y última página con texto del fragmento."""
        paginas = [item.pagina for item in self.items if item.pagina is not None]
        return (min(paginas), max(paginas)) if paginas else (None, None)

    @property
    def bloque_refs(self) -> list[str]:
        """El `self_ref` de Docling de cada ítem."""
        return [item.bloque_ref for item in self.items]


def _encabezados(documento: Documento) -> tuple[set[str], set[str]]:
    """Los textos de furniture del informe y los títulos que se repiten en muchas páginas (normalizados)."""
    furniture = {fold(i.texto) for i in documento.items if i.capa != "body" and i.texto.strip()}
    paginas = defaultdict(set)
    for item in documento.items:
        if item.capa == "body" and item.etiqueta in TITULOS:
            paginas[fold(item.texto)].add(item.pagina)
    return furniture, {titulo for titulo, vistas in paginas.items() if len(vistas) >= REPETIDO_EN_PAGINAS}


def _es_falso(titulo: str, reglas: Secciones, calificadora: str | None,
              encabezados: tuple[set[str], set[str]]) -> bool:
    furniture, repetidos = encabezados
    plano = fold(titulo)
    return (reglas.es_falso(calificadora, titulo) or plano in repetidos
            or any(texto.startswith(plano) for texto in furniture))


def _misma_columna(titulo: _Titulo, item: Item) -> bool:
    """Si el título es de la página del ítem o de la anterior y las franjas horizontales se superponen."""
    if titulo.bbox is None or item.bbox is None:
        return True
    cerca = titulo.pagina is None or item.pagina is None or item.pagina - 1 <= titulo.pagina
    return cerca and titulo.bbox[0] < item.bbox[2] and item.bbox[0] < titulo.bbox[2]


def _titulo_de(item: Item, titulos: list[_Titulo]) -> _Titulo | None:
    """El último título de la misma columna que el ítem; si no hay ninguno, el último título."""
    mismo = next((titulo for titulo in reversed(titulos) if _misma_columna(titulo, item)), None)
    return mismo or (titulos[-1] if titulos else None)


def armar(documento: Documento, reglas: Secciones, calificadora: str | None = None) -> list[Fragmento]:
    """Los fragmentos del documento, en orden de lectura, con la categoría de su sección."""
    encabezados = _encabezados(documento)
    titulos: list[_Titulo] = []
    fragmentos, actual, de_actual, descargo = [], Fragmento(None, OTRA), None, False
    for item in sorted(documento.items, key=lambda i: i.orden):
        if item.capa != "body" or not item.texto.strip():
            continue
        if item.etiqueta in TITULOS:
            if not _es_falso(item.texto, reglas, calificadora, encabezados):
                categoria = reglas.categoria(calificadora, item.texto)
                titulos.append(_Titulo(item.texto.strip(), categoria, item.pagina, item.bbox))
                descargo = False
            continue
        if item.etiqueta not in TEXTOS:
            continue
        descargo = descargo or reglas.es_descargo(calificadora, item.texto)
        if descargo:
            continue
        titulo = _titulo_de(item, titulos)
        if titulo is not de_actual or (actual.items and len(actual.texto) + len(item.texto) > MAXIMO):
            fragmentos.append(actual)
            actual = Fragmento(titulo.texto, titulo.categoria) if titulo else Fragmento(None, OTRA)
            de_actual = titulo
        actual.items.append(item)
    fragmentos.append(actual)
    return [fragmento for fragmento in fragmentos if fragmento.items]
