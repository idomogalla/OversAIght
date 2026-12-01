"""Las reglas sobre Docling de punta a punta: ubicar, leer y construir, para un informe.

1. **Ubicar** (`ubicar.py`): el perfil de la calificadora y su variante de diseño, y las tablas que esta dice.
2. **Leer** (`tablas.py`, `notas.py`, `campos.py`): registros crudos con su procedencia y los hechos de la
   lectura.
3. **Construir** (`construir.py`): cada registro entra al contrato con sus señales; solo lo que el contrato no
   puede representar queda pendiente con su error.

Lo que la regla no encuentra queda `null` y se lista con el fragmento donde se buscó: cada métrica del
catálogo que no tiene fila en ninguna tabla ubicada (una entrada por tabla, con su fragmento) y cada celda con
un dato ausente; si la variante espera tablas y no se ubicó ninguna, cada métrica sin fragmento; y el emisor,
la fecha o las notas que no salieron. Sin emisor la extracción se arma igual, marcada `informe_sin_emisor`;
sin ningún dato del informe (ni emisor, ni fecha, ni tipo) no hay evidencia para el informe y la extracción
queda `null`, con sus notas y métricas en los registros.
"""
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date

from oversaight import perfiles as perfiles_
from oversaight import seccionado, secciones
from oversaight.catalog import METRIC_IDS
from oversaight.documento import Documento
from oversaight.escalas import Escala
from oversaight.extraccion import campos, construir, notas, tablas, ubicar
from oversaight.extraccion.crudos import CampoLeido, Crudo, Nulo, Registro, Resultado
from oversaight.perfiles import Perfil, Variante
from oversaight.schema import ReportExtraction
from oversaight.seccionado import Categorias

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Leido:
    ubicadas: list[ubicar.Ubicada]
    lecturas: list[tablas.Lectura]
    campos: list[CampoLeido]
    notas: list


def _registrar[T](crudos: Sequence[Crudo], fabricar: Callable[[Crudo], T], prefijo: str,
                  registros: list[Registro]) -> list[T]:
    """Construye cada crudo; anota su registro (con la ruta del dato o el error) y devuelve lo construido."""
    construidos: list[T] = []
    for crudo in crudos:
        objeto, error = construir.intentar(lambda crudo=crudo: fabricar(crudo))
        if objeto is None:
            registros.append(Registro(crudo=crudo, estado="pendiente", error=error))
        else:
            ruta = f"{prefijo}[{len(construidos)}]"
            registros.append(Registro(crudo=crudo, estado="construido", ruta=ruta))
            construidos.append(objeto)
    return construidos


def _informe(leido: _Leido, perfil: Perfil, registros: list[Registro]):
    """El `ReportInfo`, o `None`; cada dato del informe queda como registro con el mismo estado."""
    report, error = construir.intentar(lambda: construir.informe(leido.campos, perfil.agencia))
    for campo in leido.campos:
        registros.append(Registro(crudo=campo, estado="construido", ruta=f"report.{campo.campo}") if report
                         else Registro(crudo=campo, estado="pendiente", error=error))
    return report


def _nulos(variante: Variante, leido: _Leido) -> list[Nulo]:
    nulos = [nulo for lectura in leido.lecturas for nulo in lectura.ausentes]
    encontradas = {metric for lectura in leido.lecturas for metric in lectura.encontradas}
    for ubicada in leido.ubicadas:
        tabla = ubicada.tabla
        texto = tablas.fragmento(tabla.filas)
        nulos += [Nulo(campo=f"metrics.{m}", fragmento=texto, bloque_ref=tabla.bloque_ref,
                       pagina=tabla.pagina)
                  for m in METRIC_IDS if m not in encontradas]
    if variante.tablas and not leido.ubicadas:
        nulos += [Nulo(campo=f"metrics.{m}") for m in METRIC_IDS]
    hallados = {campo.campo for campo in leido.campos}
    nulos += [Nulo(campo=f"report.{c}") for c in ("issuer_name", "report_date") if c not in hallados]
    return nulos + ([Nulo(campo="ratings")] if not leido.notas else [])


def _leer(documento: Documento, variante: Variante, categorias: Categorias) -> _Leido:
    ubicadas = ubicar.tablas(documento, variante, categorias)
    return _Leido(ubicadas, [tablas.leer(u, variante) for u in ubicadas], campos.leer(variante, documento),
                  notas.leer(variante, documento, categorias))


def _construir(perfil: Perfil, variante: Variante, leido: _Leido, escalas: dict[str, Escala]) -> Resultado:
    registros: list[Registro] = []
    fecha = next((date.fromisoformat(c.valor) for c in leido.campos if c.campo == "report_date"), None)
    report = _informe(leido, perfil, registros)
    ratings = _registrar(leido.notas, lambda n: construir.nota(n, fecha, escalas), "ratings", registros)
    celdas = [celda for lectura in leido.lecturas for celda in lectura.celdas]
    metrics = _registrar(celdas, construir.metrica, "metrics", registros)
    extraccion = ReportExtraction(report=report, ratings=ratings, metrics=metrics) if report else None
    descartadas = sum(lectura.descartadas for lectura in leido.lecturas)
    return Resultado(perfil=perfil.nombre, variante=variante.nombre, extraccion=extraccion,
                     registros=registros, nulos=_nulos(variante, leido), celdas_descartadas=descartadas,
                     unidas=[list(u.partes) for u in leido.ubicadas if u.partes])


def extraer(documento: Documento, perfiles: Sequence[Perfil], escalas: dict[str, Escala]) -> Resultado:
    """Las reglas sobre un documento ingerido; sin perfil o variante, sale sin tabla ubicada y lo avisa."""
    perfil = perfiles_.detectar(perfiles, [item.texto for item in documento.items])
    variante = ubicar.variante(documento, perfil) if perfil else None
    if perfil is None or variante is None:
        nombre = perfil.nombre if perfil else None
        log.warning("Sin tabla ubicada: %s", f"ninguna variante de {nombre}" if perfil else "sin perfil")
        nulos = [Nulo(campo=f"metrics.{m}") for m in METRIC_IDS]
        nulos += [Nulo(campo="report"), Nulo(campo="ratings")]
        return Resultado(perfil=nombre, variante=None, extraccion=None, registros=[], nulos=nulos)
    categorias = seccionado.categorias(documento, secciones.cargar(), perfil.agencia)
    return _construir(perfil, variante, _leer(documento, variante, categorias), escalas)
