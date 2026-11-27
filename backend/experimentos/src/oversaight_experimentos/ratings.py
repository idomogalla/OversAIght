"""Escalas versionadas desde configuración y cálculo determinístico de notches.

Las categorías de acciones se reconocen, pero no generan notches crediticios.
Las escalas sociales y verdes no generan notches crediticios: solo se comparan llamando a `comparar`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from oversaight_experimentos import rutas
from oversaight_experimentos.numbers import normalize_text

SIMBOLO_FUERA_DE_ESCALA = "SIMBOLO_FUERA_DE_ESCALA"
ESCALA_NO_CONFIGURADA = "ESCALA_NO_CONFIGURADA"
ESCALA_NO_VERIFICADA = "ESCALA_NO_VERIFICADA"
FECHA_FUERA_DE_VIGENCIA = "FECHA_FUERA_DE_VIGENCIA"
ESCALAS_NO_COMPARABLES = "ESCALAS_NO_COMPARABLES"

_ESCALAS = {
    "fix_lt": "FIX_SCR",
    "fix_st": "FIX_SCR_CP",
    "moodys_lt": "MOODYS_LOCAL_AR",
    "moodys_st": "MOODYS_LOCAL_AR_CP",
    "untref_bs": "UNTREF_ACR_UP_BS",
    "untref_bv": "UNTREF_ACR_UP_BV",
}


def load_escalas(path: Path | str | None = None) -> dict:
    """Lee la configuración sin depender del directorio de ejecución."""
    archivo = rutas.CONFIG / "escalas.yaml" if path is None else Path(path)
    return yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}


def normalizar_simbolo(simbolo: str) -> str:
    """Tolera espacios y mayúsculas como el intérprete original."""
    return re.sub(r"\s+", "", simbolo).upper()


def simbolo_en_texto(simbolo: str, texto: str) -> bool:
    """Reconoce un símbolo completo aunque el PDF separe sus caracteres."""
    cuerpo = r"\s*".join(re.escape(c) for c in normalizar_simbolo(simbolo))
    if not cuerpo:
        return False
    return bool(re.search(rf"(?<![A-Z0-9+\-]){cuerpo}(?![A-Z0-9+\-])",
                          normalize_text(texto), flags=re.IGNORECASE))


def _como_fecha(fecha: date | str) -> date:
    return fecha if isinstance(fecha, date) else date.fromisoformat(fecha)


def version_vigente(escala: str, fecha: date | str, escalas: dict | None = None) -> dict | None:
    """Selecciona la versión por fecha, con límites inclusivos y null abiertos."""
    escalas = load_escalas() if escalas is None else escalas
    fecha = _como_fecha(fecha)
    for version in escalas.get(escala, {}).get("versiones", []):
        vigencia = version.get("vigencia", {})
        desde, hasta = vigencia.get("desde"), vigencia.get("hasta")
        if ((desde is None or _como_fecha(desde) <= fecha)
                and (hasta is None or fecha <= _como_fecha(hasta))):
            return version
    return None


def _indice_en(simbolo: str, version: dict) -> int | None:
    orden = [normalizar_simbolo(s) for s in version["orden"]]
    simbolo = normalizar_simbolo(simbolo)
    return orden.index(simbolo) if simbolo in orden else None


def indice(simbolo: str, escala: str, fecha: date | str,
           escalas: dict | None = None) -> int | None:
    """Posición en la versión vigente (0 = mejor); None si no se determina."""
    version = version_vigente(escala, fecha, escalas)
    return None if version is None else _indice_en(simbolo, version)


def comparar(anterior: str, nuevo: str, escala: str,
             fecha_anterior: date | str, fecha_nuevo: date | str,
             escalas: dict | None = None) -> tuple[str, int | None, list[str]]:
    """Devuelve dirección, escalones (positivo = mejora) y motivos/advertencias."""
    escalas = load_escalas() if escalas is None else escalas
    if escala not in escalas:
        return "no_determinable", None, [ESCALA_NO_CONFIGURADA]
    advertencias: list[str] = []
    indices: list[int] = []
    for simbolo, fecha in ((anterior, fecha_anterior), (nuevo, fecha_nuevo)):
        version = version_vigente(escala, fecha, escalas)
        if version is None:
            advertencias.append(FECHA_FUERA_DE_VIGENCIA)
            continue
        if not version.get("verificado", False):
            advertencias.append(ESCALA_NO_VERIFICADA)
        idx = _indice_en(simbolo, version)
        if idx is None:
            advertencias.append(SIMBOLO_FUERA_DE_ESCALA)
        else:
            indices.append(idx)
    advertencias = list(dict.fromkeys(advertencias))
    if len(indices) != 2:
        return "no_determinable", None, advertencias
    escalones = indices[0] - indices[1]
    direccion = "upgrade" if escalones > 0 else "downgrade" if escalones < 0 else "sin_cambio"
    return direccion, escalones, advertencias


def _escala_crediticia(text: str) -> str | None:
    """Identifica la familia por sintaxis; la pertenencia se consulta en YAML."""
    compact = normalizar_simbolo(text)
    if compact.endswith("(ARG)"):
        return "fix_st" if re.fullmatch(r"A[123]\+?\(ARG\)", compact) else "fix_lt"
    if compact.endswith(".AR"):
        return "moodys_st" if compact.startswith("ML") else "moodys_lt"
    return None


@dataclass(frozen=True)
class ParsedRating:
    scale: str
    category: str
    index: int | None  # 0 = mejor; None si no hay índice vigente o no es crédito

    @property
    def key(self) -> str:
        return f"{self.scale}:{self.category}"


def parse_rating(text: str) -> ParsedRating | None:
    compact = normalizar_simbolo(text)
    m = re.fullmatch(r"(?:CATEGOR[IÍ]A)?([1-4])", compact)
    if m:
        return ParsedRating("equity", m.group(1), None)
    escalas = load_escalas()
    # Una sola fuente de pertenencia para todas las familias: el orden del YAML.
    # Los nombres cortos conservan la interfaz histórica del paquete.
    nombres = {nombre: clave for clave, nombre in _ESCALAS.items()}
    for nombre, configuracion in escalas.items():
        if any(_indice_en(text, v) is not None for v in configuracion.get("versiones", [])):
            clave = nombres.get(nombre, nombre)
            sufijo = normalizar_simbolo(configuracion.get("sufijo", ""))
            cat = compact.removesuffix(sufijo) if sufijo else compact
            if clave == "moodys_st":
                cat = "ML " + cat[2:]
            es_crediticia = clave in {"fix_lt", "fix_st", "moodys_lt", "moodys_st"}
            idx = indice(text, nombre, date.today(), escalas) if es_crediticia else None
            return ParsedRating(clave, cat, idx)
    return None


def notch_change(previous: str, new: str,
                 fecha_anterior: date | str | None = None, fecha_nuevo: date | str | None = None,
                 *, advertencias: list[str] | None = None) -> tuple[str, int] | None:
    """Cambio crediticio compatible con la interfaz original; motivos opcionales.

    Sin fechas se usa hoy; con una sola, se aplica a ambos símbolos. Los
    consumidores con fecha de informe deben proporcionarla explícitamente.
    """
    fecha_anterior = fecha_anterior or fecha_nuevo or date.today()
    fecha_nuevo = fecha_nuevo or fecha_anterior
    a, b = _escala_crediticia(previous), _escala_crediticia(new)
    if a is None or b is None or a != b:
        motivos = [SIMBOLO_FUERA_DE_ESCALA if a is None or b is None else ESCALAS_NO_COMPARABLES]
        if advertencias is not None:
            advertencias.extend(motivos)
        return None
    direccion, escalones, motivos = comparar(previous, new, _ESCALAS[a], fecha_anterior, fecha_nuevo)
    if advertencias is not None:
        advertencias.extend(motivos)
    if escalones is None or escalones == 0:
        return None
    return direccion, abs(escalones)


def normalize_rating(text: str) -> str:
    p = parse_rating(text)
    return p.key if p else normalizar_simbolo(text)
