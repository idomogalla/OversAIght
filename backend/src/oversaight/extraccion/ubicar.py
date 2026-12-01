"""Paso 1, ubicar: qué variante de diseño tiene el informe y qué tablas dice su perfil que hay que leer.

La variante es la primera del perfil cuyo `detectar` aparece en un texto del cuerpo. Una tabla se lee si su
contexto coincide con alguna zona de la variante. El contexto son los textos del cuerpo entre la tabla
anterior y ella (en su página o en la anterior), donde suelen ir el título, la sección y la escala, más las
filas de encabezado de la tabla.
"""
from dataclasses import dataclass

from oversaight.documento import Documento, Item, Tabla
from oversaight.perfiles import Perfil, Variante
from oversaight.seccionado import Categorias
from oversaight.secciones import GLOSARIO


@dataclass(frozen=True)
class Ubicada:
    """Una tabla que hay que leer, con su contexto y el texto que la ubicó (su título)."""

    tabla: Tabla
    contexto: str
    titulo: str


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


def contexto_de(documento: Documento, tabla: Tabla) -> str:
    """El contexto de una tabla como lo arma `tablas`: desde la tabla anterior en orden de lectura."""
    desde = max((otra.orden for otra in documento.tablas if otra.orden < tabla.orden), default=-1)
    return contexto(documento, tabla, desde)


def tablas(documento: Documento, variante: Variante, categorias: Categorias) -> list[Ubicada]:
    """Las tablas cuyo contexto coincide con alguna zona de la variante, en orden de lectura; las del
    glosario, que no es fuente de ninguna variable, no."""
    ubicadas, desde = [], -1
    for tabla in sorted(documento.tablas, key=lambda t: t.orden):
        texto = contexto(documento, tabla, desde)
        desde = tabla.orden
        if categorias.de(tabla.orden) == GLOSARIO:
            continue
        for zona in variante.tablas:
            coincidencia = zona.contexto.search(texto)
            if coincidencia and (zona.paginas is None or tabla.pagina in zona.paginas):
                ubicadas.append(Ubicada(tabla, texto, coincidencia.group(0)))
                break
    return ubicadas
