"""Normalización determinística de números, períodos y texto.

Convención argentina: «.» separa miles y «,» decimales. Los paréntesis indican
negativo. «NA», «N/A» y «-» son ausencia de dato (no cero). «>1000x» es un
valor censurado: se guarda la cota y el calificador.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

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
    ambiguo: bool = False

    @property
    def is_numeric(self) -> bool:
        return self.value is not None and self.qualifier is None


def _literal_numerico(literal: str) -> tuple[str, bool]:
    """Quita moneda, unidad y signo sin interpretar los separadores."""

    texto = re.sub(r"\s", "", normalize_text(literal).lower().replace("−", "-"))
    texto = re.sub(r"^(?:u\$s|us\$|\$)", "", texto).rstrip("x%")
    negativo = texto.startswith("(") and texto.endswith(")")
    if negativo:
        texto = texto[1:-1]
    if texto.startswith("-"):
        negativo, texto = not negativo, texto[1:]
    elif texto.startswith("+"):
        texto = texto[1:]
    return texto, negativo


def _interpretaciones(digitos: str) -> set[Decimal]:
    """Enumera lecturas con coma o punto decimal y miles agrupados de a tres."""

    valores = set()
    for miles, decimal in ((".", ","), (",", ".")):
        if digitos.count(decimal) > 1:
            continue
        entero, separador, fraccion = digitos.partition(decimal)
        grupos = entero.split(miles)
        if len(grupos) > 1 and not (
            1 <= len(grupos[0]) <= 3 and all(len(g) == 3 for g in grupos[1:])
        ):
            continue
        entero = entero.replace(miles, "")
        if not re.fullmatch(r"\d+", entero):
            continue
        if separador and not re.fullmatch(r"\d+", fraccion):
            continue
        valores.add(Decimal(entero + ("." + fraccion if separador else "")))
    return valores


def valores_posibles(literal: str) -> set[Decimal]:
    """Lecturas numéricas posibles; devuelve vacío si el literal es inválido.

    Por ejemplo, «1.002» admite 1002 y 1.002; «1.002.061» solo 1002061.
    No aplica escala a porcentajes y conserva la precisión con Decimal.
    """

    texto, negativo = _literal_numerico(literal)
    return {v.copy_negate() if negativo else v for v in _interpretaciones(texto)}


def parse_value(raw: str) -> ParsedValue:
    """Interpreta la convención argentina; señala lecturas inseguras como ambiguas.

    Mantiene la lectura histórica de miles («5.904» → 5904), aunque también
    exista una lectura decimal. Una notación ajena a esa convención requiere
    revisión, incluso si admite una única lectura en otra convención.
    """

    text = normalize_text(raw).strip()
    text = text.replace(" ", "")
    if text.lower() in _MISSING:
        return ParsedValue(None, missing=True)

    qualifier = None
    if text[:1] in "<>":
        qualifier, text = text[0], text[1:]

    valores = valores_posibles(text)
    digitos, negative = _literal_numerico(text)
    if not valores or not re.fullmatch(r"\d{1,3}(\.\d{3})*(,\d+)?|\d+(,\d+)?", digitos):
        return ParsedValue(None, qualifier, ambiguo=True)
    value = Decimal(digitos.replace(".", "").replace(",", "."))
    if negative:
        value = value.copy_negate()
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
