"""La web de OversAIght sobre la base SQLite: al entrar, quién revisa y en qué base (Producción, Testing o un
archivo local); después, las páginas En vivo, Bandeja, Emisores, Alertas y Estado. La barra lateral tiene el
perfil del revisor, el entorno y las novedades (cómo terminaron las corridas)."""
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

RAIZ_UI = Path(__file__).resolve().parent
if str(RAIZ_UI) not in sys.path:
    sys.path.insert(0, str(RAIZ_UI))

from componentes import tarjetas  # noqa: E402
from componentes.estado import (  # noqa: E402
    BaseWeb,
    contar_pendientes_ui,
    datos_nuevos,
    informes_nuevos,
    inicializar_base,
    leer_actividad,
    leer_alertas,
    leer_corridas,
    mostrar_aviso_sin_base,
    regenerar_testing,
    visto,
)
from paginas import alertas, bandeja_hitl, en_vivo, ficha_emisor, sistema  # noqa: E402

from oversaight import base, rutas  # noqa: E402

st.set_page_config(page_title="OversAIght", page_icon=str(RAIZ_UI / "icono.png"), layout="wide")
st.html(RAIZ_UI / "estilo.css")  # espacios y tamaños que el tema no alcanza


def _hora(fecha_iso: str | None) -> str:
    return datetime.fromisoformat(fecha_iso).strftime("%H:%M") if fecha_iso else "?"


def _novedad(corrida: dict) -> tuple[str, str, str]:
    """Una corrida como un aviso `(tono, título, detalle)` del color de cómo terminó."""
    detalle = (f"{corrida['comando']} {corrida['inicio']:%d/%m %H:%M} · "
               f"{corrida['procesados']}/{corrida['total']} informe(s)")
    if corrida["estado"] == "cortada":
        return "error", f"Cortada ({corrida['motivo']})", detalle
    if corrida["estado"] == "sin_registro":
        return "gris", "Terminada, sin registro de cierre (corrida anterior)", detalle
    if corrida["estado"] == "sin_cerrar":
        ultimo = _hora(corrida["ultimo_evento"])
        return "aviso", f"Sin cerrar, último evento {ultimo}: en curso o detenida a la fuerza", detalle
    if corrida["errores"]:
        return "aviso", f"Completa, {corrida['errores']} con error", detalle
    return "ok", "Completa", detalle


# Cada entorno: qué dice y su tono. «Local» elige un archivo .sqlite; solo existe fuera del servidor.
_ENTORNOS = {"Producción": ("Las revisiones se guardan en la base principal.", "ok"),
             "Testing": ("Los cambios duran hasta que regeneres Testing.", "aviso"),
             "Local": ("Las revisiones se guardan en el archivo de tu equipo.", "gris")}


def _entornos(pruebas: Path | None) -> list[str]:
    """Los entornos que se pueden elegir: sin Testing configurado, solo la base del sistema."""
    local = "OVERSAIGHT_ENTORNO" not in os.environ
    if pruebas is None:
        return ["Local" if local else "Producción"]
    return ["Producción", "Testing"] + (["Local"] if local else [])


def _ingreso(opciones: list[str]) -> None:
    """Quién revisa (sin contraseña: su nombre firma cada revisión) y en qué base. Para cambiar de base, se
    sale y se vuelve a entrar."""
    _, centro, _ = st.columns([1, 1, 1])
    with centro.container(border=True):
        st.markdown("#### :violet[:material/fact_check:] OversAIght")
        st.caption("Notas, indicadores y factores de los informes de calificación, con su página y su cita.")
        nombre = st.text_input("¿Quién revisa?", placeholder="Tu nombre o usuario", key="ingreso_nombre",
                               live=True)
        entorno = st.radio("Base", opciones, captions=[_ENTORNOS[o][0] for o in opciones],
                           index=opciones.index("Testing") if "Testing" in opciones else 0)
        archivo = (st.text_input("Archivo SQLite", str(rutas.base()), placeholder="Ruta del archivo .sqlite",
                                 key="ingreso_archivo", live=True) if entorno == "Local" else "")
        if st.button("Entrar", type="primary", width="stretch", disabled=not nombre.strip(), key="entrar"):
            st.session_state.update(revisor=nombre.strip(), entorno=entorno, archivo=archivo.strip(),
                                    entrando=True,
                                    desde=datetime.now().isoformat(timespec="seconds"))
            st.rerun()


def _elegida(entorno: str, pruebas: Path | None) -> BaseWeb | None:
    """La base del entorno. Solo el servidor ve el holdout: en la PC, Producción es una base local que lo
    oculta."""
    if entorno == "Testing":
        ruta = pruebas
    elif entorno == "Local":
        ruta = Path(st.session_state["archivo"]) if st.session_state["archivo"] else None
    else:
        ruta = rutas.base()
    return BaseWeb(ruta.resolve(), entorno == "Producción" and rutas.produccion()) if ruta else None


def _abrir(elegida: BaseWeb, entorno: str) -> bool:
    """Migra la base si hace falta. Sin la base (o con un error), lo dice y devuelve `False`; a Testing le
    ofrece regenerarla desde Producción."""
    try:
        rutas.exigir_fuera_de_respaldos(elegida.ruta)
        if inicializar_base(str(elegida.ruta)):
            return True
        mostrar_aviso_sin_base(elegida.ruta, entorno == "Testing")
    except (base.CatalogoError, base.MigracionError, ValueError, OSError) as error:
        st.error(str(error))
    except sqlite3.OperationalError as error:
        st.error(_error_sqlite(error))
    if entorno == "Testing" and st.button("Regenerar Testing", icon=":material/restart_alt:"):
        if error := regenerar_testing():
            st.error(error)
        else:
            st.rerun()
    return False


def _actividad(ruta_str: BaseWeb, revisor: str, desde: str) -> None:
    hecho = leer_actividad(ruta_str, revisor, desde)
    tarjetas.mostrar(tarjetas.avisos([("indigo", f"{hecho['desde']} revisada(s) en esta sesión",
                                       "Desde que entraste")] + [
        ("ok" if r["decision"] != "no_esta" else "gris", f"{r['decision']} · {r['tipo_dato']}",
         f"{r['creado_en'][11:16]} · {r['doc_id']}") for r in hecho["ultimas"]]))


def _barra_lateral(ruta_str: BaseWeb, entorno: str) -> None:
    """La tarjeta del revisor con su entorno y dos pestañas: las novedades (las corridas) y lo que revisó."""
    revisor = st.session_state["revisor"]
    desde = st.session_state.setdefault("desde", datetime.now().isoformat(timespec="seconds"))
    with st.sidebar:
        tarjetas.mostrar(tarjetas.perfil(revisor, f"Revisando desde las {desde[11:16]}"))
        tarjetas.mostrar(tarjetas.pastillas([(entorno, _ENTORNOS[entorno][1])]))
        novedades, mia = st.tabs(["Novedades", "Mi actividad"])
        with novedades:
            corridas = leer_corridas()
            if corridas:
                tarjetas.mostrar(tarjetas.avisos([_novedad(c) for c in corridas]))
            else:
                st.caption("Sin corridas en runs/")
        with mia:
            _actividad(ruta_str, revisor, desde)
        if st.button("Salir", key="salir", type="tertiary", icon=":material/logout:",
                     help="Para cambiar de base, salí y volvé a entrar"):
            st.session_state.clear()
            st.rerun()


def main() -> None:
    """El ingreso, la base elegida y las páginas, con «En vivo» por defecto y el total de la bandeja."""
    try:
        pruebas = rutas.base_pruebas()
    except (OSError, ValueError) as error:
        st.error(str(error))
        return
    opciones = _entornos(pruebas)
    if not st.session_state.get("revisor") or st.session_state.get("entorno") not in opciones:
        _ingreso(opciones)
        return
    entorno = st.session_state["entorno"]
    carga = st.empty()  # al entrar, el ojo parpadea mientras se abre la base y se cuentan los pendientes
    if st.session_state.pop("entrando", False):
        carga.html(tarjetas.cargando(f"Hola, {st.session_state['revisor']}. Ya casi…"))
    ruta_str = _elegida(entorno, pruebas)
    if ruta_str is None or not _abrir(ruta_str, entorno):
        carga.empty()
        _barra_lateral_minima()
        return
    _barra_lateral(ruta_str, entorno)
    total = contar_pendientes_ui(ruta_str, None, None)
    # Como los mensajes sin leer: cuántas alertas y datos de los informes nuevos falta abrir.
    recientes = {n["doc_id"] for n in informes_nuevos()}
    alertas_nuevas = sum(a["doc_id"] in recientes and not visto(("alerta", a["doc_id"]))
                         for a in leer_alertas(ruta_str, None)["alertas"])
    datos = sum(not visto(("dato", i["dato_id"])) for items in datos_nuevos(ruta_str).values() for i in items)
    # El círculo va por CSS: si fuera parte del título, cambiarlo rearmaría la navegación en cada clic.
    st.html(tarjetas.contadores({"bandeja": datos, "alertas": alertas_nuevas}))
    carga.empty()
    paginas = [
        st.Page(lambda: en_vivo.render(ruta_str, entorno), title="En vivo", url_path="en-vivo",
                icon=":material/bolt:", default=True),
        st.Page(lambda: bandeja_hitl.render(ruta_str), title=f"Bandeja ({total})", url_path="bandeja",
                icon=":material/inbox:"),
        st.Page(lambda: ficha_emisor.render(ruta_str), title="Emisores", url_path="emisores",
                icon=":material/apartment:"),
        st.Page(lambda: alertas.render(ruta_str), title="Alertas", url_path="alertas",
                icon=":material/notifications:"),
        st.Page(lambda: sistema.render(ruta_str, entorno), title="Estado", url_path="estado",
                icon=":material/info:"),
    ]
    st.session_state["pagina_emisores"] = paginas[2]  # Alertas abre la ficha de un emisor
    st.session_state["pagina_alertas"] = paginas[3]  # En vivo abre el informe del monitoreo
    try:
        st.navigation(paginas, position="top").run()
    except sqlite3.OperationalError as error:
        st.error(_error_sqlite(error))


def _error_sqlite(error: sqlite3.OperationalError) -> str:
    if getattr(error, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        return "La base SQLite está bloqueada. Volvé a intentar cuando termine la escritura."
    return f"No se pudo acceder a la base SQLite: {error}"


def _barra_lateral_minima() -> None:
    """Sin base que abrir, solo la salida (para elegir otra)."""
    with st.sidebar:
        if st.button("Salir", key="salir", type="tertiary", icon=":material/logout:"):
            st.session_state.clear()
            st.rerun()


if __name__ == "__main__":
    main()
# La página Estado muestra el último deploy (deploy/desplegar.sh).
