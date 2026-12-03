"""Acceso centralizado de solo lectura/escritura a `oversaight.revision` y caché de Streamlit."""
import tempfile
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import streamlit as st

from oversaight import base, registro
from oversaight.revision import (
    ConsultaTextoInforme,
    FiltroAlertas,
    FiltroInformes,
    FiltroPendientes,
    ResultadoRevision,
    SolicitudRevision,
    avisos_periodo,
    buscar_en_emisor,
    buscar_en_informe,
    contar_pendientes,
    ficha_emisor,
    historial,
    item,
    leer_despliegue,
    listar_alertas,
    listar_informes,
    listar_pendientes,
    opciones_filtros,
    pedir_reintento,
    registrar_revision,
    reintento_pedido,
    resumen_corpus,
    tablas_ingesta_locales,
)

# La última migración del sistema: sin fijarla a mano, una migración nueva no queda sin aplicar en la web.
VERSION_ESQUEMA = max(int(m.name[:4]) for m in base.MIGRACIONES.glob("[0-9][0-9][0-9][0-9]_*.sql"))


@dataclass(frozen=True)
class BaseWeb:
    """La ruta y su visibilidad forman juntas la clave de caché de cada consulta."""

    ruta: Path
    produccion: bool


def _abrir(elegida: BaseWeb | str, *, escritura: bool = False):
    abrir = base.escritura if escritura else base.lectura
    if isinstance(elegida, BaseWeb):
        conexion = abrir(elegida.ruta)
        conexion.produccion = elegida.produccion
        return conexion
    return abrir(Path(elegida))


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
    """Registro del último deploy (`None` en local), con caché corta: cambia con cada deploy."""
    return leer_despliegue()


def pedir_reintento_cache() -> None:
    """Pide reintentar el despliegue fallido; lo corre el timer del servidor."""
    pedir_reintento()
    leer_despliegue_cache.clear()


def regenerar_testing() -> None:
    """Copia producción sobre Testing e invalida las lecturas en caché, que pueden ser de la anterior."""
    base.regenerar_pruebas()
    st.cache_data.clear()


def reintento_pendiente() -> str | None:
    """Hora del pedido de reintento que el servidor todavía no tomó."""
    return reintento_pedido()


def hace(fecha_iso: str, ahora: datetime | None = None) -> str:
    """«hace 3 min», «hace 2 h» o «hace 4 d» desde una fecha ISO 8601 con zona."""
    segundos = ((ahora or datetime.now().astimezone()) - datetime.fromisoformat(fecha_iso)).total_seconds()
    minutos = max(int(segundos // 60), 0)
    if minutos < 60:
        return f"hace {minutos} min"
    if minutos < 24 * 60:
        return f"hace {minutos // 60} h"
    return f"hace {minutos // (24 * 60)} d"


def copia_de_la_base(ruta: Path) -> bytes:
    """Genera la descarga en otro hilo con la ruta capturada al dibujar el botón."""
    with tempfile.TemporaryDirectory() as carpeta:
        destino = Path(carpeta) / "copia.sqlite"
        base.copiar(destino, ruta)
        return destino.read_bytes()


def exigir_revisor() -> str | None:
    """Devuelve el nombre de revisor activo si no está vacío."""
    return st.session_state.get("revisor", "").strip() or None


def mostrar_aviso_sin_base(ruta: Path, testing: bool = False) -> None:
    """Informa de forma clara cómo generar o conectar la base SQLite si aún no existe."""
    if testing:
        st.warning(f"Falta la base SQLite en `{ruta}`. Usá «Regenerar Testing» en la barra lateral.")
    else:
        st.warning(f"Falta la base SQLite en `{ruta}`. Para crearla, corré `oversaight cargar --catalogo`.")


def guardar_revision(ruta_str: BaseWeb | str, solicitud: SolicitudRevision) -> ResultadoRevision:
    """Guarda una revisión (una versión nueva del dato) e invalida la caché de lecturas."""
    with closing(_abrir(ruta_str, escritura=True)) as conexion:
        resultado = registrar_revision(conexion, solicitud)
    st.cache_data.clear()
    return resultado


@st.cache_data(ttl=120)
def leer_resumen(ruta_str: BaseWeb | str) -> dict:
    """Resumen general del corpus (SQLite RO)."""
    with closing(_abrir(ruta_str)) as conexion:
        return resumen_corpus(conexion)


@st.cache_data(ttl=120)
def leer_opciones(ruta_str: BaseWeb | str) -> dict:
    """Valores distintos de calificadoras, emisores, señales y motivos para filtros."""
    with closing(_abrir(ruta_str)) as conexion:
        return opciones_filtros(conexion)


@st.cache_data(ttl=120)
def leer_informes(
    ruta_str: BaseWeb | str, estado: str | None, calificadora: str | None, cuit: str | None,
    senal: str | None, limite: int, offset: int, doc_id: str | None = None,
) -> list[dict]:
    """Página de informes extraídos; `pendiente`: sus datos esperan con `informe_pendiente`."""
    filtro = FiltroInformes(estado=estado, calificadora=calificadora, cuit=cuit, senal=senal, limite=limite,
                            offset=offset, doc_id=doc_id)
    with closing(_abrir(ruta_str)) as conexion:
        return listar_informes(conexion, filtro)


def _filtro_pendientes(doc_id, tipo_dato, motivo, senal, calificadora, limite=None, offset=0):
    return FiltroPendientes(doc_id=doc_id, tipo_dato=tipo_dato, motivo=motivo, senal=senal,
                            calificadora=calificadora, limite=limite, offset=offset)


@st.cache_data(ttl=120)
def contar_pendientes_ui(
    ruta_str: BaseWeb | str, doc_id: str | None, tipo_dato: str | None, motivo: str | None, senal: str | None,
    calificadora: str | None,
) -> int:
    """Cantidad de datos en la bandeja, para paginar sin cargar todo en memoria."""
    with closing(_abrir(ruta_str)) as conexion:
        return contar_pendientes(conexion, _filtro_pendientes(doc_id, tipo_dato, motivo, senal, calificadora))


@st.cache_data(ttl=120)
def leer_pendientes(
    ruta_str: BaseWeb | str, doc_id: str | None, tipo_dato: str | None, motivo: str | None, senal: str | None,
    calificadora: str | None, limite: int, offset: int,
) -> list[dict]:
    """Página de datos de la bandeja (`v_bandeja`)."""
    filtro = _filtro_pendientes(doc_id, tipo_dato, motivo, senal, calificadora, limite, offset)
    with closing(_abrir(ruta_str)) as conexion:
        return listar_pendientes(conexion, filtro)


@st.cache_data(ttl=120)
def leer_texto_informe(
    ruta_str: BaseWeb | str,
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
    with closing(_abrir(ruta_str)) as conexion:
        return buscar_en_informe(conexion, consulta)


@st.cache_data(ttl=120)
def leer_ficha_emisor(ruta_str: BaseWeb | str, cuit: str, calificadora: str | None) -> dict:
    """Calificaciones, ratios, montos intra-informe y reexpresiones del emisor."""
    with closing(_abrir(ruta_str)) as conexion:
        return ficha_emisor(conexion, cuit, calificadora)


@st.cache_data(ttl=120)
def leer_avisos_periodo(ruta_str: BaseWeb | str, doc_id: str) -> list[dict]:
    """Fórmulas sin calcular por períodos distintos en el informe."""
    with closing(_abrir(ruta_str)) as conexion:
        return avisos_periodo(conexion, doc_id)


@st.cache_data(ttl=120)
def leer_dato_revisado(ruta_str: BaseWeb | str, tipo: str, dato_id: str) -> dict | None:
    """La versión vigente de un dato revisado o descartado por una persona."""
    with closing(_abrir(ruta_str)) as conexion:
        dato = item(conexion, tipo, dato_id)
        return dato if dato and dato["estado"] in ("revisado", "descartado") else None


@st.cache_data(ttl=120)
def leer_historial(ruta_str: BaseWeb | str, tipo_dato: str, dato_id: str) -> list[dict]:
    """Las versiones de un dato, de las reglas a la última."""
    with closing(_abrir(ruta_str)) as conexion:
        return historial(conexion, tipo_dato, dato_id)


@st.cache_data(ttl=120)
def leer_alertas(ruta_str: BaseWeb | str, cuit: str | None, calificadora: str | None) -> dict:
    """Alertas del monitoreo (`v_alerta`) con sus causas y eventos observables vigentes."""
    with closing(_abrir(ruta_str)) as conexion:
        return listar_alertas(conexion, FiltroAlertas(cuit=cuit, calificadora=calificadora))


@st.cache_data(ttl=120)
def leer_buscar_emisor(
    ruta_str: BaseWeb | str, texto: str, cuit: str, fecha_corte: str, categoria: str | None,
) -> list[dict]:
    """Búsqueda FTS5 en informes vigentes del emisor hasta `fecha_corte` (sin `holdout`)."""
    with closing(_abrir(ruta_str)) as conexion:
        return buscar_en_emisor(conexion, texto, cuit, fecha_corte, categoria)


@st.cache_data(ttl=120)
def leer_tablas_locales(ruta_str: BaseWeb | str, doc_id: str, config_hash: str | None) -> list[dict]:
    """Tablas CSV locales de `artifacts/ingesta/` si existen en disco."""
    if not config_hash:
        return []
    with closing(_abrir(ruta_str)) as conexion:
        return tablas_ingesta_locales(doc_id, config_hash, conexion)
