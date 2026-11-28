"""Contratos Pydantic de entrada y salida para las acciones y consultas HITL."""
import re
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from oversaight.base.escribir import cuit_valido
from oversaight.numbers import parse_value
from oversaight.schema import (
    Currency,
    CurrencyScope,
    FactorCategory,
    FactorKind,
    InstrumentType,
    Outlook,
    PeriodType,
    Polarity,
    RatingAction,
    Scale,
    ValueKind,
)

AccionRevision = Literal["confirmar", "corregir", "no_esta", "resolver_duplicado"]
TipoDatoRevision = Literal["informe", "metrica", "nota", "factor"]
_CIERRE = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")

def _exigir_algun_campo(modelo: BaseModel) -> None:
    if not modelo.model_dump(exclude_none=True):
        raise ValueError("indicá al menos un campo para corregir")

class CorreccionMetrica(_Estricto):
    """Campos editables de una métrica en revisión humana."""
    valor: Decimal | None = Field(default=None, allow_inf_nan=False)
    valor_literal: str | None = Field(default=None, min_length=1)
    escala: Scale | None = None
    moneda: Currency | None = None
    fecha_cierre: str | None = None
    meses: int | None = Field(default=None, ge=1, le=12)
    tipo_periodo: PeriodType | None = None
    base_monetaria: str | None = Field(default=None, min_length=1)
    periodo_original: str | None = Field(default=None, min_length=1)

    @field_validator("fecha_cierre")
    @classmethod
    def _cierre_valido(cls, cierre: str | None) -> str | None:
        if cierre is not None and not _CIERRE.fullmatch(cierre):
            raise ValueError("fecha_cierre debe tener formato YYYY-MM")
        return cierre

    @model_validator(mode="after")
    def _coherencia(self) -> "CorreccionMetrica":
        if self.valor is None and self.valor_literal is not None:
            leido = parse_value(self.valor_literal)
            if leido.value is None:
                raise ValueError("valor_literal no es un número legible en convención argentina")
            self.valor = leido.value
        if self.tipo_periodo == "ltm" and self.meses is not None and self.meses != 12:
            raise ValueError("un período ltm debe durar 12 meses")
        _exigir_algun_campo(self)
        return self

    def validar_tipo(self, tipo: ValueKind) -> None:
        """Verifica que no se asigne escala monetaria a porcentajes ni múltiplos."""
        if tipo != "currency" and self.escala is not None:
            raise ValueError("escala solo aplica a métricas monetarias (kind=currency)")

    def como_json(self) -> dict[str, Any]:
        """Serializa los campos corregidos guardando `valor` como texto Decimal canónico."""
        datos = self.model_dump(exclude_none=True)
        if "valor" in datos:
            datos["valor"] = str(datos["valor"])
        return datos


class CorreccionNota(_Estricto):
    """Campos editables de una calificación en revisión humana."""

    nota: str | None = Field(default=None, min_length=1)
    instrumento: str | None = Field(default=None, min_length=1)
    tipo_instrumento: InstrumentType | None = None
    alcance_moneda: CurrencyScope | None = None
    perspectiva: Outlook | None = None
    rating_watch: Literal["positiva", "negativa", "en_desarrollo"] | None = None
    accion: RatingAction | None = None

    @model_validator(mode="after")
    def _algun_campo(self) -> "CorreccionNota":
        _exigir_algun_campo(self)
        return self


class CorreccionFactor(_Estricto):
    """Campos editables de un factor cualitativo en revisión humana."""

    tipo: FactorKind | None = None
    categoria: FactorCategory | None = None
    polaridad: Polarity | None = None
    enunciado: str | None = Field(default=None, min_length=5, max_length=300)

    @model_validator(mode="after")
    def _algun_campo(self) -> "CorreccionFactor":
        _exigir_algun_campo(self)
        return self


class ResolucionInforme(_Estricto):
    """Campos para resolver un informe pendiente por CUIT, fecha o emisor."""

    cuit: str | None = None
    fecha_publicacion: str | None = None
    nombre_impreso: str | None = Field(default=None, min_length=1)

    @field_validator("cuit")
    @classmethod
    def _validar_cuit(cls, cuit: str | None) -> str | None:
        if cuit is not None and not cuit_valido(cuit):
            raise ValueError("cuit inválido: debe tener 11 dígitos y dígito verificador válido")
        return cuit

    @field_validator("fecha_publicacion")
    @classmethod
    def _validar_fecha(cls, fecha: str | None) -> str | None:
        if fecha is None:
            return None
        if not _FECHA.fullmatch(fecha):
            raise ValueError("fecha_publicacion debe ser YYYY-MM-DD")
        date.fromisoformat(fecha)
        return fecha

    @model_validator(mode="after")
    def _algun_campo(self) -> "ResolucionInforme":
        _exigir_algun_campo(self)
        return self


CorreccionPayload = CorreccionMetrica | CorreccionNota | CorreccionFactor | ResolucionInforme


class SolicitudRevision(_Estricto):
    """Pedido validado de una acción humana sobre un informe o dato."""

    doc_id: str = Field(min_length=1)
    clave: str = Field(min_length=1)
    tipo_dato: TipoDatoRevision
    accion: AccionRevision
    revisor: str = Field(min_length=1, max_length=120)
    correccion: CorreccionPayload | None = None
    duracion_seg: int | None = Field(default=None, ge=0)
    notas: str | None = Field(default=None, max_length=1000)

    @field_validator("revisor")
    @classmethod
    def _limpiar_revisor(cls, texto: str) -> str:
        limpio = texto.strip()
        if not limpio:
            raise ValueError("indicá el nombre del revisor")
        return limpio

    @model_validator(mode="after")
    def _validar_accion(self) -> "SolicitudRevision":
        requiere = self.accion in ("corregir", "resolver_duplicado")
        if requiere and self.correccion is None:
            raise ValueError(f"la acción {self.accion} requiere campos de corrección")
        if not requiere and self.correccion is not None:
            raise ValueError(f"la acción {self.accion} no admite campos de corrección")
        esperado = {
            "informe": ResolucionInforme,
            "metrica": CorreccionMetrica,
            "nota": CorreccionNota,
            "factor": CorreccionFactor,
        }[self.tipo_dato]
        if self.correccion is not None and not isinstance(self.correccion, esperado):
            raise ValueError(f"correccion no corresponde al tipo_dato {self.tipo_dato}")
        return self


class ResultadoRevision(_Estricto):
    """Confirmación de una revisión persistida en SQLite."""

    id: int
    doc_id: str
    clave: str
    tipo_dato: TipoDatoRevision
    accion: AccionRevision
    revisado_en: str
    sincronizado_decision: bool


class FiltroInformes(_Estricto):
    """Filtros para listar informes del corpus desde `v_hitl_informe`."""
    estado_efectivo: str | None = None
    calificadora: str | None = None
    cuit: str | None = None
    senal: str | None = None
    solo_conflictos: bool = False
    limite: int | None = Field(default=None, ge=1)
    offset: int = Field(default=0, ge=0)

class FiltroPendientes(_Estricto):
    """Filtros para la bandeja de ítems pendientes, duplicados y conflictos."""
    doc_id: str | None = None
    tipo_dato: Literal["metrica", "nota", "factor"] | None = None
    senal: str | None = None
    calificadora: str | None = None
    cuit: str | None = None
    solo_sin_resolver: bool = True
    solo_conflictos: bool = False
    limite: int | None = Field(default=None, ge=1)
    offset: int = Field(default=0, ge=0)


class ConsultaTextoInforme(_Estricto):
    """Parámetros de lectura o búsqueda FTS5 acotada a un informe."""
    doc_id: str = Field(min_length=1)
    texto: str = ""
    pagina: int | None = Field(default=None, ge=1)
    categoria: str | None = None
    incluir_texto_fijo: bool = True
    limite: int = Field(default=30, ge=1, le=200)


class FiltroAlertas(_Estricto):
    """Filtros para consultar alertas D12 y eventos de monitoreo."""
    cuit: str | None = None
    calificadora: str | None = None


class AlertaResumen(_Estricto):
    """Registro uniforme de alertas (D12) o eventos de monitoreo observables."""
    doc_id: str
    cuit: str | None
    calificadora: str | None
    fecha_publicacion: str | None
    tipo: str
    severidad: str
    titulo: str
    detalle: str
    origen: str
