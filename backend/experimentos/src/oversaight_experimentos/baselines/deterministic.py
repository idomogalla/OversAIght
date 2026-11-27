"""Baseline B2: extracción determinística sobre las tablas, sin LLM.

Mide qué parte del problema se resuelve con software convencional:
- ubica la tabla resumen en ARS por su título (FIX: «Resumen Financiero –
  … (Millones de ARS …)»; Moody's Local: «Anexo I: Información contable…») y
  se detiene antes de la tabla en USD;
- infiere las columnas por posición en el texto con layout y lee período y
  duración de los encabezados;
- reconoce filas SOLO por coincidencia exacta con los alias del catálogo;
- lee las calificaciones con expresiones regulares (portada de FIX, cuadro
  «Información Complementaria» de Moody's Local).
No extrae factores cualitativos: no se le exige semántica narrativa.

B2b: con el parser ``docling``, las mismas reglas corren sobre un texto con layout dibujado desde los
artefactos de la ingesta (``_paginas_con_layout``: ítems en orden de lectura y filas de las tablas unidas con
columnas alineadas), no sobre el markdown por página.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from oversaight_experimentos.catalog import BY_ID, FIX, METRICS, MOODYS
from oversaight_experimentos.numbers import fold, normalize_text, parse_period_label
from oversaight_experimentos.parsing import CeldaParseada, ParsedDocument
from oversaight_experimentos.perfiles import detectar
from oversaight_experimentos.ratings import ESCALA_NO_VERIFICADA, notch_change
from oversaight_experimentos.schema import (
    Evidence,
    MetricObservation,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
)

_VALUE = re.compile(r"^(?:[<>]?\(?-?[\d.]+(?:,\d+)?\)?[x%]?|N/?A|-|NM)$", re.I)
_MONTHS_ES = ("enero febrero marzo abril mayo junio julio agosto septiembre octubre "
              "noviembre diciembre").split()


@dataclass
class _Seg:
    text: str
    start: int
    end: int

    @property
    def center(self) -> float:
        return (self.start + self.end) / 2


def _segments(line: str) -> list[_Seg]:
    out = []
    for m in re.finditer(r"\S+(?: \S+)*", line):
        out.append(_Seg(m.group(0), m.start(), m.end()))
    return out


# --------------------------------------------------------------------------- table


def _table_lines(doc: ParsedDocument, agency: str) -> tuple[list[tuple[int, str]], dict[str, str | None]]:
    lines: list[tuple[int, str]] = []
    meta: dict[str, str | None] = {"currency": None, "scale": None, "basis": None, "title": None}
    started = False
    for p in range(1, doc.n_pages + 1):
        page_lines = doc.pages[p - 1].splitlines()
        for i, line in enumerate(page_lines):
            f = fold(line)
            if not started:
                if agency == FIX and re.search(r"resumen financiero\s*-\s*\S", f):
                    window = fold(" ".join(page_lines[i:i + 3]))
                    m = re.search(r"\((millones|miles) de (ars|usd)", window)
                    if m and m.group(2) == "ars":
                        started, meta["title"] = True, line.strip()
                        meta["scale"], meta["currency"] = m.group(1), "ARS"
                        continue
                if agency == MOODYS and re.search(r"anexo i\s*:\s*informacion contable", f):
                    started, meta["title"] = True, line.strip()
                    continue
            else:
                if agency == FIX and (re.search(r"resumen financiero\s*-\s*\S", f) or
                                      f.startswith("anexo ii")):
                    return lines, meta
                if agency == MOODYS and f.startswith("anexo ii"):
                    return lines, meta
                if agency == MOODYS:
                    m = re.search(r"en (millones|miles) de (ars|usd)(?: \((moneda homogenea[^)]*)\))?", f)
                    if m and meta["scale"] is None:
                        meta["scale"], meta["currency"] = m.group(1), m.group(2).upper()
                        if m.group(3):
                            meta["basis"] = m.group(3)
                lines.append((p, line))
    return lines, meta


def _fix_basis(doc: ParsedDocument) -> str | None:
    for page in doc.pages:
        m = re.search(r"datos actualizados a moneda de (\w+ \d{4})", fold(page))
        if m:
            return f"moneda constante {m.group(1)}"
    return None


def _is_value_row(segs: list[_Seg]) -> bool:
    return len(segs) >= 2 and all(_VALUE.match(s.text.replace(" ", "")) for s in segs[1:])


def _columns(lines: list[tuple[int, str]]) -> tuple[list[float], int]:
    """Column centers from the widest value row; returns (centers, first data line idx)."""

    best: list[_Seg] = []
    first = len(lines)
    for idx, (_, line) in enumerate(lines):
        segs = _segments(line)
        if _is_value_row(segs) and len(segs) - 1 >= max(len(best), 3):
            if not best:
                first = idx
            if len(segs) - 1 > len(best):
                best = segs[1:]
    return [s.center for s in best], first


def _headers(lines: list[tuple[int, str]], centers: list[float], upto: int) -> list[str]:
    texts = ["" for _ in centers]
    for _, line in lines[:upto]:
        for seg in _segments(line):
            if seg.start < 30 and not re.search(r"\d", seg.text):
                continue  # row label such as «Período»
            j = min(range(len(centers)), key=lambda k: abs(centers[k] - seg.center))
            if abs(centers[j] - seg.center) <= 12:
                texts[j] += " " + seg.text
    return [t.strip() for t in texts]


def _period(header: str) -> tuple[str | None, int | None, str | None]:
    f = fold(header)
    end = parse_period_label(header)
    months = None
    m = re.search(r"(\d{1,2})\s*meses", f) or re.search(r"\b(\d{1,2})m\s*\d{4}", f)
    if m:
        months = int(m.group(1))
    ltm = "movil" in f or "ult. 12" in f or "ultimos 12" in f
    if ltm:
        return end, 12, "ltm"
    if months is None and end:
        months = 12
    if months == 12:
        return end, 12, "fiscal_year"
    return end, months, "interim" if months else None


def extract_table(doc: ParsedDocument, agency: str) -> tuple[list[MetricObservation], dict]:
    lines, meta = _table_lines(doc, agency)
    if not lines:
        return [], meta
    if agency == FIX:
        meta["basis"] = _fix_basis(doc)
    centers, first = _columns(lines)
    if not centers:
        return [], meta
    headers = _headers(lines, centers, first + 6)
    periods = [_period(h) for h in headers]
    for j, (end, months, ptype) in enumerate(periods):  # «Año Móvil» sin fecha
        if end is None and ptype == "ltm":
            right = next((p[0] for p in periods[j + 1:] if p[0]), None)
            periods[j] = (right, months, ptype)

    alias = {fold(a): m.id for m in METRICS for a in m.aliases.get(agency, ())}
    out: list[MetricObservation] = []
    seen: set[str] = set()
    for page, line in lines:
        segs = _segments(line)
        if not _is_value_row(segs):
            continue
        metric = alias.get(fold(segs[0].text))
        if metric is None or metric in seen or len(segs) - 1 != len(centers):
            continue
        seen.add(metric)
        kind = BY_ID[metric].kind
        for j, seg in enumerate(segs[1:]):
            end, months, ptype = periods[j]
            if end is None or months is None or ptype is None:
                continue
            try:
                out.append(MetricObservation(
                    metric=metric, label_original=segs[0].text, value_raw=seg.text.replace(" ", ""),
                    kind=kind, currency=meta["currency"],
                    scale=meta["scale"] if kind == "currency" else None,
                    currency_basis=meta["basis"], period_end=end, period_months=months,
                    period_type=ptype, origin="extracted",
                    evidence=[Evidence(page=page, quote=segs[0].text, table=meta["title"],
                                       row=segs[0].text, column=headers[j])],
                ))
            except Exception:  # noqa: BLE001 - B2 skips what its rules cannot type
                continue
    return out, meta


# --------------------------------------------------------------------------- ratings


def _outlook(text: str | None) -> str | None:
    f = fold(text or "")
    for o in ("estable", "positiva", "negativa"):
        if o in f:
            return o
    return "en_desarrollo" if "desarrollo" in f else None


def _fix_ratings(doc: ParsedDocument) -> list[RatingObservation]:
    page1 = doc.pages[0]
    outlook = None
    m = re.search(r"^\s*Perspectiva\s{2,}(\w+)", page1, re.M)
    if m:
        outlook = _outlook(m.group(1))
    dictamen = fold(" ".join(doc.pages))
    action = "not_stated"
    am = re.search(r"(asigno|confirmo|subio|bajo|retiro)\S*\s+(?:a |en )?categoria", dictamen)
    if am:
        action = {"asigno": "assigned", "confirmo": "affirmed", "subio": "upgraded",
                  "bajo": "downgraded", "retiro": "withdrawn"}[am.group(1)]
    prev = re.search(r"desde categoria\s+(\S+\s?\(arg\))", dictamen)
    out = []
    for line in page1.splitlines():
        mm = re.search(r"(Emisor de (?:Largo|Corto) Plazo|ON Clase \S+|Acciones)\s{2,}(\S+)", line)
        if not mm:
            continue
        name, rating = mm.group(1), mm.group(2)
        itype = ("equity" if name == "Acciones" else
                 "issuer_short_term" if "Corto" in name else
                 "issuer_long_term" if "Emisor" in name else "debt_instrument")
        is_lt = itype in ("issuer_long_term", "debt_instrument")
        out.append(RatingObservation(
            instrument=name, instrument_type=itype, currency_scope="unspecified", rating=rating,
            outlook=outlook if is_lt else None,
            action=action if itype != "equity" else "not_stated",
            previous_rating=(prev.group(1).replace(" ", "").upper().replace("(ARG)", "(arg)")
                             if prev and is_lt else None),
            evidence=[Evidence(page=1, quote=f"{name}")],
        ))
    return out


def _moodys_ratings(doc: ParsedDocument, report_date: str | None = None) -> list[RatingObservation]:
    out = []
    for p in range(1, doc.n_pages + 1):
        lines = doc.pages[p - 1].splitlines()
        start = next((i for i, ln in enumerate(lines)
                      if fold(ln).strip().startswith("informacion complementaria")), None)
        if start is None:
            continue
        for line in lines[start:start + 25]:
            segs = [s.text for s in _segments(line)]
            if len(segs) < 2 or not re.search(r"\.ar$", segs[1]):
                continue
            name, rating = segs[0], segs[1]
            rest = segs[2:] + ["-", "-", "-"]
            f = fold(name)
            itype = ("issuer_short_term" if "corto plazo" in f and "emisor" in f else
                     "debt_instrument" if "obligaciones" in f else
                     "issuer_long_term" if "emisor" in f else "other")
            scope = "local" if "moneda local" in f else "foreign" if "moneda extranjera" in f else "unspecified"
            prev = rest[1] if rest[1] != "-" else None
            if prev is None:
                action = "assigned"
            else:
                motivos: list[str] = []
                ch = notch_change(prev, rating, report_date, report_date, advertencias=motivos)
                action = ch[0] + "d" if ch else (
                    "affirmed" if not motivos or motivos == [ESCALA_NO_VERIFICADA] else "not_stated")
            out.append(RatingObservation(
                instrument=name, instrument_type=itype, currency_scope=scope, rating=rating,
                outlook=_outlook(rest[0]), action=action, previous_rating=prev,
                previous_outlook=_outlook(rest[2]) if prev else None,
                evidence=[Evidence(page=p, quote=name)],
            ))
        break
    return out


# --------------------------------------------------------------------------- report


def _report_info(doc: ParsedDocument, agency: str) -> ReportInfo:
    text = doc.pages[0]
    issuer = next((ln.strip().split("  ")[0] for ln in text.splitlines()
                   if re.search(r"S\.A\.|S\.R\.L\.", ln)), doc.path.stem)
    date = None
    f = fold(text)
    months = "|".join(_MONTHS_ES)
    # FIX: pie «Informe de Calificación | 13 octubre 2025»; Moody's: encabezado.
    m = (re.search(r"informe de calificacion\s*\S?\s*(\d{1,2}) (" + months + r") (\d{4})", f)
         or re.search(r"(\d{1,2}) (?:de )?(" + months + r") (?:de )?(\d{4})", f))
    if m:
        date = f"{m.group(3)}-{_MONTHS_ES.index(m.group(2)) + 1:02d}-{int(m.group(1)):02d}"
    rtype = None
    m = re.search(r"(Informe (?:Integral|de Actualizaci[oó]n|inicial completo|de revisi[oó]n completo))",
                  text)
    if m:
        rtype = m.group(1)
    quote = issuer if len(issuer) >= 3 else (rtype or "Informe")
    return ReportInfo(issuer_name=issuer, agency=agency, report_date=date, report_type=rtype,
                      evidence=[Evidence(page=1, quote=quote)])


# --------------------------------------------------------------------------- docling (B2b)


def _fila_con_layout(fila: list[CeldaParseada], ancho0: int, ancho: int) -> str:
    """Una fila de la grilla como línea de ``pdftotext -layout``: rótulo a la izquierda, valores a la derecha
    de su columna, celda combinada una sola vez y centrada sobre las columnas que abarca."""
    linea = ""
    for celda in fila:
        texto = " ".join(celda.texto.split())
        if celda.copia or not texto:
            continue
        inicio = 0 if celda.columna == 0 else ancho0 + (celda.columna - 1) * ancho
        fin = ancho0 + (celda.columna + celda.abarca - 1) * ancho
        if celda.columna == 0 and celda.abarca == 1:
            pos = 0
        elif celda.abarca == 1:
            pos = fin - len(texto)
        else:
            pos = inicio + (fin - inicio - len(texto)) // 2
        if linea:
            pos = max(pos, len(linea) + 2)  # dos espacios separan celdas, como en el texto con layout
        linea = linea.ljust(pos) + texto
    return linea


def _paginas_con_layout(doc: ParsedDocument) -> list[str]:
    """Texto con layout dibujado desde Docling, para correr B2 sin cambiar sus reglas.

    Cada ítem, en orden de lectura, es una línea de su página; cada fila de una tabla (unida), una línea con
    columnas alineadas, en la página de esa fila. Las filas de una continuación salen donde está el ítem de la
    continuación, así quedan después de lo que la precede en su página (encabezado de página, títulos).
    """
    tablas = {t.bloque_ref: t for t in doc.tablas}
    paginas: list[list[str]] = [[] for _ in range(doc.n_pages)]
    pendientes: dict[int, list[str]] = {}  # filas de continuaciones, por página, hasta que aparezca su ítem
    for item in doc.items:
        if item.etiqueta == "table":
            tabla = tablas.get(item.bloque_ref)
            if tabla is None:  # continuación de una tabla unida
                if item.pagina in pendientes:
                    paginas[item.pagina - 1].extend(pendientes.pop(item.pagina))
                continue
            textos = [(c.columna, len(" ".join(c.texto.split()))) for f in tabla.celdas for c in f
                      if not c.copia and c.abarca == 1]
            ancho0 = max([n for col, n in textos if col == 0] + [0]) + 4
            ancho = max([n for col, n in textos if col > 0] + [0]) + 4
            for fila, pagina in zip(tabla.celdas, tabla.paginas_por_fila, strict=True):
                if pagina is None or not 1 <= pagina <= doc.n_pages:
                    continue
                linea = _fila_con_layout(fila, ancho0, ancho)
                if pagina == tabla.pagina:
                    paginas[pagina - 1].append(linea)
                else:
                    pendientes.setdefault(pagina, []).append(linea)
        elif item.texto and item.pagina is not None and 1 <= item.pagina <= doc.n_pages:
            paginas[item.pagina - 1].append(" ".join(item.texto.split()))
    for pagina, lineas in pendientes.items():  # continuación sin ítem propio: al final de su página
        paginas[pagina - 1].extend(lineas)
    return [normalize_text("\n".join(p), collapse_spaces=False) for p in paginas]


def extract_deterministic(doc: ParsedDocument) -> ReportExtraction:
    if doc.backend == "docling":  # B2b: las mismas reglas sobre el texto dibujado desde la ingesta
        doc = replace(doc, pages=_paginas_con_layout(doc), _folded=[])
    calificadora, _ = detectar(" ".join(doc.pages[:2]) + " " + doc.pages[-1])
    agency = {"FIX_SCR": FIX, "MOODYS_LOCAL_AR": MOODYS}.get(calificadora, "Otra")
    report = _report_info(doc, agency)
    metrics, _ = extract_table(doc, agency) if agency != "Otra" else ([], {})
    ratings = (_fix_ratings(doc) if agency == FIX else
               _moodys_ratings(doc, report.report_date) if agency == MOODYS else [])
    return ReportExtraction(report=report, ratings=ratings, metrics=metrics)
