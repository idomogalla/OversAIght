"""Acceso centralizado de solo lectura/escritura a `oversaight.revision` y caché de Streamlit."""
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

import streamlit as st

from oversaight import base, registro, rutas
from oversaight.revision import (
    ConsultaTextoInforme,
    FiltroAlertas,
    FiltroInformes,
    FiltroPendientes,
    FiltroReauditoria,
    ResultadoRevision,
    SolicitudRevision,
    buscar_en_emisor,
    buscar_en_informe,
    contar_pendientes,
    contar_reauditoria,
    ficha_emisor,
    historial_decisiones,
    leer_despliegue,
    listar_alertas,
    listar_informes,
    listar_pendientes,
    listar_reauditoria,
    opciones_filtros,
    registrar_revision,
    resumen_corpus,
    tablas_ingesta_locales,
)

# La última migración del sistema: sin fijarla a mano, una migración nueva no queda sin aplicar en la web.
VERSION_ESQUEMA = max(int(m.name[:4]) for m in base.MIGRACIONES.glob("[0-9][0-9][0-9][0-9]_*.sql"))


@st.cache_resource
def inicializar_base(ruta_str: str) -> bool:
    """Verifica existencia y aplica las migraciones que falten; devuelve False si falta el archivo."""
    ruta = Path(ruta_str)
    if not ruta.is_file():
        return False
    with closing(base.lectura(ruta)) as lectora:
        actual = base.version(lectora)
    if actual < VERSION_ESQUEMA:
        with closing(base.escritura(ruta)) as escritora:
            base.migrar(escritora)
    return True


@st.cache_data(ttl=30)
def leer_corridas() -> list[dict]:
    """Las últimas corridas de `runs/` y cómo terminaron, con caché corta: cambian mientras corren."""
    return registro.corridas()


@st.cache_data(ttl=30)
def leer_despliegue_cache() -> dict | None:
    """Registro del último deploy (`None` en local), con caché corta: cambia mientras se reextrae."""
    return leer_despliegue()


def hace(fecha_iso: str, ahora: datetime | None = None) -> str:
    """«hace 3 min», «hace 2 h» o «hace 4 d» desde una fecha ISO 8601 con zona."""
    segundos = ((ahora or datetime.now().astimezone()) - datetime.fromisoformat(fecha_iso)).total_seconds()
    minutos = max(int(segundos // 60), 0)
    if minutos < 60:
        return f"hace {minutos} min"
    if minutos < 24 * 60:
        return f"hace {minutos // 60} h"
    return f"hace {minutos // (24 * 60)} d"


def copia_de_la_base() -> bytes:
    """Copia entera de `rutas.base()` (nunca de la ruta escrita en la barra) para bajarla. La llama
    `st.download_button` al hacer clic, en un hilo sin sesión de Streamlit."""
    with tempfile.TemporaryDirectory() as carpeta:
        destino = Path(carpeta) / "copia.sqlite"
        base.copiar(destino, rutas.base())
        return destino.read_bytes()


def ruta_base_actual() -> Path:
    """Ruta SQLite configurada en sesión o desde `OVERSAIGHT_BASE` / valor por defecto."""
    if "base_ruta" not in st.session_state:
        st.session_state["base_ruta"] = str(rutas.base())
    return Path(st.session_state["base_ruta"])


def exigir_revisor() -> str | None:
    """Devuelve el nombre de revisor activo si no está vacío."""
    return st.session_state.get("revisor", "").strip() or None


def mostrar_aviso_sin_base(ruta: Path) -> None:
    """Informa de forma clara cómo generar o conectar la base SQLite si aún no existe."""
    st.warning(f"Falta la base SQLite en `{ruta}`. Para crearla, corré `oversaight cargar --catalogo`.")
    st.markdown(
        "Para generar o conectar la base:\n"
        "- Corré `uv run oversaight cargar --catalogo`, **o**\n"
        "- Definí la variable `OVERSAIGHT_BASE` apuntando a un archivo `.sqlite` existente, **o**\n"
        "- Ingresá la ruta del `.sqlite` en la barra lateral izquierda."
    )


def guardar_revision(ruta_str: str, solicitud: SolicitudRevision) -> ResultadoRevision:
    """Persiste una decisión humana en conexión de escritura e invalida la caché de lecturas."""
    with closing(base.escritura(Path(ruta_str))) as conexion:
        resultado = registrar_revision(conexion, solicitud)
    st.cache_data.clear()
    return resultado


@st.cache_data(ttl=120)
def leer_resumen(ruta_str: str) -> dict:
    """Resumen general del corpus (SQLite RO)."""
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return resumen_corpus(conexion)


@st.cache_data(ttl=120)
def leer_opciones(ruta_str: str) -> dict:
    """Valores distintos de calificadoras, emisores y señales para filtros."""
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return opciones_filtros(conexion)


@st.cache_data(ttl=120)
def leer_informes(
    ruta_str: str,
    estado: str | None,
    calificadora: str | None,
    cuit: str | None,
    senal: str | None,
    solo_conflictos: bool,
    limite: int,
    offset: int,
) -> list[dict]:
    """Listado paginado de informes desde `v_informe_estado`."""
    filtro = FiltroInformes(
        estado_efectivo=estado,
        calificadora=calificadora,
        cuit=cuit,
        senal=senal,
        solo_conflictos=solo_conflictos,
        limite=limite,
        offset=offset,
    )
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return listar_informes(conexion, filtro)


@st.cache_data(ttl=120)
def contar_pendientes_ui(
    ruta_str: str,
    doc_id: str | None,
    tipo_dato: str | None,
    senal: str | None,
    calificadora: str | None,
    cuit: str | None,
    solo_sin_resolver: bool,
    solo_conflictos: bool,
) -> int:
    """Cantidad de ítems lógicos en bandeja para paginar sin cargar todo en memoria."""
    filtro = FiltroPendientes(
        doc_id=doc_id,
        tipo_dato=tipo_dato,
        senal=senal,
        calificadora=calificadora,
        cuit=cuit,
        solo_sin_resolver=solo_sin_resolver,
        solo_conflictos=solo_conflictos,
    )
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return contar_pendientes(conexion, filtro)


@st.cache_data(ttl=120)
def leer_pendientes(
    ruta_str: str,
    doc_id: str | None,
    tipo_dato: str | None,
    senal: str | None,
    calificadora: str | None,
    cuit: str | None,
    solo_sin_resolver: bool,
    solo_conflictos: bool,
    limite: int,
    offset: int,
) -> list[dict]:
    """Página de ítems pendientes/duplicados/conflictos desde staging."""
    filtro = FiltroPendientes(
        doc_id=doc_id,
        tipo_dato=tipo_dato,
        senal=senal,
        calificadora=calificadora,
        cuit=cuit,
        solo_sin_resolver=solo_sin_resolver,
        solo_conflictos=solo_conflictos,
        limite=limite,
        offset=offset,
    )
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return listar_pendientes(conexion, filtro)


@st.cache_data(ttl=120)
def contar_reauditoria_ui(
    ruta_str: str,
    doc_id: str | None,
    tipo_dato: str | None,
    calificadora: str | None,
) -> int:
    """Cantidad de ítems sorteados para re-auditoría a ciegas."""
    filtro = FiltroReauditoria(doc_id=doc_id, tipo_dato=tipo_dato, calificadora=calificadora)
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return contar_reauditoria(conexion, filtro)


@st.cache_data(ttl=120)
def leer_reauditoria(
    ruta_str: str,
    doc_id: str | None,
    tipo_dato: str | None,
    calificadora: str | None,
    revisor_actual: str | None,
    limite: int,
    offset: int,
) -> list[dict]:
    """Página de ítems sorteados para re-auditoría a ciegas (sin decisión ni revisor previos)."""
    filtro = FiltroReauditoria(
        doc_id=doc_id,
        tipo_dato=tipo_dato,
        calificadora=calificadora,
        revisor_actual=revisor_actual,
        limite=limite,
        offset=offset,
    )
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return listar_reauditoria(conexion, filtro)


@st.cache_data(ttl=120)
def leer_texto_informe(
    ruta_str: str,
    doc_id: str,
    texto: str,
    pagina: int | None,
    categoria: str | None,
    incluir_fijo: bool,
    limite: int = 30,
) -> list[dict]:
    """Búsqueda FTS5 o recorrido secuencial por página dentro de un informe."""
    consulta = ConsultaTextoInforme(
        doc_id=doc_id,
        texto=texto,
        pagina=pagina,
        categoria=categoria,
        incluir_texto_fijo=incluir_fijo,
        limite=limite,
    )
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return buscar_en_informe(conexion, consulta)


@st.cache_data(ttl=120)
def leer_ficha_emisor(ruta_str: str, cuit: str, calificadora: str | None) -> dict:
    """Calificaciones, ratios, montos intra-informe y reexpresiones del emisor."""
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return ficha_emisor(conexion, cuit, calificadora)


@st.cache_data(ttl=120)
def leer_historial(ruta_str: str, doc_id: str, clave: str) -> list[dict]:
    """Historial append-only de decisiones sobre `(doc_id, clave)`."""
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return historial_decisiones(conexion, doc_id, clave)


@st.cache_data(ttl=120)
def leer_alertas(ruta_str: str, cuit: str | None, calificadora: str | None) -> dict:
    """Alertas del monitoreo (`v_alerta`) con sus causas y eventos observables vigentes."""
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return listar_alertas(conexion, FiltroAlertas(cuit=cuit, calificadora=calificadora))


@st.cache_data(ttl=120)
def leer_buscar_emisor(
    ruta_str: str, texto: str, cuit: str, fecha_corte: str, categoria: str | None,
) -> list[dict]:
    """Búsqueda FTS5 en informes vigentes del emisor hasta `fecha_corte` (sin `holdout`)."""
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return buscar_en_emisor(conexion, texto, cuit, fecha_corte, categoria)


@st.cache_data(ttl=120)
def leer_tablas_locales(ruta_str: str, doc_id: str, config_hash: str | None) -> list[dict]:
    """Tablas CSV locales de `artifacts/ingesta/` si existen en disco."""
    if not config_hash:
        return []
    with closing(base.lectura(Path(ruta_str))) as conexion:
        return tablas_ingesta_locales(doc_id, config_hash, conexion)
