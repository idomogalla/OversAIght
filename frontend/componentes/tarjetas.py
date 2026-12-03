"""Tarjetas de la web en HTML propio (estilos `ov-*` de `frontend/estilo.css`): lo que Streamlit no alinea ni
colorea como en los prototipos. Solo dibujan; lo que se toca (botones, campos) sigue siendo de Streamlit. Todo
texto que viene de la base pasa por `html.escape`."""
from html import escape

import streamlit as st

# Tonos: índigo (lo que hay), ok (bien), aviso (a mirar), error (mal), gris (neutro).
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
