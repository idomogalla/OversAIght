"""Validación determinística por dato sobre el contrato 0.2 y el artefacto de Docling (D02)."""
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Literal

from oversaight.catalog import POR_ID
from oversaight.documento import Celda, Documento, Tabla
from oversaight.escalas import Escala, en_escala
from oversaight.extraccion import tablas, ubicar
from oversaight.numbers import esta, fold, parse_value, token
from oversaight.perfiles import Variante
from oversaight.schema import Evidence, MetricObservation, RatingObservation, ReportExtraction

Severidad = Literal["bloquea", "revision"]


@dataclass(frozen=True)
class Incidencia:
    """Una falla o alerta detectada por la validación determinística sobre un dato."""

    codigo: str
    severidad: Severidad
    ruta: str
    mensaje: str


def _paginas_tabla(tabla: Tabla) -> set[int]:
    pags = {p for p in tabla.paginas_por_fila if p is not None}
    return pags | {p for p, _ in tabla.procedencia}


def _max_pagina(documento: Documento) -> int:
    pags = [i.pagina for i in documento.items if i.pagina is not None]
    for tabla in documento.tablas:
        pags.extend(_paginas_tabla(tabla))
    return max(pags, default=0)


def _textos_pagina(documento: Documento, pagina: int) -> list[str]:
    textos = [i.texto for i in documento.items if i.pagina == pagina]
    for tabla in documento.tablas:
        if pagina in _paginas_tabla(tabla):
            textos.append(tablas.fragmento(tabla.filas))
    return textos


def cita_en_bloque(documento: Documento, ev: Evidence, unidas: ubicar.Unidas = ()) -> bool:
    """Si la cita está literal en el bloque que cita (`bloque_ref`), en la página que dice; una tabla que las
    reglas unieron con su continuación (`unidas`) es un solo bloque."""
    if not ev.bloque_ref:
        return False
    ubicada = ubicar.de_ref(documento, ev.bloque_ref, unidas)
    if ubicada is not None:
        tabla = ubicada.tabla
        return ev.page in _paginas_tabla(tabla) and esta(ev.quote, tablas.fragmento(tabla.filas))
    item = next((i for i in documento.items if i.bloque_ref == ev.bloque_ref), None)
    return item is not None and item.pagina == ev.page and esta(ev.quote, item.texto)


def validar_evidencia(
    documento: Documento, ev: Evidence, ruta: str, unidas: ubicar.Unidas = (),
) -> list[Incidencia]:
    """Valida página, bloque y cita literal de una evidencia contra `documento`, con las tablas que las reglas
    unieron con su continuación (`unidas`) como un solo bloque."""
    max_pag = _max_pagina(documento)
    if max_pag and ev.page > max_pag:
        return [Incidencia("page_out_of_range", "bloquea", ruta, f"la página {ev.page} supera {max_pag}")]
    textos = _textos_pagina(documento, ev.page)
    if not textos:
        msg = f"página {ev.page} sin texto verificable"
        return [Incidencia("evidence_unverifiable", "revision", ruta, msg)]
    if cita_en_bloque(documento, ev, unidas) or any(esta(ev.quote, t) for t in textos):
        return []
    otras = [
        p for p in range(1, max_pag + 1)
        if p != ev.page and any(esta(ev.quote, t) for t in _textos_pagina(documento, p))
    ]
    if otras:
        msg = f"la cita figura en otra(s) página(s): {otras}"
        return [Incidencia("quote_wrong_page", "revision", ruta, msg)]
    return [Incidencia("quote_not_found", "bloquea", ruta, "la cita no figura en el documento")]


def _fila_coincide(fila: tuple[Celda, ...], metrica: MetricObservation, variante: Variante) -> bool:
    rotulo = fila[0].texto
    if fold(rotulo) == fold(metrica.label_original):
        return True
    rec = variante.reconocer(rotulo)
    return rec is not None and rec.metric == metrica.metric


def _veredictos_columna(
    ubicada: ubicar.Ubicada, metrica: MetricObservation, variante: Variante,
) -> list[str | None]:
    esperado = (metrica.period_end, metrica.period_months, metrica.period_type)
    veredictos: list[str | None] = []
    rigen = tablas.vigentes(ubicada, variante)
    for fila, vigente in zip(ubicada.tabla.filas, rigen, strict=True):
        if not _fila_coincide(fila, metrica, variante):
            continue
        for celda in fila[1:]:
            if not token(metrica.value_raw, celda.texto):
                continue
            p = vigente.periodo(variante, celda.columna)
            leido = (p.fin, p.meses, p.tipo)
            if None in leido or leido == esperado:
                veredictos.append(None)
            else:
                veredictos.append(f"columna con período {leido}, distinto de {esperado}")
    return veredictos


def _columna_incorrecta(
    metrica: MetricObservation, documento: Documento, variante: Variante | None, unidas: ubicar.Unidas,
) -> str | None:
    if variante is None or metrica.origin == "derived":
        return None
    if None in (metrica.period_end, metrica.period_months, metrica.period_type):
        return None
    veredictos: list[str | None] = []
    for ev in metrica.evidence:
        ubicada = ubicar.de_ref(documento, ev.bloque_ref, unidas)
        if ubicada is not None:
            veredictos.extend(_veredictos_columna(ubicada, metrica, variante))
    return None if (not veredictos or None in veredictos) else veredictos[0]


def _validar_valor_metrica(
    m: MetricObservation, documento: Documento, lectura_tabla: tuple[Variante | None, ubicar.Unidas],
    ruta: str,
) -> list[Incidencia]:
    variante, unidas = lectura_tabla
    incidencias: list[Incidencia] = []
    lectura = parse_value(m.value_raw)
    if m.origin != "derived":
        pags = [ev.page for ev in m.evidence if _textos_pagina(documento, ev.page)]
        en_pag = any(token(m.value_raw, t) for p in pags for t in _textos_pagina(documento, p))
        if not lectura.missing and pags and not en_pag:
            msg = f"el valor «{m.value_raw}» no figura en la página"
            incidencias.append(Incidencia("value_not_on_page", "bloquea", ruta, msg))
        elif motivo := _columna_incorrecta(m, documento, variante, unidas):
            incidencias.append(Incidencia("value_wrong_column", "revision", ruta, motivo))
    if lectura.missing:
        incidencias.append(Incidencia("value_missing", "revision", ruta, "valor ausente (NA/-)"))
    elif m.value is None:
        incidencias.append(Incidencia("value_ambiguous", "revision", ruta, "valor numérico ambiguo"))
    return incidencias


def _validar_metrica(
    m: MetricObservation, documento: Documento, lectura_tabla: tuple[Variante | None, ubicar.Unidas],
    ruta: str,
) -> list[Incidencia]:
    unidas = lectura_tabla[1]
    incidencias = [inc for ev in m.evidence for inc in validar_evidencia(documento, ev, ruta, unidas)]
    if m.kind != POR_ID[m.metric].kind:
        incidencias.append(Incidencia("kind_mismatch", "revision", ruta, f"tipo {m.kind} distinto"))
    incidencias.extend(_validar_valor_metrica(m, documento, lectura_tabla, ruta))
    if m.period_type == "interim" and m.period_months == 12:
        incidencias.append(Incidencia("interim_12m", "revision", ruta, "período interino de 12 meses"))
    if m.period_type == "fiscal_year" and m.period_months not in (None, 12):
        incidencias.append(Incidencia("short_fiscal_year", "revision", ruta, "ejercicio != 12 meses"))
    return incidencias


def _validar_nota(
    r: RatingObservation,
    documento: Documento,
    contexto: tuple[Variante | None, Mapping[str, Escala] | None, date | None],
    ruta: str,
) -> list[Incidencia]:
    variante, escalas, fecha = contexto
    incidencias = [inc for ev in r.evidence for inc in validar_evidencia(documento, ev, ruta)]
    pags = [ev.page for ev in r.evidence if _textos_pagina(documento, ev.page)]
    if pags and not any(token(r.rating, t) for p in pags for t in _textos_pagina(documento, p)):
        msg = f"la nota «{r.rating}» no figura en la página"
        incidencias.append(Incidencia("rating_not_in_evidence", "bloquea", ruta, msg))
    if variante and escalas and fecha and r.instrument:
        hallado = variante.instrumento(r.instrument)
        if hallado and hallado[1].escalas and en_escala(r.rating, hallado[1].escalas, escalas, fecha) is None:
            incidencias.append(
                Incidencia("nota_fuera_de_escala", "revision", ruta, f"«{r.rating}» fuera de escala")
            )
    return incidencias


def _fecha_informe(extraccion: ReportExtraction) -> date | None:
    try:
        return date.fromisoformat(extraccion.report.report_date) if extraccion.report.report_date else None
    except ValueError:
        return None


def validar(
    extraccion: ReportExtraction,
    documento: Documento,
    variante: Variante | None = None,
    escalas: Mapping[str, Escala] | None = None,
    unidas: ubicar.Unidas = (),
) -> dict[str, list[Incidencia]]:
    """Valida toda la extracción contra el documento y devuelve incidencias agrupadas por ruta, con las tablas
    que las reglas unieron con su continuación (`unidas`) como una sola."""
    salida: dict[str, list[Incidencia]] = {}
    fecha = _fecha_informe(extraccion)
    if inc_rep := [
        inc for ev in extraccion.report.evidence for inc in validar_evidencia(documento, ev, "report")
    ]:
        salida["report"] = inc_rep
    for idx, metrica in enumerate(extraccion.metrics):
        if incs := _validar_metrica(metrica, documento, (variante, unidas), f"metrics[{idx}]"):
            salida[f"metrics[{idx}]"] = incs
    for idx, nota in enumerate(extraccion.ratings):
        if incs := _validar_nota(nota, documento, (variante, escalas, fecha), f"ratings[{idx}]"):
            salida[f"ratings[{idx}]"] = incs
    for idx, factor in enumerate(extraccion.factors):
        ruta = f"factors[{idx}]"
        if incs := [inc for ev in factor.evidence for inc in validar_evidencia(documento, ev, ruta)]:
            salida[ruta] = incs
    return salida
