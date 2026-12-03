"""Fragmentos del texto narrativo de un informe, para la búsqueda: por sección, sin tablas ni descargo legal.

La sección de cada ítem la da `seccionado.recorrer`, que también usa la extracción. Se toman los ítems de la
capa `body` en orden de lectura. Un título (`title` o `section_header`) abre una
sección: su texto queda como `seccion` de los fragmentos que siguen, con la categoría que le dan las reglas
de `secciones`. Un título falso no abre sección y su texto sigue en la sección anterior; cuándo es falso lo
decide `seccionado` (reglas, encabezados y pies, `seccionado.REPETIDO_EN_PAGINAS`). Cada texto va bajo el
último título de su página o de la anterior cuya franja horizontal se superpone con la suya (así la barra
lateral de la portada no se queda con el texto de la columna principal); si ninguno se superpone, o falta
la caja, bajo el último. El texto anterior al primer título real queda sin sección, con la categoría que su
calificadora declara en `sin_titulo` (`otra` si no declara ninguna o si no se conoce la calificadora). Desde
el texto que abre el descargo legal hasta el próximo título real no se guarda nada.

Jerarquía (la tipografía de la ingesta, en `Item.nivel` e `Item.rotulo`): un título de nivel 2 es subsección
del último título real de nivel 1 cuya franja horizontal se superpone con la suya, que queda como
`seccion_padre` de sus fragmentos; si ninguna regla reconoce
la subsección, o si su sección es texto fijo (`TEXTO_FIJO`: la caja de la portada de Moody's), toma la
categoría de su sección. Un párrafo con rótulo abre un fragmento nuevo con ese `rotulo`
(que también sigue en el texto); los párrafos que lo siguen en la misma sección van en ese fragmento, salvo
que se parta por `MAXIMO`: la continuación no lleva rótulo. Si una regla de `secciones` reconoce el rótulo,
el fragmento toma esa categoría en vez de la de su sección.

Los párrafos, ítems de lista y notas al pie se juntan hasta `MAXIMO` caracteres; una sección más larga se
parte en el límite de un ítem, nunca a mitad de uno. Las tablas no son ítems de texto y los pies de tabla
(`caption`) se dejan afuera.
"""
from dataclasses import dataclass, field

from oversaight.documento import Documento, Item
from oversaight.seccionado import Titulo, recorrer
from oversaight.secciones import Secciones

MAXIMO = 2000
TEXTOS = {"text", "paragraph", "list_item", "footnote"}


@dataclass
class Fragmento:
    """Un bloque de texto de una sección, con su categoría, su sección padre, su rótulo, las páginas y los
    `bloque_ref` de sus ítems."""

    seccion: str | None
    categoria: str
    items: list[Item] = field(default_factory=list)
    seccion_padre: str | None = None
    rotulo: str | None = None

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


def _abrir(titulo: Titulo | None, rotulo: str | None, categoria: str | None) -> Fragmento:
    """`categoria`: la del texto sin título, o la que una regla le da al rótulo (manda sobre la sección)."""
    if titulo is None:
        return Fragmento(None, categoria, rotulo=rotulo)
    return Fragmento(titulo.texto, categoria or titulo.categoria,
                     seccion_padre=titulo.padre and titulo.padre.texto, rotulo=rotulo)


def armar(documento: Documento, reglas: Secciones, calificadora: str | None = None) -> list[Fragmento]:
    """Los fragmentos del documento, en orden de lectura, con la categoría de su sección."""
    sin_titulo = reglas.sin_titulo(calificadora)
    fragmentos, actual, de_actual, descargo = [], Fragmento(None, sin_titulo), None, False
    for item, titulo, es_titulo in recorrer(documento, reglas, calificadora):
        if es_titulo:
            descargo = False
            continue
        if item.etiqueta not in TEXTOS:
            continue
        descargo = descargo or reglas.es_descargo(calificadora, item.texto)
        if descargo:
            continue
        largo = actual.items and len(actual.texto) + len(item.texto) > MAXIMO
        if titulo is not de_actual or item.rotulo or largo:
            fragmentos.append(actual)
            por_rotulo = None
            if item.rotulo:
                secciones = (t.texto for t in (titulo, titulo and titulo.padre) if t)
                por_rotulo = reglas.categoria_rotulo(calificadora, item.rotulo, *secciones)
            actual = _abrir(titulo, item.rotulo, por_rotulo or (sin_titulo if titulo is None else None))
            de_actual = titulo
        actual.items.append(item)
    fragmentos.append(actual)
    return [fragmento for fragmento in fragmentos if fragmento.items]
