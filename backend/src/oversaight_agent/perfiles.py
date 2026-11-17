"""Perfiles por calificadora: detección, pistas para el LLM y escalas por objeto."""

import logging
import re
from functools import lru_cache
from pathlib import Path

import yaml

from oversaight_agent import rutas

CARPETA_PERFILES = rutas.CONFIG / "perfiles"
GENERICO = "GENERICO"
CALIFICADORAS = ("MOODYS_LOCAL_AR", "FIX_SCR", "UNTREF_ACR_UP")
_logger = logging.getLogger(__name__)


@lru_cache
def cargar(nombre: str, carpeta: Path = CARPETA_PERFILES) -> dict:
    """Carga el perfil y completa sus claves ausentes con valores vacíos."""
    perfil = yaml.safe_load((Path(carpeta) / f"{nombre}.yaml").read_text(encoding="utf-8")) or {}
    return {
        "nombre": nombre,
        "deteccion": perfil.get("deteccion") or [],
        "texto_para_llm": (perfil.get("texto_para_llm") or "").strip(),
        "escalas": perfil.get("escalas") or {},
    }


def _coincidencias(perfil: dict, texto: str) -> int:
    return sum(len(re.findall(patron, texto, flags=re.IGNORECASE)) for patron in perfil["deteccion"])


def detectar(texto: str, carpeta: Path = CARPETA_PERFILES) -> tuple[str | None, dict]:
    """Devuelve el identificador con más coincidencias y su perfil; sin coincidencias usa GENERICO.

    Los empates respetan el orden de CALIFICADORAS.
    """
    mejor, maximo = None, 0
    for calificadora in CALIFICADORAS:
        if not (Path(carpeta) / f"{calificadora}.yaml").exists():
            continue
        n = _coincidencias(cargar(calificadora, carpeta), texto)
        if n > maximo:
            mejor, maximo = calificadora, n
    if mejor is None:
        _logger.warning("Calificadora no reconocida; se usa el perfil GENERICO sin reglas ni escalas.")
    return mejor, cargar(mejor or GENERICO, carpeta)


def escala_de(calificadora: str | None, objeto: str, carpeta: Path = CARPETA_PERFILES) -> str | None:
    """Devuelve la clave de escalas para el objeto, o None si no está configurada."""
    if calificadora is None or not (Path(carpeta) / f"{calificadora}.yaml").exists():
        return None
    return cargar(calificadora, carpeta)["escalas"].get(objeto)
