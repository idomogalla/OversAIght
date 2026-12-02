"""Capa de revisión humana (HITL) sobre los datos versionados: cada revisión es una versión nueva del dato."""

from oversaight.revision.acciones import registrar_revision
from oversaight.revision.consultas import (
    actividad,
    buscar,
    contar_pendientes,
    historial,
    listar_alertas,
    listar_emisores,
    listar_informes,
    listar_pendientes,
    por_motivo,
    resumen_corpus,
    ultimos_informes,
)
from oversaight.revision.despliegue import leer_despliegue
from oversaight.revision.lecturas_ficha import (
    buscar_en_emisor,
    ficha_emisor,
)
from oversaight.revision.modelos import (
    AlertaResumen,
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
from oversaight.revision.recorte import pagina_pdf, recorte, ruta_pdf

__all__ = [
    "AlertaResumen",
    "CorreccionFactor",
    "CorreccionMetrica",
    "CorreccionNota",
    "FiltroAlertas",
    "FiltroInformes",
    "FiltroPendientes",
    "ResolucionInforme",
    "ResultadoRevision",
    "SolicitudRevision",
    "actividad",
    "buscar",
    "buscar_en_emisor",
    "contar_pendientes",
    "ficha_emisor",
    "historial",
    "leer_despliegue",
    "listar_alertas",
    "listar_emisores",
    "listar_informes",
    "listar_pendientes",
    "pagina_pdf",
    "por_motivo",
    "recorte",
    "registrar_revision",
    "resumen_corpus",
    "ruta_pdf",
    "ultimos_informes",
]
