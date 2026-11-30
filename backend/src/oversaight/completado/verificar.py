"""Verificación en Python de cada respuesta del LLM contra su fragmento, y su paso al contrato.

Una respuesta vale solo si su cita está literal en el fragmento y contiene el valor (o la nota). Se compara
sin mayúsculas, tildes ni separadores de celda: el texto tiene que estar, no parecerse. Lo que pasa sale en el
contrato con `metodo_extraccion="llm"` y `revision.estado="pendiente"`; la página y el bloque son los del
fragmento, nunca los que diga el LLM. Lo que no pasa queda con su motivo, que vuelve al LLM en el reintento.
"""
import re
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, ValidationError

from oversaight.catalog import POR_ID
from oversaight.completado.esquema import AtributosDe, DatosInforme, NotaPropuesta, ValorLeido
from oversaight.completado.pedidos import Pedido
from oversaight.numbers import fold, parse_value
from oversaight.schema import Evidence, MetricObservation, RatingObservation

TOPE_CITA = 400  # el del contrato (`Evidence.quote`)
TOPE_CITAS = 3  # de los atributos de una nota: acción, instrumento y perspectiva
_FECHA = re.compile(r"\d{4}-\d{2}-\d{2}")  # la del contrato (`ReportInfo.report_date`)


@dataclass(frozen=True)
class Item:
    """Una respuesta del LLM para un pedido: el dato verificado, o el motivo por el que no se verificó. Sin
    dato ni motivo, el LLM dijo que no está."""

    pedido: Pedido
    crudo: dict
    dato: object | None = None
    motivo: str | None = None


class NoVerificaError(ValueError):
    """La respuesta no se puede verificar contra el fragmento."""


def _plano(texto: str) -> str:
    return fold(texto.replace("|", " "))


def esta(texto: str, en: str) -> bool:
    """Si `texto` está literal en `en` (sin mayúsculas, tildes ni separadores de celda)."""
    return bool(texto.strip()) and _plano(texto) in _plano(en)


def token(texto: str, en: str) -> bool:
    """Si `texto` está en `en` como token entero: sin pegarse a otra letra, cifra, signo o paréntesis
    (`5.904` no está en `(5.904)`, `1` no está en `11,06x` ni `BBB` en `BBB+(arg)`)."""
    patron = rf"(?<![\w.,(+\-]){re.escape(_plano(texto))}(?![\w+\-)]|[.,]\d)"
    return bool(texto.strip()) and re.search(patron, _plano(en)) is not None


def _exigir(texto: str | None, en: str, que: str, donde: str, entero: bool = False) -> None:
    if texto is not None and not (token(texto, en) if entero else esta(texto, en)):
        raise NoVerificaError(f"{que} «{texto}» no está {'entero ' if entero else ''}en {donde}")


def _evidencia(pedido: Pedido, cita: str, **extra: str | None) -> dict:
    _exigir(cita, pedido.fragmento, "la cita", "el fragmento")
    if len(cita) > TOPE_CITA:
        raise NoVerificaError(f"la cita tiene más de {TOPE_CITA} caracteres: acortala")
    evidencia = {"page": pedido.pagina, "quote": cita, "bloque_ref": pedido.bloque_ref, **extra}
    _contrato(Evidence, evidencia)  # los atributos y los datos del informe no pasan por otro modelo
    return evidencia


def _contrato[M: BaseModel](modelo: type[M], datos: dict) -> M:
    try:
        return modelo.model_validate(datos)
    except ValidationError as error:
        campos = ", ".join(".".join(map(str, e["loc"])) for e in error.errors())
        raise NoVerificaError(f"la respuesta no cumple el contrato en {campos}") from None


def _metrica(pedido: Pedido, valor: ValorLeido) -> MetricObservation:
    periodo = pedido.periodo or valor.periodo  # el del pedido lo armaron las reglas con este fragmento
    evidencia = _evidencia(pedido, valor.cita, row=valor.rotulo, column=periodo)
    _exigir(valor.valor, valor.cita, "el valor", "su cita", entero=True)
    _exigir(valor.rotulo, pedido.fragmento, "el rótulo", "el fragmento")
    if pedido.periodo is None:  # el pedido con período lo trae de las filas del encabezado, unidas
        _exigir(valor.periodo, pedido.fragmento, "el período", "el fragmento")
    if parse_value(valor.valor).value is None:
        raise NoVerificaError(f"el valor «{valor.valor}» no es un número")
    kind = POR_ID[valor.metrica].kind
    return _contrato(MetricObservation, {
        "metric": valor.metrica, "label_original": valor.rotulo, "value_raw": valor.valor, "kind": kind,
        "currency": valor.moneda, "scale": valor.escala if kind == "currency" else None,
        "period_raw": periodo, "period_end": valor.cierre, "period_months": valor.meses,
        "period_type": valor.tipo_periodo, "metodo_extraccion": "llm",
        "revision": {"estado": "pendiente"}, "evidence": [evidencia]})


def _nota(pedido: Pedido, nota: NotaPropuesta) -> RatingObservation:
    evidencia = _evidencia(pedido, nota.cita)
    _exigir(nota.nota, nota.cita, "la nota", "su cita", entero=True)
    _exigir(nota.instrumento, pedido.fragmento, "el instrumento", "el fragmento")
    _exigir(nota.nota_anterior, pedido.fragmento, "la nota anterior", "el fragmento", entero=True)
    return _contrato(RatingObservation, {
        "instrument": nota.instrumento, "instrument_type": nota.tipo_instrumento,
        "currency_scope": nota.alcance, "rating": nota.nota, "outlook": nota.perspectiva,
        "action": nota.accion, "previous_rating": nota.nota_anterior, "metodo_extraccion": "llm",
        "revision": {"estado": "pendiente"}, "evidence": [evidencia]})


def _atributos(pedido: Pedido, atributos: AtributosDe) -> dict | None:
    """Los atributos que trae; `None` si dice que no hay ninguno. Cada cita tiene que estar literal en el
    fragmento (de 1 a 3, cada una dentro del tope) y la nota anterior, entera en alguna."""
    if atributos.accion == "not_stated" and atributos.perspectiva is None and atributos.nota_anterior is None:
        return None
    if not atributos.citas:
        raise NoVerificaError("falta la cita de los atributos")
    if len(atributos.citas) > TOPE_CITAS:
        raise NoVerificaError(f"hay más de {TOPE_CITAS} citas: dejá una por cada parte")
    evidencias = [_evidencia(pedido, cita) for cita in atributos.citas]
    anterior = atributos.nota_anterior
    if anterior is not None and not any(token(anterior, cita) for cita in atributos.citas):
        raise NoVerificaError(f"la nota anterior «{atributos.nota_anterior}» no está entera en ninguna cita")
    return {"action": atributos.accion, "outlook": atributos.perspectiva,
            "previous_rating": atributos.nota_anterior, "evidence": evidencias}


def _informe(pedido: Pedido, datos: DatosInforme) -> dict | None:
    """El emisor o la fecha que pide `pedido`; `None` si dice que no está."""
    if pedido.campo == "report.issuer_name":
        valor, cita, campo = datos.emisor, datos.cita_emisor, "issuer_name"
    else:
        valor, cita, campo = datos.fecha, datos.cita_fecha, "report_date"
    if valor is None:
        return None
    if cita is None:
        raise NoVerificaError(f"falta la cita de {campo}")
    evidencia = _evidencia(pedido, cita)
    if campo == "issuer_name":
        _exigir(valor, cita, "el emisor", "su cita")
    else:
        _fecha(valor, cita)
    return {campo: valor, "evidence": evidencia}


def _fecha(valor: str, cita: str) -> None:
    """La fecha es AAAA-MM-DD, como exige el contrato (`date.fromisoformat` acepta también `AAAAMMDD` y
    semanas ISO), y su cita trae el día y el año (el mes puede estar en letras)."""
    try:
        if not _FECHA.fullmatch(valor):
            raise ValueError
        fecha = date.fromisoformat(valor)
    except ValueError:
        raise NoVerificaError(f"la fecha «{valor}» no es AAAA-MM-DD") from None
    for parte in (str(fecha.year), str(fecha.day)):
        if not any(token(forma, cita) for forma in {parte, parte.zfill(2)}):
            raise NoVerificaError(f"la cita de la fecha no trae «{parte}» entero")


def _item(pedido: Pedido, crudo: BaseModel, armar) -> Item:
    try:
        return Item(pedido, crudo.model_dump(mode="json"), armar(pedido, crudo))
    except NoVerificaError as error:
        return Item(pedido, crudo.model_dump(mode="json"), motivo=str(error))


def _de_metrica(grupo: list[Pedido], valor: ValorLeido) -> list[Pedido]:
    """Los pedidos a los que responde un valor: los de su métrica sin período y, de los que traen período, el
    único con el mismo período o, si no hay uno igual, el único cuyo período contiene sus palabras. Las reglas
    unen las filas del encabezado («2.018 12 meses») y el LLM puede devolver una sola celda («2.018»); si las
    palabras están en más de un período («12 meses»), no responde a ninguno. Un período igual gana aunque esté
    contenido en otro («1T 2023» y «1T 2023 (Últ.12 meses)»)."""
    propios = [p for p in grupo if p.campo == f"metrics.{valor.metrica}"]
    palabras = fold(valor.periodo).split()
    con_periodo = [p for p in propios if p.periodo is not None and palabras]
    iguales = [p for p in con_periodo if fold(p.periodo).split() == palabras]
    contienen = [p for p in con_periodo if set(palabras) <= set(fold(p.periodo).split())]
    elegidos = iguales if len(iguales) == 1 else contienen if not iguales and len(contienen) == 1 else []
    return [p for p in propios if p.periodo is None] + elegidos


def _corresponde_nota(pedido: Pedido, item: Item, instrumento: bool = True) -> bool:
    """Una nota del LLM responde a la nota con incidencia de su tipo y alcance y, si las reglas leyeron el
    instrumento y `instrumento`, del mismo (sin mayúsculas ni tildes). Un tipo vacío o un alcance
    `unspecified` de las reglas aceptan cualquiera. La que no verifica, a todas."""
    if pedido.clave_dato is None or item.dato is None:
        return True
    leido, tipo, alcance = pedido.clave_dato.removeprefix("nota|").rsplit("|", 2)
    dato = item.dato
    return (tipo in ("", dato.instrument_type) and alcance in ("unspecified", dato.currency_scope)
            and (not instrumento or leido == "" or fold(leido) == fold(dato.instrument or "")))


def _de_nota(pedido: Pedido, armadas: list[tuple[Pedido, Item]]) -> list[Item]:
    """Las notas que responden a `pedido`: las de su instrumento o, si ninguna lo nombra igual (las reglas
    pueden haberlo leído recortado, «ON», y el pedido no lo dice), las de su tipo y alcance con la misma nota
    que leyeron las reglas: otra nota de otro instrumento no confirma nada. Las que no verifican, siempre."""
    suyas = [item for p, item in armadas if p is pedido and _corresponde_nota(p, item, instrumento=False)]
    exactas = [item for item in suyas if item.dato is not None and _corresponde_nota(pedido, item)]
    if not exactas:
        exactas = [item for item in suyas if item.dato is not None and pedido.nota_reglas is not None
                   and fold(item.dato.rating) == fold(pedido.nota_reglas)]
    return [item for item in suyas if item.dato is None or item in exactas]


def _notas(grupo: list[Pedido], respuesta: BaseModel) -> list[tuple[int, Item]]:
    """Cada nota de la respuesta (por su posición) con el pedido al que responde."""
    armadas = [(p, _item(p, n, _nota)) for n in respuesta.notas for p in grupo]
    posicion = {id(item): i // len(grupo) for i, (_, item) in enumerate(armadas)}
    return [(posicion[id(item)], item) for p in grupo for item in _de_nota(p, armadas)]


def sueltas(grupo: list[Pedido], respuesta: BaseModel) -> list[dict]:
    """Lo que respondió el LLM que no corresponde a ningún pedido del grupo, crudo: no cuenta para ninguno,
    pero queda en la corrida para ver por qué un pedido se agotó."""
    if grupo[0].tipo == "metricas":
        return [v.model_dump(mode="json") for v in respuesta.valores if not _de_metrica(grupo, v)]
    if grupo[0].tipo == "notas":
        asignadas = {posicion for posicion, _ in _notas(grupo, respuesta)}
        return [n.model_dump(mode="json") for i, n in enumerate(respuesta.notas) if i not in asignadas]
    if grupo[0].tipo == "atributos":
        return [a.model_dump(mode="json") for a in respuesta.atributos if not 1 <= a.pedido <= len(grupo)]
    return []


def items(grupo: list[Pedido], respuesta: BaseModel) -> list[Item]:
    """Cada respuesta del grupo verificada, con el pedido al que responde; lo no pedido no cuenta."""
    if grupo[0].tipo == "metricas":
        return [_item(p, v, _metrica) for v in respuesta.valores for p in _de_metrica(grupo, v)]
    if grupo[0].tipo == "notas":
        return [item for _, item in _notas(grupo, respuesta)]
    if grupo[0].tipo == "atributos":
        return [_item(p, a, _atributos) for numero, p in enumerate(grupo, 1)
                for a in respuesta.atributos if a.pedido == numero]
    return [_item(p, respuesta, _informe) for p in grupo]
