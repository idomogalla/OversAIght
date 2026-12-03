"""Aplicación Streamlit para revisión HITL y exploración de la base SQLite de OversAIght."""
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from functools import partial
from pathlib import Path

import streamlit as st

RAIZ_UI = Path(__file__).resolve().parent
if str(RAIZ_UI) not in sys.path:
    sys.path.insert(0, str(RAIZ_UI))

from componentes.estado import (  # noqa: E402
    BaseWeb,
    copia_de_la_base,
    hace,
    inicializar_base,
    leer_corridas,
    leer_despliegue_cache,
    leer_resumen,
    mostrar_aviso_sin_base,
    pedir_reintento_cache,
    regenerar_testing,
    reintento_pendiente,
)
from paginas import alertas, bandeja_hitl, ficha_emisor, resumen  # noqa: E402

from oversaight import base, registro, rutas  # noqa: E402

st.set_page_config(page_title="OversAIght · Revisión HITL", layout="wide")

AVISO_HOLDOUT = "La descarga incluye los informes del holdout, que esta pestaña oculta."
FALLO_DESPLIEGUE = {
    "imagen": "No se pudo construir la imagen nueva. La base no cambió y sigue la versión anterior.",
    "migracion": "No se pudo preparar la base con la versión nueva. La base no cambió y sigue la versión "
                 "anterior.",
    "web": "La base ya quedó migrada a la versión nueva, pero la web no se pudo reemplazar: sigue la "
           "anterior, que puede fallar con el esquema nuevo. Las tareas quedan en pausa hasta reintentar.",
}


def _hora(fecha_iso: str | None) -> str:
    return datetime.fromisoformat(fecha_iso).strftime("%H:%M") if fecha_iso else "?"


def _reintento() -> None:
    if pedido := reintento_pendiente():
        st.info(f"Reintento pedido {hace(pedido)}. El servidor lo toma en 5 minutos como máximo.")
    elif st.button("Reintentar despliegue", icon=":material/refresh:", width="stretch"):
        pedir_reintento_cache()
        st.rerun()


def _despliegue() -> None:
    st.subheader("Despliegue")
    try:
        ultimo = leer_despliegue_cache()
    except (ValueError, OSError) as error:
        st.error(f"No se pudo leer despliegue.json: {error}")
        return
    if ultimo is None:
        st.caption("Local, sin despliegue")
        return
    desplegado = ultimo["desplegado_en"]
    st.markdown(f"{ultimo['rama']} · `{ultimo['commit'][:7]}` · {ultimo['titulo']}")
    cuando = f"{hace(desplegado)} ({datetime.fromisoformat(desplegado):%d/%m/%Y %H:%M})"
    if ultimo.get("estado") == "fallido":
        detalle = FALLO_DESPLIEGUE.get(ultimo.get("paso"), "Sigue la versión anterior.")
        st.error(f"Despliegue fallido {cuando}. {detalle}")
        _reintento()
    else:
        st.caption(f"Desplegado {cuando}")


def _descarga(elegida: BaseWeb) -> None:
    if elegida.ruta.is_file():
        with closing(base.lectura(elegida.ruta)) as conexion:
            st.caption(f"Base: versión {base.version(conexion)}")
        commit = (registro.commit() or "local")[:7]  # el código que corre, aunque el último deploy fallara
        nombre = f"oversaight-{commit}-{datetime.now():%Y%m%d-%H%M}.sqlite"
        st.download_button(
            "Descargar base", data=partial(copia_de_la_base, elegida.ruta), file_name=nombre,
            mime="application/vnd.sqlite3", on_click="ignore", width="stretch",
        )
        if not elegida.produccion:
            st.caption(AVISO_HOLDOUT)


def _corridas() -> None:
    st.subheader("Corridas")
    filas = leer_corridas()
    if not filas:
        st.caption("Sin corridas en runs/")
    for corrida in filas:
        texto = (f"{corrida['comando']} {corrida['inicio']:%d/%m %H:%M} · "
                 f"{corrida['procesados']}/{corrida['total']} informe(s)")
        if corrida["estado"] == "cortada":
            st.error(f"{texto} · cortada ({corrida['motivo']})")
        elif corrida["estado"] == "sin_registro":
            st.info(f"{texto} · terminada, sin registro de cierre (corrida anterior)")
        elif corrida["estado"] == "sin_cerrar":
            st.warning(f"{texto} · sin cerrar, último evento {_hora(corrida['ultimo_evento'])}: "
                       "en curso o detenida a la fuerza")
        elif corrida["errores"]:
            st.warning(f"{texto} · completa, {corrida['errores']} con error")
        else:
            st.success(f"{texto} · completa")


def _error_sqlite(error: sqlite3.OperationalError) -> None:
    if getattr(error, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        st.error("La base SQLite está bloqueada. Volvé a intentar cuando termine la escritura.")
    else:
        st.error(f"No se pudo acceder a la base SQLite: {error}")


def _entornos(pruebas: Path | None):
    local = "OVERSAIGHT_ENTORNO" not in os.environ
    opciones = ["Producción", "Testing"] + (["Local"] if local else [])
    if pruebas is None:
        return ("Local" if local else "Base del servidor"), None
    if "selector_base" not in st.session_state:
        anterior = st.session_state.get("entorno_actual")
        if anterior in opciones:
            st.session_state["selector_base"] = anterior
    pestanas = st.tabs(opciones, key="selector_base", on_change="rerun")
    opcion = st.session_state["selector_base"]
    st.session_state["entorno_actual"] = opcion
    return opcion, pestanas[opciones.index(opcion)]


def _seleccionar_base(opcion: str, pruebas: Path | None) -> BaseWeb | None:
    ruta = rutas.base()
    if opcion == "Local":
        entrada = st.text_input("Archivo SQLite local", "" if pruebas else str(ruta), key="base_ruta_input",
                                placeholder="Ruta del archivo .sqlite", persist_state="session")
        ruta = Path(entrada.strip()) if entrada.strip() else None
    elif opcion == "Testing" and pruebas is not None:
        ruta = pruebas
    # Solo el servidor ve el holdout: en la PC, la pestaña Producción es una base local y lo oculta.
    produccion = opcion in ("Producción", "Base del servidor") and rutas.produccion()
    elegida = BaseWeb(ruta.resolve(), produccion) if ruta is not None else None
    if st.session_state.get("base_elegida") != (opcion, elegida):
        for clave in list(st.session_state):
            if clave not in ("selector_base", "entorno_actual", "base_ruta_input", "revisor"):
                del st.session_state[clave]
        st.session_state["base_elegida"] = (opcion, elegida)
    return elegida


def _barra_lateral(elegida: BaseWeb) -> bool:
    with st.sidebar:
        st.text_input(
            "Revisor (obligatorio para guardar)",
            key="revisor",
            persist_state="session",
            placeholder="Ej: f.sanmartino",
        )
        if st.button("Recargar base / limpiar caché", width='stretch'):
            st.cache_data.clear()
            st.rerun()

        _despliegue()
        try:
            ok = inicializar_base(str(elegida.ruta))
            res = leer_resumen(elegida) if ok else None
            _descarga(elegida)
        except (base.CatalogoError, base.MigracionError) as error:
            st.error(str(error))
            st.stop()
        except sqlite3.OperationalError as error:
            _error_sqlite(error)
            st.stop()
        if ok:
            st.success("Base conectada (lecturas RO)")
            st.caption(
                f"Informes: {res['informes']} ({res['informes_pendientes']} pend.) · "
                f"En la bandeja: {res['datos_pendientes']}"
            )
        else:
            st.error("Base SQLite no encontrada")
        _corridas()
        return ok


def _mostrar_entorno(opcion: str, elegida: BaseWeb) -> None:
    if opcion == "Testing":
        aviso, icono, detalle = st.warning, "science", "Los cambios duran hasta que regeneres Testing."
    elif opcion == "Local":
        aviso, icono, detalle = st.info, "computer", "Las revisiones se guardan en el archivo de tu equipo."
    else:
        aviso, icono, detalle = st.success, "dns", "Las revisiones se guardan en la base principal."
        if elegida.produccion:
            opcion = "Producción"
    ubicacion = f"**Ubicación de la base**  \n`{elegida.ruta}`"
    datos_vm = os.getenv("OVERSAIGHT_DATOS")
    if datos_vm and elegida.ruta.is_relative_to("/app/artifacts"):
        archivo_vm = Path(datos_vm) / elegida.ruta.relative_to("/app")
        ubicacion = f"**Archivo en la VM**  \n`{archivo_vm}`  \n**Ruta en el contenedor**  \n`{elegida.ruta}`"
    aviso(f"{detalle}\n\n{ubicacion}", title=opcion, icon=f":material/{icono}:")


def _regenerar() -> None:
    """Disponible aunque Testing falte o no abra: la recrea desde producción."""
    with st.popover("Regenerar Testing", icon=":material/restart_alt:", width="stretch"):
        st.markdown("Reemplaza Testing por una copia de Producción tal como está ahora. "
                    "Se pierden los cambios hechos en Testing; Producción no se toca.")
        if st.button("Confirmar", key="regenerar_testing", type="primary", width="stretch"):
            try:
                regenerar_testing()
            except (ValueError, OSError, sqlite3.Error) as error:
                st.error(f"No se pudo regenerar Testing: {error}")
            else:
                st.session_state["testing_regenerada"] = True
                st.rerun()
    if st.session_state.pop("testing_regenerada", False):
        st.success("Testing regenerada desde Producción.")


def _pagina(opcion: str, pruebas: Path | None) -> None:
    with st.sidebar:
        st.title("OversAIght")
        ruta_str = _seleccionar_base(opcion, pruebas)
    if ruta_str is None:
        st.info("Ingresá la ubicación de un archivo SQLite en la barra lateral.", title="Local",
                icon=":material/computer:")
        return
    _mostrar_entorno(opcion, ruta_str)
    if opcion == "Testing":
        with st.sidebar:
            _regenerar()
    try:
        rutas.exigir_fuera_de_respaldos(ruta_str.ruta)
    except (ValueError, OSError) as error:
        st.error(f"{error}. Para consultar un respaldo, abrí una copia en otra ubicación.")
        return
    if not _barra_lateral(ruta_str):
        mostrar_aviso_sin_base(ruta_str.ruta, opcion == "Testing")
        return

    p_res = st.Page(
        lambda: resumen.render(ruta_str), title="Estado del corpus", url_path="resumen", default=True,
    )
    p_hitl = st.Page(lambda: bandeja_hitl.render(ruta_str), title="Bandeja HITL", url_path="bandeja")
    p_emi = st.Page(lambda: ficha_emisor.render(ruta_str), title="Ficha de emisor", url_path="emisor")
    p_ale = st.Page(lambda: alertas.render(ruta_str), title="Alertas", url_path="alertas")
    st.session_state["paginas_nav"] = {
        "resumen": p_res,
        "bandeja": p_hitl,
        "emisor": p_emi,
        "alertas": p_ale,
    }
    pagina = st.navigation([p_res, p_hitl, p_emi, p_ale])
    try:
        pagina.run()
    except sqlite3.OperationalError as error:
        with st.sidebar:
            _error_sqlite(error)


def main() -> None:
    """Renderiza solo la pestaña de entorno elegida y su página activa."""
    try:
        pruebas = rutas.base_pruebas()
    except (OSError, ValueError) as error:
        st.error(str(error))
        return
    opcion, pestana = _entornos(pruebas)
    if pestana is None:
        _pagina(opcion, pruebas)
    else:
        with pestana:
            _pagina(opcion, pruebas)


if __name__ == "__main__":
    main()
# La barra lateral muestra el estado del deploy (deploy/desplegar.sh).
