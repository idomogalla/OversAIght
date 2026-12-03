"""Tarjetas de la web en HTML propio (estilos `ov-*` de `frontend/estilo.css`): lo que Streamlit no alinea ni
colorea como en los prototipos. Solo dibujan; lo que se toca (botones, campos) sigue siendo de Streamlit. Todo
texto que viene de la base pasa por `html.escape`."""
from html import escape

import streamlit as st

# Tonos: índigo (lo que hay), ok (bien), aviso (a mirar), error (mal), gris (neutro).
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
_SIMBOLO = {"ok": "✓", "aviso": "!", "error": "✕", "gris": "•", "indigo": "•"}


def mostrar(cuerpo: str) -> None:
    st.html(cuerpo)


def pastillas(items: list[tuple[str, str]]) -> str:
    """Una fila de pastillas `(texto, tono)`."""
    return '<div class="ov-pastillas">' + "".join(
        f'<span class="ov-pastilla {tono}">{escape(texto)}</span>' for texto, tono in items) + "</div>"


def avisos(items: list[tuple[str, str, str]]) -> str:
    """Avisos `(tono, título, detalle)` uno debajo del otro, con un símbolo del color del tono."""
    return '<div class="ov-avisos">' + "".join(
        f'<div class="ov-aviso {tono}"><span class="ov-simbolo">{_SIMBOLO[tono]}</span>'
        f'<div><div class="ov-titulo">{escape(titulo)}</div>'
        f'<div class="ov-detalle">{escape(detalle)}</div></div>'
        "</div>" for tono, titulo, detalle in items) + "</div>"


def _iniciales(nombre: str) -> str:
    return "".join(p[0] for p in nombre.split()[:2] if p[0].isalnum()).upper() or "?"


def perfil(nombre: str, detalle: str) -> str:
    """La tarjeta del revisor: sus iniciales en un círculo, su nombre y desde cuándo revisa."""
    iniciales = _iniciales(nombre)
    return (f'<div class="ov-perfil"><div class="ov-avatar">{escape(iniciales)}</div><div>'
            f'<div class="ov-titulo">{escape(nombre)}</div><div class="ov-detalle">{escape(detalle)}</div>'
            "</div></div>")


def ajustes(renglones: list[tuple[str, str]]) -> str:
    """Una lista de ajustes: cada renglón, el nombre a la izquierda y el valor (HTML ya escapado) a la
    derecha."""
    return '<div class="ov-ajustes">' + "".join(
        f'<div class="ov-renglon"><span class="ov-nombre">{escape(nombre)}</span>'
        f'<span class="ov-valor">{valor}</span></div>' for nombre, valor in renglones) + "</div>"


def pastilla(texto: str, tono: str) -> str:
    return f'<span class="ov-pastilla {tono}">{escape(texto)}</span>'


def cabecera(nombre: str, detalle: str, nota: str, nota_detalle: str) -> str:
    """La banda azul noche del emisor, con su nota vigente en una caja blanca a la derecha."""
    return (f'<div class="ov-cabecera"><div><div class="ov-nombre-emisor">{escape(nombre)}</div>'
            f'<div class="ov-detalle">{escape(detalle)}</div></div>'
            f'<div class="ov-nota"><div class="ov-nota-valor">{escape(nota)}</div>'
            f'<div class="ov-detalle">{escape(nota_detalle)}</div></div></div>')


def notas(filas: list[tuple[str, str, str, str]]) -> str:
    """Notas `(fecha, nota, flecha, instrumento)` en una grilla alineada; flecha: `sube`, `baja` o vacía."""
    flecha = {"sube": '<span class="ov-sube">↑</span>', "baja": '<span class="ov-baja">↓</span>'}
    return '<div class="ov-notas">' + "".join(
        f'<span class="ov-detalle">{escape(fecha)}</span>{pastilla(nota, "indigo")}'
        f'<span>{flecha.get(sentido, "")}</span><span class="ov-detalle">{escape(instrumento)}</span>'
        for fecha, nota, sentido, instrumento in filas) + "</div>"


def pasos(items: list[tuple[str, str]]) -> str:
    """La historia de un dato como una fila de pasos `(etapa, detalle)` unidos por flechas."""
    return '<div class="ov-pasos">' + '<span class="ov-flecha">→</span>'.join(
        f'<div class="ov-paso"><div class="ov-titulo">{escape(etapa)}</div>'
        f'<div class="ov-detalle">{escape(detalle)}</div></div>' for etapa, detalle in items) + "</div>"


def cambios(filas: list[tuple[str, str, str, str, str]]) -> str:
    """Cambios de nota `(fecha, emisor, nota, sentido, detalle)` en una grilla; sentido: `sube`, `baja` o
    vacío."""
    flecha = {"sube": '<span class="ov-sube">↑</span>', "baja": '<span class="ov-baja">↓</span>'}
    return '<div class="ov-cambios">' + "".join(
        f'<span class="ov-detalle">{escape(fecha)}</span><span class="ov-titulo">{escape(emisor)}</span>'
        f'{pastilla(nota, "indigo")}<span>{flecha.get(sentido, "")}</span>'
        f'<span class="ov-detalle">{escape(detalle)}</span>'
        for fecha, emisor, nota, sentido, detalle in filas) + "</div>"


def barra(proporcion: float, elegida: bool) -> str:
    """Una barra horizontal del largo de `proporcion` (0 a 1); la elegida, en índigo fuerte."""
    return (f'<div class="ov-pista"><div class="ov-barra{" elegida" if elegida else ""}" '
            f'style="width: {max(proporcion, 0.02) * 100:.1f}%"></div></div>')


def renglon_informe(nombre: str, detalle: str, etiqueta: str, tono: str) -> str:
    """Un informe en una lista: las iniciales del emisor en el color de `tono`, su nombre, el detalle y una
    pastilla."""
    return (f'<div class="ov-fila"><div class="ov-avatar {tono}">{escape(_iniciales(nombre))}</div>'
            f'<div class="ov-texto"><div class="ov-titulo">{escape(nombre)}</div>'
            f'<div class="ov-detalle">{escape(detalle)}</div></div>{pastilla(etiqueta, tono)}</div>')


def stepper(etapas: list[tuple[str, str]]) -> str:
    """Los pasos `(nombre, estado)` como círculos numerados unidos por una línea; estado: `hecho`, `en_curso`,
    `error` o `pendiente`. La línea que llega a un paso toma su color."""
    partes = []
    for numero, (nombre, estado) in enumerate(etapas, 1):
        if numero > 1:
            partes.append(f'<div class="ov-linea {estado}"></div>')
        simbolo = {"hecho": "✓", "error": "✕"}.get(estado, str(numero))
        partes.append(f'<div class="ov-etapa {estado}"><div class="ov-circulo">{simbolo}</div>'
                      f"{escape(nombre)}</div>")
    return '<div class="ov-stepper">' + "".join(partes) + "</div>"


def checklist(tareas: list[tuple[str, str, str, str | None]]) -> str:
    """Tareas `(texto, estado, tiempo, mensaje de error)` que se tildan: spinner en la que corre, ✓ hecha,
    ✕ con el mensaje si falló y una caja vacía si espera."""
    marca = {"hecho": '<span class="ov-marca hecho">✓</span>',
             "error": '<span class="ov-marca error">✕</span>',
             "en_curso": '<span class="ov-spinner"></span>', "pendiente": '<span class="ov-marca"></span>'}
    return '<div class="ov-tareas">' + "".join(
        f'<div class="ov-tarea {estado}">{marca[estado]}<span class="ov-texto">{_con_ia(texto)}'
        + (f'<span class="ov-mensaje">{escape(mensaje)}</span>' if mensaje else "")
        + f'</span><span class="ov-tiempo">{escape(tiempo)}</span></div>'
        for texto, estado, tiempo, mensaje in tareas) + "</div>"


def radar(texto: str) -> str:
    """Un radar que late (tres ondas) con el texto debajo: mientras se consulta la CNV."""
    return ('<div class="ov-radar-caja"><div class="ov-radar"><span></span><span></span><span></span>'
            f'<b></b></div><div class="ov-detalle">{escape(texto)}</div></div>')


def invitacion(titulo: str, detalle: str) -> str:
    """El estado vacío antes de buscar: un radar quieto, el título y una línea que explica."""
    return (f'<div class="ov-invitacion"><div class="ov-radar quieto"><span></span><b></b></div>'
            f'<div class="ov-titulo">{escape(titulo)}</div>'
            f'<div class="ov-detalle">{escape(detalle)}</div></div>')


def dia(texto: str, demora: float | None = None) -> str:
    """El encabezado de un día en la línea de tiempo, con su punto sobre la línea; con `demora`, el punto
    se enciende a los `demora` segundos."""
    animado = f' animado" style="animation-delay: {demora:.2f}s' if demora is not None else ""
    return f'<div class="ov-dia"><span class="ov-punto{animado}"></span>{escape(texto)}</div>'


def entra(cuerpo: str, demora: float | None) -> str:
    """Envuelve una tarjeta para que suba y aparezca a los `demora` segundos (sin animación si es `None`)."""
    if demora is None:
        return cuerpo
    return f'<div class="ov-entra" style="animation-delay: {demora:.2f}s">{cuerpo}</div>'


def panel_informe(nombre: str, detalle: str, nota: str | None, extra: str, tono: str) -> str:
    """El informe elegido en grande: iniciales, nombre, calificadora y fecha, la nota y una línea más."""
    nota_html = pastilla(nota, "indigo") if nota else ""
    return (f'<div class="ov-panel"><div class="ov-avatar grande {tono}">{escape(_iniciales(nombre))}</div>'
            f'<div class="ov-nombre-panel">{escape(nombre)}</div>'
            f'<div class="ov-detalle">{escape(detalle)}</div>'
            f'<div class="ov-nota-panel">{nota_html}<span class="ov-detalle">{escape(extra)}</span></div>'
            '<div class="ov-detalle ov-recorrido">Descarga → ingesta → extracción → LLM → monitoreo</div>'
            "</div>")


def _peldano(nota: str, clase: str, texto: str) -> str:
    return f'<div class="ov-peldano {clase}">{escape(nota)}<span>{escape(texto)}</span></div>'


def monitoreo(sentido: str, titulo: str, subtitulo: str, anterior: str, nueva: str, detalle: str,
              escalera: list[str] | None) -> str:
    """El resultado del monitoreo como tarjeta: a la izquierda qué pasó y de qué nota a cuál; a la derecha la
    escalera de la escala, donde la marca sale de la nota anterior y llega a la nueva. `sentido`: `sube`,
    `baja` o `igual`."""
    flecha = {"sube": "↑", "baja": "↓", "igual": "="}[sentido]
    izquierda = (f'<div><div class="ov-mon-cabeza"><span class="ov-mon-icono">{flecha}</span><div>'
                 f'<div class="ov-mon-titulo">{escape(titulo)}</div>'
                 f'<div class="ov-mon-sub">{escape(subtitulo)}</div></div></div>'
                 f'<div class="ov-mon-notas">{escape(anterior)} <span>→</span> {escape(nueva)}</div>'
                 f'<div class="ov-mon-sub">{escape(detalle)}</div></div>')
    if not escalera:
        return f'<div class="ov-mon {sentido}">{izquierda}</div>'
    normal = [nota.replace(" ", "").upper() for nota in escalera]
    desde = normal.index(anterior.replace(" ", "").upper())
    hasta = normal.index(nueva.replace(" ", "").upper())
    peldanos = "".join(
        _peldano(nota, "nueva", f"ahora {flecha}") if i == hasta
        else _peldano(nota, "antes", "antes") if i == desde
        else _peldano(nota, "", "") for i, nota in enumerate(escalera))
    return (f'<div class="ov-mon {sentido}">{izquierda}<div class="ov-escalera" '
            f'style="--desde: {desde * 2}rem; --hasta: {hasta * 2}rem"><div class="ov-esc-marca"></div>'
            f"{peldanos}</div></div>")


def _con_ia(texto: str) -> str:
    """El texto escapado, con «Inteligencia Artificial» destacada: en negrita, con un destello."""
    return escape(texto).replace("Inteligencia Artificial",
                                 '<strong class="ov-ia"><span>✦</span> Inteligencia Artificial</strong>')


def cabecera_ejecucion(titulo: str, detalle: str, reloj: str) -> str:
    """El encabezado de una ejecución: el informe y su id a la izquierda, el reloj pegado a la derecha."""
    return (f'<div class="ov-cab-ejecucion"><div><div class="ov-titulo">{escape(titulo)}</div>'
            f'<div class="ov-detalle">{escape(detalle)}</div></div>'
            f'<div class="ov-reloj">◷ {escape(reloj)}</div></div>')


def cargando(texto: str) -> str:
    """El ojo de OversAIght que parpadea, con un texto debajo: la espera después de entrar. Es HTML y CSS:
    `st.html` no dibuja SVG."""
    return ('<div class="ov-cargando"><div class="ov-ojo"><div class="ov-almendra"><div class="ov-iris">'
            f'<span></span></div></div></div><div class="ov-titulo">{escape(texto)}</div></div>')


_EJEMPLO = {"baja": ("↓", "Baja de nota · alerta", "error"), "suba": ("↑", "Suba de nota", "ok"),
            "datos": ("✎", "Muchos datos para revisar", "indigo")}


def ejemplo(tipo: str, nombre: str, detalle: str, descripcion: str, pendientes: int) -> str:
    """Un caso de la demo: qué muestra (baja, suba o datos para revisar), el emisor, la descripción y cuántos
    datos esperan en la bandeja."""
    simbolo, rotulo, tono = _EJEMPLO[tipo]
    return (f'<div class="ov-ejemplo {tono}"><div class="ov-ejemplo-tipo"><span>{simbolo}</span>'
            f"{escape(rotulo)}</div><div class=\"ov-nombre-panel\">{escape(nombre)}</div>"
            f'<div class="ov-detalle">{escape(detalle)}</div><p>{escape(descripcion)}</p>'
            f"{pastilla(f'{pendientes} datos para revisar', 'aviso' if pendientes else 'gris')}</div>")


def titulo_informe(antetitulo: str, titulo: str, detalle: str) -> str:
    """El encabezado de un informe: un antetítulo chico, el título grande y una línea de detalle."""
    return (f'<div class="ov-titulo-informe"><div class="ov-antetitulo">{escape(antetitulo)}</div>'
            f'<div class="ov-nombre-informe">{escape(titulo)}</div><div class="ov-detalle">{escape(detalle)}'
            "</div></div>")


def analisis_ia(texto: str) -> str:
    """El análisis de la IA como una cita destacada: barra violeta, la marca «✦» y el texto en serif."""
    return ('<div class="ov-analisis"><span class="ov-marca-ia">✦ Análisis con Inteligencia Artificial</span>'
            f"<p>{escape(texto)}</p></div>")


def abreviar(texto: str, maximo: int = 220) -> str:
    """Un texto largo con el medio cortado por «[…]», partiendo en palabras: el principio y el final, que
    suelen llevar el sujeto y la conclusión."""
    if len(texto) <= maximo:
        return texto
    principio = texto[:maximo * 2 // 3].rsplit(" ", 1)[0]
    final = texto[-(maximo // 3):].split(" ", 1)[-1]
    return f"{principio} […] {final}"


def causa(orden: int, enunciado: str, cita: str | None, pagina: int | None, otro_informe: str | None) -> str:
    """Una causa en la línea numerada: el número sobre la línea, el enunciado, la cita literal y la página
    (y el informe, si la cita es de otro)."""
    donde = f"pág. {pagina}" if pagina else "sin página"
    if otro_informe:
        donde += f" · {otro_informe}"
    cita_html = f'<div class="ov-causa-cita">«{escape(abreviar(cita))}»</div>' if cita else ""
    return (f'<div class="ov-causa"><span class="ov-causa-num">{orden}</span>'
            f'<div class="ov-causa-texto">{escape(enunciado)}</div>{cita_html}'
            f'<span class="ov-causa-pag">{escape(donde)}</span></div>')


def alerta(emisor: str, titulo: str, detalle: str, accion: str, nueva: bool = False) -> str:
    """Una alerta del monitoreo como tarjeta roja: el emisor y la baja, el resumen y, abajo a la derecha, la
    acción («Ver el informe · 3 causas →»), que es la de toda la tarjeta. Sin abrir, con la marca «NUEVA»."""
    marca = '<span class="ov-nueva">● NUEVA</span>' if nueva else ""
    return (f'<div class="ov-alerta{" sin-abrir" if nueva else ""}"><span class="ov-simbolo">↓</span>'
            '<div class="ov-alerta-cuerpo">'
            f'<div class="ov-titulo">{escape(emisor)} · {escape(titulo)}{marca}</div>'
            f'<div class="ov-detalle">{escape(detalle)}</div>'
            f'<div class="ov-alerta-accion">{escape(accion)} →</div></div></div>')


def grupo(texto: str, cantidad: int | None, nuevo: bool) -> str:
    """El encabezado de un grupo de una lista, con una línea hasta el borde; el de lo nuevo, en azul y con el
    contador de lo que falta abrir (como los mensajes sin leer)."""
    contador = f'<span class="ov-contador">{cantidad}</span>' if cantidad else ""
    return f'<div class="ov-grupo{" nuevo" if nuevo else ""}">{escape(texto)}{contador}</div>'


def contadores(por_pagina: dict[str, int]) -> str:
    """Una regla CSS que pone, junto al nombre de cada página de la barra (por su `url_path`), un círculo
    azul con lo que falta abrir, como los mensajes sin leer; sin nada pendiente, no hay círculo."""
    reglas = "".join(
        f'a[data-testid="stTopNavLink"][href$="/{pagina}"]::after {{ content: "{cantidad}"; }}'
        for pagina, cantidad in por_pagina.items() if cantidad)
    return f"<style>{reglas}</style>"


def sin_abrir(dato_ids: list[str]) -> str:
    """Una regla CSS que pinta de celeste, con la marca «● NUEVO», las filas de la bandeja que todavía no se
    abrieron (por la clave de su contenedor, `nuevo_<dato_id>`)."""
    if not dato_ids:
        return ""
    filas = ", ".join(f".st-key-nuevo_{d} details" for d in dato_ids)
    marcas = ", ".join(f".st-key-nuevo_{d} summary p::before" for d in dato_ids)
    return (f"<style>{filas} {{ background: #E6F1FB; border-color: #85B7EB; }}"
            f'{marcas} {{ content: "● NUEVO"; margin-right: 0.5rem; padding: 0.05rem 0.45rem; '
            "border-radius: 999px; background: #378ADD; color: #fff; font-size: 0.72rem; font-weight: 700; }"
            "</style>")
