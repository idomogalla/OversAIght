"""Acceso centralizado de solo lectura/escritura a `oversaight.revision` y caché de Streamlit."""
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import streamlit as st

from oversaight import base, registro
from oversaight.revision import (
    FiltroAlertas,
    FiltroInformes,
    FiltroPendientes,
    ResultadoRevision,
    SolicitudRevision,
    actividad,
    avisos_periodo,
    buscar,
    buscar_en_emisor,
    contar_pendientes,
    ficha_emisor,
    historial,
    item,
    leer_despliegue,
    listar_alertas,
    listar_emisores,
    listar_informes,
    listar_pendientes,
    pagina_pdf,
    pedir_reintento,
    por_motivo,
    recorte,
    registrar_revision,
    reintento_pedido,
    resumen_corpus,
    ruta_pdf,
    ultimos_informes,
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


@st.cache_data(ttl=30, show_spinner=False)
def leer_corridas() -> list[dict]:
    """Las últimas corridas de `runs/` y cómo terminaron, con caché corta: cambian mientras corren."""
    return registro.corridas()


@st.cache_data(ttl=30, show_spinner=False)
def leer_despliegue_cache() -> dict | None:
    """Registro del último deploy (`None` en local), con caché corta: cambia con cada deploy."""
    return leer_despliegue()


def pedir_reintento_cache() -> None:
    """Pide reintentar el despliegue fallido; lo corre el timer del servidor."""
    pedir_reintento()
    leer_despliegue_cache.clear()


def regenerar_testing() -> str | None:
    """Copia producción sobre Testing e invalida las lecturas en caché, que pueden ser de la anterior.
    Devuelve por qué no se pudo (falta producción, está bloqueada…) o `None`."""
    try:
        base.regenerar_pruebas()
    except (ValueError, OSError, sqlite3.Error) as error:
        return f"No se pudo regenerar Testing: {error}"
    st.cache_data.clear()
    return None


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
    """Cómo crear o conectar la base cuando todavía no existe."""
    if testing:
        st.warning(f"Falta la base SQLite en `{ruta}`. Usá «Regenerar Testing», acá abajo, para copiarla "
                   "desde Producción.")
    else:
        st.warning(f"Falta la base SQLite en `{ruta}`. Para crearla, corré `oversaight cargar --catalogo`, o "
                   "definí `OVERSAIGHT_BASE` con la ruta de un `.sqlite` existente.")


def guardar_revision(ruta_str: BaseWeb | str, solicitud: SolicitudRevision) -> ResultadoRevision:
    """Guarda una revisión (una versión nueva del dato) y vacía solo las lecturas que cambian con ella: los
    totales se recalculan recién cuando una página los pide, y los recortes van por versión."""
    with closing(_abrir(ruta_str, escritura=True)) as conexion:
        resultado = registrar_revision(conexion, solicitud)
    cambian = [leer_resumen, leer_informes, contar_pendientes_ui, leer_pendientes, leer_por_motivo,
               leer_ficha_emisor, leer_historial, leer_alertas, leer_actividad, leer_avisos_periodo,
               leer_dato_revisado]
    if solicitud.tipo_dato == "informe":  # puede cambiar el CUIT o el nombre del emisor
        cambian += [leer_emisores, leer_buscar]
    for lectura in cambian:
        lectura.clear()
    return resultado


@st.cache_data(ttl=600, show_spinner=False)
def leer_resumen(ruta_str: BaseWeb | str) -> dict:
    """Resumen general del corpus (SQLite RO)."""
    with closing(_abrir(ruta_str)) as conexion:
        return resumen_corpus(conexion)


@st.cache_data(ttl=600, show_spinner=False)
def leer_emisores(ruta_str: BaseWeb | str) -> dict[str, str | None]:
    """El nombre de cada emisor, por CUIT."""
    with closing(_abrir(ruta_str)) as conexion:
        return {e["cuit"]: e["nombre"] for e in listar_emisores(conexion)}


@st.cache_data(ttl=600, show_spinner=False)
def leer_informes(ruta_str: BaseWeb | str, cuit: str | None) -> list[dict]:
    """Los informes pendientes (sus datos esperan con `informe_pendiente`), de un emisor o de todos."""
    filtro = FiltroInformes(estado="pendiente", cuit=cuit)
    with closing(_abrir(ruta_str)) as conexion:
        return listar_informes(conexion, filtro)


@st.cache_data(ttl=600, show_spinner=False)
def contar_pendientes_ui(ruta_str: BaseWeb | str, doc_id: str | None, cuit: str | None,
                         motivo: str | None = None, senal: str | None = None) -> int:
    """Cantidad de datos en la bandeja (de un informe o un emisor, y de un motivo), para paginar."""
    filtro = FiltroPendientes(doc_id=doc_id, cuit=cuit, motivo=motivo, senal=senal)
    with closing(_abrir(ruta_str)) as conexion:
        return contar_pendientes(conexion, filtro)


@st.cache_data(ttl=600, show_spinner=False)
def leer_por_motivo(ruta_str: BaseWeb | str, doc_id: str | None, cuit: str | None) -> list[dict]:
    """Cuántos datos esperan por cada motivo (y señal), de un informe o un emisor."""
    with closing(_abrir(ruta_str)) as conexion:
        return por_motivo(conexion, FiltroPendientes(doc_id=doc_id, cuit=cuit))


@st.cache_data(ttl=600, show_spinner=False)
def leer_pendientes(ruta_str: BaseWeb | str, doc_id: str | None, cuit: str | None, motivo: str | None,
                    senal: str | None, limite: int, offset: int) -> list[dict]:
    """Página de datos de la bandeja (`v_bandeja`)."""
    filtro = FiltroPendientes(doc_id=doc_id, cuit=cuit, motivo=motivo, senal=senal, limite=limite,
                              offset=offset)
    with closing(_abrir(ruta_str)) as conexion:
        return listar_pendientes(conexion, filtro)


@st.cache_data(ttl=600, show_spinner=False)
def leer_ficha_emisor(ruta_str: BaseWeb | str, cuit: str) -> dict:
    """Calificaciones, ratios y montos de cada informe del emisor."""
    with closing(_abrir(ruta_str)) as conexion:
        return ficha_emisor(conexion, cuit)


@st.cache_data(ttl=600, show_spinner=False)
def leer_avisos_periodo(ruta_str: BaseWeb | str, doc_id: str) -> list[dict]:
    """Fórmulas sin calcular por períodos distintos en el informe."""
    with closing(_abrir(ruta_str)) as conexion:
        return avisos_periodo(conexion, doc_id)


@st.cache_data(ttl=600, show_spinner=False)
def leer_dato_revisado(ruta_str: BaseWeb | str, tipo: str, dato_id: str) -> dict | None:
    """La versión vigente de un dato revisado o descartado por una persona."""
    with closing(_abrir(ruta_str)) as conexion:
        dato = item(conexion, tipo, dato_id)
        return dato if dato and dato["estado"] in ("revisado", "descartado") else None


@st.cache_data(ttl=600, show_spinner=False)
def leer_historial(ruta_str: BaseWeb | str, tipo_dato: str, dato_id: str) -> list[dict]:
    """Las versiones de un dato, de las reglas a la última."""
    with closing(_abrir(ruta_str)) as conexion:
        return historial(conexion, tipo_dato, dato_id)


@st.cache_data(ttl=600, show_spinner=False)
def leer_alertas(ruta_str: BaseWeb | str, cuit: str | None) -> dict:
    """Alertas del monitoreo (`v_alerta`), con sus causas, y los eventos observables vigentes; de un emisor o
    de todos."""
    with closing(_abrir(ruta_str)) as conexion:
        return listar_alertas(conexion, FiltroAlertas(cuit=cuit))


@st.cache_data(ttl=600, show_spinner=False)
def leer_buscar_emisor(ruta_str: BaseWeb | str, texto: str, cuit: str, fecha_corte: str) -> list[dict]:
    """Búsqueda FTS5 en informes vigentes del emisor hasta `fecha_corte` (sin `holdout`)."""
    with closing(_abrir(ruta_str)) as conexion:
        return buscar_en_emisor(conexion, texto, cuit, fecha_corte)


@st.cache_data(ttl=600, show_spinner=False)
def leer_buscar(ruta_str: BaseWeb | str, texto: str) -> list[dict]:
    """Emisores e informes que coinciden con el texto del buscador (sin `holdout`)."""
    with closing(_abrir(ruta_str)) as conexion:
        return buscar(conexion, texto)


# En `cache_resource`: guardar una revisión limpia la caché de `cache_data`, y un recorte no cambia mientras
# no cambie su versión.
@st.cache_resource(ttl=600, max_entries=200, show_spinner=False)
def leer_recorte(ruta_str: BaseWeb | str, tipo_dato: str, dato_id: str, version: int) -> bytes | None:
    """El PNG del bloque de la cita de la versión vigente del dato (`version` es la clave de la caché)."""
    with closing(_abrir(ruta_str)) as conexion:
        return recorte(conexion, tipo_dato, dato_id)


def leer_pdf(ruta_str: BaseWeb | str, doc_id: str) -> bytes | None:
    """Los bytes del PDF del informe, o `None` si no está en esta máquina (sin `holdout`)."""
    with closing(_abrir(ruta_str)) as conexion:
        ruta = ruta_pdf(conexion, doc_id)
    return ruta.read_bytes() if ruta else None


@st.cache_data(ttl=600, show_spinner=False)
def leer_actividad(ruta_str: BaseWeb | str, autor: str, desde: str) -> dict:
    """Cuánto revisó la persona desde `desde` y sus últimas revisiones."""
    with closing(_abrir(ruta_str)) as conexion:
        return actividad(conexion, autor, desde)


@st.cache_resource(ttl=600, max_entries=100, show_spinner=False)
def leer_pagina(ruta_str: BaseWeb | str, doc_id: str, numero: int) -> tuple[bytes, int] | None:
    """Una página del PDF del informe (PNG) y el total de páginas."""
    with closing(_abrir(ruta_str)) as conexion:
        return pagina_pdf(conexion, doc_id, numero)


@st.cache_data(ttl=600, show_spinner=False)
def leer_ultimos(ruta_str: BaseWeb | str) -> list[dict]:
    """Los últimos informes extraídos."""
    with closing(_abrir(ruta_str)) as conexion:
        return ultimos_informes(conexion)
