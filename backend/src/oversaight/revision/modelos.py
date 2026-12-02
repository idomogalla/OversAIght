"""Contratos Pydantic de entrada y salida para las acciones y consultas HITL."""
import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from oversaight import schema
from oversaight.base.escribir import cuit_valido
from oversaight.numbers import formatear_decimal, parse_value

AccionRevision = Literal["confirmar", "corregir", "no_esta"]
TipoDatoRevision = Literal["informe", "metrica", "nota", "factor"]
CAMPO_DEL_NULL = {"metrica": "valor", "nota": "nota", "factor": "enunciado"}
_CIERRE = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")


def _limpiar_opcional(valor: Any) -> Any:
    return (valor.strip() or None) if isinstance(valor, str) else valor


TextoOpcional = Annotated[str | None, BeforeValidator(_limpiar_opcional)]


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _exigir_algun_campo(modelo: BaseModel) -> None:
    if not modelo.model_fields_set:
        raise ValueError("indicá al menos un campo para corregir")


class _ConEvidenciaOpcional(_Estricto):
    """Evidencia opcional aportada por la persona al corregir un dato."""
    pagina: int | None = Field(default=None, ge=1)
    cita: TextoOpcional = Field(default=None, min_length=3, max_length=400)


class CorreccionMetrica(_ConEvidenciaOpcional):
    """Campos editables de una métrica en revisión humana."""
    valor: Decimal | None = Field(default=None, allow_inf_nan=False)
    valor_literal: TextoOpcional = Field(default=None, min_length=1)
    escala: schema.Scale | None = None
    moneda: schema.Currency | None = None
    fecha_cierre: TextoOpcional = None
    meses: int | None = Field(default=None, ge=1, le=12)
    tipo_periodo: schema.PeriodType | None = None
    base_monetaria: TextoOpcional = Field(default=None, min_length=1)
    periodo_original: TextoOpcional = Field(default=None, min_length=1)

    @field_validator("fecha_cierre")
    @classmethod
    def _cierre_valido(cls, cierre: str | None) -> str | None:
        if cierre is not None and not _CIERRE.fullmatch(cierre):
            raise ValueError("fecha_cierre debe tener formato YYYY-MM")
        return cierre

    @model_validator(mode="after")
    def _coherencia(self) -> "CorreccionMetrica":
        if self.valor_literal is not None:
            leido = parse_value(self.valor_literal)
            if leido.missing:
                raise ValueError("un literal ausente no respalda un valor")
            if self.valor is None and leido.value is None:
                raise ValueError("valor_literal no es un número legible en convención argentina")
            if self.valor is None:
                self.valor = leido.value
        elif self.valor is not None and "valor_literal" not in self.model_fields_set:
            self.valor_literal = formatear_decimal(self.valor)
        if self.tipo_periodo == "ltm" and self.meses is not None and self.meses != 12:
            raise ValueError("un período ltm debe durar 12 meses")
        _exigir_algun_campo(self)
        return self

    def validar_tipo(self, tipo: schema.ValueKind) -> None:
        """Verifica que no se asigne escala monetaria a porcentajes ni múltiplos."""
        if tipo != "currency" and self.escala is not None:
            raise ValueError("escala solo aplica a métricas monetarias (kind=currency)")

    def como_json(self) -> dict[str, Any]:
        """Serializa los campos corregidos guardando `valor` como texto Decimal canónico."""
        datos = self.model_dump(exclude_unset=True)
        if datos.get("valor") is not None:
            datos["valor"] = str(datos["valor"])
        return datos


class CorreccionNota(_ConEvidenciaOpcional):
    """Campos editables de una calificación en revisión humana."""
    nota: TextoOpcional = Field(default=None, min_length=1)
    instrumento: TextoOpcional = Field(default=None, min_length=1)
    tipo_instrumento: schema.InstrumentType | None = None
    alcance_moneda: schema.CurrencyScope | None = None
    perspectiva: schema.Outlook | None = None
    rating_watch: Literal["positiva", "negativa", "en_desarrollo"] | None = None
    accion: schema.RatingAction | None = None

    @model_validator(mode="after")
    def _algun_campo(self) -> "CorreccionNota":
        _exigir_algun_campo(self)
        return self


class CorreccionFactor(_ConEvidenciaOpcional):
    """Campos editables de un factor cualitativo en revisión humana."""
    tipo: schema.FactorKind | None = None
    categoria: schema.FactorCategory | None = None
    polaridad: schema.Polarity | None = None
    enunciado: TextoOpcional = Field(default=None, min_length=5, max_length=300)

    @model_validator(mode="after")
    def _algun_campo(self) -> "CorreccionFactor":
        _exigir_algun_campo(self)
        return self


class ResolucionInforme(_Estricto):
    """Campos para resolver un informe pendiente: CUIT y fecha van al catálogo; la razón social, a
    `emisor`."""
    cuit: TextoOpcional = None
    fecha_publicacion: TextoOpcional = None
    nombre_impreso: TextoOpcional = Field(default=None, min_length=1)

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
        if not self.model_dump(exclude_none=True):
            raise ValueError("indicá al menos un campo para corregir")
        return self


CorreccionPayload = CorreccionMetrica | CorreccionNota | CorreccionFactor | ResolucionInforme
_CORRECCIONES = {"informe": ResolucionInforme, "metrica": CorreccionMetrica,
                 "nota": CorreccionNota, "factor": CorreccionFactor}


class SolicitudRevision(_Estricto):
    """Pedido validado de una acción humana sobre un dato (por su UUID, `dato_id`) o sobre el informe."""
    doc_id: str = Field(min_length=1)
    tipo_dato: TipoDatoRevision
    dato_id: str | None = None  # el UUID del dato; `None` en el informe
    version_vista: int | None = Field(default=None, ge=1)
    conflicto_visto: dict[str, int] | None = None  # UUID y versión de cada alternativa que vio el tercero
    cabecera_vista: tuple[str, str | None, str | None, str | None] | None = None
    accion: AccionRevision
    revisor: str = Field(min_length=1, max_length=120)
    correccion: CorreccionPayload | None = None
    duracion_seg: int | None = Field(default=None, ge=0)
    notas: str | None = Field(default=None, max_length=1000)

    @field_validator("correccion", mode="before")
    @classmethod
    def _por_tipo(cls, valor: Any, info: ValidationInfo) -> Any:
        modelo = _CORRECCIONES.get(info.data.get("tipo_dato"))
        return modelo.model_validate(valor) if modelo and isinstance(valor, dict) else valor

    @field_validator("revisor")
    @classmethod
    def _limpiar_revisor(cls, texto: str) -> str:
        limpio = texto.strip()
        if not limpio:
            raise ValueError("indicá el nombre del revisor")
        if limpio.casefold() == "calculadora":
            raise ValueError("«calculadora» está reservado para los recálculos de derivados")
        return limpio

    @model_validator(mode="after")
    def _validar_accion(self) -> "SolicitudRevision":
        if (self.tipo_dato == "informe") != (self.dato_id is None):
            raise ValueError("un dato se revisa por su dato_id; el informe, sin dato_id")
        dato_visto = self.version_vista is not None or self.conflicto_visto is not None
        if (dato_visto and self.tipo_dato == "informe"
                or self.cabecera_vista is not None and self.tipo_dato != "informe"):
            raise ValueError("indicá la versión del dato o la cabecera del informe que revisaste")
        if self.tipo_dato == "informe" and self.accion == "no_esta":
            raise ValueError("un informe se confirma o se corrige")
        if (self.accion == "corregir") != (self.correccion is not None):
            raise ValueError("solo corregir lleva campos de corrección, y los lleva siempre")
        esperado = _CORRECCIONES[self.tipo_dato]
        if self.correccion is not None and not isinstance(self.correccion, esperado):
            raise ValueError(f"correccion no corresponde al tipo_dato {self.tipo_dato}")
        return self


class ResultadoRevision(_Estricto):
    """La revisión guardada: la versión nueva del dato (`None` en el informe)."""
    doc_id: str
    tipo_dato: TipoDatoRevision
    dato_id: str | None
    accion: AccionRevision
    version: int | None
    revisado_en: str


class FiltroInformes(_Estricto):
    """Filtros para listar los informes extraídos; `pendiente`: sus datos esperan con `informe_pendiente`."""
    estado: Literal["pendiente", "aprobado"] | None = None
    doc_id: str | None = None
    calificadora: str | None = None
    cuit: str | None = None
    senal: str | None = None
    limite: int | None = Field(default=None, ge=1)
    offset: int = Field(default=0, ge=0)


class FiltroPendientes(_Estricto):
    """Filtros para la bandeja de datos (`v_bandeja`)."""
    doc_id: str | None = None
    tipo_dato: Literal["metrica", "nota", "factor"] | None = None
    motivo: str | None = None
    senal: str | None = None
    calificadora: str | None = None
    cuit: str | None = None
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
    """Filtros de emisor y calificadora para las alertas del monitoreo y los eventos observables."""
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
