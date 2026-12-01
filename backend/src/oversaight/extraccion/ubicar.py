"""Paso 1, ubicar: qué variante de diseño tiene el informe y qué tablas dice su perfil que hay que leer.

La variante es la primera del perfil cuyo `detectar` aparece en un texto del cuerpo. Una tabla se lee si su
contexto coincide con alguna zona de la variante. El contexto son los textos del cuerpo entre la tabla
anterior y ella (en su página o en la anterior), donde suelen ir el título, la sección y la escala, más las
filas de encabezado de la tabla.

Una tabla que no ubica ninguna zona es la continuación de la anterior si esta está ubicada por una zona sin
páginas fijas (o es a su vez continuación), termina en la página previa, tiene las mismas columnas y no hay un
título entre las dos (uno repetido en otras páginas es un encabezado de página y no cuenta): el «Resumen
Financiero» de FIX que sigue en otra página sin título ni períodos. Se lee con el estado con el que terminó la
anterior (`tablas.leer`).
"""
from collections import defaultdict
from dataclasses import dataclass

from oversaight.documento import Documento, Item, Tabla
from oversaight.perfiles import Perfil, Variante
from oversaight.seccionado import TITULOS, Categorias
from oversaight.secciones import GLOSARIO


@dataclass(frozen=True)
class Ubicada:
    """Una tabla que hay que leer, con su contexto, el texto que la ubicó (su título) y, si es la continuación
    de otra, esa (`previa`)."""

    tabla: Tabla
    contexto: str
    titulo: str
    previa: "Ubicada | None" = None


def cuerpo(documento: Documento) -> list[Item]:
    """Los textos del cuerpo, sin encabezados ni pies de página."""
    return [item for item in documento.items if item.capa == "body"]


def variante(documento: Documento, perfil: Perfil) -> Variante | None:
    """La primera variante del perfil que aparece en el cuerpo, o `None` si ninguna aplica."""
    textos = [item.texto for item in cuerpo(documento)]
    return next((v for v in perfil.variantes if any(v.detectar.search(t) for t in textos)), None)


def _encabezado(tabla: Tabla) -> list[str]:
    """Texto de las filas de encabezado de columnas; si Docling no marcó ninguna, el de la primera fila."""
    marcadas = [fila for fila in tabla.filas if any(celda.encabezado_columna for celda in fila)]
    filas = marcadas or tabla.filas[:1]
    return [" ".join(celda.texto for celda in fila) for fila in filas]


def contexto(documento: Documento, tabla: Tabla, desde: int) -> str:
    """Textos del cuerpo entre el orden `desde` y la tabla, en su página o en la anterior, y su encabezado."""
    paginas = {tabla.pagina, (tabla.pagina or 0) - 1}
    previos = [i.texto for i in cuerpo(documento) if desde < i.orden < tabla.orden and i.pagina in paginas]
    return "\n".join(previos + _encabezado(tabla))


def _columnas(tabla: Tabla) -> int:
    return max((len(fila) for fila in tabla.filas), default=0)


def _titulos(documento: Documento) -> list[Item]:
    """Los títulos del cuerpo, salvo los que se repiten en otra página, en el cuerpo o fuera de él (un
    encabezado de página que Docling dejó en el cuerpo, como «Finanzas Corporativas» en FIX)."""
    titulos = [i for i in cuerpo(documento) if i.etiqueta in TITULOS]
    paginas = defaultdict(set)
    for item in documento.items:
        paginas[item.texto].add(item.pagina)
    return [item for item in titulos if len(paginas[item.texto]) == 1]


def _continua(titulos: list[Item], anterior: Ubicada | None, tabla: Tabla) -> bool:
    """Si `tabla` sigue a `anterior` (la tabla inmediata previa, si puede continuar) en la página siguiente,
    sin un título en el medio."""
    if anterior is None or not anterior.tabla.procedencia or tabla.pagina is None:
        return False
    ultima = max(pagina for pagina, _ in anterior.tabla.procedencia)
    titulo = any(anterior.tabla.orden < i.orden < tabla.orden for i in titulos)
    return tabla.pagina == ultima + 1 and _columnas(tabla) == _columnas(anterior.tabla) and not titulo


def tablas(documento: Documento, variante: Variante, categorias: Categorias) -> list[Ubicada]:
    """Las tablas cuyo contexto coincide con alguna zona de la variante, en orden de lectura; las del
    glosario, que no es fuente de ninguna variable, no."""
    ubicadas, desde, anterior, titulos = [], -1, None, _titulos(documento)  # `anterior`: puede seguir
    for tabla in sorted(documento.tablas, key=lambda t: t.orden):
        texto = contexto(documento, tabla, desde)
        desde, previa, anterior = tabla.orden, anterior, None
        if categorias.de(tabla.orden) == GLOSARIO:
            continue
        encabezado = "\n".join(_encabezado(tabla))
        for zona in variante.tablas:
            coincidencia = zona.contexto.search(encabezado if zona.encabezado else texto)
            if coincidencia and (zona.paginas is None or tabla.pagina in zona.paginas):
                ubicadas.append(Ubicada(tabla, texto, coincidencia.group(0)))
                anterior = ubicadas[-1] if zona.paginas is None else None  # la de portada no sigue
                break
        else:
            if _continua(titulos, previa, tabla):
                anterior = Ubicada(tabla, texto, previa.titulo, previa)
                ubicadas.append(anterior)
    return ubicadas
