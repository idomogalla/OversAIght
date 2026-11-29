r"""Control determinístico de lo que propone el analista: cada cita en su página y cada cifra con fuente.

Lo hace el código, no un LLM. Una causa pasa si su `doc_id` es uno de los informes permitidos, la página
existe en su `documento.md` y la cita está literal en el texto de esa página. Antes de comparar, cita y página
pierden los escapes que deja Docling (entidades HTML como `&amp;` o `&#124;`, y la barra de `\_`), las
marcas de Markdown (`*`, `#`, `|`, `_`, `` ` ``), los espacios repetidos y la diferencia entre mayúsculas y
minúsculas («la baja» es «La baja»); no se cambian palabras ni acentos. Una cita de menos de 4 palabras no
pasa.
El resumen pasa si cada número que trae figura entero (sin separadores) en una cita aceptada o en los datos
aprobados: notas, notches, valores, períodos y años de publicación, nunca CUIT ni `doc_id`.
"""
import html
import re

from pydantic import BaseModel, ConfigDict, Field

MARCA_PAGINA = re.compile(r"<!-- página (\d+) -->")
_MARKDOWN = re.compile(r"[*#|_`]+")
_ESCAPE = re.compile(r"\\(?=[\\`*_{}\[\]()#+\-.!|<>~])")  # la barra de un escape de Markdown (`\_`)
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
_PALABRA = re.compile(r"[^\W\d_]{2,}")
MIN_PALABRAS = 4


class Causa(BaseModel):
    """Una causa del downgrade con su evidencia."""

    model_config = ConfigDict(extra="forbid")

    enunciado: str = Field(min_length=5, max_length=400, description="Síntesis breve y fiel de la causa.")
    doc_id: str = Field(description="Informe de donde sale la cita.")
    pagina: int = Field(ge=1, description="Página de la marca <!-- página N --> que precede a la cita.")
    cita: str = Field(max_length=400, description="Fragmento literal de esa página, de al menos 4 palabras.")


class AnalisisDowngrade(BaseModel):
    """Lo que entrega el analista: las causas y el resumen de la alerta."""

    model_config = ConfigDict(extra="forbid")

    causas: list[Causa] = Field(min_length=1, max_length=5)
    resumen: str = Field(min_length=20, max_length=2000)


def paginas(markdown: str) -> dict[int, str]:
    """El texto de cada página del `documento.md`, por número."""
    partes = MARCA_PAGINA.split(markdown)
    return {int(numero): texto for numero, texto in zip(partes[1::2], partes[2::2], strict=True)}


def normalizar(texto: str) -> str:
    """Sin escapes de Docling, marcas de Markdown ni espacios repetidos, y en minúsculas (`casefold`)."""
    sin_escapes = _ESCAPE.sub("", html.unescape(texto))
    return " ".join(_MARKDOWN.sub(" ", sin_escapes).split()).casefold()


def error_de_causa(causa: Causa, documentos: dict[str, dict[int, str]]) -> str | None:
    """Por qué la causa no pasa el control, o `None` si pasa."""
    if causa.doc_id not in documentos:
        return f"el doc_id {causa.doc_id} no es uno de los informes permitidos ({', '.join(documentos)})"
    texto = documentos[causa.doc_id].get(causa.pagina)
    if texto is None:
        return f"la página {causa.pagina} no existe en {causa.doc_id}"
    if len(_PALABRA.findall(normalizar(causa.cita))) < MIN_PALABRAS:
        return f"la cita tiene menos de {MIN_PALABRAS} palabras: copiá una oración entera del informe"
    if normalizar(causa.cita) not in normalizar(texto):
        otras = [n for n, t in documentos[causa.doc_id].items() if normalizar(causa.cita) in normalizar(t)]
        donde = f"; está en la página {otras[0]}" if otras else "; no está en el informe"
        return f"la cita no aparece literal en la página {causa.pagina} de {causa.doc_id}{donde}"
    return None


def _digitos(texto: str) -> str:
    return texto.replace(".", "").replace(",", "")


def cifras_sin_fuente(resumen: str, fuentes: list[str]) -> list[str]:
    """Los números del resumen que no figuran enteros en ninguna fuente («3,2» no tiene fuente en «13,25»)."""
    numeros = {_digitos(numero) for fuente in fuentes for numero in _NUMERO.findall(fuente)}
    return [numero for numero in _NUMERO.findall(resumen) if _digitos(numero) not in numeros]
