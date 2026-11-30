"""La marca y el valor de cada pedido, a partir de sus lecturas (decisión 9 de la spec D01b).

Cada lectura, para un pedido, trae un valor verificado, dice que no está o se agotó (falló la llamada, no
cumplió el esquema o su cita no verificó tras el reintento). La marca es una sola:
- `llm_propuesta_verificada`: alguna lectura trae un valor verificado. Por cada clave natural (indicador y
  período, o instrumento) va el contenido más repetido entre las lecturas que lo traen; empate, el de la
  primera. Que las lecturas coincidan o no lo calcula D02, no esto;
- `null_confirmado`: un `null` cuyas lecturas dicen todas que no está;
- `llm_agotado`: ninguna lectura verificó y no todas dicen que no está. En un dato con incidencia, «no está»
  tampoco confirma nada: cuenta como agotado y el dato conserva el valor de las reglas.
"""
import json
from collections import Counter, defaultdict
from dataclasses import dataclass

from oversaight.base import claves
from oversaight.completado.lecturas import Lectura
from oversaight.completado.pedidos import AGOTADO, NULL_CONFIRMADO, VERIFICADA, Pedido
from oversaight.schema import MetricObservation, RatingObservation


@dataclass(frozen=True)
class Propuesta:
    """Lo que el LLM propone para un pedido: su marca, los datos elegidos (en JSON), las lecturas crudas y,
    si se agotó, el motivo."""

    pedido: Pedido
    marca: str
    datos: list[dict]
    lecturas: list[dict]
    motivo: str | None = None


def _clave(dato: object) -> str:
    if isinstance(dato, MetricObservation):
        return claves.metrica(dato)
    return claves.nota(dato) if isinstance(dato, RatingObservation) else ""


def _contenido(dato: object) -> object:
    if isinstance(dato, MetricObservation | RatingObservation):
        return claves.contenido(dato)
    return json.dumps({k: v for k, v in dato.items() if k != "evidence"}, sort_keys=True)


def _json(dato: object) -> dict:
    return dato.model_dump(mode="json") if isinstance(dato, MetricObservation | RatingObservation) else dato


def _estado(pedido: Pedido, lectura: Lectura) -> tuple[str, list]:
    propios = [item for item in lectura.items if item.pedido.clave == pedido.clave]
    datos = [item.dato for item in propios if item.dato is not None]
    if datos:
        return "valor", datos
    if lectura.fallo or any(item.motivo for item in propios):
        return "agotada", []
    return "no_esta", []


def _elegir(por_lectura: list[list]) -> list[dict]:
    """De cada clave, el contenido más repetido entre las lecturas (cada una vota una vez por clave)."""
    candidatos: dict[str, list] = defaultdict(list)
    for datos in por_lectura:
        for clave in dict.fromkeys(map(_clave, datos)):
            candidatos[clave].append(next(d for d in datos if _clave(d) == clave))
    elegidos = []
    for lista in candidatos.values():
        votos = Counter(map(_contenido, lista))
        elegidos.append(next(d for d in lista if votos[_contenido(d)] == max(votos.values())))
    return [_json(dato) for dato in elegidos]


def _cruda(pedido: Pedido, lectura: Lectura) -> dict:
    """Una lectura tal como respondió el LLM para este pedido, para que D02 calcule la coincidencia."""
    respuestas = [{"respuesta": item.crudo, "verificada": item.dato is not None, "motivo": item.motivo}
                  for item in lectura.items if item.pedido.clave == pedido.clave]
    return {"lectura": lectura.indice, "reintento": lectura.reintento, "fallo": lectura.fallo,
            "fallo_reintento": lectura.fallo_reintento, "sin_respuesta": lectura.sin_respuesta,
            "respuestas": respuestas}


def combinar(pedido: Pedido, lecturas: list[Lectura]) -> Propuesta:
    """La propuesta de un pedido a partir de sus lecturas."""
    estados = [_estado(pedido, lectura) for lectura in lecturas]
    crudas = [_cruda(pedido, lectura) for lectura in lecturas]
    con_valor = [datos for estado, datos in estados if estado == "valor"]
    if con_valor:
        return Propuesta(pedido, VERIFICADA, _elegir(con_valor), crudas)
    if pedido.origen == "null" and all(estado == "no_esta" for estado, _ in estados):
        return Propuesta(pedido, NULL_CONFIRMADO, [], crudas)
    motivos = [r["motivo"] for c in crudas for r in c["respuestas"] if r["motivo"]]
    motivos += [f for c in crudas for f in (c["fallo"], c["fallo_reintento"]) if f]
    motivo = "; ".join(dict.fromkeys(motivos)) or "el LLM no lo encontró"
    return Propuesta(pedido, AGOTADO, [], crudas, motivo)
