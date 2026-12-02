"""Detección del downgrade, en código: la nota de emisor de largo plazo del informe nuevo contra la del
anterior.

El anterior es el último informe del mismo CUIT y la misma calificadora publicado antes del nuevo (por
`fecha_publicacion`), de cualquier estado; sus notas cuentan solo si están vigentes (aprobadas o confirmadas).
Las dos notas se emparejan por alcance de moneda y se comparan por su posición en la versión de la escala
vigente en la fecha de cada informe: un número mayor es una nota peor. Sin downgrade, la detección devuelve un
motivo fijo (`upgrade`, `sin_cambio`, `sin_anterior`…). Solo se monitorean notas vigentes: una nota de emisor
que existe pero sigue pendiente da `nota_nueva_sin_aprobar`, y un informe sin ninguna, `sin_nota_de_emisor`.
Para auditar, la detección deja también las notas vigentes de emisor de largo plazo de cada informe que miró.
"""
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date

from oversaight.base import leer
from oversaight.escalas import Escala, en_escala, normalizar
from oversaight.perfiles import Perfil

LARGO_PLAZO = "issuer_long_term"


@dataclass(frozen=True)
class Deteccion:
    """Lo que decidió el código: si hay alerta, por qué, y los informes que mira el análisis.

    `comparaciones` trae las dos notas con su página y su cita (las ve el analista); `notas`, las notas
    vigentes de emisor de largo plazo de cada informe, por `doc_id`."""

    alerta: bool
    motivo: str
    nuevo: dict
    previos: tuple[dict, ...] = ()  # el anterior primero
    comparaciones: tuple[dict, ...] = field(default_factory=tuple)
    notas: dict[str, list[dict]] = field(default_factory=dict)


def escalas_largo_plazo(perfiles: Sequence[Perfil], calificadora: str) -> list[str]:
    """Las escalas contra las que el perfil de la calificadora comprueba la nota de emisor de largo plazo."""
    return sorted({nombre for perfil in perfiles if perfil.agencia == calificadora
                   for variante in perfil.variantes for instrumento in variante.instrumentos
                   if instrumento.instrument_type == LARGO_PLAZO for nombre in instrumento.escalas})


def posicion(nota: str, nombres: list[str], escalas: dict[str, Escala], fecha: date) -> int | None:
    """Posición de la nota en su escala vigente en `fecha` (0 = la mejor); `None` si no está en ninguna."""
    nombre = en_escala(nota, nombres, escalas, fecha)
    if nombre is None:
        return None
    vigente = next(version for version in escalas[nombre].versiones if version.rige(fecha))
    return [normalizar(simbolo) for simbolo in vigente.orden].index(normalizar(nota))


def _largo_plazo(conexion, doc_id: str) -> dict[str, dict]:
    """Las notas vigentes de emisor de largo plazo del informe, por alcance de moneda."""
    return {nota["alcance_moneda"]: nota for nota in leer.notas(conexion, doc_id)
            if nota["tipo_instrumento"] == LARGO_PLAZO}


def _comparar(nueva: dict, anterior: dict, fechas: tuple[str, str], nombres: list[str],
              escalas: dict[str, Escala]) -> dict:
    """Una comparación: las dos notas con su página y cita, y los notches (positivo = baja)."""
    hoy, antes = (posicion(n["nota"], nombres, escalas, date.fromisoformat(f))
                  for n, f in zip((nueva, anterior), fechas, strict=True))
    notches = None if hoy is None or antes is None else hoy - antes
    return {"alcance_moneda": nueva["alcance_moneda"], "notches": notches,
            "nueva": {c: nueva[c] for c in ("nota", "perspectiva", "pagina", "cita")},
            "anterior": {c: anterior[c] for c in ("nota", "perspectiva", "pagina", "cita")}}


def _motivo(comparaciones: list[dict]) -> str:
    """El motivo de las comparaciones: `downgrade` si alguna bajó."""
    notches = [c["notches"] for c in comparaciones if c["notches"] is not None]
    if not notches:
        return "nota_fuera_de_escala"
    if max(notches) > 0:
        return "downgrade"
    return "upgrade" if min(notches) < 0 else "sin_cambio"


def detectar(conexion, doc_id: str, n_previos: int, perfiles: Sequence[Perfil],
             escalas: dict[str, Escala]) -> Deteccion:
    """Compara el informe `doc_id`, que tiene que estar en la base, con su anterior."""
    deteccion = _detectar(conexion, doc_id, n_previos, perfiles, escalas)
    informes = (deteccion.nuevo, *deteccion.previos)
    return replace(deteccion, notas={i["doc_id"]: list(_largo_plazo(conexion, i["doc_id"]).values())
                                     for i in informes})


def _detectar(conexion, doc_id: str, n_previos: int, perfiles: Sequence[Perfil],
              escalas: dict[str, Escala]) -> Deteccion:
    """La decisión, sin las notas de cada informe. La calificadora del catálogo (el nombre del perfil,
    `FIX_SCR`) sale con el nombre de la calificadora (`FIX SCR`)."""
    agencias = {perfil.nombre: perfil.agencia for perfil in perfiles}
    def con_nombre(informe: dict) -> dict:
        return informe | {"calificadora": agencias.get(informe["calificadora"], informe["calificadora"])}
    del_catalogo = leer.informe(conexion, doc_id)
    nuevo = con_nombre(del_catalogo)
    if nuevo["fecha_publicacion"] is None:
        return Deteccion(False, "sin_fecha", nuevo)
    for campo in ("cuit", "calificadora"):
        if nuevo[campo] is None:
            return Deteccion(False, f"sin_{campo}", nuevo)
    previos = tuple(con_nombre(i) for i in leer.informes_previos(
        conexion, nuevo["cuit"], del_catalogo["calificadora"], nuevo["fecha_publicacion"], n_previos))
    if not previos:
        return Deteccion(False, "sin_anterior", nuevo)
    anterior, nuevas = previos[0], _largo_plazo(conexion, doc_id)
    if not nuevas:
        pendiente = leer.tiene_nota(conexion, doc_id, LARGO_PLAZO)
        motivo = "nota_nueva_sin_aprobar" if pendiente else "sin_nota_de_emisor"
        return Deteccion(False, motivo, nuevo, previos)
    anteriores = _largo_plazo(conexion, anterior["doc_id"])
    pares = [(nueva, anteriores[alcance]) for alcance, nueva in nuevas.items() if alcance in anteriores]
    if not pares:
        return Deteccion(False, "anterior_sin_nota_aprobada", nuevo, previos)
    nombres = escalas_largo_plazo(perfiles, nuevo["calificadora"])
    fechas = (nuevo["fecha_publicacion"], anterior["fecha_publicacion"])
    comparaciones = [_comparar(nueva, vieja, fechas, nombres, escalas) for nueva, vieja in pares]
    motivo = _motivo(comparaciones)
    return Deteccion(motivo == "downgrade", motivo, nuevo, previos, tuple(comparaciones))
