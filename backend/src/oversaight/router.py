"""Router determinístico y gate de autonomía ganada por grupo y versión.

El router aprueba solo la lectura limpia de las reglas: todo dato que tocó el LLM va a revisión (`llm` o
`llm_agotado`), igual que una métrica no derivada sin cierre de período (`duda_router`). La autonomía por
grupo está desactivada (`autonomia.yaml`, `activa: false`): `decidir` no consulta grupos, y el gate, las
bajas y la vigilancia quedan en el código sin uso; para reactivarlos hay que adaptarlos al esquema de la
migración 17.
"""
import hashlib
import math
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from oversaight import rutas
from oversaight.base import catalogo

DecisionRouter = Literal["aprobar", "revisar", "bloquear", "retirar"]
MotivoRouter = Literal["informe_pendiente", "bloqueado", "duplicado", "duda_router", "llm", "llm_agotado",
                       "repetido", "sin_propuesta", "conflicto_humano", "conflicto_resuelto"]

_SQL_GATE = """
SELECT grupo, version,
       COUNT(*) AS n,
       SUM(decision IN ('corregir', 'no_esta')) AS errores
FROM (
    SELECT doc_id, clave, grupo, version, decision
    FROM decision d
    WHERE d.ronda = 1
      AND d.id = (
        SELECT MAX(x.id) FROM decision x
        WHERE x.doc_id = d.doc_id AND x.clave = d.clave AND x.version IS d.version AND x.ronda = 1
    )
      AND d.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND d.grupo IS NOT NULL AND d.version IS NOT NULL
      AND d.motivo IN ('candidato_en_calibracion', 'auditoria_azar')
      AND d.decision IN ('confirmar', 'corregir', 'no_esta')
)
GROUP BY grupo, version
"""

_SQL_COBERTURA = """
SELECT grupo, version,
       SUM(COALESCE(cerrado_candidato, 0) = 1) AS candidatos,
       COUNT(*) AS total
FROM pendiente
WHERE doc_id NOT IN (SELECT value FROM json_each(:holdout))
  AND tipo_dato != 'informe'
  AND grupo IS NOT NULL AND version IS NOT NULL
GROUP BY grupo, version
"""

_SQL_BAJAS = "SELECT grupo, version, fecha FROM autonomia_baja ORDER BY fecha, id"


class LineaBase(BaseModel):
    """Indicadores sin etiquetas medidos al soltar un grupo a `autonomous` (D03b)."""

    model_config = ConfigDict(extra="forbid")

    pedidos_grupo: float | None = Field(default=None, ge=0.0, le=1.0)
    cerrados_candidatos: float | None = Field(default=None, ge=0.0, le=1.0)
    difiere_reglas_llm: float | None = Field(default=None, ge=0.0, le=1.0)
    lecturas_no_unanimes: float | None = Field(default=None, ge=0.0, le=1.0)
    llm_agotado: float | None = Field(default=None, ge=0.0, le=1.0)


class ConfigGrupo(BaseModel):
    """Estado de autonomía declarado en `autonomia.yaml` para un grupo."""

    model_config = ConfigDict(extra="forbid")

    modo: Literal["calibration", "autonomous"] = "calibration"
    version: str | None = None
    fecha: str | None = None
    n: int | None = Field(default=None, ge=0)
    errores: int | None = Field(default=None, ge=0)
    cota: float | None = Field(default=None, ge=0.0, le=1.0)
    cobertura: float | None = Field(default=None, ge=0.0, le=1.0)
    linea_base: LineaBase | None = None


class ConfigAutonomia(BaseModel):
    """Parámetros globales del router y lista de grupos habilitados."""

    model_config = ConfigDict(extra="forbid")

    activa: bool = False  # autonomía por grupo: desactivada desde la migración 17
    semilla: str = "oversaight-router-v1"
    tasa_auditoria: float = Field(default=0.05, ge=0.0, le=1.0)
    tope_error: float = Field(default=0.02, ge=0.0, le=1.0)
    minimo_etiquetas: int = Field(default=150, ge=1)
    factor_banda: float = Field(default=2.0, gt=1.0)
    minimo_datos_corrida: int = Field(default=30, ge=1)
    ventana_auditoria: int = Field(default=150, ge=1)
    grupos: dict[str, ConfigGrupo] = Field(default_factory=dict)


@dataclass(frozen=True)
class EntradaDato:
    """Lo comprobable de un dato para rutearlo (sin ground truth)."""

    doc_id: str
    clave: str
    tipo_dato: str
    metodo: str | None
    origen_llm: str | None  # `null` o `incidencia` si el LLM lo tocó
    pendiente_extraccion: bool
    incompleto: bool
    duplicado: bool
    incidencias_severidad: tuple[str, ...]
    sin_cierre: bool = False  # una métrica no derivada sin `period_end`


@dataclass(frozen=True)
class EntradaNull:
    """Pedido `null` de un dato entero sin dato en el contrato (`null_confirmado` o `llm_agotado`)."""

    clave: str
    tipo: str
    tipo_dato: str
    campo: str
    marca: Literal["null_confirmado", "llm_agotado"]
    propuesta_id: int | None = None


@dataclass(frozen=True)
class ResultadoRouter:
    """Decisión del router y su motivo (`None` cuando aprueba)."""

    decision: DecisionRouter
    motivo: MotivoRouter | None


@dataclass(frozen=True)
class EstadoGate:
    """Resumen de etiquetas y cota de error de un par `(grupo, version)` para `autonomia`."""

    grupo: str
    version: str
    modo: str
    n: int
    errores: int
    cobertura: float | None
    cota: float | None
    habilitado: bool


def cargar_config() -> ConfigAutonomia:
    """Carga `autonomia.yaml`; si falta, todos los grupos quedan en `calibration`."""
    archivo = rutas.config_autonomia()
    if not archivo.is_file():
        return ConfigAutonomia()
    datos = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
    return ConfigAutonomia.model_validate(datos)


def nombre_grupo(calificadora: str | None, tipo_dato: str, origen_llm: str | None) -> str:
    """Clave canónica de grupo: `calificadora · tipo_dato · origen|regla`."""
    return f"{calificadora or '—'} · {tipo_dato} · {origen_llm or 'regla'}"


def version_dato(
    version_llm: str | None, perfil_hash: str | None, modelo_respondio: str | None,
) -> str | None:
    """Versión compuesta del dato del LLM (`propuesta_llm.version|perfil ...|respondio ...`)."""
    if not version_llm:
        return None
    return f"{version_llm}|perfil {perfil_hash or '-'}|respondio {modelo_respondio or '-'}"


def sorteado(semilla: str, doc_id: str, clave: str, tasa: float) -> bool:
    """Sorteo determinístico reproducible por SHA-256 de `(semilla, doc_id, clave)`."""
    if tasa <= 0.0:
        return False
    if tasa >= 1.0:
        return True
    digest = hashlib.sha256(f"{semilla}\x1f{doc_id}\x1f{clave}".encode()).digest()
    fraccion = int.from_bytes(digest[:8], "big") / (1 << 64)
    return fraccion < tasa


def instante(texto: str) -> datetime:
    """Fecha ISO como hora local sin zona, la de `autonomia_baja.fecha` y `decision.revisado_en`; una fecha
    sin hora es su 00:00."""
    dt = datetime.fromisoformat(texto)
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def baja_vigente(fecha_yaml: str | None, fecha_baja: str | None) -> bool:
    """Verdadero si hay una bajada registrada y la fecha del yaml no es posterior a ella."""
    if not fecha_baja:
        return False
    if not fecha_yaml:
        return True
    return instante(fecha_yaml) <= instante(fecha_baja)


def faltantes_linea_base(cfg: ConfigGrupo) -> list[str]:
    """Indicadores de `linea_base` que faltan en el yaml: sin los cinco, la alarma B no puede vigilar el
    grupo y no queda suelto (D03b)."""
    return [campo for campo in LineaBase.model_fields
            if cfg.linea_base is None or getattr(cfg.linea_base, campo) is None]


def fechas_baja(conexion: sqlite3.Connection) -> dict[tuple[str, str], str]:
    """`(grupo, version) -> fecha` de la última bajada de `autonomia_baja` (D03b), para `decidir`; `{}` en
    una base anterior a la versión 12."""
    if conexion.execute("PRAGMA user_version").fetchone()[0] < 12:
        return {}
    return {(grupo, version): fecha for grupo, version, fecha in conexion.execute(_SQL_BAJAS)}


def _es_autonomo_vigente(
    grupo: str, version: str | None, config: ConfigAutonomia,
    bajas: Mapping[tuple[str, str], str] | None = None,
) -> bool:
    cfg = config.grupos.get(grupo)
    if (
        cfg is None
        or cfg.modo != "autonomous"
        or not version
        or version.endswith("|respondio -")
        or cfg.version != version
        or faltantes_linea_base(cfg)
    ):
        return False
    return not baja_vigente(cfg.fecha, (bajas or {}).get((grupo, version)))


def decidir(entrada: EntradaDato, estado_informe: str) -> ResultadoRouter:
    """La tabla de decisión en orden estricto: aprueba solo la lectura limpia de las reglas."""
    if estado_informe != "aprobado":
        return ResultadoRouter("revisar", "informe_pendiente")
    if "bloquea" in entrada.incidencias_severidad:
        return ResultadoRouter("bloquear", "bloqueado")
    if entrada.duplicado:
        return ResultadoRouter("revisar", "duplicado")
    if entrada.origen_llm is not None or entrada.metodo == "llm":
        return ResultadoRouter("revisar", "llm")
    if (entrada.metodo != "regla" or entrada.pendiente_extraccion or entrada.incompleto or entrada.sin_cierre
            or entrada.incidencias_severidad):
        return ResultadoRouter("revisar", "duda_router")
    return ResultadoRouter("aprobar", None)


def decidir_null(entrada: EntradaNull) -> ResultadoRouter:
    """Un `null` que tocó el LLM va siempre a revisión: `llm_agotado`, o `llm` si lo confirmó."""
    return ResultadoRouter("revisar", "llm" if entrada.marca == "null_confirmado" else "llm_agotado")


def _binomial_cdf(n: int, k: int, p: float) -> float:
    """Probabilidad acumulada P(X <= k) para X ~ Binomial(n, p), en log-espacio."""
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0
    log_p, log_q, log_n = math.log(p), math.log1p(-p), math.lgamma(n + 1)
    return sum(
        math.exp(log_n - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * log_p + (n - i) * log_q)
        for i in range(k + 1)
    )


def cota_error(n: int, errores: int, alfa: float = 0.05) -> float | None:
    """Cota superior unilateral Clopper-Pearson al `1 - alfa` (95 % por defecto)."""
    if n <= 0:
        return None
    if errores >= n:
        return 1.0
    if errores <= 0:
        return 1.0 - alfa ** (1.0 / n)
    bajo, alto = 0.0, 1.0
    for _ in range(64):
        medio = (bajo + alto) / 2.0
        if _binomial_cdf(n, errores, medio) > alfa:
            bajo = medio
        else:
            alto = medio
    return alto


def habilita(n: int, errores: int, tope: float = 0.02, minimo: int = 150) -> bool:
    """Verdadero si `n >= minimo` y la cota superior al 95 % es <= `tope`."""
    cota = cota_error(n, errores)
    return n >= minimo and cota is not None and cota <= tope



def _armar_estado(
    clave: tuple[str, str],
    etiquetas: dict[tuple[str, str], tuple[int, int]],
    coberturas: dict[tuple[str, str], tuple[int, int]],
    config: ConfigAutonomia,
) -> EstadoGate:
    grupo, version = clave
    n, errores = etiquetas.get(clave, (0, 0))
    cfg = config.grupos.get(grupo)
    autonomo = cfg is not None and cfg.modo == "autonomous" and cfg.version == version
    modo = "autonomous" if autonomo else "calibration"
    if autonomo:
        cobertura = cfg.cobertura
    else:
        cands, tot = coberturas.get(clave, (0, 0))
        cobertura = (cands / tot) if tot else None
    cota = cota_error(n, errores)
    return EstadoGate(
        grupo=grupo,
        version=version,
        modo=modo,
        n=n,
        errores=errores,
        cobertura=cobertura,
        cota=cota,
        habilitado=habilita(n, errores, config.tope_error, config.minimo_etiquetas),
    )


def gate_desde_base(
    conexion: sqlite3.Connection,
    config: ConfigAutonomia | None = None,
) -> list[EstadoGate]:
    """Calcula el estado del gate por `(grupo, version)` desde `decision` y `pendiente` (sin `holdout`)."""
    if conexion.execute("PRAGMA user_version").fetchone()[0] < 14:
        raise ValueError("la base es anterior a la versión 14: corré `oversaight extraer` o `cargar`")
    cfg = config or cargar_config()
    params = {"holdout": catalogo.ocultos_json(conexion)}
    etiquetas = {
        (r["grupo"], r["version"]): (r["n"], r["errores"] or 0)
        for r in conexion.execute(_SQL_GATE, params)
    }
    coberturas = {
        (r["grupo"], r["version"]): (r["candidatos"] or 0, r["total"])
        for r in conexion.execute(_SQL_COBERTURA, params)
    }
    claves = set(etiquetas) | set(coberturas) | {
        (g, cg.version) for g, cg in cfg.grupos.items() if cg.version
    }
    return [_armar_estado(clave, etiquetas, coberturas, cfg) for clave in sorted(claves)]
