"""Acceso centralizado de solo lectura/escritura a `oversaight.revision` y caché de Streamlit."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import streamlit as st
import yaml

from oversaight import base, descarga, escalas, registro, rutas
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
    contar_filas,
    contar_pendientes,
    ficha_emisor,
    historial,
    informes,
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
    sin_procesar,
    ultimo_monitoreo,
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
    """Copia producción sobre Testing (con una espera mientras copia) e invalida las lecturas en caché, que
    pueden ser de la anterior; al terminar, un aviso que sobrevive a la recarga. Devuelve por qué no se pudo
    (falta producción, está bloqueada…) o `None`."""
    try:
        with st.spinner("Regenerando Testing: copiando Producción…"):
            base.regenerar_pruebas()
    except (ValueError, OSError, sqlite3.Error) as error:
        return f"No se pudo regenerar Testing: {error}"
    st.cache_data.clear()
    st.toast("Testing regenerado: es una copia de Producción de recién.", icon="✅")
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


def error_sqlite(error: sqlite3.OperationalError) -> str:
    """Un error de SQLite en palabras: la base bloqueada por una escritura, o el error tal cual."""
    if getattr(error, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        return "La base SQLite está bloqueada. Volvé a intentar cuando termine la escritura."
    return f"No se pudo acceder a la base SQLite: {error}"


def guardar_revision(ruta_str: BaseWeb | str, solicitud: SolicitudRevision,
                     *otras: SolicitudRevision) -> ResultadoRevision:
    """Guarda una revisión (una versión nueva del dato), y las de `otras` lecturas de la misma cifra en la
    misma transacción, y vacía solo las lecturas que cambian con ella: los totales se recalculan recién
    cuando una página los pide, y los recortes van por versión."""
    with closing(_abrir(ruta_str, escritura=True)) as conexion:
        resultado = registrar_revision(conexion, solicitud, *otras)
    cambian = [leer_resumen, leer_informes, contar_pendientes_ui, contar_filas_ui, leer_pendientes,
               leer_por_motivo, leer_ficha_emisor, leer_historial, leer_alertas, leer_actividad,
               leer_avisos_periodo, leer_dato_revisado]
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
    """Los informes pendientes cuyos datos esperan con `informe_pendiente`, de un emisor o de todos. Una
    extracción sin datos (otra calificadora) también figura pendiente, pero no hay qué resolver: no va."""
    filtro = FiltroInformes(estado="pendiente", cuit=cuit)
    with closing(_abrir(ruta_str)) as conexion:
        return [inf for inf in listar_informes(conexion, filtro) if inf["datos_pendientes"]]


@st.cache_data(ttl=600, show_spinner=False)
def contar_pendientes_ui(ruta_str: BaseWeb | str, doc_id: str | None, cuit: str | None,
                         motivo: str | None = None, senal: str | None = None) -> int:
    """Cantidad de datos en la bandeja (de un informe o un emisor, y de un motivo), para paginar."""
    filtro = FiltroPendientes(doc_id=doc_id, cuit=cuit, motivo=motivo, senal=senal)
    with closing(_abrir(ruta_str)) as conexion:
        return contar_pendientes(conexion, filtro)


@st.cache_data(ttl=600, show_spinner=False)
def contar_filas_ui(ruta_str: BaseWeb | str, doc_id: str | None, cuit: str | None, motivo: str | None,
                    senal: str | None) -> int:
    """Cuántas filas tiene la bandeja (las lecturas de una cifra son una), para paginar."""
    filtro = FiltroPendientes(doc_id=doc_id, cuit=cuit, motivo=motivo, senal=senal)
    with closing(_abrir(ruta_str)) as conexion:
        return contar_filas(conexion, filtro)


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


@st.cache_data(ttl=600, show_spinner=False)
def leer_sin_procesar(ruta_str: BaseWeb | str) -> list[dict]:
    """Los informes de los últimos 30 días que se descargaron y todavía no se procesaron."""
    with closing(_abrir(ruta_str)) as conexion:
        return sin_procesar(conexion)


# Los pasos del flujo en vivo (`oversaight flujo`): la etapa en eventos.jsonl, el nombre corto y la tarea.
PASOS_FLUJO = (("descarga", "Descarga", "Descargando el PDF de la CNV e incorporándolo al catálogo"),
               ("ingesta", "Ingesta", "Convirtiendo el PDF con Docling y leyendo su tipografía"),
               ("extraccion", "Extracción",
                "Extrayendo notas, indicadores y factores con reglas deterministas"),
               ("llm", "IA", "Validando, corrigiendo y extrayendo con Inteligencia Artificial"),
               ("monitoreo", "Monitoreo", "Monitoreando con Inteligencia Artificial"))
# Mientras corre el paso del LLM, su tarea va rotando entre lo que hace (cada 4 segundos).
TAREAS_IA = ("Validando con Inteligencia Artificial", "Corrigiendo con Inteligencia Artificial",
             "Extrayendo con Inteligencia Artificial")
_ESTADO_EVENTO = {"inicio": "en_curso", "fin": "hecho", "error": "error"}


_LANZANDO = threading.Lock()


@st.cache_resource
def _lanzados() -> dict:
    """El último flujo lanzado desde esta web: su `Popen` se consulta en cada lectura y no queda zombi."""
    return {}


def lanzar_flujo(ruta: Path, opcion: str, valor: str) -> bool:
    """Lanza `oversaight flujo --url|--doc` en segundo plano sobre la base `ruta`; su salida queda en
    `runs/flujo-salida.log`. La clave del LLM llega por el entorno, nunca por argumentos. Si otra sesión ya
    lanzó uno (o el candado está tomado), no lanza nada y devuelve `False`."""
    with _LANZANDO:  # dos sesiones a la vez: la segunda ve el primer proceso y no pisa su salida
        if flujo_activo():
            return False
        ejecutable = shutil.which("oversaight", path=str(Path(sys.executable).parent)) or "oversaight"
        carpeta = rutas.carpeta_corridas()
        carpeta.mkdir(parents=True, exist_ok=True)
        with (carpeta / "flujo-salida.log").open("w", encoding="utf-8") as salida:
            _lanzados()["flujo"] = subprocess.Popen(  # noqa: S603 — ejecutable y opciones fijos
                [ejecutable, "flujo", opcion, valor], cwd=rutas.RAIZ, stdout=salida, stderr=subprocess.STDOUT,
                env={**os.environ, "OVERSAIGHT_BASE": str(ruta)})
        return True


def flujo_activo() -> bool:
    """Si hay un flujo corriendo: el que lanzó esta web sigue vivo (`poll` además lo recoge al terminar) o el
    candado está tomado (también uno lanzado desde la consola)."""
    proceso = _lanzados().get("flujo")
    if proceso is not None and proceso.poll() is None:
        return True
    with registro.candado_flujo() as libre:
        return not libre


def leer_salida_flujo() -> str:
    """La salida del último flujo lanzado desde la web (`runs/flujo-salida.log`), para cuando no arranca."""
    archivo = rutas.carpeta_corridas() / "flujo-salida.log"
    return archivo.read_text(encoding="utf-8", errors="replace")[-4000:] if archivo.is_file() else ""


def leer_flujo() -> dict | None:
    """El último flujo de `runs/`: el estado, la duración y el error de cada paso, el informe, cuándo empezó y
    cuándo terminó (`None` mientras corre). Un flujo sin cierre y sin candado se cortó a la fuerza."""
    archivos = sorted(rutas.carpeta_corridas().glob("*-flujo-*/eventos.jsonl"), key=lambda r: r.parent.name)
    if not archivos:
        return None
    pasos = {etapa: {"estado": "pendiente", "duracion_ms": None, "mensaje": None}
             for etapa, *_ in PASOS_FLUJO}
    flujo = {"run_id": archivos[-1].parent.name, "pasos": pasos, "doc_id": None, "fin": None}
    for linea in archivos[-1].read_text(encoding="utf-8").splitlines():
        try:
            evento = json.loads(linea)
        except json.JSONDecodeError:  # la última línea puede estar a medio escribir
            continue
        if evento["etapa"] == "corrida":
            flujo["fin"] = evento["ts"]
        elif evento["etapa"] in pasos and evento["evento"] in _ESTADO_EVENTO:
            pasos[evento["etapa"]] = {"estado": _ESTADO_EVENTO[evento["evento"]],
                                      "duracion_ms": evento["duracion_ms"], "mensaje": evento.get("mensaje"),
                                      "inicio": evento["ts"]}
            if evento.get("informe"):  # el fin de la descarga trae el doc_id del informe
                flujo["doc_id"] = evento["informe"]
            elif evento["etapa"] != "descarga":
                flujo["doc_id"] = evento["doc_id"]
    if flujo["fin"] is None and not flujo_activo():
        flujo["fin"] = "cortado"
        for paso in pasos.values():
            if paso["estado"] == "en_curso":
                paso.update(estado="error", mensaje="El proceso se detuvo antes de terminar este paso.")
    return flujo


@st.cache_data(ttl=300, show_spinner=False)
def leer_recientes(ruta: Path) -> list[dict]:
    """Las presentaciones de la CNV de los últimos 30 días que el catálogo de `ruta` no tiene (un pedido a la
    CNV cada cinco minutos como mucho)."""
    return [asdict(p) for p in descarga.recientes(descarga.sesion(), ruta)]


def leer_monitoreo(ruta_str: BaseWeb | str, doc_id: str) -> dict | None:
    """La última ejecución del monitoreo de un informe, con sus causas."""
    with closing(_abrir(ruta_str)) as conexion:
        return ultimo_monitoreo(conexion, doc_id)


@st.cache_resource(show_spinner=False)
def _escalas() -> dict:
    return escalas.cargar()


def leer_tramo(anterior: str, nueva: str, fecha: date) -> list[str] | None:
    """El tramo de la escala de la calificadora que va de una nota a la otra, para la escalera."""
    return escalas.tramo(anterior, nueva, _escalas(), fecha)


@st.cache_data(ttl=60, show_spinner=False)
def leer_ejemplos(ruta_str: BaseWeb | str) -> list[dict]:
    """Los ejemplos de la demo (`config/sistema/demo.yaml`) que están en la base elegida, con su tipo, su
    descripción y lo que dice el catálogo de cada informe."""
    if not rutas.config_demo().is_file():  # una instalación sin demo
        return []
    ejemplos = yaml.safe_load(rutas.config_demo().read_text(encoding="utf-8"))["ejemplos"]
    with closing(_abrir(ruta_str)) as conexion:
        catalogo = {i["doc_id"]: i for i in informes(conexion, [e["doc_id"] for e in ejemplos])}
    return [e | catalogo[e["doc_id"]] for e in ejemplos if e["doc_id"] in catalogo]


# Lo nuevo, como los mensajes sin leer: los informes que entraron por el flujo en las últimas horas. Lo que la
# persona abre se recuerda en la sesión; al volver a entrar, vuelve a ser nuevo.
HORAS_NUEVOS = 24


def informes_nuevos() -> list[dict]:
    """Los informes de las ejecuciones del flujo de las últimas `HORAS_NUEVOS` horas, del más reciente al más
    viejo y una vez cada uno: `doc_id` y hora de la ejecución."""
    limite = datetime.now() - timedelta(hours=HORAS_NUEVOS)
    nuevos: dict[str, datetime] = {}
    for ruta in sorted(rutas.carpeta_corridas().glob("*-flujo-*/eventos.jsonl"), key=lambda r: r.parent.name,
                       reverse=True):
        inicio = datetime.strptime(ruta.parent.name[:15], "%Y%m%d-%H%M%S")
        if inicio < limite:
            break
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            try:
                evento = json.loads(linea)
            except json.JSONDecodeError:
                continue
            doc_id = evento.get("informe") or (evento["doc_id"] if evento["etapa"] == "ingesta" else None)
            if doc_id:
                nuevos.setdefault(doc_id, inicio)
                break
    return [{"doc_id": doc_id, "hora": hora} for doc_id, hora in nuevos.items()]


def visto(clave: tuple[str, str]) -> bool:
    """Si la persona ya abrió en esta sesión la alerta (`("alerta", doc_id)`) o el dato (`("dato", id)`)."""
    return clave in st.session_state.get("vistos", set())


def marcar_visto(clave: tuple[str, str]) -> None:
    st.session_state.setdefault("vistos", set()).add(clave)


def datos_nuevos(ruta_str: BaseWeb | str, motivo: str | None = None,
                 senal: str | None = None) -> dict[str, list[dict]]:
    """Por informe nuevo, sus datos en la bandeja, del motivo (y señal) elegido si hay uno (sin los que la IA
    buscó y no encontró)."""
    nuevos = {}
    for n in informes_nuevos():
        total = contar_pendientes_ui(ruta_str, n["doc_id"], None)
        if not total:  # el flujo todavía no extrajo el informe: la bandeja no tiene filas suyas
            nuevos[n["doc_id"]] = []
            continue
        items = leer_pendientes(ruta_str, n["doc_id"], None, motivo, senal, total, 0)
        nuevos[n["doc_id"]] = [i for i in items if not (i["es_null"] and i["metodo_extraccion"] == "llm")]
    return nuevos
