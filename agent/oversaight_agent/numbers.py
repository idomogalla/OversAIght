"""Normalización determinística de números, períodos y texto.

Convención argentina: «.» separa miles y «,» decimales. Los paréntesis indican
negativo. «NA», «N/A» y «-» son ausencia de dato (no cero). «>1000x» es un
valor censurado: se guarda la cota y el calificador.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

SCALE_MULTIPLIER = {
    "unidades": Decimal(1),
    "miles": Decimal(1_000),
    "millones": Decimal(1_000_000),
    "miles_de_millones": Decimal(1_000_000_000),
}

_MISSING = {"", "-", "–", "—", "na", "n/a", "n.a.", "nd", "n/d", "s/d", "nm"}


@dataclass(frozen=True)
class ParsedValue:
    value: Decimal | None
    qualifier: str | None = None  # ">" o "<" si el valor es una cota
    missing: bool = False

    @property
    def is_numeric(self) -> bool:
        return self.value is not None and self.qualifier is None


def parse_value(raw: str) -> ParsedValue:
    """Parse a printed figure such as «(5.904)», «11,06», «-1,7x» or «>1.000%»."""

    text = normalize_text(raw).strip()
    text = text.replace(" ", "")
    if text.lower() in _MISSING:
        return ParsedValue(None, missing=True)

    qualifier = None
    if text[:1] in "<>":
        qualifier, text = text[0], text[1:]

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    text = text.rstrip("x%X")
    if text.startswith("-"):
        negative, text = (not negative), text[1:]
    elif text.startswith("+"):
        text = text[1:]

    if not re.fullmatch(r"\d{1,3}(\.\d{3})*(,\d+)?|\d+(,\d+)?", text):
        return ParsedValue(None, missing=True)
    number = text.replace(".", "").replace(",", ".")
    try:
        value = Decimal(number)
    except InvalidOperation:
        return ParsedValue(None, missing=True)
    if negative:
        value = -value
    return ParsedValue(value, qualifier)


def decimals_of(raw: str) -> int:
    """Number of decimals printed, used as the matching tolerance."""

    m = re.search(r",(\d+)", raw)
    return len(m.group(1)) if m else 0


def normalize_text(text: str, *, collapse_spaces: bool = True) -> str:
    """NFKC (splits ligatures like «ﬁ»), unify quotes/dashes, collapse spaces.

    ``collapse_spaces=False`` keeps the column alignment of layout text.
    """

    text = unicodedata.normalize("NFKC", text)
    text = (
        text.replace("’", "'")
        .replace("‘", "'")
        .replace("“", '"')
        .replace("”", '"')
        .replace("–", "-")
        .replace("—", "-")
        .replace(" ", " ")
    )
    return re.sub(r"[ \t]+", " ", text) if collapse_spaces else text


def fold(text: str) -> str:
    """Aggressive normalization for fuzzy containment checks."""

    text = normalize_text(text).lower()
    text = "".join(
        c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:[.,][0-9]+)*", fold(text))


_MONTHS = {
    "ene": 1, "jan": 1, "feb": 2, "mar": 3, "abr": 4, "apr": 4, "may": 5,
    "jun": 6, "jul": 7, "ago": 8, "aug": 8, "sep": 9, "sept": 9, "set": 9,
    "oct": 10, "nov": 11, "dic": 12, "dec": 12,
}  # fmt: skip


def parse_period_label(label: str) -> str | None:
    """Return YYYY-MM for labels like «sep-24», «Dic-2024», «30/09/2024»."""

    s = fold(label)
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return f"{int(m.group(3)):04d}-{int(m.group(2)):02d}"
    for m in re.finditer(r"\b([a-z]{3,10})[-/ .]*(\d{4}|\d{2})\b", s):
        word = m.group(1)
        month = _MONTHS.get(word) or _MONTHS.get(word[:4]) or _MONTHS.get(word[:3])
        if month is None or (len(word) > 4 and word[:3] not in ("sep", "set", "dic", "ene", "feb",
                                                                  "mar", "abr", "may", "jun", "jul",
                                                                  "ago", "oct", "nov")):
            continue
        year = int(m.group(2))
        year = year + 2000 if year < 100 else year
        return f"{year:04d}-{month:02d}"
    return None
