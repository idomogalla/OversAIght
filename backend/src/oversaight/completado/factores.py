"""Factores cualitativos con LLM (D04): entrada narrativa, verificación contra párrafos y emparejamiento.

Arma un único pedido por informe con los fragmentos `fundamentos` y `sensibilidad` (capa `body`, sin tablas,
furniture ni glosario), verifica cada factor propuesto ubicando su cita en el único ítem de la entrada que la
contiene, o en el único que empieza con ella (página, `bloque_ref` y `bbox` salen siempre del documento, nunca
del LLM), y empareja las lecturas por solapamiento de citas en el mismo párrafo, con un factor por cita en
cada lectura. Ante empate sin mayoría en categoría o polaridad, deja ese campo en `None` con su señal
(`empate_categoria` / `empate_polaridad`) para revisión humana sin pre-cargado.
"""
import re
from collections import Counter

from pydantic import ValidationError

from oversaight import secciones
from oversaight.base import fragmentos
from oversaight.completado.esquema import Factores, FactorPropuesto
from oversaight.documento import Documento, Item
from oversaight.numbers import esta, plano
from oversaight.schema import QualitativeFactor, Revision

SECCIONES = ("fundamentos", "sensibilidad")
LARGO_CITA = (3, 400)


def entrada(documento: Documento, calificadora: str) -> tuple[str, tuple[Item, ...]] | None:
    """El texto y los ítems de `fundamentos` y `sensibilidad`, en orden de lectura y sin tope.

    Abre cada sección con `### <título>` (o `### <categoría>` sin título) solo cuando cambia respecto al
    fragmento anterior, para no repetir el encabezado encima de cada rótulo de FIX. Un ítem sin página no
    entra: una cita suya no se podría ubicar. Sin ítems en esas dos categorías, devuelve `None`.
    """
    trozos = [f for f in fragmentos.armar(documento, secciones.cargar(), calificadora)
              if f.categoria in SECCIONES]
    bloques, items, ultimo = [], [], None
    for trozo in trozos:
        propios = [item for item in trozo.items if item.pagina is not None]
        titulo = trozo.seccion or trozo.categoria
        if propios and titulo != ultimo:
            bloques.append(f"### {titulo}")
            ultimo = titulo
        bloques += [item.texto for item in propios]
        items += propios
    return ("\n\n".join(bloques), tuple(items)) if items else None


def _motivo_contrato(error: ValidationError) -> str:
    """Cada error del contrato con su campo y por qué, para que la corrección diga qué arreglar."""
    detalles = [(f"{'.'.join(map(str, e['loc']))}: " if e["loc"] else "")
                + e["msg"].removeprefix("Value error, ") for e in error.errors()]
    return f"la respuesta no cumple el contrato ({'; '.join(detalles)})"


def _sin_vineta(texto: str) -> str:
    return re.sub(r"^\W+", "", plano(texto))


def _ubicar(items: tuple[Item, ...], cita: str) -> tuple[Item | None, str | None]:
    """El ítem de la cita: el único que la contiene o, si son varios, el único que empieza con ella."""
    con_cita = [item for item in items if esta(cita, item.texto)]
    if not con_cita:
        return None, f"la cita «{cita}» no está en ningún párrafo de la entrada"
    al_comienzo = [item for item in con_cita if _sin_vineta(item.texto).startswith(_sin_vineta(cita))]
    if len(con_cita) == 1 or len(al_comienzo) == 1:
        return (con_cita if len(con_cita) == 1 else al_comienzo)[0], None
    return None, (f"la cita «{cita}» está en más de un párrafo de la entrada: copiá una frase más larga, "
                  "desde el comienzo del factor, que esté en uno solo")


def _verificar_uno(items: tuple[Item, ...],
                   propuesto: FactorPropuesto) -> tuple[QualitativeFactor | None, str | None]:
    """Ubica la cita en su ítem (`_ubicar`) y valida el contrato; devuelve `(factor, motivo)`."""
    minimo, maximo = LARGO_CITA
    if not minimo <= len(propuesto.cita.strip()) <= maximo:
        return None, f"la cita «{propuesto.cita}» tiene que tener de {minimo} a {maximo} caracteres"
    ubicado, motivo = _ubicar(items, propuesto.cita)
    if ubicado is None:
        return None, motivo
    evidencia = {"page": ubicado.pagina, "quote": propuesto.cita, "bloque_ref": ubicado.bloque_ref,
                 "bbox": ubicado.bbox}
    datos = {"kind": propuesto.tipo, "category": propuesto.categoria, "polarity": propuesto.polaridad,
             "statement": propuesto.enunciado, "origin": "inferred", "metodo_extraccion": "llm",
             "revision": {"estado": "pendiente"}, "evidence": [evidencia]}
    try:
        return QualitativeFactor.model_validate(datos), None
    except ValidationError as error:
        return None, _motivo_contrato(error)


def verificar(items: tuple[Item, ...],
              respuesta: Factores) -> list[tuple[dict, QualitativeFactor | None, str | None]]:
    """Verifica cada factor de una lectura contra los ítems de la entrada: `(crudo, factor, motivo)`."""
    resultado = []
    for propuesto in respuesta.factores:
        factor, motivo = _verificar_uno(items, propuesto)
        resultado.append((propuesto.model_dump(mode="json"), factor, motivo))
    return resultado


def _solape_citas(cita_a: str, cita_b: str, texto: str) -> int:
    """Caracteres en común entre las posiciones de dos citas en el texto plano de su ítem."""
    base, plana_a, plana_b = plano(texto), plano(cita_a), plano(cita_b)
    inicio_a, inicio_b = base.find(plana_a), base.find(plana_b)
    if inicio_a < 0 or inicio_b < 0:
        return 0
    return max(0, min(inicio_a + len(plana_a), inicio_b + len(plana_b)) - max(inicio_a, inicio_b))


def _solape(uno: QualitativeFactor, otro: QualitativeFactor, textos: dict[str, str], *,
            mismo_tipo: bool = True) -> int:
    ev_a, ev_b = uno.evidence[0], otro.evidence[0]
    if (mismo_tipo and uno.kind != otro.kind) or not ev_a.bloque_ref or ev_a.bloque_ref != ev_b.bloque_ref:
        return 0
    return _solape_citas(ev_a.quote, ev_b.quote, textos.get(ev_a.bloque_ref, ""))


def misma_cita(uno: QualitativeFactor, otro: QualitativeFactor, items: tuple[Item, ...]) -> bool:
    """Si dos factores verificados citan lo mismo (mismo bloque y citas solapadas en el texto plano), sea cual
    sea su tipo: dentro de una lectura, son el mismo factor."""
    return _solape(uno, otro, {item.bloque_ref: item.texto for item in items}, mismo_tipo=False) > 0


def _sin_repetidos(lista: list[QualitativeFactor], items: tuple[Item, ...]) -> list[QualitativeFactor]:
    """Los factores de una lectura sin los que citan lo mismo que uno anterior: queda el primero."""
    unicos: list[QualitativeFactor] = []
    for factor in lista:
        if not any(misma_cita(factor, previo, items) for previo in unicos):
            unicos.append(factor)
    return unicos


def _mayoria(valores: list[str | None]) -> str | None:
    """El valor más votado sin empate; `None` si empatan dos o más valores."""
    cuentas = Counter(v for v in valores if v is not None)
    if not cuentas:
        return None
    tope = max(cuentas.values())
    ganadores = [valor for valor, cantidad in cuentas.items() if cantidad == tope]
    return ganadores[0] if len(ganadores) == 1 else None


def _cerrar_grupo(grupo: list[tuple[int, QualitativeFactor]]) -> dict:
    """El factor combinado y sus lecturas emparejadas; empate sin mayoría deja el campo `None` y su señal."""
    categoria = _mayoria([factor.category for _, factor in grupo])
    polaridad = _mayoria([factor.polarity for _, factor in grupo])
    senales = (["empate_categoria"] if categoria is None else []) + (
        ["empate_polaridad"] if polaridad is None else [])
    elegido = next((f for _, f in grupo if (categoria is None or f.category == categoria)
                    and (polaridad is None or f.polarity == polaridad)), grupo[0][1])
    final = elegido.model_copy(update={"category": categoria, "polarity": polaridad,
                                       "revision": Revision(estado="pendiente", senales=senales)})
    lecturas = [{"lectura": indice, "category": f.category, "polarity": f.polarity,
                 "quote": f.evidence[0].quote} for indice, f in grupo]
    return {"factor": final.model_dump(mode="json"), "lecturas": lecturas}


def _mejor_grupo(grupos: list[list[tuple[int, QualitativeFactor]]], indice: int, factor: QualitativeFactor,
                 textos: dict[str, str]) -> list[tuple[int, QualitativeFactor]] | None:
    """El grupo sin `indice` con mayor solapamiento contra alguna de sus citas, o `None` si no se solapa."""
    candidatos = [
        (max(_solape(factor, otro, textos) for _, otro in grupo), grupo)
        for grupo in grupos if all(i != indice for i, _ in grupo)
    ]
    con_solape = [par for par in candidatos if par[0] > 0]
    return max(con_solape, key=lambda par: par[0])[1] if con_solape else None


def emparejar(por_lectura: list[tuple[int, list[QualitativeFactor]]], items: tuple[Item, ...]) -> list[dict]:
    """Empareja los factores verificados de las lecturas (con su índice original) por solapamiento; un factor
    que repite la cita de otro de su misma lectura no abre un grupo propio."""
    textos = {item.bloque_ref: item.texto for item in items}
    grupos: list[list[tuple[int, QualitativeFactor]]] = []
    for indice, lista in por_lectura:
        for factor in _sin_repetidos(lista, items):
            destino = _mejor_grupo(grupos, indice, factor, textos)
            if destino is None:
                grupos.append([(indice, factor)])
            else:
                destino.append((indice, factor))
    return [_cerrar_grupo(grupo) for grupo in grupos]
