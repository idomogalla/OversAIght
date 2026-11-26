"""Fragmentos del texto narrativo de un informe, para la búsqueda: uno por sección, sin tablas ni furniture.

Se toman los ítems de la capa `body` en orden de lectura. Un título (`title` o `section_header`) abre una
sección nueva, y su texto queda como `seccion` de los fragmentos que siguen. Los párrafos, ítems de lista y
notas al pie se juntan hasta `MAXIMO` caracteres; una sección más larga se parte en el límite de un ítem,
nunca a mitad de uno. Las tablas no son ítems de texto y los pies de tabla (`caption`) se dejan afuera.
"""
from dataclasses import dataclass, field

from oversaight.documento import Documento, Item

MAXIMO = 2000
TITULOS = {"title", "section_header"}
TEXTOS = {"text", "paragraph", "list_item", "footnote"}


@dataclass
class Fragmento:
    """Un bloque de texto de una sección, con las páginas y los `bloque_ref` de sus ítems."""

    seccion: str | None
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


def armar(documento: Documento) -> list[Fragmento]:
    """Los fragmentos del documento, en orden de lectura."""
    fragmentos: list[Fragmento] = []
    seccion, actual = None, Fragmento(None)
    for item in sorted(documento.items, key=lambda i: i.orden):
        if item.capa != "body" or not item.texto.strip():
            continue
        if item.etiqueta in TITULOS:
            fragmentos.append(actual)
            seccion = item.texto.strip()
            actual = Fragmento(seccion)
        elif item.etiqueta in TEXTOS:
            if actual.items and len(actual.texto) + len(item.texto) > MAXIMO:
                fragmentos.append(actual)
                actual = Fragmento(seccion)
            actual.items.append(item)
    fragmentos.append(actual)
    return [fragmento for fragmento in fragmentos if fragmento.items]
