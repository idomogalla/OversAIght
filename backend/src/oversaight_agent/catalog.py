"""Catálogo cerrado de métricas financieras (v0.2).

El LLM no crea conceptos: elige un `metric_id` de esta lista o no reporta la
fila. Cada definición declara qué tipo de valor es y los rótulos con los que
aparece en cada calificadora. Los alias sirven al baseline determinístico (B2)
y como pista en el prompt; el agente puede reconocer variantes no listadas,
pero siempre debe mapearlas a uno de estos IDs.

Equivalencias con el catálogo de OversAIght-Local:
    Local              | metric_id
    margen_ebitda      | margen_ebitda
    deuda_ebitda       | deuda_total_ebitda
    deuda_neta_ebitda  | deuda_neta_ebitda
    cfo_deuda          | cfo_deuda
    ebitda_intereses   | ebitda_intereses
    ventas_netas      | ventas
    ebitda            | ebitda
    deuda             | deuda_total
    cfo               | flujo_caja_operativo

Sinónimos de Local: config/indicadores.yaml; atribución por agencia y rótulos
adicionales contrastados con observaciones verificadas de DEV, excluyendo su
muestra de validación. No se usan rótulos de TEST. Se conservan las variantes
de espacios del YAML porque B2 compara con fold, sin normalizar las barras.
El sentido es metadato: no cambia las reglas de alertas. Los ratios de deuda
sobre EBITDA negativo no son interpretables aunque tengan sentido declarado.

Decisiones de mapeo (guía de etiquetado del corpus, sección 3):
- FIX publica «Deuda Total con Deuda Asimilable al Patrimonio / EBITDA» y
  Moody's Local «Deuda ajustada / EBITDA». Ambas se mapean a
  `deuda_total_ebitda`, pero NO son la misma definición: la comparación entre
  agencias queda bloqueada por `agency_specific=True`.
- «Deuda Total Ajustada / EBITDAR Operativo» (FIX) incluye deuda fuera de
  balance y NO se mapea a `deuda_total_ebitda`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ValueKind = Literal["currency", "percent", "times"]
Sentido = Literal["MAYOR_ES_MEJOR", "MENOR_ES_MEJOR", "NEUTRO"]


@dataclass(frozen=True)
class MetricDef:
    id: str
    name: str
    kind: ValueKind
    description: str
    aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # Si es True, el valor depende de la definición de cada agencia y no se
    # compara entre agencias distintas.
    agency_specific: bool = True
    sentido: Sentido = "NEUTRO"


FIX = "FIX SCR"
MOODYS = "Moody's Local AR"

METRICS: tuple[MetricDef, ...] = (
    MetricDef(
        "ventas",
        "Ventas / ingresos",
        "currency",
        "Ventas netas o ingresos totales del período.",
        {FIX: ("Ventas Netas", "Ingresos"), MOODYS: ("Ventas netas",)},
    ),
    MetricDef(
        "ebitda",
        "EBITDA",
        "currency",
        "EBITDA (operativo) del período, tal como lo publica la agencia.",
        {FIX: ("EBITDA Operativo", "EBITDA"), MOODYS: ("EBITDA",)},
        sentido="MAYOR_ES_MEJOR",
    ),
    MetricDef(
        "margen_ebitda",
        "Margen EBITDA",
        "percent",
        "EBITDA / ventas, en porcentaje.",
        {
            FIX: ("Margen de EBITDA", "EBITDA (%)", "EBITDA(%)"),
            MOODYS: ("EBITDA / Ventas netas",),
        },
        sentido="MAYOR_ES_MEJOR",
    ),
    MetricDef(
        "resultado_neto",
        "Resultado neto",
        "currency",
        "Resultado neto del período.",
        {FIX: ("Resultado Neto",), MOODYS: ("Resultado neto",)},
    ),
    MetricDef(
        "flujo_caja_operativo",
        "Flujo de caja operativo",
        "currency",
        "Flujo de caja operativo (FCO / CFO), después de capital de trabajo.",
        {FIX: ("Flujo de Caja Operativo (FCO)",), MOODYS: ("CFO",)},
        sentido="MAYOR_ES_MEJOR",
    ),
    MetricDef(
        "flujo_fondos_libre",
        "Flujo de fondos libre",
        "currency",
        "Flujo de fondos libre (FFL / FCF).",
        {FIX: ("Flujo de Fondos Libre (FFL)",), MOODYS: ("FCF",)},
    ),
    MetricDef(
        "caja_inversiones",
        "Caja e inversiones corrientes",
        "currency",
        "Caja, equivalentes e inversiones corrientes al cierre.",
        {FIX: ("Caja e Inversiones Corrientes",), MOODYS: ("Caja y equivalentes",)},
    ),
    MetricDef(
        "deuda_total",
        "Deuda total",
        "currency",
        "Deuda financiera total al cierre (sin deuda fuera de balance).",
        {FIX: ("Deuda Total", "Deuda Financiera"), MOODYS: ("Deuda total", "Deuda")},
    ),
    MetricDef(
        "total_activos",
        "Total activos",
        "currency",
        "Activo total al cierre.",
        {FIX: ("Total Activos",), MOODYS: ("Total activos",)},
    ),
    MetricDef(
        "patrimonio",
        "Patrimonio neto",
        "currency",
        "Patrimonio neto total al cierre.",
        {FIX: ("Total Patrimonio",), MOODYS: ("Patrimonio neto",)},
    ),
    MetricDef(
        "deuda_total_ebitda",
        "Deuda total / EBITDA",
        "times",
        "Apalancamiento bruto: deuda total (según definición de la agencia) / EBITDA.",
        {
            FIX: (
                "Deuda Total con Deuda Asimilable al Patrimonio / EBITDA",
                "Deuda Total / EBITDA (x)",
                "Deuda Total /EBITDA(x)",
                "Deuda Total/EBITDA",
                "Deuda Total/EBITDA (x)",
                "Deuda Total / EBITDA",
                "Deuda / EBITDA(x)",
            ),
            MOODYS: ("Deuda ajustada / EBITDA", "Deuda / EBITDA"),
        },
        sentido="MENOR_ES_MEJOR",
    ),
    MetricDef(
        "deuda_neta_ebitda",
        "Deuda neta / EBITDA",
        "times",
        "Apalancamiento neto: (deuda − caja) / EBITDA.",
        {
            FIX: (
                "Deuda Neta Total con Deuda Asimilable al Patrimonio / EBITDA",
                "Deuda Neta Total / EBITDA",
                "Deuda Neta Total / EBITDA (x)",
                "Deuda Neta Total/ EBITDA",
                "Deuda Neta Total/ EBITDA (x)",
                "Deuda Neta Total/EBITDA(x)",
            ),
            MOODYS: ("Deuda neta ajustada / EBITDA",),
        },
        sentido="MENOR_ES_MEJOR",
    ),
    MetricDef(
        "ebitda_intereses",
        "EBITDA / intereses",
        "times",
        "Cobertura de intereses: EBITDA / intereses financieros brutos.",
        {
            FIX: (
                "EBITDA / Intereses Financieros Brutos",
                "EBITDA / Intereses",
                "EBITDA / Intereses (x)",
                "EBITDA/ Intereses",
                "EBITDA/ Intereses (x)",
                "EBITDA/Intereses",
                "EBITDA/Intereses(x)",
                "EBITDA / Intereses(x)",
                "EBITDA/Intereses (x)",
            ),
            MOODYS: ("EBITDA / Gastos financieros",),
        },
        sentido="MAYOR_ES_MEJOR",
    ),
    MetricDef(
        "cfo_deuda",
        "CFO / deuda",
        "percent",
        "Flujo de caja operativo (CFO) / deuda, en porcentaje según la agencia.",
        {MOODYS: ("CFO / Deuda",)},
        sentido="MAYOR_ES_MEJOR",
    ),
)

METRIC_IDS: tuple[str, ...] = tuple(m.id for m in METRICS)
BY_ID: dict[str, MetricDef] = {m.id: m for m in METRICS}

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


def catalog_for_prompt(agency: str | None = None) -> str:
    """Render the catalog as compact text for the extraction prompts."""

    lines = []
    for m in METRICS:
        alias_sets = (
            [m.aliases.get(agency, ())]
            if agency in m.aliases
            else list(m.aliases.values())
        )
        aliases = sorted({a for group in alias_sets for a in group})
        alias_text = "; ".join(f"«{a}»" for a in aliases)
        lines.append(f"- {m.id} [{m.kind}]: {m.description} Rótulos típicos: {alias_text}")
    return "\n".join(lines)


def factor_categories_for_prompt() -> str:
    return "\n".join(f"- {k}: {v}" for k, v in FACTOR_CATEGORIES.items())
