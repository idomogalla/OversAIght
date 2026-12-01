"""Catálogo cerrado de métricas y de categorías de factores, y el reconocimiento de rótulos de fila.

Cada métrica es un concepto con una familia de nombres, como las etiquetas de XBRL: su nombre
estándar y los alias comunes a todas las calificadoras. Los alias propios de una calificadora van
en su perfil (`perfiles.py`). Un rótulo impreso se reconoce en dos pasos: rótulo → clave canónica →
métrica; el rótulo original se conserva aparte.

- `exacto`: la clave canónica del rótulo es la de un alias;
- `parcial`: coincide recién sin los paréntesis («Ventas (millones de ARS)» → «Ventas»).

No hay coincidencia difusa: «Deuda Total Ajustada / EBITDAR» no es `deuda_total_ebitda`. Un alias
nuevo lo decide una persona.
"""
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from oversaight.numbers import fold

ValueKind = Literal["currency", "percent", "times"]
Coincidencia = Literal["exacto", "parcial"]


@dataclass(frozen=True)
class Metrica:
    """Una métrica del catálogo: id, nombre estándar, tipo de valor y alias comunes."""

    id: str
    nombre: str
    kind: ValueKind
    alias: tuple[str, ...]


METRICAS: tuple[Metrica, ...] = (
    Metrica("ventas", "Ventas", "currency", ("Ventas", "Ventas netas")),
    Metrica("ebitda", "EBITDA", "currency", ("EBITDA",)),
    Metrica("margen_ebitda", "Margen EBITDA", "percent",
            ("Margen EBITDA", "Margen de EBITDA", "EBITDA (%)", "EBITDA / Ventas netas")),
    Metrica("resultado_neto", "Resultado neto", "currency", ("Resultado neto",)),
    Metrica("flujo_caja_operativo", "Flujo de caja operativo", "currency",
            ("Flujo de caja operativo", "Flujo de caja operativo (FCO)", "CFO")),
    Metrica("flujo_fondos_libre", "Flujo de fondos libre", "currency",
            ("Flujo de fondos libre", "Flujo de fondos libres", "Flujo de fondos libre (FFL)",
             "FCF")),
    Metrica("caja_inversiones", "Caja e inversiones corrientes", "currency",
            ("Caja e inversiones corrientes", "Caja y equivalentes")),
    Metrica("deuda_total", "Deuda total", "currency",
            ("Deuda total", "Deuda financiera", "Deuda financiera total")),
    Metrica("total_activos", "Total activos", "currency", ("Total activos",)),
    Metrica("patrimonio", "Patrimonio neto", "currency", ("Patrimonio neto", "Total patrimonio")),
    Metrica("deuda_total_ebitda", "Deuda total / EBITDA", "times", ("Deuda total / EBITDA",)),
    Metrica("deuda_neta_ebitda", "Deuda neta / EBITDA", "times",
            ("Deuda neta / EBITDA", "Deuda neta total / EBITDA")),
    Metrica("ebitda_intereses", "EBITDA / intereses", "times",
            ("EBITDA / Intereses", "EBITDA / Intereses financieros brutos")),
    Metrica("cfo_deuda", "CFO / deuda", "percent", ("CFO / Deuda",)),
)

METRIC_IDS: tuple[str, ...] = tuple(m.id for m in METRICAS)
POR_ID: dict[str, Metrica] = {m.id: m for m in METRICAS}

FACTOR_CATEGORIES: dict[str, str] = {
    "soporte_accionista": "Vínculo, soporte o calidad crediticia del grupo/accionista.",
    "posicion_competitiva": "Posición de mercado, escala, liderazgo, concentración de clientes.",
    "riesgo_regulatorio_sectorial": "Marco regulatorio, tarifas, concesiones, riesgo del sector.",
    "rentabilidad_flujos": "Márgenes, generación de EBITDA y flujos de fondos.",
    "endeudamiento_liquidez": "Apalancamiento, liquidez, flexibilidad financiera, refinanciación.",
    "entorno_macro": "Contexto macroeconómico, inflación, tipo de cambio, riesgo soberano.",
    "gobierno_corporativo": "Gobierno corporativo, estrategia, administración.",
    "otro": "Cualquier otro determinante explícito de la calificación.",
}


@dataclass(frozen=True)
class Reconocido:
    """Qué métrica es un rótulo, con qué alias y de qué modo coincidió."""

    metric: str
    alias: str
    coincidencia: Coincidencia


def canonico(rotulo: str) -> str:
    """Clave de comparación: sin llamadas «(1)» ni «*», sin «(x)» ni «:» final; «/» y paréntesis pegados."""
    texto = fold(re.sub(r"(\w)-\s+(\w)", r"\1\2", rotulo))  # «Endeuda- miento», cortado en dos líneas
    texto = re.sub(r"\(\s*(?:\d{1,2}|x)\s*\)|\*+", " ", texto)
    texto = re.sub(r"\s*/\s*", "/", texto)
    texto = re.sub(r"\s*\(\s*", "(", texto)
    texto = re.sub(r"\s*\)", ")", texto)
    return re.sub(r"\s+", " ", texto).strip(" :")


def _sin_parentesis(rotulo: str) -> str:
    return re.sub(r"\([^)]*\)", " ", rotulo)


def indice(extra: Mapping[str, Sequence[str]]) -> dict[str, tuple[str, str]]:
    """Clave canónica → (métrica, alias) del catálogo y de `extra`; una clave con dos métricas es error."""
    resultado: dict[str, tuple[str, str]] = {}
    pares = [(m.id, a) for m in METRICAS for a in m.alias]
    pares += [(metric, a) for metric, lista in extra.items() for a in lista]
    for metric, alias in pares:
        if metric not in POR_ID:
            raise ValueError(f"alias {alias!r}: la métrica {metric!r} no está en el catálogo")
        clave = canonico(alias)
        if resultado.get(clave, (metric,))[0] != metric:
            raise ValueError(f"el alias {alias!r} es de {metric} y de {resultado[clave][0]}")
        resultado.setdefault(clave, (metric, alias))
    return resultado


def reconocer(rotulo: str, alias: Mapping[str, tuple[str, str]]) -> Reconocido | None:
    """La métrica del rótulo según el índice `alias` (de `indice`), o `None` si ningún alias coincide."""
    for coincidencia, clave in (("exacto", canonico(rotulo)), ("parcial", canonico(_sin_parentesis(rotulo)))):
        if clave in alias:
            metric, nombre = alias[clave]
            return Reconocido(metric, nombre, coincidencia)
    return None
