"""Paso 2, leer las notas: en las celdas de las tablas y en los ítems del cuerpo, con la regex del perfil.

- **En una tabla:** el instrumento es el rótulo de la fila. La perspectiva sale de la propia celda
  («AA+.ar/EST»), de la columna `perspectiva` o de la fila siguiente si su rótulo es la perspectiva. La
  columna `anterior` da la nota y la perspectiva anteriores, y no cuenta como otra nota. Una tabla cuyo título
  coincide con `anteriores` («CALIFICACIONES ANTERIORES») da la nota anterior de cada instrumento, no notas
  vigentes.
- **En el texto:** Docling puede dejar instrumento, nota y perspectiva en ítems separados. El instrumento es
  el más cercano dentro del mismo ítem o, si no hay, el ítem anterior más cercano del mismo bloque que lo
  nombre. La perspectiva sale de la propia nota, del mismo ítem o del ítem siguiente del bloque. Un bloque es
  la serie de ítems seguidos de una página, sin un título en medio.

La acción se lee solo en el ítem o la fila de su nota, nunca en todo el documento. Si la misma nota del mismo
instrumento aparece dos veces (sin contar lo que va entre paréntesis, como «(ML)»), queda la primera en orden
de lectura.

Nota de emisor (spec D01c):
- **La tabla gana:** si una tabla dio la nota de emisor de un tipo y alcance, las del texto de ese tipo y
  alcance no se leen.
- **«a X desde Y»:** la nota que sigue a «desde» es la anterior y no se lee como otra nota. Las de emisor del
  mismo ítem quedan con la señal `nota_con_desde` (pendientes): cuál es la vigente lo revisa el LLM.
- **Definiciones y glosario:** no se leen notas en un párrafo que empieza con la nota y dos puntos («Categoría
  A(arg):», «→ BBB.ar:»), ni en tablas ni ítems de una sección `metodologia_glosario`.
"""
import re

from oversaight.documento import Celda, Documento, Item, Tabla
from oversaight.escalas import normalizar
from oversaight.extraccion.crudos import Cita, NotaLeida, Procedencia
from oversaight.extraccion.ubicar import contexto, cuerpo
from oversaight.numbers import fold
from oversaight.perfiles import Variante
from oversaight.schema import RatingAction
from oversaight.seccionado import Categorias
from oversaight.secciones import GLOSARIO

TOPE_CITA = 400
TOPE_ROTULO = 120  # un ítem más largo es un párrafo, no el rótulo de un instrumento
_TITULOS = {"section_header", "title"}
EMISOR = {"issuer_long_term", "issuer_short_term"}
_DESDE = re.compile(r"\bdesde\s+(?:la\s+)?(?:categor[ií]a\s+)?[\"'“”«]?\s*$", re.IGNORECASE)
_ANTES_DE_DEFINICION = re.compile(r"^[\W_]*(?:categor[ií]a\s+)?[\"'“«]?$", re.IGNORECASE)
_DOS_PUNTOS = re.compile(r"^[\"'”»*\s]*:")


def cita(texto: str, inicio: int, fin: int) -> str:
    """El texto entero si entra en la cita; si no, un recorte literal alrededor de [inicio, fin)."""
    if len(texto) <= TOPE_CITA:
        return texto
    desde = max(0, min(inicio - TOPE_CITA // 3, fin - TOPE_CITA))
    return texto[desde:desde + TOPE_CITA]


def es_definicion(variante: Variante, texto: str) -> bool:
    """Si el párrafo empieza con una nota y dos puntos: la definición de una categoría de la escala."""
    primera = variante.nota.search(texto)
    return bool(primera and _ANTES_DE_DEFINICION.match(texto[:primera.start()])
                and _DOS_PUNTOS.match(texto[primera.end():]))


def es_desde(texto: str, nota: re.Match) -> bool:
    """Si la nota sigue a «desde» («bajó a BBB(arg) desde A(arg)»): es la anterior, no otra vigente."""
    return bool(_DESDE.search(texto[max(0, nota.start() - 40):nota.start()]))


def accion(variante: Variante, texto: str) -> RatingAction:
    """La acción que nombra el texto según el perfil, o `not_stated`."""
    halladas = (nombre for nombre, patron in variante.acciones.items() if patron.search(texto))
    return next(halladas, "not_stated")


def _nota(variante: Variante, instrumento: str | None, nota: re.Match, texto: str) -> dict:
    """Campos de la nota que salen del instrumento, de la propia coincidencia y del texto que la contiene."""
    clase = variante.instrumento(instrumento) if instrumento else None
    tipo = clase[1] if clase else None
    perspectiva = nota.groupdict().get("perspectiva")
    return {"instrumento": instrumento, "instrument_type": tipo.instrument_type if tipo else None,
            "currency_scope": tipo.currency_scope if tipo else "unspecified",
            "escalas": tipo.escalas if tipo else [], "nota": nota.group("nota"),
            "perspectiva": variante.perspectiva(perspectiva) if perspectiva else None,
            "accion": accion(variante, texto)}


# --- Tablas ------------------------------------------------------------------------------------------

def _columnas(variante: Variante, tabla: Tabla) -> tuple[set[int], set[int]]:
    """Columnas de perspectiva y de nota anterior, según el encabezado (primera fila)."""
    def con(patron: re.Pattern | None) -> set[int]:
        """Columnas cuyo encabezado coincide con el patrón."""
        return {c.columna for c in tabla.filas[0] if patron and patron.search(c.texto)}
    anterior = con(variante.columnas.anterior)
    return con(variante.columnas.perspectiva) - anterior, anterior


def _procedencia_celda(tabla: Tabla, celda: Celda) -> Procedencia:
    pagina = tabla.paginas_por_fila[celda.fila]
    return Procedencia(pagina=pagina, bloque_ref=tabla.bloque_ref,
                       bbox=celda.bbox or dict(tabla.procedencia).get(pagina))


def _perspectiva_en(variante: Variante, tabla: Tabla, fila: int, columnas: set[int]) -> str | None:
    """La perspectiva de la fila en esas columnas, o en la fila siguiente si su rótulo es la perspectiva."""
    candidatas = [c for c in tabla.filas[fila] if c.columna in columnas]
    siguiente = tabla.filas[fila + 1] if fila + 1 < len(tabla.filas) else ()
    patron = variante.columnas.perspectiva
    if siguiente and patron and patron.search(siguiente[0].texto):
        candidatas += [c for c in siguiente if c.columna in columnas]
    return next((p for c in candidatas if (p := variante.perspectiva(c.texto))), None)


def _de_fila(variante: Variante, tabla: Tabla, fila: int) -> list[NotaLeida]:
    columnas_perspectiva, columnas_anterior = _columnas(variante, tabla)
    celdas = tabla.filas[fila]
    anteriores = [m for c in celdas if c.columna in columnas_anterior if (m := variante.nota.search(c.texto))]
    notas = []
    for celda in celdas[1:]:
        coincidencia = variante.nota.search(celda.texto)
        if celda.columna in columnas_anterior or not coincidencia:
            continue
        campos = _nota(variante, celdas[0].texto, coincidencia, " ".join(c.texto for c in celdas))
        campos["perspectiva"] = campos["perspectiva"] or _perspectiva_en(
            variante, tabla, fila, columnas_perspectiva | {celda.columna})
        notas.append(NotaLeida(
            **campos, anterior=anteriores[0].group("nota") if anteriores else None,
            perspectiva_anterior=_perspectiva_en(variante, tabla, fila, columnas_anterior),
            citas=[Cita(texto=cita(celda.texto, coincidencia.start(), coincidencia.end()),
                        procedencia=_procedencia_celda(tabla, celda))]))
    return notas


def de_tablas(variante: Variante, documento: Documento,
              categorias: Categorias) -> tuple[list[tuple[int, NotaLeida]], list[NotaLeida]]:
    """Las notas de las tablas, con el orden de su tabla, aparte de las de tablas de notas anteriores; las
    tablas del glosario no se leen."""
    vigentes, anteriores, desde = [], [], -1
    for tabla in sorted(documento.tablas, key=lambda t: t.orden):
        titulo = contexto(documento, tabla, desde)
        desde = tabla.orden
        if categorias.de(tabla.orden) == GLOSARIO:
            continue
        leidas = [nota for fila in range(len(tabla.filas)) for nota in _de_fila(variante, tabla, fila)]
        if variante.anteriores and variante.anteriores.search(titulo):
            anteriores += leidas
        else:
            vigentes += [(tabla.orden, nota) for nota in leidas]
    return vigentes, anteriores


# --- Texto -------------------------------------------------------------------------------------------

def bloques(items: list[Item]) -> list[list[Item]]:
    """Ítems seguidos de una misma página, cortados por cada título o sección."""
    resultado: list[list[Item]] = []
    pagina = None
    for item in items:
        if item.etiqueta in _TITULOS or item.pagina != pagina:
            resultado.append([])
        if item.etiqueta not in _TITULOS:
            resultado[-1].append(item)
        pagina = item.pagina
    return [bloque for bloque in resultado if bloque]


def _procedencia_item(item: Item) -> Procedencia:
    return Procedencia(pagina=item.pagina, bloque_ref=item.bloque_ref, bbox=item.bbox)


def _instrumento(variante: Variante, bloque: list[Item], k: int, posicion: int) -> tuple[str, Item] | None:
    """El instrumento más cercano a la nota en su ítem o, si no hay, el del ítem anterior más cercano."""
    item = bloque[k]
    cercanos = [m for i in variante.instrumentos for m in i.patron.finditer(item.texto)]
    if cercanos:
        return min(cercanos, key=lambda m: abs(m.start() - posicion)).group(0), item
    previo = next((i for i in reversed(bloque[:k]) if variante.instrumento(i.texto)), None)
    if previo is None:
        return None
    rotulo = previo.texto.strip()
    return (rotulo if len(rotulo) <= TOPE_ROTULO else variante.instrumento(rotulo)[0].group(0)), previo


def _perspectiva_rotulada(variante: Variante, texto: str) -> str | None:
    """La perspectiva que sigue al rótulo `columnas.perspectiva` («Perspectiva Estable»), o ninguna."""
    patron = variante.columnas.perspectiva
    rotulo = patron.search(texto) if patron else None
    return variante.perspectiva(texto[rotulo.end():rotulo.end() + 40]) if rotulo else None


def _de_item(variante: Variante, bloque: list[Item], k: int) -> list[NotaLeida]:
    item, notas = bloque[k], []
    if es_definicion(variante, item.texto):
        return []
    siguiente = bloque[k + 1].texto if k + 1 < len(bloque) else ""
    todas = list(variante.nota.finditer(item.texto))
    vigentes = [c for c in todas if not es_desde(item.texto, c)]
    for coincidencia in vigentes:
        hallado = _instrumento(variante, bloque, k, coincidencia.start())
        campos = _nota(variante, hallado[0] if hallado else None, coincidencia, item.texto)
        campos["perspectiva"] = (campos["perspectiva"]
                                 or _perspectiva_rotulada(variante, item.texto[coincidencia.end():])
                                 or _perspectiva_rotulada(variante, siguiente))
        citas = [Cita(texto=cita(item.texto, coincidencia.start(), coincidencia.end()),
                      procedencia=_procedencia_item(item))]
        if hallado and hallado[1] is not item:
            citas.append(Cita(texto=cita(hallado[1].texto, 0, 0), procedencia=_procedencia_item(hallado[1])))
        desde = len(vigentes) < len(todas) and campos["instrument_type"] in EMISOR
        notas.append(NotaLeida(**campos, anterior=None, perspectiva_anterior=None, citas=citas,
                               senales=["nota_con_desde"] if desde else []))
    return notas


def de_texto(variante: Variante, documento: Documento, categorias: Categorias) -> list[tuple[int, NotaLeida]]:
    """Las notas de los ítems del cuerpo, con su orden de lectura; los ítems del glosario no se leen."""
    return [(bloque[k].orden, nota) for bloque in bloques(cuerpo(documento))
            for k in range(len(bloque)) if categorias.de(bloque[k].orden) != GLOSARIO
            for nota in _de_item(variante, bloque, k)]


def _clave(nota: NotaLeida) -> str:
    """El instrumento para comparar: tipo y moneda si es el emisor (la tabla y el texto lo nombran distinto);
    si no, su nombre sin lo que va entre paréntesis («(ML)»)."""
    if nota.instrument_type in EMISOR:
        return f"{nota.instrument_type}:{nota.currency_scope}"
    return fold(re.sub(r"\([^)]*\)", "", nota.instrumento or ""))


def _con_anterior(nota: NotaLeida, anteriores: dict[str, NotaLeida]) -> NotaLeida:
    """Si la nota no trae la anterior y una tabla de anteriores tiene su instrumento, la toma con su cita."""
    previa = anteriores.get(_clave(nota)) if nota.anterior is None else None
    if previa is None:
        return nota
    return nota.model_copy(update={"anterior": previa.nota, "perspectiva_anterior": previa.perspectiva,
                                   "citas": nota.citas + previa.citas})


def leer(variante: Variante, documento: Documento, categorias: Categorias) -> list[NotaLeida]:
    """Las notas vigentes en orden de lectura, sin repetir la misma nota del mismo instrumento; la nota de
    emisor de una tabla gana sobre las del texto del mismo tipo y alcance."""
    vigentes, anteriores = de_tablas(variante, documento, categorias)
    de_tabla = {_clave(nota) for _, nota in vigentes if nota.instrument_type in EMISOR}
    del_texto = [(orden, nota) for orden, nota in de_texto(variante, documento, categorias)
                 if _clave(nota) not in de_tabla]
    por_instrumento: dict[str, NotaLeida] = {}
    for nota in anteriores:
        por_instrumento.setdefault(_clave(nota), nota)
    vistas, resultado = set(), []
    for _, nota in sorted(vigentes + del_texto, key=lambda p: p[0]):
        if (_clave(nota), normalizar(nota.nota)) not in vistas:
            vistas.add((_clave(nota), normalizar(nota.nota)))
            resultado.append(_con_anterior(nota, por_instrumento))
    return resultado
