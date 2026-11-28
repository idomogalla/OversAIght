"""La sección de cada ítem del cuerpo: qué título real le corresponde y con qué categoría.

Lo usan los fragmentos de texto (`base.fragmentos`) y la extracción (`extraccion`, que no lee variables del
glosario). Se toman los ítems de la capa `body` con texto, en orden de lectura. Un título (`title` o
`section_header`) abre una sección con la categoría que le dan las reglas de `secciones`, salvo que sea falso:
si las reglas lo dicen, si es el comienzo de un encabezado o pie del mismo informe o si se repite en
`REPETIDO_EN_PAGINAS` páginas o más. Cada texto va bajo el último título de su página o de la anterior cuya
franja horizontal se superpone con la suya (así la barra lateral de la portada no se queda con el texto de la
columna principal); si ninguno se superpone, o falta la caja, bajo el último. Un título de nivel 2 es
subsección del último título real de nivel 1 de su franja, y toma su categoría si ninguna regla la reconoce o
si la sección es texto fijo.
"""
import bisect
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from oversaight.documento import Bbox, Documento, Item
from oversaight.numbers import fold
from oversaight.secciones import OTRA, TEXTO_FIJO, Secciones

REPETIDO_EN_PAGINAS = 3
SUBSECCION = 2  # nivel de un título que cuelga de la última sección
TITULOS = {"title", "section_header"}


@dataclass(frozen=True)
class Titulo:
    """Un título real, con su categoría, su página, su caja y la sección de la que cuelga."""

    texto: str
    categoria: str
    pagina: int | None
    bbox: Bbox | None
    padre: "Titulo | None" = None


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


def _misma_franja(una: Bbox | None, otra: Bbox | None) -> bool:
    """Si las franjas horizontales de dos cajas se superponen (sin caja, sí)."""
    return una is None or otra is None or (una[0] < otra[2] and otra[0] < una[2])


def _misma_columna(titulo: Titulo, item: Item) -> bool:
    """Si el título es de la página del ítem o de la anterior y las franjas horizontales se superponen."""
    cerca = titulo.pagina is None or item.pagina is None or item.pagina - 1 <= titulo.pagina
    return cerca and _misma_franja(titulo.bbox, item.bbox)


def _titulo_de(item: Item, titulos: list[Titulo]) -> Titulo | None:
    """El último título de la misma columna que el ítem; si no hay ninguno, el último título."""
    mismo = next((titulo for titulo in reversed(titulos) if _misma_columna(titulo, item)), None)
    return mismo or (titulos[-1] if titulos else None)


def _titulo(item: Item, reglas: Secciones, calificadora: str | None, secciones: list[Titulo]) -> Titulo:
    """El título de un ítem. Una subsección cuelga de la última sección de su franja horizontal (la barra
    lateral no es padre de la columna principal, ni al revés) y toma su categoría si no tiene regla propia
    o si la sección es texto fijo."""
    padre = None
    if item.nivel == SUBSECCION:
        padre = next((s for s in reversed(secciones) if _misma_franja(s.bbox, item.bbox)), None)
    categoria = reglas.categoria(calificadora, item.texto)
    if padre and (categoria == OTRA or padre.categoria in TEXTO_FIJO):
        categoria = padre.categoria
    return Titulo(item.texto.strip(), categoria, item.pagina, item.bbox, padre)


def recorrer(documento: Documento, reglas: Secciones,
             calificadora: str | None) -> Iterator[tuple[Item, Titulo | None, bool]]:
    """Cada ítem del cuerpo con texto, en orden de lectura, con su título real (`None` antes del primero) y si
    el ítem es él mismo un título real. Los títulos falsos no se devuelven."""
    encabezados = _encabezados(documento)
    titulos: list[Titulo] = []
    secciones: list[Titulo] = []  # los títulos reales de nivel 1
    for item in sorted(documento.items, key=lambda i: i.orden):
        if item.capa != "body" or not item.texto.strip():
            continue
        if item.etiqueta in TITULOS:
            if not _es_falso(item.texto, reglas, calificadora, encabezados):
                titulos.append(_titulo(item, reglas, calificadora, secciones))
                secciones += [titulos[-1]] if item.nivel == 1 else []
                yield item, titulos[-1], True
            continue
        yield item, _titulo_de(item, titulos), False


@dataclass(frozen=True)
class Categorias:
    """La categoría de sección de cada ítem del cuerpo, por su orden de lectura."""

    ordenes: list[int]
    categorias: list[str]
    sin_titulo: str

    def de(self, orden: int) -> str:
        """La categoría del ítem de ese orden o, si no es un ítem de texto (una tabla), la del último ítem
        anterior; antes del primero, la de `sin_titulo`."""
        posicion = bisect.bisect_right(self.ordenes, orden) - 1
        return self.categorias[posicion] if posicion >= 0 else self.sin_titulo


def categorias(documento: Documento, reglas: Secciones, calificadora: str | None) -> Categorias:
    """Las categorías de sección del documento."""
    sin_titulo = reglas.sin_titulo(calificadora)
    pares = [(item.orden, titulo.categoria if titulo else sin_titulo)
             for item, titulo, _ in recorrer(documento, reglas, calificadora)]
    return Categorias([orden for orden, _ in pares], [categoria for _, categoria in pares], sin_titulo)
