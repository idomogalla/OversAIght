"""En vivo: el flujo de un informe nuevo, de la CNV a la bandeja. Se elige una presentación nueva de la CNV
(o un informe ya procesado), «Ejecutar» lanza `oversaight flujo` en segundo plano y la página muestra cada
paso mientras corre; al terminar, los datos del informe para revisar y el resultado del monitoreo."""
from datetime import date, datetime
from itertools import groupby

import requests
import streamlit as st
from componentes import tarjetas
from componentes.estado import (
    PASOS_FLUJO,
    TAREAS_IA,
    BaseWeb,
    flujo_activo,
    lanzar_flujo,
    leer_ejemplos,
    leer_flujo,
    leer_monitoreo,
    leer_recientes,
    leer_salida_flujo,
    leer_sin_procesar,
    leer_ultimos,
)
from paginas import alertas, bandeja_hitl

from oversaight.descarga import calificadora

_MONITOREO = {"downgrade": ("error", "Bajó la nota: hay alerta"), "upgrade": ("ok", "Subió la nota"),
              "sin_cambio": ("ok", "Sin cambios de nota"),
              "sin_anterior": ("gris", "Primer informe del emisor: no hay con qué compararlo")}


def _reloj(segundos: float) -> str:
    segundos = max(round(segundos), 0)
    return f"{segundos // 60}:{segundos % 60:02d}"


def _tiempo(paso: dict, ahora: datetime) -> str:
    if paso["estado"] == "en_curso":
        return _reloj((ahora - datetime.fromisoformat(paso["inicio"])).total_seconds())
    if paso["duracion_ms"] is None:
        return ""
    segundos = paso["duracion_ms"] / 1000
    return _reloj(segundos) if segundos >= 60 else f"{segundos:.0f} s"


# Nombre corto y tono de cada calificadora (código de `descarga.CALIFICADORAS`).
_CALIFICADORA = {"FIX_SCR": ("FIX", "indigo"), "MOODYS_LOCAL_AR": ("Moody's Local", "ok"),
                 "SP_GLOBAL": ("S&P", "aviso"), "UNTREF_ACR_UP": ("UNTREF", "aviso"),
                 "PROFESSIONAL_RATING": ("Professional Rating", "gris"),
                 "EVALUADORA_LATAM": ("Evaluadora Latam", "gris")}
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MESES = tarjetas.MESES


def _dia(fecha: date | None) -> str:
    if fecha is None:
        return "Sin fecha"
    texto = f"{_DIAS[fecha.weekday()]} {fecha.day} de {_MESES[fecha.month - 1]}"
    return f"Hoy · {texto}" if fecha == date.today() else texto.capitalize()


def _de_la_cnv(p: dict) -> dict:
    nombre, tono = _CALIFICADORA.get(calificadora(p["calificadora"])[0], (p["calificadora"], "gris"))
    cantidad = f"{p['calificaciones']} calificaciones" if p["calificaciones"] > 1 else "1 calificación"
    return {"opcion": "--url", "valor": p["url"], "emisor": p["emisor"] or "Emisor sin nombre",
            "fecha": p["fecha"], "calificadora": nombre, "tono": tono, "nota": p["nota"], "extra": cantidad}


def _procesado(i: dict, extra: str = "ya procesado") -> dict:
    nombre, tono = _CALIFICADORA.get(i["calificadora"], (i["calificadora"] or "—", "gris"))
    fecha = date.fromisoformat(i["fecha_publicacion"]) if i["fecha_publicacion"] else None
    return {"opcion": "--doc", "valor": i["doc_id"], "emisor": i["nombre"] or i["cuit"] or i["doc_id"],
            "fecha": fecha, "calificadora": nombre, "tono": tono, "nota": None, "extra": extra}


def _buscar(ruta: BaseWeb) -> list[dict] | None:
    """Las presentaciones nuevas de la CNV: el radar late mientras se consultan. Antes de la primera
    búsqueda, una invitación con el botón; si la CNV no responde, un aviso y `None`."""
    buscado = st.session_state.get("ev_buscado")
    if buscado:
        izquierda, derecha = st.columns([3, 1], vertical_alignment="center")
        izquierda.caption(f"Informes de la CNV de los últimos 30 días que no están en el catálogo · "
                          f"consultado a las {buscado}")
        boton = derecha.button("Volver a buscar", key="ev_buscar", icon=":material/radar:", width="stretch")
    else:
        tarjetas.mostrar(tarjetas.invitacion(
            "¿Hay informes nuevos en la CNV?",
            "Busca las presentaciones de los últimos 30 días que todavía no están en el catálogo."))
        _, centro, _ = st.columns([1, 1, 1])
        boton = centro.button("Buscar informes nuevos", key="ev_buscar", icon=":material/radar:",
                              type="primary", width="stretch")
    espera = st.empty()
    if boton:
        espera.html(tarjetas.radar("Consultando la CNV…"))
        leer_recientes.clear()
        leer_sin_procesar.clear()
        try:
            leer_recientes(ruta.ruta)
        except (requests.RequestException, ValueError, KeyError) as error:
            espera.warning(f"No se pudo consultar la CNV ({type(error).__name__}). Probá de nuevo en un "
                           "rato.")
            return None
        st.session_state.update(ev_buscado=f"{datetime.now():%H:%M}", ev_animar=True, ev_elegido=None)
        st.rerun()  # vuelve a dibujar ya con el encabezado de «Volver a buscar»
    if not buscado:
        return None
    return [_de_la_cnv(p) for p in leer_recientes(ruta.ruta)]


def _demora(orden: int) -> float:
    """La cascada de entrada: 0,12 s entre tarjetas, con tope para que una lista larga no tarde."""
    return min(orden, 12) * 0.12 + 0.1


def _linea_de_tiempo(items: list[dict]) -> dict:
    """Los informes por día sobre una línea; cada uno se elige con un clic. Recién buscados, la línea se
    dibuja, los días se encienden y las tarjetas suben en cascada. Devuelve el elegido."""
    animar = st.session_state.pop("ev_animar", False)
    claves = [item["valor"] for item in items]
    if st.session_state.get("ev_elegido") not in claves:
        st.session_state["ev_elegido"] = claves[0]
    orden = 0
    with st.container(key="ev_linea_anim" if animar else "ev_linea"):
        for fecha, grupo in groupby(items, key=lambda item: item["fecha"]):
            tarjetas.mostrar(tarjetas.dia(_dia(fecha), _demora(orden) if animar else None))
            for item in grupo:
                i = claves.index(item["valor"])
                elegido = item["valor"] == st.session_state["ev_elegido"]
                with st.container(key=f"ev_item_{i}_sel" if elegido else f"ev_item_{i}"):
                    detalle = f"{item['calificadora']} · {item['extra']}"
                    renglon = tarjetas.renglon_informe(item["emisor"], detalle,
                                                       item["nota"] or item["calificadora"], item["tono"])
                    tarjetas.mostrar(tarjetas.entra(renglon, _demora(orden) + 0.1 if animar else None))
                    if st.button("", key=f"ev_ver_{i}", type="tertiary", help="Elegir este informe"):
                        st.session_state["ev_elegido"] = item["valor"]
                        st.rerun()
                orden += 1
    return items[claves.index(st.session_state["ev_elegido"])]


def _panel(ruta: BaseWeb, item: dict) -> None:
    """El informe elegido en grande, con «Ejecutar». Entra desde la derecha cuando cambia la elección."""
    animar = st.session_state.get("ev_panel_visto") != item["valor"]
    st.session_state["ev_panel_visto"] = item["valor"]
    with st.container(key="ev_panel_anim" if animar else "ev_panel"):
        fecha = f"{item['fecha'].day} de {_MESES[item['fecha'].month - 1]}" if item["fecha"] else "sin fecha"
        tarjetas.mostrar(tarjetas.panel_informe(item["emisor"], f"{item['calificadora']} · {fecha}",
                                                item["nota"], item["extra"], item["tono"]))
        if st.button("Ejecutar", type="primary", icon=":material/play_arrow:", key="ev_correr",
                     width="stretch"):
            _lanzar(ruta, item["opcion"], item["valor"])


def _lanzar(ruta: BaseWeb, opcion: str, valor: str) -> None:
    """Lanza el flujo y pasa a la pestaña «Ejecución», donde se mira el avance."""
    st.session_state.pop("ev_error", None)
    if lanzar_flujo(ruta.ruta, opcion, valor):
        st.session_state["ev_lanzado"] = f"{datetime.now():%Y%m%d-%H%M%S}"
    st.session_state["ev_ir_ejecucion"] = True
    st.rerun()


def _ejemplos(ruta: BaseWeb) -> None:
    """Los casos preparados para la demo (`config/sistema/demo.yaml`): informes ya procesados que se vuelven a
    ejecutar para mostrar una baja con su alerta, una suba o muchos datos para revisar."""
    ejemplos = leer_ejemplos(ruta)
    if not ejemplos:
        st.info("Ninguno de los ejemplos de la demo está en esta base.")
        return
    st.caption("Informes ya procesados que se vuelven a ejecutar de punta a punta, para mostrar cada caso.")
    for fila in range(0, len(ejemplos), 2):
        for i, (columna, ejemplo) in enumerate(zip(st.columns(2, gap="medium"), ejemplos[fila:fila + 2],
                                                    strict=False), start=fila):
            with columna, st.container(key=f"ev_ejemplo_{i}"):
                nombre = _CALIFICADORA.get(ejemplo["calificadora"], (ejemplo["calificadora"] or "—",))[0]
                fecha = date.fromisoformat(ejemplo["fecha"]) if ejemplo["fecha"] else None
                detalle = f"{nombre} · {_dia(fecha).lower() if fecha else 'sin fecha'}"
                emisor = ejemplo.get("emisor") or ejemplo["nombre"] or ejemplo["doc_id"]
                tarjetas.mostrar(tarjetas.ejemplo(ejemplo["tipo"], emisor,
                                                  detalle, ejemplo["descripcion"], ejemplo["pendientes"]))
                if st.button("Ejecutar de nuevo", key=f"ev_ej_{ejemplo['doc_id']}", icon=":material/replay:",
                             width="stretch"):
                    _lanzar(ruta, "--doc", ejemplo["doc_id"])


def _elegir(ruta: BaseWeb, entorno: str) -> None:
    """Buscar informes nuevos (fuera de Testing) y elegir uno en la línea de tiempo: los de la CNV que el
    catálogo no tiene y los que ya se descargaron pero no se procesaron (la tarea diaria del servidor los baja
    antes de procesarlos). Si no hay nuevos, los ya procesados para volver a correrlos."""
    if entorno == "Testing":
        st.caption("En Testing solo se vuelve a correr un informe ya procesado.")
        items = []
    else:
        items = _buscar(ruta)
        if items is None:
            return
        items += [_procesado(i, "descargado, sin procesar") for i in leer_sin_procesar(ruta)]
        if not items:
            st.caption("No hay informes nuevos en la CNV en los últimos 30 días: podés volver a correr uno "
                       "ya procesado.")
    items = items or [_procesado(i) for i in leer_ultimos(ruta)]
    items.sort(key=lambda item: item["fecha"] or date.min, reverse=True)  # groupby agrupa por día
    if not items:
        st.info("No hay informes nuevos en la CNV ni informes ya procesados para volver a correr.")
        return
    izquierda, derecha = st.columns([3, 2], gap="large")
    with izquierda:
        elegido = _linea_de_tiempo(items)
    with derecha:
        _panel(ruta, elegido)


def _tarea(etapa: str, tarea: str, paso: dict, ahora: datetime) -> str:
    """El texto de la tarea; el del LLM, mientras corre, rota entre validar, corregir y extraer."""
    if paso["estado"] != "en_curso":
        return tarea
    if etapa == "llm":
        segundos = (ahora - datetime.fromisoformat(paso["inicio"])).total_seconds()
        tarea = TAREAS_IA[int(segundos // 4) % len(TAREAS_IA)]
    return tarea + "…"


def _arrancando(flujo: dict | None) -> bool:
    """Si se lanzó un flujo desde esta sesión que todavía no creó su corrida: mientras el proceso vive, dibuja
    la espera; si terminó sin corrida, guarda su salida para mostrarla y vuelve a dibujar la página."""
    lanzado = st.session_state.get("ev_lanzado")
    if not lanzado or (flujo and flujo["run_id"][:15] >= lanzado):
        return False
    if flujo_activo():
        espera = (datetime.now() - datetime.strptime(lanzado, "%Y%m%d-%H%M%S")).total_seconds()
        tarjetas.mostrar(tarjetas.checklist([("Iniciando la ejecución…", "en_curso", _reloj(espera), None)]))
        return True
    st.session_state.pop("ev_lanzado")
    st.session_state["ev_error"] = leer_salida_flujo() or "(sin salida)"
    st.rerun()


def _avance(activo: bool) -> None:
    """La corrida del último flujo: el informe, el reloj, el stepper y las tareas que se tildan. Si la
    página se dibujó con un flujo activo y ya no lo está, la vuelve a dibujar entera (con los resultados y la
    caché al día): el cierre de la corrida llega un instante antes de que se suelte el candado."""
    flujo = leer_flujo()
    if _arrancando(flujo) or flujo is None:
        return
    ahora = datetime.now()
    inicio = datetime.strptime(flujo["run_id"][:15], "%Y%m%d-%H%M%S")
    fin = datetime.fromisoformat(flujo["fin"]) if flujo["fin"] not in (None, "cortado") else ahora
    with st.container(border=True, key="ev_corrida"):
        tarjetas.mostrar(tarjetas.cabecera_ejecucion(flujo["doc_id"] or "Presentación de la CNV",
                                                     f"Ejecución {flujo['run_id']}",
                                                     _reloj((fin - inicio).total_seconds())))
        pasos = flujo["pasos"]
        tarjetas.mostrar(tarjetas.stepper([(nombre, pasos[etapa]["estado"])
                                           for etapa, nombre, _ in PASOS_FLUJO]))
        tarjetas.mostrar(tarjetas.checklist([
            (_tarea(etapa, tarea, pasos[etapa], ahora), pasos[etapa]["estado"], _tiempo(pasos[etapa], ahora),
             pasos[etapa]["mensaje"]) for etapa, _, tarea in PASOS_FLUJO]))
    if activo and not flujo_activo():
        st.session_state.pop("ev_lanzado", None)
        st.cache_data.clear()  # la bandeja, las alertas y las presentaciones nuevas cambiaron
        st.rerun()


def _monitoreo(ruta: BaseWeb, doc_id: str) -> None:
    st.markdown("**Monitoreo**")
    resultado = leer_monitoreo(ruta, doc_id)
    if resultado is None:
        st.caption("Este informe no tiene monitoreo todavía.")
        return
    alertas.tarjeta_o_aviso(resultado)
    if resultado["resumen"] and resultado["alerta"]:
        tarjetas.mostrar(tarjetas.analisis_ia(resultado["resumen"]))
    for c in resultado["causas"]:
        tarjetas.mostrar(tarjetas.causa(c["orden"], c["enunciado"], c["cita"], c["pagina"],
                                        c["doc_id"] if c["doc_id"] != doc_id else None))
    alertas.trazabilidad(resultado)
    etiqueta = "Ver el informe de la alerta" if resultado["alerta"] else "Ver el informe del monitoreo"
    if st.button(etiqueta, key="ev_informe", icon=":material/notifications:", type="primary",
                 width="stretch"):
        alertas.ir_al_informe(doc_id)
    if st.button("Ver la ficha del emisor", key="ev_ficha", icon=":material/apartment:",
                 disabled=not resultado["cuit"], width="stretch"):
        alertas.ir_a_la_ficha(resultado["cuit"], None)


def _resultado(ruta: BaseWeb) -> None:
    """Al terminar el último flujo: a la izquierda los datos del informe para revisar, a la derecha el
    monitoreo."""
    flujo = leer_flujo()
    extraido = flujo and flujo["pasos"]["extraccion"]["estado"] == "hecho"
    if not extraido or not flujo["fin"] or not flujo["doc_id"]:
        return
    izquierda, derecha = st.columns([3, 2], gap="large")
    with izquierda:
        st.markdown("**Datos para revisar**")
        bandeja_hitl.datos(ruta, flujo["doc_id"], None, sin_no_encontrados=True)
    with derecha:
        _monitoreo(ruta, flujo["doc_id"])


def render(ruta: BaseWeb, entorno: str) -> None:
    """Dibuja la elección, el botón, el avance (que se refresca cada dos segundos mientras corre) y el
    resultado."""
    st.title("En vivo")
    st.caption("Un informe de la CNV a la bandeja, paso por paso: descarga, ingesta, extracción, LLM y "
               "monitoreo.")
    activo = flujo_activo()
    if st.session_state.pop("ev_ir_ejecucion", False):  # antes de dibujar las pestañas: después no se puede
        st.session_state["ev_tab"] = "Ejecución"
    nuevos, demo, ejecucion = st.tabs(["Informes nuevos", "Ejemplos para la demo", "Ejecución"],
                                      key="ev_tab", on_change="rerun")
    ocupado = ("Hay un informe en ejecución: mirá su avance en «Ejecución». Cuando termine, vas a poder "
               "elegir otro.")
    with nuevos:
        if activo:
            st.info(ocupado)
        else:
            _elegir(ruta, entorno)
    with demo:
        if activo:
            st.info(ocupado)
        else:
            _ejemplos(ruta)
    with ejecucion:
        if error := st.session_state.get("ev_error"):
            st.error("La ejecución no arrancó. Salida del comando:")
            st.code(error)
        st.fragment(_avance, run_every=2 if activo else None)(activo)
        if not activo:
            _resultado(ruta)
