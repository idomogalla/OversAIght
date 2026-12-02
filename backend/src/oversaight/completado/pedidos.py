"""Qué se le pide al LLM de un informe: los `null` de las reglas y, a ciegas, lo que leyeron con una
incidencia.

- **`null`** (origen `null`): una métrica que no está en una tabla ubicada (fragmento: la tabla) o que la
  tabla da como «-» o «n.a.» (la fila); emisor y fecha no leídos (la primera página); ninguna nota leída
  (el texto de la categoría `calificaciones`); y acción `not_stated`, perspectiva o nota anterior `null` de
  una nota leída sin incidencia (el texto de `calificaciones`, todas las del informe en una llamada).
- **Con incidencia** (origen `incidencia`): un dato `pendiente` o con `clave_repetida`, con su tabla o el
  texto de `calificaciones`. El pedido nombra el campo y el período tal como figura (en una nota, solo su tipo
  y alcance), nunca el valor ni el instrumento que leyeron las reglas. Si las reglas leyeron la nota fuera de
  esa sección (en Moody's, la tabla de la portada o un párrafo de los fundamentos), el fragmento suma el
  bloque donde la leyeron, entero. Sin la sección, va ese bloque o, si no se encuentra, el texto de su cita.

Un informe sin extracción (sin perfil o sin datos del informe) no genera pedidos, ni una variante sin
tablas genera pedidos de métricas: no hay de dónde. La **huella** de un pedido es el hash de su tipo, campo,
período y fragmento: con la misma huella y la misma versión, la respuesta guardada sirve y no se paga dos
veces.

La página de una cita sale del documento, no del pedido: si el fragmento es una tabla (unida a su
continuación, si las reglas la unieron), es la de la fila donde está la cita (`Pedido.pagina_de`).
"""
import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from typing import Literal

from oversaight import seccionado, secciones
from oversaight.base import claves
from oversaight.completado import factores
from oversaight.documento import Documento, Item
from oversaight.extraccion import ubicar
from oversaight.extraccion.crudos import Nulo, Resultado
from oversaight.extraccion.tablas import fragmento as texto_tabla
from oversaight.numbers import plano, token
from oversaight.schema import MetricObservation, RatingObservation, ReportExtraction

VERIFICADA, NULL_CONFIRMADO, AGOTADO = "llm_propuesta_verificada", "null_confirmado", "llm_agotado"
MARCAS = (VERIFICADA, NULL_CONFIRMADO, AGOTADO)  # las marcas de resultado de un pedido
TOPE_FRAGMENTO = 8000  # caracteres del texto de una sección; una tabla va entera
_INFORME = ("report.issuer_name", "report.report_date")


@dataclass(frozen=True)
class Pedido:
    """Un dato que se le pide al LLM. `ruta` y `clave_dato` (dónde está y la clave natural del dato de las
    reglas) son internos: no van en el pedido."""

    clave: str
    origen: Literal["null", "incidencia"]
    tipo: Literal["metricas", "notas", "atributos", "informe", "factores"]
    campo: str
    periodo: str | None
    fragmento: str
    pagina: int | None
    bloque_ref: str | None
    ruta: str | None = None
    clave_dato: str | None = None
    descripcion: str | None = None  # qué nota se pide, sin lo que se le pregunta
    nota_reglas: str | None = None  # la nota que leyeron las reglas: interna, nunca va al LLM
    items: tuple[Item, ...] = ()  # ítems de la entrada de factores: internos, para ubicar cada cita
    filas: tuple[tuple[str, int | None], ...] = ()  # si el fragmento es una tabla, cada fila y su página

    @property
    def huella(self) -> str:
        """Hash de lo que ve el LLM de este pedido."""
        partes = [self.tipo, self.campo, self.periodo or "", self.descripcion or "", self.fragmento]
        texto = "\x1f".join(partes)
        return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]

    def pagina_de(self, cita: str, valor: str | None = None) -> int | None:
        """La página de una cita del fragmento: en una tabla, la de la última fila de su primera aparición que
        tiene el valor (si abarca varias filas, la del valor aunque la cita siga en la página siguiente); sin
        valor o si ninguna fila lo tiene, la de la fila donde termina. Si no, o sin página, la del pedido."""
        buscada = plano(cita)
        inicio = plano("\n".join(texto for texto, _ in self.filas)).find(buscada) if buscada else -1
        if inicio < 0:
            return self.pagina
        fin, previas, abarcadas = inicio + len(buscada), [], []
        for texto, pagina in self.filas:
            previas.append(texto)
            largo = len(plano("\n".join(previas)))
            if largo > inicio:
                abarcadas.append((texto, pagina))
            if largo >= fin:
                con_valor = [p for t, p in abarcadas if valor and token(valor, t)]
                elegida = con_valor[-1] if con_valor else pagina
                return elegida if elegida is not None else self.pagina
        return self.pagina


def _pendiente(dato: MetricObservation | RatingObservation) -> bool:
    return dato.revision is not None and dato.revision.estado == "pendiente"


def _repetidas(datos: list, clave) -> set[int]:
    """Las posiciones de los datos cuya clave natural se repite con otro contenido (`clave_repetida`)."""
    grupos = defaultdict(list)
    for posicion, dato in enumerate(datos):
        grupos[clave(dato)].append(posicion)
    return {p for posiciones in grupos.values()
            if len({claves.contenido(datos[p]) for p in posiciones}) > 1 for p in posiciones}


def _citas(nota: RatingObservation) -> str:
    return "\n".join(evidencia.quote for evidencia in nota.evidence)


def _descripcion(nota: RatingObservation, incidencia: bool) -> str:
    """Una nota con incidencia, solo por tipo y alcance (a ciegas), sin nombrar lo que las reglas no
    determinaron (tipo vacío, alcance `unspecified`): si no, el LLM busca una nota de alcance «unspecified» y
    en Moody's, que siempre dice la moneda, no hay ninguna. La de atributos, también por instrumento y nota,
    que no se preguntan."""
    if incidencia:
        partes = [f"tipo {nota.instrument_type}" if nota.instrument_type else "",
                  f"alcance {nota.currency_scope}" if nota.currency_scope != "unspecified" else ""]
        return ", ".join(p for p in partes if p) or "cualquier tipo y alcance"
    descripcion = f"tipo {nota.instrument_type}, alcance {nota.currency_scope}"
    return f"{descripcion}, instrumento «{nota.instrument or ''}», nota «{nota.rating}»"


def _metricas_null(nulos: list[Nulo]) -> list[Pedido]:
    return [Pedido("", "null", "metricas", n.campo, n.periodo, n.fragmento, n.pagina, n.bloque_ref)
            for n in nulos if n.campo.startswith("metrics.") and n.fragmento]


def _portada(documento: Documento) -> tuple[str, str] | None:
    items = [item for item in documento.items if item.pagina == 1 and item.capa == "body"]
    return ("\n".join(i.texto for i in items)[:TOPE_FRAGMENTO], items[0].bloque_ref) if items else None


def _calificaciones(documento: Documento, agencia: str) -> tuple[str, str, int | None] | None:
    categorias = seccionado.categorias(documento, secciones.cargar(), agencia)
    items = [i for i in documento.items if i.capa == "body" and categorias.de(i.orden) == "calificaciones"]
    if not items:
        return None
    return "\n".join(i.texto for i in items)[:TOPE_FRAGMENTO], items[0].bloque_ref, items[0].pagina


def _sin_fragmento(nulos: list[Nulo], documento: Documento, seccion: tuple | None) -> list[Pedido]:
    """Emisor y fecha con la primera página; las notas, con el texto de `calificaciones`."""
    pedidos, campos = [], [n.campo for n in nulos]
    portada = _portada(documento) if set(_INFORME) & set(campos) else None
    if portada:
        pedidos += [Pedido("", "null", "informe", c, None, portada[0], 1, portada[1])
                    for c in _INFORME if c in campos]
    if seccion and "ratings" in campos:
        pedidos.append(Pedido("", "null", "notas", "ratings", None, seccion[0], seccion[2], seccion[1]))
    return pedidos


def _tabla(documento: Documento, bloque_ref: str | None, unidas: ubicar.Unidas = ()) -> str | None:
    """El texto de la tabla con ese `bloque_ref`; si las reglas la unieron con su continuación, de todas sus
    partes, como la leyeron."""
    ubicada = ubicar.de_ref(documento, bloque_ref, unidas)
    return texto_tabla(ubicada.tabla.filas) if ubicada else None


def _metricas_incidencia(extraccion: ReportExtraction, documento: Documento,
                         unidas: list[list[str]]) -> list[Pedido]:
    repetidas, pedidos = _repetidas(extraccion.metrics, claves.metrica), []
    for posicion, metrica in enumerate(extraccion.metrics):
        evidencia = metrica.evidence[0]
        tabla = _tabla(documento, evidencia.bloque_ref, unidas)
        if tabla and (_pendiente(metrica) or posicion in repetidas):
            pedidos.append(Pedido("", "incidencia", "metricas", f"metrics.{metrica.metric}",
                                  metrica.period_raw, tabla, evidencia.page, evidencia.bloque_ref,
                                  f"metrics[{posicion}]"))
    return pedidos


def _bloque(documento: Documento, bloque_ref: str | None) -> str | None:
    """El texto entero del bloque (tabla o ítem) con ese `bloque_ref`."""
    return _tabla(documento, bloque_ref) or next(
        (item.texto for item in documento.items if item.bloque_ref == bloque_ref), None)


def _fragmento(nota: RatingObservation, incidencia: bool, seccion: tuple | None, documento: Documento) -> str:
    """El texto de `calificaciones`. A una nota con incidencia se le suma el bloque de cada cita de las
    reglas que no está en él (en Moody's, la tabla de la portada queda en `administrativo`)."""
    texto = seccion[0] if seccion else ""
    faltan = [e for e in nota.evidence if plano(e.quote) not in plano(texto)] if incidencia else []
    if not faltan:
        return texto or _citas(nota)
    bloques = dict.fromkeys(_bloque(documento, e.bloque_ref) or e.quote for e in faltan)
    return "\n".join([texto, *bloques] if texto else bloques)


def _notas(extraccion: ReportExtraction, seccion: tuple | None, documento: Documento) -> list[Pedido]:
    """Las notas con incidencia, enteras; las demás, sus atributos que faltan."""
    repetidas, pedidos = _repetidas(extraccion.ratings, claves.nota), []
    for posicion, nota in enumerate(extraccion.ratings):
        incidencia = _pendiente(nota) or posicion in repetidas
        faltan = nota.action == "not_stated" or nota.outlook is None or nota.previous_rating is None
        if not incidencia and not faltan:
            continue
        evidencia, ruta = nota.evidence[0], f"ratings[{posicion}]"
        pedido = Pedido("", "incidencia" if incidencia else "null", "notas" if incidencia else "atributos",
                        "ratings", None, _fragmento(nota, incidencia, seccion, documento), evidencia.page,
                        evidencia.bloque_ref, ruta, claves.nota(nota), _descripcion(nota, incidencia),
                        nota.rating if incidencia else None)
        pedidos.append(pedido)
    return pedidos


def _numerar(pedidos: list[Pedido]) -> list[Pedido]:
    """La clave de cada pedido: origen, tipo, campo y período o nota, y su número si se repite."""
    vistos, numerados = Counter(), []
    for pedido in pedidos:
        partes = [pedido.origen, pedido.tipo, pedido.campo, pedido.periodo or "", pedido.clave_dato or ""]
        base = "|".join(partes)
        vistos[base] += 1
        numerados.append(replace(pedido, clave=base if vistos[base] == 1 else f"{base}#{vistos[base]}"))
    return numerados


def _factores(documento: Documento, agencia: str) -> list[Pedido]:
    """Un pedido por informe con las secciones `fundamentos` y `sensibilidad` enteras."""
    entrada = factores.entrada(documento, agencia)
    if entrada is None:
        return []
    fragmento, items = entrada
    return [Pedido("", "null", "factores", "factores", None, fragmento, items[0].pagina,
                   items[0].bloque_ref, items=items)]


def _con_filas(pedidos: list[Pedido], documento: Documento, unidas: ubicar.Unidas) -> list[Pedido]:
    """Cada pedido cuyo fragmento es su tabla entera, con el texto y la página de cada fila."""
    salida = []
    for pedido in pedidos:
        ubicada = ubicar.de_ref(documento, pedido.bloque_ref, unidas)
        if ubicada and texto_tabla(ubicada.tabla.filas) == pedido.fragmento:
            filas = tuple((texto_tabla((fila,)), pagina) for fila, pagina
                          in zip(ubicada.tabla.filas, ubicada.tabla.paginas_por_fila, strict=True))
            pedido = replace(pedido, filas=filas)
        salida.append(pedido)
    return salida


def armar(resultado: Resultado, documento: Documento) -> list[Pedido]:
    """Los pedidos de un informe, en orden de documento."""
    extraccion = resultado.extraccion
    if extraccion is None:
        return []
    agencia = extraccion.report.agency
    seccion = _calificaciones(documento, agencia)
    pedidos = (_metricas_null(resultado.nulos) + _sin_fragmento(resultado.nulos, documento, seccion)
               + _metricas_incidencia(extraccion, documento, resultado.unidas)
               + _notas(extraccion, seccion, documento) + _factores(documento, agencia))
    return _numerar(_con_filas(pedidos, documento, resultado.unidas))


def grupos(pedidos: list[Pedido]) -> list[list[Pedido]]:
    """Los pedidos que van en la misma llamada: mismo tipo, origen y fragmento."""
    juntos: dict[tuple, list[Pedido]] = {}
    for pedido in pedidos:
        clave = (pedido.tipo, pedido.origen, pedido.fragmento)
        juntos.setdefault(clave, []).append(pedido)
    return list(juntos.values())
