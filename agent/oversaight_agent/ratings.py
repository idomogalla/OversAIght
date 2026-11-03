"""Escalas de calificación y cálculo determinístico de notches.

Generaliza `workflow/oversaight_workflow/alerts.py` (solo «(arg)» de largo
plazo) a las dos calificadoras del corpus. Una nota fuera de escala no se
adivina: `parse_rating` devuelve None y el validador lo reporta.

Escalas soportadas:
- FIX SCR, nacional largo plazo:  AAA(arg) … D(arg)
- FIX SCR, nacional corto plazo:  A1+(arg), A1(arg), A2(arg), A3(arg), B(arg), C(arg), D(arg)
- Moody's Local AR, largo plazo:  AAA.ar … C.ar
- Moody's Local AR, corto plazo:  ML A-1.ar, ML A-2.ar, ML A-3.ar
  (los escalones inferiores no se cargaron: verificar contra la metodología
  vigente antes de agregarlos).
Las categorías de acciones de FIX («Categoría 1» … «4») miden liquidez, no
riesgo crediticio: se reconocen pero no generan notches.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_LT = (
    "AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-",
    "BB+", "BB", "BB-", "B+", "B", "B-", "CCC+", "CCC", "CCC-", "CC", "C", "D",
)  # fmt: skip
_FIX_ST = ("A1+", "A1", "A2", "A3", "B", "C", "D")
_MOODYS_ST = ("ML A-1", "ML A-2", "ML A-3")

SCALES: dict[str, tuple[str, ...]] = {
    "fix_lt": _LT,
    "fix_st": _FIX_ST,
    "moodys_lt": _LT[:-1],  # Moody's Local no usa «D»
    "moodys_st": _MOODYS_ST,
}


@dataclass(frozen=True)
class ParsedRating:
    scale: str  # key of SCALES, or "equity"
    category: str
    index: int | None  # 0 = best; None for non-credit scales

    @property
    def key(self) -> str:
        return f"{self.scale}:{self.category}"


def parse_rating(text: str) -> ParsedRating | None:
    s = re.sub(r"\s+", " ", text.strip())
    compact = s.replace(" ", "").upper()

    m = re.fullmatch(r"(?:CATEGOR[IÍ]A)?([1-4])", compact)
    if m:
        return ParsedRating("equity", m.group(1), None)

    if compact.endswith("(ARG)"):
        cat = compact[: -len("(ARG)")]
        if cat in _LT:
            return ParsedRating("fix_lt", cat, _LT.index(cat))
        if cat in _FIX_ST:
            return ParsedRating("fix_st", cat, _FIX_ST.index(cat))
        return None

    if compact.endswith(".AR"):
        cat = compact[: -len(".AR")]
        if cat.startswith("ML"):
            st = "ML " + cat[2:]
            if st in _MOODYS_ST:
                return ParsedRating("moodys_st", st, _MOODYS_ST.index(st))
            return None
        if cat in SCALES["moodys_lt"]:
            return ParsedRating("moodys_lt", cat, _LT.index(cat))
    return None


def notch_change(previous: str, new: str) -> tuple[str, int] | None:
    """Return (direction, notches) or None if equal / not comparable."""

    a, b = parse_rating(previous), parse_rating(new)
    if a is None or b is None or a.scale != b.scale or a.index is None or b.index is None:
        return None
    if a.index == b.index:
        return None
    return ("upgrade" if b.index < a.index else "downgrade", abs(b.index - a.index))


def normalize_rating(text: str) -> str:
    p = parse_rating(text)
    return p.key if p else re.sub(r"\s+", "", text).upper()
