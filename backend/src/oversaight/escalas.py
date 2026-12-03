"""Escalas de calificación versionadas (`config/sistema/escalas.yaml`): si una nota pertenece a la vigente.

Cada escala tiene versiones con vigencia (`desde` y `hasta` inclusivos; `null` es abierto). Una nota se
comprueba contra la versión que rige en la fecha del informe, ignorando espacios y mayúsculas («A2 (arg)» es
«A2(arg)»). Qué escalas corresponden a cada instrumento lo dice el perfil de la calificadora.
"""
import re
from datetime import date

import yaml
from pydantic import BaseModel, ConfigDict

from oversaight import rutas


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Vigencia(_Estricto):
    """Desde y hasta cuándo rige una versión; `None` es abierto."""

    desde: date | None
    hasta: date | None


class Version(_Estricto):
    """Una versión de la escala: vigencia, símbolos de mejor a peor y de dónde salen."""

    vigencia: Vigencia
    fuente: list[str]
    verificado: bool
    orden: list[str]
    notas: str = ""

    def rige(self, fecha: date) -> bool:
        """Si la fecha cae en la vigencia de esta versión."""
        desde, hasta = self.vigencia.desde, self.vigencia.hasta
        return (desde is None or desde <= fecha) and (hasta is None or fecha <= hasta)


class Escala(_Estricto):
    """Una escala con sus versiones."""

    versiones: list[Version]


def normalizar(nota: str) -> str:
    """La nota sin espacios y en mayúsculas, para comparar con la escala."""
    return re.sub(r"\s+", "", nota).upper()


def cargar() -> dict[str, Escala]:
    """Las escalas del sistema, validadas; un YAML con otra forma es un error al cargar."""
    datos = yaml.safe_load(rutas.config_escalas().read_text(encoding="utf-8"))
    return {nombre: Escala.model_validate(escala) for nombre, escala in datos.items()}


def en_escala(nota: str, nombres: list[str], escalas: dict[str, Escala], fecha: date) -> str | None:
    """La primera de `nombres` cuya versión vigente en `fecha` contiene la nota, o `None`."""
    buscada = normalizar(nota)
    for nombre in nombres:
        vigente = next((v for v in escalas[nombre].versiones if v.rige(fecha)), None)
        if vigente is not None and buscada in {normalizar(s) for s in vigente.orden}:
            return nombre
    return None


def tramo(anterior: str, nueva: str, escalas: dict[str, Escala], fecha: date,
          margen: int = 2) -> list[str] | None:
    """Los símbolos de la escala vigente en `fecha` que contiene las dos notas, de mejor a peor, desde
    `margen` escalones por encima de la mejor hasta `margen` por debajo de la peor; `None` si ninguna escala
    las tiene a las dos."""
    buscadas = normalizar(anterior), normalizar(nueva)
    for escala in escalas.values():
        vigente = next((v for v in escala.versiones if v.rige(fecha)), None)
        orden = [normalizar(s) for s in vigente.orden] if vigente else []
        if all(b in orden for b in buscadas):
            i, j = sorted(orden.index(b) for b in buscadas)
            return vigente.orden[max(i - margen, 0):j + margen + 1]
    return None
