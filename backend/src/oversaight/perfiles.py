"""Perfiles por calificadora (`config/sistema/perfiles/*.yaml`): dónde mirar y cómo leer cada variante.

Un perfil dice cómo reconocer su calificadora (`deteccion`) y trae una lista ordenada de variantes de diseño
(portada, anexo, integral). Cada variante tiene todo lo que las reglas necesitan: qué tablas mirar, las regex
de período, escala, nota, fecha, emisor y tipo de informe, cómo se leen la perspectiva, la acción y el
instrumento, y los alias de fila que no están en el catálogo. Las regex viven acá y no en el código, y se
comprueban al cargar: compilan y traen los grupos con nombre que se les piden. Lo común entre variantes se
comparte con anclas de YAML.
"""
import re
from collections.abc import Sequence
from typing import Annotated

import yaml
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, PrivateAttr, field_validator

from oversaight import catalog, rutas
from oversaight.numbers import fold
from oversaight.schema import (
    Agency,
    Currency,
    CurrencyScope,
    InstrumentType,
    MetricId,
    Outlook,
    RatingAction,
    Scale,
)


def _compilar(patron: object) -> object:
    return re.compile(patron, re.IGNORECASE) if isinstance(patron, str) else patron


def _grupos(obligatorios: set[str], permitidos: set[str]) -> AfterValidator:
    """Validador: la regex trae los grupos `obligatorios` y ninguno fuera de `permitidos`."""
    def validar(patron: re.Pattern) -> re.Pattern:
        """Comprueba los grupos con nombre de la regex."""
        grupos = set(patron.groupindex)
        if not obligatorios <= grupos or not grupos <= permitidos:
            raise ValueError(f"la regex {patron.pattern!r} tiene los grupos {sorted(grupos)}; "
                             f"pide {sorted(obligatorios)} y admite {sorted(permitidos)}")
        return patron
    return AfterValidator(validar)


Patron = Annotated[re.Pattern, BeforeValidator(_compilar)]


class _Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Zona(_Estricto):
    """Una tabla que mirar: regex sobre su contexto (textos previos y encabezado) y, si se dice, páginas. Con
    `encabezado`, solo sobre el encabezado y fuera de la portada (página 1)."""

    contexto: Patron
    paginas: list[int] | None = None
    encabezado: bool = False


class Instrumento(_Estricto):
    """Rótulo impreso de un instrumento → tipo, moneda y escalas contra las que se comprueba su nota."""

    patron: Patron
    instrument_type: InstrumentType
    currency_scope: CurrencyScope = "unspecified"
    escalas: list[str] = []


class Columnas(_Estricto):
    """Encabezados de las columnas de una tabla de calificaciones."""

    perspectiva: Patron | None = None
    anterior: Patron | None = None


class Variante(_Estricto):
    """Un diseño de informe de la calificadora, con todo lo que las reglas leen en él."""

    nombre: str
    detectar: Patron
    tablas: list[Zona] = []
    periodo: list[Annotated[Patron, _grupos(set(), {"mes", "anio", "meses", "movil", "trimestre"})]] = []
    cierre: Annotated[Patron, _grupos({"mes"}, {"mes"})] | None = None
    ejercicio: Patron | None = None  # encabezado entero que, por convención, es un ejercicio de 12 meses
    escala: list[Annotated[Patron, _grupos(set(), {"escala", "moneda", "base"})]] = []
    escalas_texto: dict[str, Scale] = {}
    monedas: dict[str, Currency] = {}
    nota: Annotated[Patron, _grupos({"nota"}, {"nota", "perspectiva"})]
    columnas: Columnas = Columnas()
    anteriores: Patron | None = None
    perspectivas: dict[str, Outlook]
    acciones: dict[RatingAction, Patron] = {}
    instrumentos: list[Instrumento]
    emisor: Annotated[Patron, _grupos({"emisor"}, {"emisor"})]
    fecha: list[Annotated[Patron, _grupos({"mes", "anio"}, {"dia", "mes", "anio"})]]
    tipo_informe: Annotated[Patron, _grupos({"tipo"}, {"tipo"})] | None = None
    alias: dict[MetricId, list[str]] = {}
    _indice: dict[str, tuple[str, str]] = PrivateAttr()
    _perspectiva: re.Pattern = PrivateAttr()

    @field_validator("escalas_texto", "monedas", "perspectivas")
    @classmethod
    def _claves_normalizadas(cls, mapa: dict) -> dict:
        return {fold(clave): valor for clave, valor in mapa.items()}

    def model_post_init(self, _contexto: object) -> None:
        """Arma el índice de alias (falla si un alias es de dos métricas) y la regex de perspectivas."""
        self._indice = catalog.indice(self.alias)
        claves = sorted(self.perspectivas, key=len, reverse=True)
        self._perspectiva = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, claves)) + r")(?!\w)")

    def reconocer(self, rotulo: str) -> catalog.Reconocido | None:
        """La métrica de un rótulo de fila, con los alias del catálogo y los de esta variante."""
        return catalog.reconocer(rotulo, self._indice)

    def perspectiva(self, texto: str) -> Outlook | None:
        """La perspectiva que nombra el texto («Estable», «EST», «En evolución»), o `None`."""
        encontrada = self._perspectiva.search(fold(texto)) if self.perspectivas else None
        return self.perspectivas[encontrada.group(0)] if encontrada else None

    def instrumento(self, texto: str) -> tuple[re.Match, Instrumento] | None:
        """El primer instrumento del perfil que aparece en el texto, con su coincidencia."""
        for instrumento in self.instrumentos:
            if coincidencia := instrumento.patron.search(texto):
                return coincidencia, instrumento
        return None


class Perfil(_Estricto):
    """Una calificadora: cómo se la reconoce y sus variantes de diseño, en el orden en que se prueban."""

    nombre: str
    agencia: Agency
    deteccion: list[Patron]
    variantes: list[Variante]


def cargar() -> tuple[Perfil, ...]:
    """Los perfiles del sistema, validados, en orden de nombre de archivo."""
    archivos = sorted(rutas.config_perfiles().glob("*.yaml"))
    return tuple(Perfil.model_validate({"nombre": a.stem, **yaml.safe_load(a.read_text(encoding="utf-8"))})
                 for a in archivos)


def comprobar_escalas(perfiles: Sequence[Perfil], escalas: set[str]) -> None:
    """Falla si algún instrumento de un perfil nombra una escala que no está en `escalas`."""
    faltan = {e for p in perfiles for v in p.variantes for i in v.instrumentos for e in i.escalas} - escalas
    if faltan:
        raise ValueError(f"escalas de los perfiles que no están en escalas.yaml: {sorted(faltan)}")


def detectar(perfiles: Sequence[Perfil], textos: Sequence[str]) -> Perfil | None:
    """El perfil con más coincidencias de `deteccion` en los textos; sin coincidencias, `None`."""
    cuentas = [(sum(len(p.findall(t)) for p in perfil.deteccion for t in textos), perfil)
               for perfil in perfiles]
    maximo = max((n for n, _ in cuentas), default=0)
    return next((perfil for n, perfil in cuentas if n == maximo), None) if maximo else None


def variante_de(perfiles: Sequence[Perfil], perfil: str | None, nombre: str | None) -> Variante | None:
    """La variante `nombre` del perfil `perfil` (los nombres que deja la extracción), o `None`."""
    return next((v for p in perfiles if p.nombre == perfil for v in p.variantes if v.nombre == nombre), None)
