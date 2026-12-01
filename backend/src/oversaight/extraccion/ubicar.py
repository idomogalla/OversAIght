"""Paso 1, ubicar: qué variante de diseño tiene el informe y qué tablas dice su perfil que hay que leer.

La variante es la primera del perfil cuyo `detectar` aparece en un texto del cuerpo. Una tabla se lee si su
contexto coincide con alguna zona de la variante. El contexto son los textos del cuerpo entre la tabla
anterior y ella (en su página o en la anterior), donde suelen ir el título, la sección y la escala, más las
filas de encabezado de la tabla.

Una zona `encabezado` solo mira las filas de encabezado (Docling a veces deja el título del anexo después de
su tabla) y no mira la portada, que resume el anexo. La tabla que ubica no tiene título.

Una tabla que no ubica ninguna zona es la continuación de la anterior si esta está ubicada por una zona sin
páginas fijas (o es a su vez continuación), termina en la página previa y tiene las mismas columnas, y entre
las dos no hay un título ni un texto que anuncie otra tabla (empieza con «Anexo» o coincide con una zona),
aunque Docling lo deje como texto: el «Resumen Financiero» de FIX que sigue en otra página sin título ni
períodos (un subtítulo suyo, como «Flujo de Caja», no corta). Un encabezado o pie de página no cuenta: está
fuera del cuerpo o se repite en el cuerpo de otra página a la misma altura (como «Finanzas Corporativas» y
el sector, que Docling deja en el cuerpo de los FIX). La continuación se une a la anterior como une la
ingesta las tablas partidas (`documento.unir`): una sola tabla, con el `bloque_ref` de la primera parte;
donde empieza cada parte, rige lo que declara su contexto (`cortes`: «(millones de USD, …)» en la primera
fila de la parte en dólares).
"""
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from oversaight.documento import Documento, Item, Tabla, unir
from oversaight.perfiles import Perfil, Variante, Zona
from oversaight.seccionado import TITULOS, Categorias
from oversaight.secciones import GLOSARIO

TOLERANCIA_ALTURA = 2  # puntos: el mismo texto en dos páginas a esta distancia vertical es de página
Unidas = Sequence[Sequence[str]]  # los `bloque_ref` de cada tabla unida con su continuación
ANEXO = re.compile(r"\s*anexo\b", re.IGNORECASE)  # un texto que empieza así abre otra tabla


@dataclass(frozen=True)
class Ubicada:
    """Una tabla que hay que leer, con su contexto y el texto que la ubicó (su título), si lo hay."""

    tabla: Tabla
    contexto: str
    titulo: str | None
    partes: tuple[str, ...] = ()  # los `bloque_ref` de las tablas unidas, si es una continuación
    cortes: tuple[tuple[int, str], ...] = ()  # fila donde empieza cada parte unida y su contexto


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


def de_ref(documento: Documento, bloque_ref: str | None, unidas: Unidas = ()) -> Ubicada | None:
    """La tabla con ese `bloque_ref` como la leyeron las reglas: unida a su continuación si un grupo de
    `unidas` empieza por ella, con el contexto de su primera parte y el de cada parte unida."""
    if not bloque_ref:
        return None
    refs = next((grupo for grupo in unidas if grupo[0] == bloque_ref), (bloque_ref,))
    por_ref = {t.bloque_ref: t for t in documento.tablas}
    partes = [por_ref[ref] for ref in refs if ref in por_ref]
    if not partes:
        return None
    cortes, fila = [], len(partes[0].filas)
    for parte in partes[1:]:
        cortes.append((fila, contexto_de(documento, parte)))
        fila += len(parte.filas)
    return Ubicada(unir(partes), contexto_de(documento, partes[0]), None,
                   tuple(p.bloque_ref for p in partes) if cortes else (), tuple(cortes))


def _columnas(tabla: Tabla) -> int:
    return max((len(fila) for fila in tabla.filas), default=0)


def _de_pagina(documento: Documento) -> set[str]:
    """Los textos que son encabezado o pie de página: fuera del cuerpo, o en el cuerpo de dos páginas a la
    misma altura (Docling deja «Finanzas Corporativas» en el cuerpo de algunas páginas de FIX, no de todas).
    Un título que se repite en otra página, a otra altura, no es de página."""
    alturas, fuera = defaultdict(list), set()
    for item in documento.items:
        if item.capa != "body":
            fuera.add(item.texto)
        elif item.bbox:
            alturas[item.texto].append((item.pagina, item.bbox[1]))
    return fuera | {texto for texto, vistas in alturas.items()
                    if any(p != q and abs(a - b) <= TOLERANCIA_ALTURA for p, a in vistas for q, b in vistas)}


def _separadores(documento: Documento, variante: Variante) -> list[Item]:
    """Los textos del cuerpo que cortan una continuación: los títulos y los que anuncian otra tabla (un anexo
    o el contexto de una zona), aunque Docling los deje como texto; no los encabezados o pies de página."""
    de_pagina = _de_pagina(documento)
    return [i for i in cuerpo(documento) if i.texto not in de_pagina and (
        i.etiqueta in TITULOS or ANEXO.match(i.texto)
        or any(not z.encabezado and z.contexto.search(i.texto) for z in variante.tablas))]


def _continua(separadores: list[Item], anterior: Ubicada | None, tabla: Tabla) -> bool:
    """Si `tabla` sigue a `anterior` (la tabla inmediata previa, si puede continuar) en la página siguiente,
    sin un separador en el medio."""
    if anterior is None or not anterior.tabla.procedencia or tabla.pagina is None:
        return False
    ultima = max(pagina for pagina, _ in anterior.tabla.procedencia)
    if tabla.pagina != ultima + 1 or _columnas(tabla) != _columnas(anterior.tabla):
        return False
    return not any(anterior.tabla.orden < i.orden < tabla.orden for i in separadores)


def _zona(zonas: list[Zona], tabla: Tabla, texto: str) -> tuple[Zona | None, str | None]:
    """La primera zona que ubica la tabla y el texto que la ubicó; sin título si es una zona `encabezado`,
    que no mira la portada."""
    encabezado = "\n".join(_encabezado(tabla))
    for zona in zonas:
        if zona.encabezado and tabla.pagina == 1:
            continue
        coincidencia = zona.contexto.search(encabezado if zona.encabezado else texto)
        if coincidencia and (zona.paginas is None or tabla.pagina in zona.paginas):
            return zona, None if zona.encabezado else coincidencia.group(0)
    return None, None


def tablas(documento: Documento, variante: Variante, categorias: Categorias) -> list[Ubicada]:
    """Las tablas cuyo contexto coincide con alguna zona de la variante, en orden de lectura, con las
    continuaciones unidas; las del glosario, que no es fuente de ninguna variable, no."""
    ubicadas, desde, anterior = [], -1, None  # `anterior`: la última ubicada, si puede seguir
    separadores = _separadores(documento, variante)
    for tabla in sorted(documento.tablas, key=lambda t: t.orden):
        texto = contexto(documento, tabla, desde)
        desde, previa, anterior = tabla.orden, anterior, None
        if categorias.de(tabla.orden) == GLOSARIO:
            continue
        zona, titulo = _zona(variante.tablas, tabla, texto)
        if zona is not None:
            ubicadas.append(Ubicada(tabla, texto, titulo))
            anterior = ubicadas[-1] if zona.paginas is None else None  # la de portada no sigue
        elif _continua(separadores, previa, tabla):
            partes = previa.partes or (previa.tabla.bloque_ref,)
            cortes = (*previa.cortes, (len(previa.tabla.filas), texto))
            anterior = Ubicada(unir([previa.tabla, tabla]), previa.contexto, previa.titulo,
                               (*partes, tabla.bloque_ref), cortes)
            ubicadas[-1] = anterior
    return ubicadas
