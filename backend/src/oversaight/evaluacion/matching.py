"""Empareja lo extraído de un informe con lo anotado y clasifica cada dato.

Cada `Dato` es un emparejamiento (`acierto`, `valor`, `escala`, `periodo`), un anotado sin extraer
(`faltante`) o un extraído sin anotación (`inexistente`, `duplicado`). Una métrica en USD es `no_puntuada`. Lo
que cae sobre una celda `NA` no deja dato. En factores, varias citas pueden caer en el mismo factor anotado:
cada una es `respaldado` (cuenta como correcta) y el factor, una vez, `encontrado` (cuenta como encontrado
bien).

- **Métricas:** clave (indicador, cierre, meses, tipo). Primero la clave exacta; después, lo que quedó sin
  clave se busca entre las celdas libres del mismo indicador con el mismo valor: es un error de período, uno.
  El valor coincide dentro de media unidad del último decimal anotado; la escala cuenta solo en los montos.
  `anualizado` se puntúa sobre las celdas `PARCIAL` acertadas.
- **Atributos** (de celda, de nota o de factor): con valor anotado, `acierto`, `valor` o `faltante` (`null`);
  vacío en el ground truth y con valor extraído, `inexistente`; vacío en los dos, no deja dato.
- **Datos del informe:** emisor y tipo sin mayúsculas ni acentos; calificadora y fecha, iguales.
- Las notas están en `evaluacion.notas` y los factores en `evaluacion.factores`.
"""
from dataclasses import dataclass, replace
from decimal import Decimal

from oversaight.base import claves
from oversaight.evaluacion.dataset import DATOS, Celda, Clave, Informe
from oversaight.numbers import fold, parse_value

_PLEGADOS = {"issuer_name", "report_type"}


ORIGEN = "_origen_pedido"  # lo pone `evaluar` desde `completado/<doc_id>.json`: no es del contrato
COMPLETADA = "_clave_completada"  # ídem: un dato con incidencia al que el LLM le completó la clave
CONFIANZA = "_confianza"  # ídem: señales y cerrado_candidato desde `confianza/<doc_id>.json`


@dataclass(frozen=True)
class Procedencia:
    """De dónde sale un dato extraído: su estado de revisión, su método, procedencia LLM y confianza."""

    estado: str
    metodo: str | None = None
    origen: str | None = None
    completada: bool = False  # con incidencia, y el LLM le completó la clave
    clave: str | None = None
    senales: tuple[str, ...] = ()
    cerrado_candidato: bool | None = None


@dataclass(frozen=True)
class Dato:
    """Un dato puntuado: variable, tipo de resultado, procedencia de lo extraído y período."""

    doc_id: str
    variable: str
    tipo: str
    de: Procedencia | None = None
    periodo: str | None = None
    ambito_exacto: bool | None = None

    @property
    def estado(self) -> str | None:
        """El estado de revisión de lo extraído; `None` en un faltante."""
        return self.de and self.de.estado

    @property
    def metodo(self) -> str | None:
        """El método de lo extraído (`regla`, `llm`); `None` en un faltante o si no lo dice."""
        return self.de and self.de.metodo

    @property
    def origen(self) -> str | None:
        """El origen del pedido al LLM de lo extraído; `None` si el LLM no lo tocó."""
        return self.de and self.de.origen

    @property
    def completada(self) -> bool:
        """Si es un dato con incidencia al que el LLM le completó la clave."""
        return bool(self.de and self.de.completada)

    @property
    def clave(self) -> str | None:
        """La clave estable del ítem extraído cuando hay contexto de confianza."""
        return self.de and self.de.clave

    @property
    def senales(self) -> tuple[str, ...]:
        """Las señales de confianza que disparó el ítem extraído."""
        return self.de.senales if self.de is not None else ()

    @property
    def cerrado_candidato(self) -> bool | None:
        """Si el ítem es candidato a cerrarse solo según D02; `None` sin reporte de confianza."""
        return self.de and self.de.cerrado_candidato

    @property
    def anotado(self) -> bool:
        """Si cuenta en el denominador de «encontrados bien»."""
        return self.tipo in {"acierto", "valor", "escala", "periodo", "faltante", "encontrado"}

    @property
    def extraido(self) -> bool:
        """Si cuenta en el denominador de «correctos»."""
        return self.tipo not in {"faltante", "no_puntuada", "encontrado"}

    @property
    def encontrado(self) -> bool:
        """Si cuenta en el numerador de «encontrados bien»."""
        return self.tipo in {"acierto", "encontrado"}

    @property
    def correcto(self) -> bool:
        """Si cuenta en el numerador de «correctos»."""
        return self.tipo in {"acierto", "respaldado"}


def atributo(doc_id: str, variable: str, esperado: object, extraido: object,
             revision: Procedencia | None) -> list[Dato]:
    """El veredicto de un atributo de un dato ya emparejado; sin valor en ninguno de los dos, ninguno."""
    if esperado is None and extraido is None:
        return []
    if esperado is None:
        tipo = "inexistente"
    elif extraido is None:
        tipo = "faltante"
    else:
        tipo = "acierto" if esperado == extraido else "valor"
    return [Dato(doc_id, variable, tipo, None if extraido is None else revision)]


def procedencia(dato: dict, clave: str | None = None) -> Procedencia:
    """El `revision.estado` de un dato extraído, método, origen, clave y señales de confianza."""
    estado = (dato.get("revision") or {}).get("estado", "automatico")
    conf = dato.get(CONFIANZA) or {}
    return Procedencia(
        estado,
        dato.get("metodo_extraccion"),
        dato.get(ORIGEN),
        dato.get(COMPLETADA, False),
        clave or conf.get("clave"),
        tuple(conf.get("senales") or ()),
        conf.get("cerrado_candidato"),
    )


def _clave(metrica: dict) -> Clave:
    return metrica["metric"], metrica["period_end"], metrica["period_months"], metrica["period_type"]


def _periodo(clave: Clave) -> str:
    return f"{clave[1]} {clave[2]}m {clave[3]}"


def _mismo_valor(metrica: dict, celda: Celda) -> bool:
    if parse_value(metrica["value_raw"]).qualifier != celda.cota:
        return False
    tolerancia = Decimal(5) * Decimal(10) ** -(celda.decimales + 1)
    return abs(Decimal(metrica["value"]) - celda.valor) <= tolerancia


def _por_clave(metrica: dict, celda: Celda) -> str:
    if not _mismo_valor(metrica, celda):
        return "valor"
    return "escala" if metrica["kind"] == "currency" and metrica["scale"] != celda.escala else "acierto"


def _puntuables(informe: Informe, metricas: list[dict]) -> tuple[list[dict], list[Dato]]:
    """Las métricas con valor y fuera de celdas `NA`; las de USD, como `no_puntuada`.

    Una métrica sin valor (`null`) no es una extracción: la celda anotada queda como faltante.
    """
    puntuables, afuera = [], []
    for metrica in metricas:
        if metrica.get("origin") == "derived":
            continue
        if metrica["value"] is None or _clave(metrica) in informe.sin_dato:
            continue
        if metrica["currency"] == "USD":
            rev = procedencia(metrica, claves.clave_dict("metrica", metrica))
            afuera.append(Dato(informe.doc_id, metrica["metric"], "no_puntuada", rev))
        else:
            puntuables.append(metrica)
    return puntuables, afuera


def _emparejada(doc_id: str, metrica: dict, celda: Celda) -> list[Dato]:
    """El veredicto de una métrica con la clave de una celda anotada y, si acierta en un `PARCIAL`, el de
    `anualizado`."""
    tipo, revision = _por_clave(metrica, celda), procedencia(metrica, claves.clave_dict("metrica", metrica))
    datos = [Dato(doc_id, celda.clave[0], tipo, revision, _periodo(celda.clave))]
    if tipo == "acierto" and celda.clave[3] == "interim":
        datos += atributo(doc_id, "anualizado", celda.anualizado, metrica.get("anualizado"), revision)
    return datos


def metricas(informe: Informe, extraidas: list[dict]) -> list[Dato]:
    """Las métricas extraídas contra las celdas anotadas del informe."""
    puntuables, datos = _puntuables(informe, extraidas)
    libres = {celda.clave: celda for celda in informe.celdas}
    vistas, sin_clave = set(), []
    for metrica in puntuables:
        clave = _clave(metrica)
        rev = procedencia(metrica, claves.clave_dict("metrica", metrica))
        if clave in vistas:
            datos.append(Dato(informe.doc_id, clave[0], "duplicado", rev, _periodo(clave)))
        elif clave in libres:
            datos += _emparejada(informe.doc_id, metrica, libres.pop(clave))
        else:
            sin_clave.append(metrica)
        vistas.add(clave)
    for metrica in sin_clave:
        clave = _clave(metrica)
        mismas = (c for c in libres.values() if c.clave[0] == clave[0] and _mismo_valor(metrica, c))
        celda = next(mismas, None)
        if celda is not None:
            del libres[celda.clave]
        tipo = "periodo" if celda else "inexistente"
        rev = procedencia(metrica, claves.clave_dict("metrica", metrica))
        datos.append(Dato(informe.doc_id, clave[0], tipo, rev, _periodo(clave)))
    datos += [Dato(informe.doc_id, clave[0], "faltante", periodo=_periodo(clave)) for clave in libres]
    return datos


def _igual(campo: str, extraido: str, anotado: str) -> bool:
    return fold(extraido) == fold(anotado) if campo in _PLEGADOS else extraido == anotado


def datos_informe(informe: Informe, reporte: dict | None) -> list[Dato]:
    """Emisor, calificadora, fecha y tipo del informe contra lo anotado; `null` es faltante."""
    datos = []
    for campo in DATOS:
        if campo not in informe.datos:
            continue
        extraido = (reporte or {}).get(campo)
        if extraido is None:
            datos.append(Dato(informe.doc_id, campo, "faltante"))
        else:
            tipo = "acierto" if _igual(campo, extraido, informe.datos[campo]) else "valor"
            origen = (reporte.get(ORIGEN) or {}).get(campo)  # el LLM completa campos sueltos del informe
            rev = replace(procedencia(reporte, f"report.{campo}"), origen=origen)
            datos.append(Dato(informe.doc_id, campo, tipo, rev))
    return datos


