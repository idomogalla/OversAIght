"""Alertas: las que lanzó el monitoreo (una baja de la nota del emisor, con sus causas y citas) y los últimos
cambios de nota de los informes (subas, bajas, retiros y Rating Watch), de los más nuevos a los más viejos."""
import json
from datetime import UTC, date, datetime
from decimal import ROUND_CEILING, Decimal
from html import escape

import streamlit as st
from componentes import tarjetas
from componentes.estado import (
    BaseWeb,
    informes_nuevos,
    leer_alertas,
    leer_emisores,
    leer_monitoreo,
    leer_pagina,
    leer_tramo,
    marcar_visto,
    visto,
)

_SENTIDO = {"upgraded": "sube", "downgraded": "baja"}
_MOTIVO = {"downgrade": ("error", "Bajó la nota: hay alerta"), "upgrade": ("ok", "Subió la nota"),
           "sin_cambio": ("ok", "Sin cambios de nota"),
           "sin_anterior": ("gris", "Primer informe del emisor: no hay con qué compararlo")}
_FILTROS = {"Todos": None, "Bajas": ("downgraded",), "Subas": ("upgraded",), "Retiros": ("withdrawn",)}


def ir_a_la_ficha(cuit: str, nombre: str | None) -> None:
    """Abre la ficha del emisor en Emisores (sin la navegación, solo vuelve a dibujar)."""
    st.session_state["em_elegido"] = {"tipo": "emisor", "cuit": cuit, "nombre": nombre}
    if pagina := st.session_state.get("pagina_emisores"):
        st.switch_page(pagina)
    st.rerun()


def _a_la_ficha(clave: str, cuit: str | None, nombre: str | None) -> None:
    """El botón «›» que se estira sobre la fila entera (`estilo.css`) y abre la ficha del emisor."""
    if st.button("", key=clave, type="tertiary", icon=":material/chevron_right:", disabled=not cuit,
                 help="Ver la ficha del emisor"):
        ir_a_la_ficha(cuit, nombre)


def _monitoreo(alertas: list[dict]) -> None:
    st.markdown("**Alertas del monitoreo**")
    if not alertas:
        st.caption("El monitoreo todavía no lanzó alertas en esta base.")
        return
    recientes = {n["doc_id"] for n in informes_nuevos()}
    nuevas = [a for a in alertas if a["doc_id"] in recientes]
    if nuevas:  # como los mensajes sin leer: arriba, con el contador de las que falta abrir
        sin_abrir = sum(not visto(("alerta", a["doc_id"])) for a in nuevas)
        tarjetas.mostrar(tarjetas.grupo("Nuevas", sin_abrir, nuevo=True))
        _alertas(nuevas, 0, nueva=True)
        tarjetas.mostrar(tarjetas.grupo("Anteriores", None, nuevo=False))
    _alertas([a for a in alertas if a["doc_id"] not in recientes], len(nuevas), nueva=False)


def _alertas(alertas: list[dict], desde: int, nueva: bool) -> None:
    """Las alertas como tarjetas enteras clickeables, que abren su informe; las nuevas sin abrir, marcadas."""
    for i, a in enumerate(alertas, start=desde):
        if renglon_alerta(a, i, nueva):
            st.session_state["al_informe"] = a["doc_id"]
            st.rerun()


def renglon_alerta(a: dict, i: int, nueva: bool) -> bool:
    """Una alerta de `listar_alertas` como tarjeta roja entera clickeable; `True` si se la apretó."""
    bajas = " · ".join(dict.fromkeys(  # la misma baja en moneda local y extranjera, una vez
        f"{b['anterior']['nota']} → {b['nueva']['nota']}" for b in a["bajas"]))
    escalones = "escalón" if a["notches_max"] == 1 else "escalones"
    causas = f" · {len(a['causas'])} causas" if a["causas"] else ""
    with st.container(key=f"renglon_alerta_{i}"):
        tarjetas.mostrar(tarjetas.alerta(
            a["nombre"] or a["cuit"] or a["doc_id"], f"bajó {a['notches_max']} {escalones} · {bajas}",
            f"{a['fecha_publicacion']} · {tarjetas.abreviar(a['resumen'] or '', 240)}",
            f"Ver el informe{causas}", nueva and not visto(("alerta", a["doc_id"]))))
        return st.button("", key=f"mon_informe_{i}", type="tertiary", help="Ver el informe del monitoreo")


def _de_la_alerta(a: dict) -> dict:
    """Una alerta del monitoreo como un cambio de nota: la baja que detectó comparando con el informe anterior
    (el informe nuevo puede no decir que bajó)."""
    return {"doc_id": a["doc_id"], "cuit": a["cuit"], "calificadora": a["calificadora"],
            "fecha_publicacion": a["fecha_publicacion"], "tipo": "downgraded",
            "titulo": f"downgraded · {a['bajas'][0]['nueva']['nota']}" if a["bajas"] else "downgraded",
            "detalle": "Emisor: detectada por el monitoreo"}


def _cambios(eventos: list[dict], emisores: dict[str, str | None], alertas: list[dict]) -> None:
    """Los cambios de nota que declaran los informes, más las bajas que detectó el monitoreo; la fila de un
    informe con alerta abre su informe del monitoreo."""
    st.markdown("**Últimos cambios de nota**")
    elegido = st.pills("Tipo", list(_FILTROS), default="Todos", key="al_tipo", label_visibility="collapsed")
    tipos = _FILTROS.get(elegido or "Todos")
    con_alerta = {a["doc_id"] for a in alertas}
    declarados = {e["doc_id"] for e in eventos}
    todos = eventos + [_de_la_alerta(a) for a in alertas if a["doc_id"] not in declarados]
    todos.sort(key=lambda e: e["fecha_publicacion"] or "", reverse=True)
    filas = [e for e in todos if tipos is None or e["tipo"] in tipos][:60]
    if not filas:
        st.caption("Sin cambios de nota.")
        return
    # Una fila por cambio, entera clickeable: abre la ficha del emisor.
    with st.container(key="cambios"):
        for i, e in enumerate(filas):
            nombre = emisores.get(e["cuit"])
            instrumento = e["detalle"].split(":", 1)[0]  # sin repetir la nota
            alerta = e["doc_id"] in con_alerta
            with st.container(key=f"renglon_cambio_{i}_alerta" if alerta else f"renglon_cambio_{i}"):
                detalle = "Alerta del monitoreo · ver el informe" if alerta else \
                    f"{instrumento} · {e['calificadora']}"
                tarjetas.mostrar(tarjetas.cambios([
                    (e["fecha_publicacion"] or "—", nombre or e["cuit"] or e["doc_id"],
                     e["titulo"].split(" · ", 1)[-1], _SENTIDO.get(e["tipo"], ""), detalle)]))
                if not alerta:
                    _a_la_ficha(f"cam_ver_{i}", e["cuit"], nombre)
                elif st.button("", key=f"cam_inf_{i}", type="tertiary", icon=":material/chevron_right:",
                               help="Ver el informe del monitoreo"):
                    st.session_state["al_informe"] = e["doc_id"]
                    st.rerun()


def render(ruta_str: BaseWeb | str) -> None:
    """Dibuja el informe del monitoreo elegido o, si no hay, las alertas del monitoreo y los últimos cambios
    de nota."""
    if doc_id := st.session_state.get("al_informe"):  # el informe es una vista propia, sin la lista
        _informe(ruta_str, doc_id)
        return
    res = leer_alertas(ruta_str, None)
    eventos = res["eventos_observables"]
    cuenta = {t: sum(e["tipo"] == t for e in eventos) for t in ("downgraded", "upgraded", "withdrawn")}
    tarjetas.mostrar(tarjetas.pastillas([
        (f"{len(res['alertas'])} alertas del monitoreo", "error" if res["alertas"] else "gris"),
        (f"{cuenta['downgraded']} bajas", "aviso"), (f"{cuenta['upgraded']} subas", "ok"),
        (f"{cuenta['withdrawn']} retiros", "gris")]))
    _monitoreo(res["alertas"])
    _cambios(eventos, leer_emisores(ruta_str), res["alertas"])


def _tarjeta(resultado: dict) -> bool:
    """La tarjeta con la escalera cuando el monitoreo comparó dos notas; `False` si no hubo comparación."""
    comparaciones = json.loads(resultado["comparaciones"] or "[]")
    if not comparaciones:
        return False
    c = max(comparaciones, key=lambda c: abs(c["notches"] or 0))
    escalones = abs(c["notches"] or 0)
    sentido = "igual" if not escalones else "baja" if c["notches"] > 0 else "sube"
    titulo = {"igual": "Mantuvo la nota", "sube": "Subió la nota", "baja": "Bajó la nota · alerta"}[sentido]
    cambio = "" if not escalones else f"{'+' if sentido == 'sube' else '−'}{escalones} " + (
        "escalón" if escalones == 1 else "escalones")
    anterior, nueva = c["anterior"]["nota"], c["nueva"]["nota"]
    publicado = resultado["fecha_publicacion"]
    fecha = date.fromisoformat(publicado) if publicado else date.today()
    contra = (f"contra el informe del {fecha_corta(resultado['fecha_anterior'])}"
              if resultado["fecha_anterior"] else "contra el informe anterior")
    tarjetas.mostrar(tarjetas.monitoreo(sentido, titulo, cambio or "Sin cambios", anterior, nueva,
                                        f"{c['instrumento'] or 'Emisor'} · {contra}",
                                        leer_tramo(anterior, nueva, fecha)))
    return True


def fecha_corta(fecha_iso: str) -> str:
    fecha = date.fromisoformat(fecha_iso)
    return f"{fecha.day} de {tarjetas.MESES[fecha.month - 1]} de {fecha.year}"


def tarjeta_o_aviso(resultado: dict) -> None:
    """La tarjeta con la escalera si el monitoreo comparó notas; si no, un aviso con su motivo."""
    if not _tarjeta(resultado):
        tono, titulo = _MOTIVO.get(resultado["motivo"],
                                   ("aviso", resultado["motivo"].replace("_", " ").capitalize()))
        tarjetas.mostrar(tarjetas.avisos([(tono, titulo, resultado["resumen"] or "")]))


def _segundos(ms: int | None) -> str | None:
    return None if ms is None else f"{ms / 1000:.1f} s".replace(".", ",")


def _usd(costo: str | None) -> str | None:
    """El costo en dólares con 4 decimales, redondeado hacia arriba, y coma decimal."""
    if costo is None:
        return None
    return f"USD {Decimal(costo).quantize(Decimal('0.0001'), rounding=ROUND_CEILING)}".replace(".", ",")


def _hora_local(momento_iso: str | None) -> str | None:
    """Un momento ISO 8601 (sin zona, en UTC) en la hora de la máquina: «3 de diciembre de 2026, 15:35»."""
    if momento_iso is None:
        return None
    momento = datetime.fromisoformat(momento_iso)
    local = (momento if momento.tzinfo else momento.replace(tzinfo=UTC)).astimezone()
    return f"{fecha_corta(local.date().isoformat())}, {local:%H:%M}"


def trazabilidad(resultado: dict) -> None:
    """Lo técnico de la ejecución del monitoreo, en un desplegable cerrado: modelo, tokens, costo, tiempos,
    extracción y las causas que el control de citas descartó, con su motivo. Lo que falta no se muestra."""
    entrada, salida = resultado["tokens_entrada"], resultado["tokens_salida"]
    total, llm = _segundos(resultado["duracion_ms"]), _segundos(resultado["duracion_llm_ms"])
    tokens = None if entrada is None and salida is None else (
        f"{'—' if entrada is None else entrada} de entrada · {'—' if salida is None else salida} de salida")
    valores = [
        ("Modelo", resultado["modelo"]),
        ("Tokens", tokens),
        ("Costo", _usd(resultado["costo_usd"])),
        ("Duración", f"{total} (LLM: {llm})" if total and llm else total),
        ("Rondas de control", resultado["rondas_de_control"]),
        ("Extracción", resultado["extraccion_id"]),
        ("Ejecutado", _hora_local(resultado["ejecutado_en"])),
    ]
    renglones = [(nombre, f"<code>{escape(str(valor))}</code>")
                 for nombre, valor in valores if valor is not None]
    descartadas = resultado["descartadas"]
    if not renglones and not descartadas:
        return
    with st.expander("Trazabilidad técnica", icon=":material/fact_check:"):
        if renglones:
            tarjetas.mostrar(tarjetas.ajustes(renglones))
        if descartadas:
            st.markdown(f"**Causas descartadas por el control de citas ({len(descartadas)})**")
            tarjetas.mostrar(tarjetas.avisos([
                ("gris", c["enunciado"] + (f" · pág. {c['pagina']}" if c["pagina"] else ""),
                 c["error"].replace("_", " ").capitalize()) for c in descartadas]))


def ir_al_informe(doc_id: str) -> None:
    """Abre en Alertas el informe del monitoreo de ese informe."""
    st.session_state["al_informe"] = doc_id
    if pagina := st.session_state.get("pagina_alertas"):
        st.switch_page(pagina)
    st.rerun()


def _informe(ruta_str: BaseWeb | str, doc_id: str) -> None:
    """El informe del monitoreo como un dossier: el emisor, la baja (o suba) con su escalera, el análisis de
    la IA como cita destacada y las causas en una línea numerada, cada una con su cita y su página del PDF."""
    resultado = leer_monitoreo(ruta_str, doc_id)
    marcar_visto(("alerta", doc_id))  # abrirla la saca de las nuevas
    if st.button("Volver a Alertas", key="al_volver", icon=":material/arrow_back:", type="tertiary"):
        st.session_state.pop("al_informe", None)
        st.rerun()
    if resultado is None:
        st.caption("Este informe no tiene monitoreo.")
        return
    emisor = leer_emisores(ruta_str).get(resultado["cuit"]) or resultado["cuit"] or doc_id
    fecha = fecha_corta(resultado["fecha_publicacion"]) if resultado["fecha_publicacion"] else "sin fecha"
    tarjetas.mostrar(tarjetas.titulo_informe(
        "Informe del monitoreo", emisor, f"{resultado['calificadora'] or '—'} · {fecha} · {doc_id}"))
    tarjeta_o_aviso(resultado)
    if resultado["resumen"]:
        tarjetas.mostrar(tarjetas.analisis_ia(resultado["resumen"]))
    if resultado["causas"]:
        st.markdown(f"**Causas ({len(resultado['causas'])})**")
    for c in resultado["causas"]:
        with st.container(key=f"al_causa_{c['orden']}"):
            tarjetas.mostrar(tarjetas.causa(c["orden"], c["enunciado"], c["cita"], c["pagina"],
                                            c["doc_id"] if c["doc_id"] != doc_id else None))
            ver = st.toggle(f"Ver la página {c['pagina']} en el PDF", key=f"al_pag_{c['orden']}") \
                if c["pagina"] else False
            if ver:
                pagina = leer_pagina(ruta_str, c["doc_id"], c["pagina"])
                if pagina:
                    st.image(pagina[0], width="stretch")
                else:
                    st.caption("El PDF de este informe no está en esta máquina.")
    trazabilidad(resultado)
    if resultado["cuit"] and st.button("Ver la ficha del emisor", key="al_informe_ficha",
                                       icon=":material/apartment:"):
        ir_a_la_ficha(resultado["cuit"], None)
