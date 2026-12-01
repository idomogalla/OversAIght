"""Notas y sus atributos: cada nota extraída se empareja con una anotada.

- **Par:** el mismo tipo y un ámbito compatible (`unspecified` va con cualquiera). Se arma de forma voraz por
  puntaje: parecido de las palabras del instrumento, más la nota igual y el ámbito exacto. La nota acierta si
  coincide sin espacios ni mayúsculas.
- **Atributos** (`perspectiva`, `rating_watch`, `accion`, `rating_anterior`, `perspectiva_anterior`):
  sobre cada par, aunque la nota no coincida; una nota faltante no suma faltantes a sus atributos. La acción
  se traduce al vocabulario del ground truth (`affirmed` → `MANTIENE`…). `not_stated` es `null` (faltante), no
  `INDETERMINADA`: el sistema lo pone cuando la regla no encontró la acción. La acción anotada
  `INDETERMINADA` (el informe no la dice) también es `null`: `not_stated` ahí no cuenta, y una acción extraída
  es `inexistente`. La nota anterior se compara como la nota.
"""
import re

from oversaight.base import claves
from oversaight.escalas import normalizar
from oversaight.evaluacion.dataset import ATRIBUTOS_NOTA, Informe, Nota
from oversaight.evaluacion.matching import Dato, atributo, procedencia
from oversaight.numbers import fold

ACCION = {"assigned": "ASIGNA", "affirmed": "MANTIENE", "upgraded": "SUBE", "downgraded": "BAJA",
          "withdrawn": "RETIRA", "not_stated": None}
_CAMPO = {"perspectiva": "outlook", "rating_watch": "rating_watch", "accion": "action",
          "rating_anterior": "previous_rating", "perspectiva_anterior": "previous_outlook"}


def _palabras(texto: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", fold(texto or "")))


def _compatibles(nota: dict, anotada: Nota) -> bool:
    ambitos = {nota["currency_scope"], anotada.ambito}
    return nota["instrument_type"] == anotada.tipo and ("unspecified" in ambitos or len(ambitos) == 1)


def _puntaje(nota: dict, anotada: Nota) -> float:
    extraidas, anotadas = _palabras(nota["instrument"]), _palabras(anotada.instrumento)
    parecido = len(extraidas & anotadas) / len(extraidas | anotadas) if extraidas | anotadas else 0.0
    misma_nota = normalizar(nota["rating"]) == normalizar(anotada.nota)
    return parecido + 0.5 * misma_nota + 0.3 * (nota["currency_scope"] == anotada.ambito)


def _sin_duplicados(doc_id: str, notas: list[dict]) -> tuple[list[dict], list[Dato]]:
    vistas, unicas, duplicadas = set(), [], []
    for nota in notas:
        clave = (fold(nota["instrument"] or ""), nota["instrument_type"], nota["currency_scope"],
                 normalizar(nota["rating"]))
        if clave in vistas:
            clave_conf = claves.clave_dict("nota", nota)
            duplicadas.append(Dato(doc_id, "notas", "duplicado", procedencia(nota, clave_conf)))
        else:
            unicas.append(nota)
        vistas.add(clave)
    return unicas, duplicadas


def _extraido(nota: dict, nombre: str) -> str | None:
    valor = nota.get(_CAMPO[nombre])
    if nombre == "accion":
        return ACCION.get(valor)
    return normalizar(valor) if nombre == "rating_anterior" and valor else valor


def _par(doc_id: str, nota: dict, anotada: Nota) -> list[Dato]:
    """El veredicto de la nota y los de sus cinco atributos."""
    tipo = "acierto" if normalizar(nota["rating"]) == normalizar(anotada.nota) else "valor"
    exacto = nota["currency_scope"] == anotada.ambito
    rev = procedencia(nota, claves.clave_dict("nota", nota))
    datos = [Dato(doc_id, "notas", tipo, rev, ambito_exacto=exacto)]
    for nombre in ATRIBUTOS_NOTA:
        esperado = anotada.atributos.get(nombre)
        if nombre == "rating_anterior" and esperado:
            esperado = normalizar(esperado)
        if nombre == "accion" and esperado == "INDETERMINADA":
            esperado = None
        datos += atributo(doc_id, nombre, esperado, _extraido(nota, nombre), rev)
    return datos


def puntuar(informe: Informe, extraidas: list[dict]) -> list[Dato]:
    """Las notas extraídas contra las anotadas del informe, con sus atributos."""
    unicas, datos = _sin_duplicados(informe.doc_id, extraidas)
    pares = sorted(((-_puntaje(n, a), i, j) for i, n in enumerate(unicas) for j, a in enumerate(informe.notas)
                    if _compatibles(n, a)))
    libres_e, libres_a = set(range(len(unicas))), set(range(len(informe.notas)))
    for _, i, j in pares:
        if i in libres_e and j in libres_a:
            libres_e.remove(i)
            libres_a.remove(j)
            datos += _par(informe.doc_id, unicas[i], informe.notas[j])
    datos += [
        Dato(
            informe.doc_id,
            "notas",
            "inexistente",
            procedencia(unicas[i], claves.clave_dict("nota", unicas[i])),
        )
        for i in sorted(libres_e)
    ]
    datos += [Dato(informe.doc_id, "notas", "faltante") for _ in libres_a]
    return datos
