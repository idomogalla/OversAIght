"""Normalización determinística de textos, números y meses.

Convención argentina: «.» separa miles y «,» decimales; los paréntesis indican negativo. «NA»,
«N/A» y «-» son ausencia de dato, no cero. «>1000x» es un valor censurado: se guarda la cota y el
calificador. Una notación ajena a la convención («2.4885», «5,628.748») queda ambigua y sin valor:
la resuelve una revisión.
"""
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

_AUSENTES = {"", "-", "--", "na", "n/a", "n.a.", "nd", "n/d", "s/d", "nm"}
_EQUIVALENTES = str.maketrans({"’": "'", "‘": "'", "´": "'", "“": '"', "”": '"',
                               "–": "-", "—": "-", "−": "-"})
_NUMERO = re.compile(r"\d{1,3}(?:\.\d{3})*(?:,\d+)?|\d+(?:,\d+)?")
ESCALAS: dict[str, Decimal] = {
    "unidades": Decimal(1),
    "miles": Decimal("1000"),
    "millones": Decimal("1000000"),
    "miles_de_millones": Decimal("1000000000"),
}
_MESES = {
    "ene": 1, "enero": 1, "jan": 1, "january": 1, "feb": 2, "febrero": 2, "february": 2,
    "mar": 3, "marzo": 3, "march": 3, "abr": 4, "abril": 4, "apr": 4, "april": 4,
    "may": 5, "mayo": 5, "jun": 6, "junio": 6, "june": 6, "jul": 7, "julio": 7, "july": 7,
    "ago": 8, "agosto": 8, "aug": 8, "august": 8, "sep": 9, "sept": 9, "set": 9,
    "septiembre": 9, "setiembre": 9, "september": 9, "oct": 10, "octubre": 10, "october": 10,
    "nov": 11, "noviembre": 11, "november": 11, "dic": 12, "diciembre": 12, "dec": 12, "december": 12,
}


@dataclass(frozen=True)
class ParsedValue:
    """Lectura de un literal: el número, la cota («>» o «<») y si es un dato ausente o ambiguo."""

    value: Decimal | None
    qualifier: str | None = None
    missing: bool = False
    ambiguo: bool = False


def normalize_text(texto: str) -> str:
    """NFKC (separa ligaduras como «ﬁ»), comillas y guiones unificados, espacios colapsados."""
    texto = unicodedata.normalize("NFKC", texto).translate(_EQUIVALENTES)
    return re.sub(r"[ \t]+", " ", texto)


def fold(texto: str) -> str:
    """Normalización para comparar: minúsculas, sin tildes y con un solo espacio entre palabras."""
    texto = unicodedata.normalize("NFD", normalize_text(texto).lower())
    sin_tildes = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sin_tildes).strip()


def plano(texto: str) -> str:
    """`fold` sin los separadores de celda (`|`): el texto contra el que se busca una cita."""
    return fold(texto.replace("|", " "))


def esta(texto: str, en: str) -> bool:
    """Si `texto` está literal en `en` (sin mayúsculas, tildes ni separadores de celda)."""
    return bool(texto.strip()) and plano(texto) in plano(en)


def token(texto: str, en: str) -> bool:
    """Si `texto` está en `en` como token entero: sin pegarse a otra letra, cifra, signo o paréntesis
    (`5.904` no está en `(5.904)`, `1` no está en `11,06x` ni `BBB` en `BBB+(arg)`)."""
    patron = rf"(?<![\w.,(+\-]){re.escape(plano(texto))}(?![\w+\-)]|[.,]\d)"
    return bool(texto.strip()) and re.search(patron, plano(en)) is not None


def _sin_signo(literal: str) -> tuple[str, bool]:
    """Quita moneda, unidad y signo sin interpretar los separadores; devuelve el resto y si es negativo."""
    texto = re.sub(r"\s", "", normalize_text(literal).lower())
    texto = re.sub(r"^(?:u\$s|us\$|\$)", "", texto).rstrip("x%")
    negativo = texto.startswith("(") and texto.endswith(")")
    if negativo:
        texto = texto[1:-1]
    if texto.startswith("-"):
        negativo, texto = not negativo, texto[1:]
    elif texto.startswith("+"):
        texto = texto[1:]
    return texto, negativo


def parse_value(literal: str) -> ParsedValue:
    """Interpreta un literal de la tabla con la convención argentina; lo que no es seguro queda ambiguo."""
    texto = normalize_text(literal).strip().replace(" ", "")
    if texto.lower() in _AUSENTES:
        return ParsedValue(None, missing=True)
    cota = None
    if texto[:1] in "<>":
        cota, texto = texto[0], texto[1:]
    digitos, negativo = _sin_signo(texto)
    if not _NUMERO.fullmatch(digitos):
        return ParsedValue(None, cota, ambiguo=True)
    valor = Decimal(digitos.replace(".", "").replace(",", "."))
    # `copy_negate` conserva todos los dígitos; sin el `and valor`, «(0)» quedaría como `-0`.
    return ParsedValue(valor.copy_negate() if negativo and valor else valor, cota)


def contar_numeros(texto: str) -> int:
    """Cuántos números distintos hay en el texto de una celda («4.591.024 (11.252.700)» → 2)."""
    return len(re.findall(r"\d[\d.,]*", texto))


def mes(texto: str) -> int | None:
    """Número de mes de «dic», «Diciembre», «Sept.» o «12»; `None` si no es un mes («mayor» no es mayo)."""
    palabra = fold(texto).rstrip(".")
    if palabra.isdigit():
        return int(palabra) if 1 <= int(palabra) <= 12 else None
    return _MESES.get(palabra)


def formatear_decimal(valor: Decimal) -> str:
    """Formatea un `Decimal` en convención argentina sin notación científica ni «-0»."""
    normalizado = Decimal(0) if valor == 0 else valor
    return format(normalizado, "f").replace(".", ",")
