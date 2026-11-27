"""Tipografía del PDF (PyMuPDF): el nivel de cada título, los títulos partidos y el rótulo en negrita.

Docling marca todos los títulos como `section_header` de nivel 1, corta en dos un título largo y deja el
rótulo pegado al párrafo («Sólido perfil operativo: La compañía…»). Esto lo recupera de los tramos de texto
(spans) del PDF que caen dentro de la caja de cada ítem de la capa body, sin reconvertir. La letra de un
título es su tamaño, negrita y color dominantes, cada uno votado por caracteres no blancos.

- **Nivel:** si el informe tiene algún título en color (FIX: rojo; Moody's: azul), un `section_header` gris o
  negro es subsección (nivel 2), salvo que su tamaño sea mayor o igual al del título en color más grande: ese
  queda en nivel 1 («RESUMEN» en negro de 12 pt en la portada de Moody's). Un título en color, uno sin tramos
  (una página con OCR no tiene capa de texto) o cualquier título de un informe sin títulos en color no se
  anota y queda en el nivel 1 de Docling.
- **Título partido:** dos `section_header` seguidos de la misma página, con la misma letra, cuyas franjas
  horizontales se superponen, con el segundo debajo del primero a no más de una línea de ese tamaño, en el
  mismo bloque de texto de PyMuPDF, sin ser más ancho que el primero (la primera línea de un título partido
  es la llena) y con el primero largo (`LARGO_PARTIDO` veces el tamaño de la letra), son un solo título: el
  segundo continúa al primero (en uno de tres líneas, todas continúan al primero). Sin las tres últimas
  condiciones se unían dos títulos cortos apilados con la misma letra («Otras consideraciones» y
  «Consideraciones ambientales…», «Anexo» y «Anexo I: …», «Informe de Actualización» y «Calificaciones»).
- **Rótulo:** el tramo inicial en negrita de un párrafo, si termina en «:» y no es todo el párrafo. Se corta
  sobre el texto de Docling contando caracteres no blancos en NFKC (PyMuPDF y Docling pueden diferir en los
  espacios y en las ligaduras: «ﬁ» es un carácter en el PDF y «fi», dos, en Docling).

El resultado va a `tipografia.json`, al lado de `docling.json`, y lo aplica `documento.aplicar_tipografia`.
"""
import unicodedata
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

import pymupdf
from docling_core.types.doc import ContentLayer, DoclingDocument, TextItem

# Sube cuando un cambio de código altera `tipografia.json`: la ingesta lo vuelve a escribir.
VERSION_TIPOGRAFIA = 2
TITULOS = {"section_header"}
PARRAFOS = {"text", "paragraph"}  # un ítem de lista empieza con la viñeta, no con el rótulo
CROMA_MINIMA = 64  # diferencia entre el canal mayor y el menor (0-255) desde la que un color no es gris
MARGEN = 2  # puntos de tolerancia alrededor de la caja de Docling
LARGO_PARTIDO = 20  # ancho mínimo de la primera línea de un título partido, en tamaños de letra (~40 letras)
# Lo que lanza PyMuPDF con un archivo que no puede abrir (incluye el vacío): la ingesta sigue sin tipografía.
NoAbre = pymupdf.FileDataError

Caja = tuple[float, float, float, float]  # x0, y0, x1, y1 con origen arriba a la izquierda, como PyMuPDF


class Tramo(NamedTuple):
    """Un span de PyMuPDF: texto, si va en negrita, su color (RGB entero), su tamaño, su caja y su bloque."""

    texto: str
    negrita: bool
    color: int
    tamano: float
    caja: Caja
    bloque: int


class Letra(NamedTuple):
    """La letra dominante de un título: tamaño (al décimo de punto), negrita y color."""

    tamano: float
    negrita: bool
    color: int


class _Leido(NamedTuple):
    item: TextItem
    pagina: int
    caja: Caja
    tramos: list[Tramo]


class _Titulo(NamedTuple):
    ref: str
    pagina: int
    caja: Caja
    letra: Letra | None
    bloques: frozenset[int]


def _en_color(color: int) -> bool:
    canales = (color >> 16 & 0xFF, color >> 8 & 0xFF, color & 0xFF)
    return max(canales) - min(canales) >= CROMA_MINIMA


def _tramos(pagina: pymupdf.Page) -> list[Tramo]:
    """Los spans con texto de la página, en el orden en que los da PyMuPDF."""
    return [Tramo(span["text"], bool(span["flags"] & pymupdf.TEXT_FONT_BOLD), span["color"],
                  round(span["size"], 1), tuple(span["bbox"]), numero)
            for numero, bloque in enumerate(pagina.get_text("dict")["blocks"]) if bloque["type"] == 0
            for linea in bloque["lines"] for span in linea["spans"] if span["text"].strip()]


def _caja(doc: DoclingDocument, item: TextItem) -> Caja:
    prov = item.prov[0]
    caja = prov.bbox.to_top_left_origin(doc.pages[prov.page_no].size.height)
    return caja.l, caja.t, caja.r, caja.b


def _dentro(tramo: Tramo, caja: Caja) -> bool:
    """Si el centro del tramo cae dentro de la caja, con `MARGEN` de tolerancia."""
    x, y = (tramo.caja[0] + tramo.caja[2]) / 2, (tramo.caja[1] + tramo.caja[3]) / 2
    return caja[0] - MARGEN <= x <= caja[2] + MARGEN and caja[1] - MARGEN <= y <= caja[3] + MARGEN


def _no_blancos(texto: str) -> int:
    return len("".join(unicodedata.normalize("NFKC", texto).split()))


def _prefijo(texto: str, caracteres: int) -> str:
    """El comienzo de `texto` que tiene `caracteres` caracteres no blancos (contados en NFKC sobre el comienzo
    entero, no letra por letra: una letra con su acento suelto cuenta una vez)."""
    for fin in range(1, len(texto) + 1):
        if _no_blancos(texto[:fin]) >= caracteres:
            return texto[:fin]
    return texto


def _rotulo(texto: str, tramos: list[Tramo]) -> str | None:
    """El tramo inicial en negrita del párrafo, si termina en «:» y no es todo el párrafo."""
    negritas = 0
    for tramo in tramos:
        if not tramo.negrita:
            break
        negritas += _no_blancos(tramo.texto)
    if not negritas or negritas >= _no_blancos(texto):
        return None
    prefijo = _prefijo(texto, negritas)
    return prefijo if prefijo.endswith(":") else None


def _letra(tramos: list[Tramo]) -> Letra | None:
    """El tamaño, la negrita y el color dominantes de los tramos, votados por caracteres no blancos."""
    if not tramos:
        return None
    votos = {campo: Counter() for campo in Letra._fields}
    for tramo in tramos:
        for campo, contador in votos.items():
            contador[getattr(tramo, campo)] += _no_blancos(tramo.texto)
    return Letra(*(votos[campo].most_common(1)[0][0] for campo in Letra._fields))


def _niveles(letras: dict[str, Letra]) -> dict[str, int]:
    """Nivel 2 para cada título gris o negro más chico que el título en color más grande del informe."""
    en_color = [letra.tamano for letra in letras.values() if _en_color(letra.color)]
    if not en_color:
        return {}
    tope = max(en_color)
    return {ref: 2 for ref, letra in letras.items() if not _en_color(letra.color) and letra.tamano < tope}


def _continua(primero: _Titulo, segundo: _Titulo) -> bool:
    """Si `segundo` es la línea siguiente de `primero`: misma página, letra y bloque, misma franja, justo
    debajo y no más ancho; `primero`, largo."""
    if primero.letra is None or primero.letra != segundo.letra or primero.pagina != segundo.pagina:
        return False
    misma_franja = primero.caja[0] < segundo.caja[2] and segundo.caja[0] < primero.caja[2]
    debajo = primero.caja[1] < segundo.caja[1] and segundo.caja[1] - primero.caja[3] <= primero.letra.tamano
    ancho = primero.caja[2] - primero.caja[0]
    angosto = segundo.caja[2] - segundo.caja[0] <= ancho and ancho >= LARGO_PARTIDO * primero.letra.tamano
    return misma_franja and debajo and angosto and bool(primero.bloques & segundo.bloques)


def _leidos(doc: DoclingDocument, archivo: pymupdf.Document) -> Iterator[_Leido | None]:
    """Cada ítem de la capa body: título o párrafo con su caja y sus tramos; `None` para cualquier otro."""
    paginas = {}
    for item, _ in doc.iterate_items(included_content_layers={ContentLayer.BODY}):
        if not isinstance(item, TextItem) or not item.prov or item.label.value not in TITULOS | PARRAFOS:
            yield None
            continue
        numero = item.prov[0].page_no
        if numero not in paginas:
            paginas[numero] = _tramos(archivo[numero - 1])
        caja = _caja(doc, item)
        yield _Leido(item, numero, caja, [tramo for tramo in paginas[numero] if _dentro(tramo, caja)])


def leer(pdf: Path, doc: DoclingDocument) -> dict:
    """Los niveles de los títulos, los títulos partidos y los rótulos de `doc`, leídos de `pdf`."""
    letras, continuaciones, rotulos, anterior = {}, {}, {}, None
    with pymupdf.open(pdf) as archivo:
        for leido in _leidos(doc, archivo):
            titulo = None
            if leido and leido.item.label.value in TITULOS:
                titulo = _Titulo(leido.item.self_ref, leido.pagina, leido.caja, _letra(leido.tramos),
                                 frozenset(tramo.bloque for tramo in leido.tramos))
                if titulo.letra:
                    letras[titulo.ref] = titulo.letra
                if anterior and _continua(anterior, titulo):
                    continuaciones[titulo.ref] = continuaciones.get(anterior.ref, anterior.ref)
            elif leido and (rotulo := _rotulo(leido.item.text, leido.tramos)):
                rotulos[leido.item.self_ref] = rotulo
            anterior = titulo
    return {"version": VERSION_TIPOGRAFIA, "pymupdf": pymupdf.__version__, "niveles": _niveles(letras),
            "continuaciones": continuaciones, "rotulos": rotulos}
