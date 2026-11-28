"""Empareja lo extraído de un informe con lo anotado y clasifica cada dato.

Cada `Dato` es un emparejamiento (`acierto`, `valor`, `escala`, `periodo`), un anotado sin extraer
(`faltante`) o un extraído sin anotación (`inexistente`, `duplicado`). Una métrica en USD es `no_puntuada`. Lo
que cae fuera del alcance o sobre una celda `NA` no deja dato.

- **Métricas:** clave (indicador, cierre, meses, tipo). Primero la clave exacta; después, lo que quedó sin
  clave se busca entre las celdas libres del mismo indicador con el mismo valor: es un error de período, uno.
  El valor coincide dentro de media unidad del último decimal anotado; la escala cuenta solo en los montos.
- **Notas:** el par exige el mismo tipo y un ámbito compatible (`unspecified` va con cualquiera). Se arma de
  forma voraz por puntaje: parecido de las palabras del instrumento, más la nota igual y el ámbito exacto.
- **Datos del informe:** emisor y tipo sin mayúsculas ni acentos; calificadora y fecha, iguales.
"""
import re
from dataclasses import dataclass
from decimal import Decimal

from oversaight.escalas import normalizar
from oversaight.evaluacion.dataset import DATOS, Celda, Clave, Informe, Nota, en_alcance
from oversaight.numbers import fold, parse_value

_PLEGADOS = {"issuer_name", "report_type"}


@dataclass(frozen=True)
class Dato:
    """Un dato puntuado: variable, tipo de resultado, estado de revisión de lo extraído y período."""

    doc_id: str
    variable: str
    tipo: str
    estado: str | None = None
    periodo: str | None = None
    ambito_exacto: bool | None = None

    @property
    def anotado(self) -> bool:
        """Si cuenta en el denominador de «encontrados bien»."""
        return self.tipo in {"acierto", "valor", "escala", "periodo", "faltante"}

    @property
    def extraido(self) -> bool:
        """Si cuenta en el denominador de «correctos»."""
        return self.tipo not in {"faltante", "no_puntuada"}


def _estado(dato: dict) -> str:
    return (dato.get("revision") or {}).get("estado", "automatico")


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
    """Las métricas con valor, dentro del alcance y fuera de celdas `NA`; las de USD, como `no_puntuada`.

    Una métrica sin valor (`null`) no es una extracción: la celda anotada queda como faltante.
    """
    alcance, puntuables, afuera = informe.alcance_metricas, [], []
    for metrica in metricas:
        fuera = alcance is not None and metrica["metric"] not in alcance
        if fuera or metrica["value"] is None or _clave(metrica) in informe.sin_dato:
            continue
        if metrica["currency"] == "USD":
            afuera.append(Dato(informe.doc_id, metrica["metric"], "no_puntuada", _estado(metrica)))
        else:
            puntuables.append(metrica)
    return puntuables, afuera


def metricas(informe: Informe, extraidas: list[dict]) -> list[Dato]:
    """Las métricas extraídas contra las celdas anotadas del informe."""
    puntuables, datos = _puntuables(informe, extraidas)
    libres = {celda.clave: celda for celda in informe.celdas}
    vistas, sin_clave = set(), []
    for metrica in puntuables:
        clave, estado = _clave(metrica), _estado(metrica)
        if clave in vistas:
            datos.append(Dato(informe.doc_id, clave[0], "duplicado", estado, _periodo(clave)))
        elif clave in libres:
            datos.append(Dato(informe.doc_id, clave[0], _por_clave(metrica, libres.pop(clave)), estado,
                              _periodo(clave)))
        else:
            sin_clave.append(metrica)
        vistas.add(clave)
    for metrica in sin_clave:
        clave = _clave(metrica)
        mismas = (c for c in libres.values() if c.clave[0] == clave[0] and _mismo_valor(metrica, c))
        celda = next(mismas, None)
        if celda is not None:
            del libres[celda.clave]
        datos.append(Dato(informe.doc_id, clave[0], "periodo" if celda else "inexistente", _estado(metrica),
                          _periodo(clave)))
    datos += [Dato(informe.doc_id, clave[0], "faltante", periodo=_periodo(clave)) for clave in libres]
    return datos


def _palabras(texto: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", fold(texto or "")))


def _compatibles(nota: dict, anotada: Nota) -> bool:
    ambitos = {nota["currency_scope"], anotada.ambito}
    return nota["instrument_type"] == anotada.tipo and ("unspecified" in ambitos or len(ambitos) == 1)


def _puntaje(nota: dict, anotada: Nota) -> float:
    extraidas, anotadas = _palabras(nota["instrument"]), _palabras(anotada.instrumento)
    parecido = len(extraidas & anotadas) / len(extraidas | anotadas) if extraidas | anotadas else 0.0
    misma_nota = normalizar(nota["rating"]) == normalizar(anotada.nota)
    return parecido + 0.5 * misma_nota + 0.3 * (nota["currency_scope"] == anotada.ambito)


def _sin_duplicados(doc_id: str, notas: list[dict]) -> tuple[list[dict], list[Dato]]:
    vistas, unicas, duplicadas = set(), [], []
    for nota in notas:
        clave = (fold(nota["instrument"] or ""), nota["instrument_type"], nota["currency_scope"],
                 normalizar(nota["rating"]))
        if clave in vistas:
            duplicadas.append(Dato(doc_id, "notas", "duplicado", _estado(nota)))
        else:
            unicas.append(nota)
        vistas.add(clave)
    return unicas, duplicadas


def notas(informe: Informe, extraidas: list[dict]) -> list[Dato]:
    """Las notas extraídas contra las anotadas del informe."""
    en_el_alcance = [n for n in extraidas
                     if en_alcance(informe.alcance_notas, n["instrument_type"], n["currency_scope"])]
    unicas, datos = _sin_duplicados(informe.doc_id, en_el_alcance)
    pares = sorted(((-_puntaje(n, a), i, j) for i, n in enumerate(unicas) for j, a in enumerate(informe.notas)
                    if _compatibles(n, a)))
    libres_e, libres_a = set(range(len(unicas))), set(range(len(informe.notas)))
    for _, i, j in pares:
        if i in libres_e and j in libres_a:
            libres_e.remove(i)
            libres_a.remove(j)
            nota, anotada = unicas[i], informe.notas[j]
            tipo = "acierto" if normalizar(nota["rating"]) == normalizar(anotada.nota) else "valor"
            datos.append(Dato(informe.doc_id, "notas", tipo, _estado(nota),
                              ambito_exacto=nota["currency_scope"] == anotada.ambito))
    datos += [Dato(informe.doc_id, "notas", "inexistente", _estado(unicas[i])) for i in sorted(libres_e)]
    datos += [Dato(informe.doc_id, "notas", "faltante") for _ in libres_a]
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
            datos.append(Dato(informe.doc_id, campo, tipo, _estado(reporte)))
    return datos


def informe(anotado: Informe, extraccion: dict | None) -> list[Dato]:
    """Todos los datos puntuados de un informe; sin extracción, todo lo anotado es faltante."""
    extraccion = extraccion or {}
    return (metricas(anotado, extraccion.get("metrics", [])) + notas(anotado, extraccion.get("ratings", []))
            + datos_informe(anotado, extraccion.get("report")))
