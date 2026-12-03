"""Capa de revisión humana (HITL) sobre los datos versionados: cada revisión es una versión nueva del dato."""

from oversaight.revision.acciones import registrar_revision
from oversaight.revision.consultas import (
    avisos_periodo,
    contar_pendientes,
    historial,
    item,
    listar_alertas,
    listar_informes,
    listar_pendientes,
    resumen_corpus,
)
from oversaight.revision.despliegue import leer_despliegue, pedir_reintento, reintento_pedido
from oversaight.revision.lecturas_ficha import (
    buscar_en_emisor,
    buscar_en_informe,
    ficha_emisor,
    opciones_filtros,
    tablas_ingesta_locales,
)
from oversaight.revision.modelos import (
    AlertaResumen,
    ConsultaTextoInforme,
    CorreccionFactor,
    CorreccionMetrica,
    CorreccionNota,
    FiltroAlertas,
    FiltroInformes,
    FiltroPendientes,
    ResolucionInforme,
    ResultadoRevision,
    SolicitudRevision,
)

__all__ = [
    "AlertaResumen",
    "ConsultaTextoInforme",
    "CorreccionFactor",
    "CorreccionMetrica",
    "CorreccionNota",
    "FiltroAlertas",
    "FiltroInformes",
    "FiltroPendientes",
    "ResolucionInforme",
    "ResultadoRevision",
    "SolicitudRevision",
    "avisos_periodo",
    "buscar_en_emisor",
    "buscar_en_informe",
    "contar_pendientes",
    "ficha_emisor",
    "historial",
    "item",
    "leer_despliegue",
    "listar_alertas",
    "listar_informes",
    "listar_pendientes",
    "opciones_filtros",
    "pedir_reintento",
    "registrar_revision",
    "reintento_pedido",
    "resumen_corpus",
    "tablas_ingesta_locales",
]
