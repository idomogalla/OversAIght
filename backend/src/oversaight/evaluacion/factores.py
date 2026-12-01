"""Factores: la regla de experimentos (`evaluation/matching.py`, `match_factors`) reescrita tal cual.

Un factor extraído se respalda en el factor anotado de la misma clase cuyo párrafo (`region`) contiene su
cita: al menos el 70 % de sus palabras, o la frase inicial del factor anotado. Una cita de menos de cuatro
palabras tiene que contener esa frase inicial. Entre los factores anotados que superan el umbral, gana el de
mejor desempate: la cita contigua dentro del párrafo y, mejor aún, la frase inicial.

Varias predicciones pueden caer en el mismo factor anotado (el sistema separó un párrafo en dos): cada una
es `respaldado` y cuenta para la precisión; el factor es `encontrado` una vez y cuenta para el recall.
`categoria` y `polaridad` se puntúan en cada predicción respaldada. Clase y polaridad se traducen al
vocabulario del ground truth (`rating_driver` → `factor_calificacion`, `positive` → `positiva`…).
"""
import re

from oversaight.base import claves
from oversaight.evaluacion.dataset import Factor, Informe
from oversaight.evaluacion.matching import Dato, atributo, procedencia
from oversaight.numbers import fold

CLASE = {"rating_driver": "factor_calificacion", "upgrade_trigger": "condicion_suba",
         "downgrade_trigger": "condicion_baja"}
POLARIDAD = {"positive": "positiva", "negative": "negativa", "mixed": "mixta"}
UMBRAL = 0.7


def _tokens(texto: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", fold(texto or ""))


def _puntaje(cita: str, region: set[str], region_texto: str, inicio: str) -> tuple[float, float]:
    """(contenido, desempate) de una cita contra el párrafo anotado y su frase inicial."""
    palabras = _tokens(cita)
    if not palabras:
        return 0.0, 0.0
    texto = " ".join(palabras)
    contenido = sum(palabra in region for palabra in palabras) / len(palabras)
    empieza = inicio in texto or texto in inicio
    if empieza and len(palabras) >= 2:
        contenido = 1.0
    if len(palabras) < 4 and not empieza:
        contenido = min(contenido, 0.69)
    return contenido, contenido + (0.5 if texto in region_texto else 0) + (0.25 if empieza else 0)


def _mejor(factor: dict, anotados: list[Factor], indices: list[tuple]) -> int | None:
    """Índice del factor anotado que respalda al extraído, o `None`."""
    mejor, mejor_rango = None, -1.0
    for j, anotado in enumerate(anotados):
        if CLASE[factor["kind"]] != anotado.clase:
            continue
        puntaje, rango = 0.0, 0.0
        for evidencia in factor["evidence"]:
            contenido, desempate = _puntaje(evidencia["quote"], *indices[j])
            if contenido > puntaje or (contenido == puntaje and desempate > rango):
                puntaje, rango = contenido, desempate
        if puntaje >= UMBRAL and rango > mejor_rango:
            mejor, mejor_rango = j, rango
    return mejor


def puntuar(informe: Informe, extraidos: list[dict]) -> list[Dato]:
    """Los factores extraídos contra los anotados del informe, por clase, con categoría y polaridad."""
    anotados, doc_id = informe.factores, informe.doc_id
    indices = [(set(_tokens(a.region)), " ".join(_tokens(a.region)), " ".join(_tokens(a.cita)))
               for a in anotados]
    datos, encontrados = [], {}
    for factor in extraidos:
        clave = claves.clave_dict("factor", factor)
        j, revision = _mejor(factor, anotados, indices), procedencia(factor, clave)
        if j is None:
            datos.append(Dato(doc_id, CLASE[factor["kind"]], "inexistente", revision))
            continue
        encontrados.setdefault(j, revision)
        datos.append(Dato(doc_id, anotados[j].clase, "respaldado", revision))
        datos += atributo(doc_id, "categoria", anotados[j].categoria, factor["category"], revision)
        pol = POLARIDAD.get(factor["polarity"])
        datos += atributo(doc_id, "polaridad", anotados[j].polaridad, pol, revision)
    for j, anotado in enumerate(anotados):
        datos.append(Dato(doc_id, anotado.clase, "encontrado", encontrados[j])
                     if j in encontrados else Dato(doc_id, anotado.clase, "faltante"))
    return datos
