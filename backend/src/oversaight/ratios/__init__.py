"""Subpaquete de calculadora de ratios derivados y comparaciones intra-informe en `Decimal`."""
from oversaight.ratios.comparar import (
    TOLERANCIA_DEUDA,
    TOLERANCIA_MARGEN,
    ReferenciaDato,
    ResultadoComparacion,
    comparar_deuda,
    comparar_dos_tablas,
    comparar_margen,
)
from oversaight.ratios.derivados import (
    DERIVADO_IDS,
    DERIVADOS,
    DefinicionDerivado,
    ResultadoCalculo,
    agregar_derivados,
    calcular_cfo_deuda,
    calcular_derivado,
    calcular_deuda_neta_ebitda,
    calcular_deuda_total_ebitda,
    calcular_margen_ebitda,
    clave_metrica,
)

__all__ = [
    "DERIVADOS",
    "DERIVADO_IDS",
    "DefinicionDerivado",
    "ReferenciaDato",
    "ResultadoCalculo",
    "ResultadoComparacion",
    "TOLERANCIA_DEUDA",
    "TOLERANCIA_MARGEN",
    "agregar_derivados",
    "calcular_cfo_deuda",
    "calcular_derivado",
    "calcular_deuda_neta_ebitda",
    "calcular_deuda_total_ebitda",
    "calcular_margen_ebitda",
    "clave_metrica",
    "comparar_deuda",
    "comparar_dos_tablas",
    "comparar_margen",
]
