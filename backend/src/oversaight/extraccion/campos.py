"""Paso 2, leer los datos del informe: emisor, fecha y tipo, con las regex del perfil.

Se buscan en la primera página (cuerpo, encabezados y pies), en orden de lectura: es donde los imprimen las
calificadoras, y así una fecha de balance de las páginas siguientes no pasa por fecha del informe. Los
patrones de fecha se prueban en el orden del perfil, cada uno sobre toda la página. Una fecha que no existe en
el calendario no se toma.
"""
import re
from datetime import date

from oversaight.documento import Documento, Item
from oversaight.extraccion.crudos import CampoLeido, Cita, Procedencia
from oversaight.extraccion.notas import cita
from oversaight.numbers import mes
from oversaight.perfiles import Variante


def _primera_pagina(documento: Documento) -> list[Item]:
    return [item for item in documento.items if item.pagina == 1]


def _campo(nombre: str, item: Item, coincidencia: re.Match, literal: str, valor: str) -> CampoLeido:
    texto = cita(item.texto, coincidencia.start(), coincidencia.end())
    procedencia = Procedencia(pagina=item.pagina, bloque_ref=item.bloque_ref, bbox=item.bbox)
    return CampoLeido(campo=nombre, literal=literal, valor=valor,
                      cita=Cita(texto=texto, procedencia=procedencia))


def _con_grupo(nombre: str, patron: re.Pattern | None, grupo: str, items: list[Item]) -> CampoLeido | None:
    """El primer texto donde la regex coincide; el literal es el grupo pedido."""
    for item in items:
        coincidencia = patron.search(item.texto) if patron else None
        if coincidencia and (literal := coincidencia.group(grupo)):
            return _campo(nombre, item, coincidencia, literal, literal.strip())
    return None


def _iso(coincidencia: re.Match) -> str | None:
    """La fecha en ISO, o `None` si le falta el día o no existe («31 de febrero»)."""
    partes = coincidencia.groupdict()
    if None in (partes.get("dia"), partes["mes"], partes["anio"]):
        return None
    numero_mes = mes(partes["mes"])
    if numero_mes is None:
        return None
    try:
        return date(int(partes["anio"]), numero_mes, int(partes["dia"])).isoformat()
    except ValueError:
        return None


def _fecha(variante: Variante, items: list[Item]) -> CampoLeido | None:
    """Los patrones del perfil en su orden, cada uno sobre toda la página: el primero es el más específico
    (en FIX, el pie con la fecha de publicación) y gana aunque otra fecha aparezca antes en el orden de
    lectura."""
    for patron in variante.fecha:
        for item in items:
            for coincidencia in patron.finditer(item.texto):
                if valor := _iso(coincidencia):
                    return _campo("report_date", item, coincidencia, coincidencia.group(0), valor)
    return None


def leer(variante: Variante, documento: Documento) -> list[CampoLeido]:
    """Los datos del informe que se encontraron (emisor, fecha y tipo); los que no, no figuran."""
    items = _primera_pagina(documento)
    encontrados = [_con_grupo("issuer_name", variante.emisor, "emisor", items), _fecha(variante, items),
                   _con_grupo("report_type", variante.tipo_informe, "tipo", items)]
    return [campo for campo in encontrados if campo is not None]
