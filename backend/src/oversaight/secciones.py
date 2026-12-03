"""Categorías de sección (`config/sistema/secciones.yaml`): qué bloque del informe es cada fragmento de texto.

El YAML trae la lista cerrada de categorías, cada una con su descripción, y reglas por calificadora más unas
comunes: regex de títulos falsos, de prefijos que se quitan, de comienzo del descargo legal y, en orden, de
cada categoría. Las de la calificadora se prueban antes que las comunes. Las regex de títulos se aplican desde
el comienzo del título normalizado (`normalizar`); las del descargo, en cualquier parte del texto normalizado.
Un título sin regla queda en `otra`. Una regla puede reconocer también rótulos (`rotulos`, como «Categoría
A(arg):» en las definiciones de notas de FIX): el fragmento que abre con ese rótulo toma su categoría. Cada
calificadora puede declarar en `sin_titulo` la categoría del texto anterior al primer título real del informe;
sin declaración, `otra`.
"""
import re
from functools import cache
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, StringConstraints, model_validator

from oversaight import rutas
from oversaight.numbers import fold
from oversaight.schema import Agency

OTRA = "otra"
GLOSARIO = "metodologia_glosario"  # no es fuente de ninguna variable
TEXTO_FIJO = (GLOSARIO, "administrativo")  # lo que `buscar` saltea si no se lo pide


def _compilar(patron: object) -> object:
    """Compila una regex del YAML; una inválida es un error de validación, no una excepción de `re`."""
    if not isinstance(patron, str):
        return patron
    try:
        return re.compile(patron)
    except re.error as error:
        raise ValueError(f"regex inválida {patron!r}: {error}") from None


Patron = Annotated[re.Pattern, BeforeValidator(_compilar)]
Descripcion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Regla(_Estricto):
    """Los títulos y los rótulos (regex sobre el texto normalizado) que van a una categoría."""

    categoria: str
    titulos: list[Patron] = []
    rotulos: list[Patron] = []  # el fragmento que abre con este rótulo toma la categoría, no la de su sección
    en_seccion: Patron | None = None  # título o padre que habilita estos rótulos, incluida la palabra Anexo


class Reglas(_Estricto):
    """Las reglas de una calificadora, o las comunes."""

    falsos: list[Patron] = []
    prefijos: list[Patron] = []
    descargo: list[Patron] = []
    reglas: list[Regla] = []
    sin_titulo: str | None = None  # categoría del texto anterior al primer título real


class Secciones(_Estricto):
    """Las categorías y sus reglas, validadas."""

    categorias: dict[str, Descripcion]
    comun: Reglas
    calificadoras: dict[Agency, Reglas] = {}

    @model_validator(mode="after")
    def _categorias_conocidas(self) -> "Secciones":
        """Falla si falta `otra` o si una regla nombra una categoría que no está en la lista."""
        todas = [self.comun, *self.calificadoras.values()]
        usadas = {regla.categoria for reglas in todas for regla in reglas.reglas}
        usadas |= {reglas.sin_titulo for reglas in todas if reglas.sin_titulo}
        faltan = (usadas | {OTRA}) - set(self.categorias)
        if faltan:
            raise ValueError(f"categorías sin describir en `categorias`: {sorted(faltan)}")
        return self

    def _de(self, calificadora: str | None) -> list[Reglas]:
        especificas = self.calificadoras.get(calificadora)
        return [especificas, self.comun] if especificas else [self.comun]

    def limpiar(self, calificadora: str | None, titulo: str) -> str:
        """El título normalizado y sin los prefijos (si el título es solo un prefijo, queda entero)."""
        normal = limpio = normalizar(titulo)
        for reglas in self._de(calificadora):
            for prefijo in reglas.prefijos:
                limpio = prefijo.sub("", limpio, count=1).strip()
        return limpio or normal

    def es_falso(self, calificadora: str | None, titulo: str) -> bool:
        """Si el título no abre una sección (encabezado de página, oración, gráfico, celda)."""
        limpio = self.limpiar(calificadora, titulo)
        return not limpio or any(p.match(limpio) for r in self._de(calificadora) for p in r.falsos)

    def es_descargo(self, calificadora: str | None, texto: str) -> bool:
        """Si el texto abre el descargo legal de la calificadora."""
        plano = fold(texto)
        return any(p.search(plano) for r in self._de(calificadora) for p in r.descargo)

    def sin_titulo(self, calificadora: str | None) -> str:
        """La categoría del texto anterior al primer título real; si la calificadora no la declara, `otra`."""
        return next((reglas.sin_titulo for reglas in self._de(calificadora) if reglas.sin_titulo), OTRA)

    def categoria(self, calificadora: str | None, titulo: str | None) -> str:
        """La categoría de la primera regla que reconoce el título; si ninguna, `otra`."""
        limpio = self.limpiar(calificadora, titulo) if titulo else ""
        return next((regla.categoria for reglas in self._de(calificadora) for regla in reglas.reglas
                     if any(p.match(limpio) for p in regla.titulos)), OTRA)

    def categoria_rotulo(self, calificadora: str | None, rotulo: str, *secciones: str) -> str | None:
        """La categoría de la primera regla que reconoce el rótulo; si ninguna, `None` (la de su sección)."""
        limpio = normalizar(rotulo)
        return next((regla.categoria for reglas in self._de(calificadora) for regla in reglas.reglas
                     if regla.en_seccion is None or any(regla.en_seccion.match(fold(s)) for s in secciones)
                     if any(p.match(limpio) for p in regla.rotulos)), None)


def normalizar(titulo: str) -> str:
    """Minúsculas y sin tildes, sin paréntesis, sin la numeración de un anexo y sin puntuación al final."""
    texto = re.sub(r"\([^)]*\)?", " ", fold(titulo))
    texto = re.sub(r"^anexo\s+[ivx\d]+\b\s*[.:\-–]?\s*", "", texto)
    return re.sub(r"\s+", " ", re.sub(r"[\s.:;,*\-–]+$", "", texto)).strip()


def cargar() -> Secciones:
    """Las categorías y reglas del sistema, validadas (cada archivo se lee una vez por proceso)."""
    return _leer(rutas.config_secciones())


@cache
def _leer(ruta: Path) -> Secciones:
    return Secciones.model_validate(yaml.safe_load(ruta.read_text(encoding="utf-8")))
