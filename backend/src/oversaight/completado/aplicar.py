"""Las propuestas del LLM dentro de la extracción de las reglas, sin aprobar nada.

- Un `null` con valor verificado entra como dato nuevo (`llm`, `pendiente`, con su marca). Los atributos y los
  datos del informe completan solo lo que las reglas dejaron vacío y solo si ese dato ya estaba `pendiente`:
  lo que las reglas leyeron sin incidencia no sale del registro final; la propuesta queda en `propuesta_llm`.
- Un dato con incidencia conserva el valor de las reglas. Si el LLM coincide en todo lo que las reglas sí
  leyeron, completa lo que falta (cierre, meses, tipo y, en un monto, escala y moneda; instrumento y su
  tipo, perspectiva, acción, nota anterior); si no, o si coinciden dos que completarían distinto (dos
  instrumentos con la misma nota), queda como estaba, con la marca a la vista. La señal
  `coincide_reglas_llm` o `difiere_reglas_llm` dice si el LLM confirmó o contradijo lo que leyeron las reglas.
- Un dato al que el LLM le completó campos sigue con el método de las reglas (`regla`): el valor es el de
  ellas. Cada campo que puso el LLM queda en una señal `llm_completo_<campo>` (`llm_completo_scale`).
- `null_confirmado` y `llm_agotado` de un `null` no cambian la extracción: quedan en `propuesta_llm`.

`reaplicar` hace lo mismo al reextraer, con lo guardado en la base y sin llamar al LLM.
"""
import json
import sqlite3
from decimal import Decimal
from pathlib import Path

from oversaight import ratios, router
from oversaight.base import propuestas
from oversaight.completado.pedidos import AGOTADO, MARCAS, VERIFICADA, Pedido, armar
from oversaight.confianza import ContextoLLM
from oversaight.documento import Documento
from oversaight.extraccion import salida
from oversaight.extraccion.crudos import Resultado
from oversaight.numbers import fold
from oversaight.schema import ReportExtraction

_CLAVE_METRICA = ("period_end", "period_months", "period_type", "scale", "currency")
_ATRIBUTOS = ("outlook", "action", "previous_rating", "previous_outlook")
_CLAVE_NOTA = ("instrument", "instrument_type", *_ATRIBUTOS)
COINCIDE, DIFIERE = "coincide_reglas_llm", "difiere_reglas_llm"  # segunda lectura de un dato con incidencia
COMPLETO = "llm_completo_"  # prefijo de la señal de cada campo que completó el LLM


def _marcar(dato: dict, marca: str, *extra: str) -> dict:
    """El dato `pendiente`, con `marca` como su única marca de resultado (y la señal de segunda lectura)."""
    revision = dato.get("revision") or {}
    previas = [s for s in revision.get("senales", []) if s not in (*MARCAS, COINCIDE, DIFIERE)]
    senales = [*previas, marca, *extra]
    return {**dato, "revision": {**revision, "estado": "pendiente", "senales": senales}}


def _es_pendiente(dato: dict) -> bool:
    return (dato.get("revision") or {}).get("estado") == "pendiente"


def _vacio(dato: dict, campo: str) -> bool:
    return dato.get(campo) is None or (campo == "action" and dato[campo] == "not_stated")


def _completar(regla: dict, llm: dict, campos: tuple[str, ...]) -> dict:
    nuevos = {c: llm[c] for c in campos if _vacio(regla, c) and not _vacio(llm, c)}
    revision = regla.get("revision") or {}
    senales = [*revision.get("senales", []), *(f"{COMPLETO}{c}" for c in nuevos)]
    return {**regla, **nuevos, "revision": {**revision, "senales": senales},
            "evidence": [*regla["evidence"], *([llm["evidence"]] if isinstance(llm["evidence"], dict)
                                               else llm["evidence"])]}


def _campos_metrica(regla: dict) -> tuple[str, ...]:
    """Lo que se compara y se completa de una métrica: escala y moneda solo en un monto (un ratio con moneda
    de las reglas no es un desacuerdo, y la del LLM no se le copia)."""
    return _CLAVE_METRICA if regla["kind"] == "currency" else _CLAVE_METRICA[:3]


def _coincide(regla: dict, llm: dict) -> bool:
    """Si el LLM leyó lo mismo que las reglas en todo lo que las reglas sí leyeron."""
    if "metric" in regla:
        if regla["value"] is None or llm["value"] is None:
            return False
        mismos = Decimal(str(regla["value"])) == Decimal(str(llm["value"]))
        return mismos and all(regla[c] is None or regla[c] == llm[c] for c in _campos_metrica(regla))
    return fold(regla["rating"]) == fold(llm["rating"]) and all(
        _vacio(regla, c) or regla[c] == llm[c] for c in ("outlook", "action"))


def _incidencia(regla: dict, propuesta: dict) -> dict:
    datos = propuesta["datos"]
    if not datos:
        return _marcar(regla, AGOTADO)
    campos = _campos_metrica(regla) if "metric" in regla else _CLAVE_NOTA
    coinciden = [dato for dato in datos if _coincide(regla, dato)]
    segunda = COINCIDE if coinciden else DIFIERE
    # si coincide más de una (dos instrumentos con la misma nota) y completarían distinto, no se elige
    if len({json.dumps({c: d.get(c) for c in campos}, sort_keys=True) for d in coinciden}) == 1:
        return _marcar(_completar(regla, coinciden[0], campos), VERIFICADA, segunda)
    return _marcar(regla, VERIFICADA, segunda)


def _en_ruta(datos: dict, pedido: Pedido, propuesta: dict) -> str | None:
    """Aplica un pedido con ruta (incidencia o atributos); devuelve su origen si cambió el dato."""
    lista, posicion = pedido.ruta.rstrip("]").split("[")
    regla = datos[lista][int(posicion)]
    if pedido.origen == "incidencia":
        datos[lista][int(posicion)] = _incidencia(regla, propuesta)
        return "incidencia"
    if propuesta["marca"] != VERIFICADA or not _es_pendiente(regla):
        return None
    datos[lista][int(posicion)] = _marcar(_completar(regla, propuesta["datos"][0], _ATRIBUTOS), VERIFICADA)
    return "null"


def _informe(datos: dict, pedido: Pedido, propuesta: dict) -> str | None:
    if propuesta["marca"] != VERIFICADA or not _es_pendiente(datos["report"]):
        return None
    propuesto, reporte = propuesta["datos"][0], datos["report"]
    campo = pedido.campo.removeprefix("report.")
    datos["report"] = _marcar({**reporte, campo: propuesto[campo],
                               "evidence": [*reporte["evidence"], propuesto["evidence"]]}, VERIFICADA)
    return "null"


def _nuevos(pedido: Pedido, datos: list[dict]) -> list[tuple[str, dict, dict | None]]:
    if pedido.tipo == "factores":
        return [("factors", item["factor"], item) for item in datos]
    lista = "metrics" if pedido.tipo == "metricas" else "ratings"
    return [(lista, dato, None) for dato in datos]


def _paginar(pedido: Pedido, propuesta: dict) -> dict:
    """La propuesta con la página de cada cita sobre la tabla del pedido como la da `Pedido.pagina_de`,
    también en lo guardado antes de que la página saliera de la fila de la cita."""
    if not pedido.filas or not propuesta.get("datos"):
        return propuesta

    def corregida(evidencia, valor: str | None):
        if not isinstance(evidencia, dict) or evidencia.get("bloque_ref") != pedido.bloque_ref:
            return evidencia
        return {**evidencia, "page": pedido.pagina_de(evidencia["quote"], valor)}

    def dato(propuesto: dict) -> dict:
        evidencia, valor = propuesto.get("evidence"), propuesto.get("value_raw") or propuesto.get("rating")
        nueva = ([corregida(e, valor) for e in evidencia] if isinstance(evidencia, list)
                 else corregida(evidencia, valor))
        return {**propuesto, "evidence": nueva} if "evidence" in propuesto else propuesto

    return {**propuesta, "datos": [dato(d) for d in propuesta["datos"]]}


def _ctx_llm(pedido: Pedido, propuesta: dict, item_factor: dict | None = None) -> ContextoLLM:
    lecturas = tuple(propuesta.get("lecturas") or ())
    lf = tuple(item_factor.get("lecturas") or ()) if item_factor else ()
    version = router.version_dato(
        propuesta.get("version"), propuesta.get("perfil_hash"), propuesta.get("modelo_respondio"),
    )
    return ContextoLLM(pedido.origen, pedido.tipo, pedido.fragmento, lecturas, lf, version)


def aplicar(
    extraccion: ReportExtraction, pares: list[tuple[Pedido, dict]],
) -> tuple[ReportExtraction, dict, dict[str, ContextoLLM]]:
    """La extracción con las propuestas (`{marca, datos}` de cada pedido), el origen de cada dato que el LLM
    tocó, por ruta (`metrics[12]`, `report.issuer_name`, `factors[0]`), y su contexto para la confianza (el
    fragmento y las lecturas crudas)."""
    datos, origenes, contextos, nuevos = extraccion.model_dump(mode="json"), {}, {}, []
    for pedido, propuesta in ((p, _paginar(p, propuesta)) for p, propuesta in pares):
        if pedido.ruta:
            if origen := _en_ruta(datos, pedido, propuesta):
                origenes[pedido.ruta] = origen
                contextos[pedido.ruta] = _ctx_llm(pedido, propuesta)
        elif pedido.tipo == "informe":
            if _informe(datos, pedido, propuesta):
                origenes[pedido.campo] = "null"
                contextos[pedido.campo] = contextos["report"] = _ctx_llm(pedido, propuesta)
        elif propuesta["marca"] == VERIFICADA:
            nuevos.extend((pedido, propuesta, item) for item in _nuevos(pedido, propuesta["datos"]))
    for pedido, propuesta, (lista, dato, item_factor) in nuevos:
        ruta = f"{lista}[{len(datos[lista])}]"
        origenes[ruta] = "null"
        contextos[ruta] = _ctx_llm(pedido, propuesta, item_factor)
        datos[lista].append(_marcar(dato, VERIFICADA))
    return ReportExtraction.model_validate(datos), origenes, contextos


def _sin_derivados(extraccion: ReportExtraction | None) -> ReportExtraction | None:
    if extraccion is None:
        return None
    return extraccion.model_copy(update={"metrics": [m for m in extraccion.metrics if m.origin != "derived"]})


def reaplicar(
    conexion: sqlite3.Connection, doc_id: str, resultado: Resultado, documento: Documento,
) -> tuple[ReportExtraction | None, dict, dict[str, ContextoLLM]]:
    """La extracción de las reglas con las propuestas guardadas que siguen vigentes y sus derivados, con el
    origen y el contexto de cada dato del LLM (como `aplicar`)."""
    if resultado.extraccion is None:
        return None, {}, {}
    pedidos = armar(resultado, documento)
    vigentes = propuestas.vigentes(conexion, doc_id, {p.clave: p.huella for p in pedidos})
    pares = [(p, vigentes[p.clave]) for p in pedidos if p.clave in vigentes]
    aplicada, origenes, contextos = aplicar(resultado.extraccion, pares)
    return ratios.agregar_derivados(aplicada), origenes, contextos


def reaplicar_corrida(
    conexion: sqlite3.Connection, prediccion: Path, extraccion: ReportExtraction | None, documento: Documento,
) -> tuple[ReportExtraction | None, dict, Resultado | None, dict[str, ContextoLLM]]:
    """La extracción de `predictions/<doc_id>.json` con lo del LLM vigente, desde su `reglas/<doc_id>.json`
    (solo lo escribe `extraer`), un aviso para el evento, el `Resultado` de las reglas y el contexto de cada
    dato del LLM. Sin `reglas/` (otra corrida, o una de `extraer` anterior al completado), o con uno de un
    esquema anterior, queda la extracción guardada con sus derivados recalculados, sin `Resultado`; en el
    segundo caso, el aviso dice por qué."""
    reglas = prediccion.parent.parent / "reglas" / prediccion.name
    if not reglas.is_file():
        return (ratios.agregar_derivados(extraccion) if extraccion else None), {}, None, {}
    try:
        resultado = salida.resultado(reglas, _sin_derivados(extraccion))
    except ValueError as error:
        return (
            (ratios.agregar_derivados(extraccion) if extraccion else None),
            {"sin_reaplicar": f"{error}: se cargó la predicción guardada"},
            None,
            {},
        )
    aplicada, _, contextos = reaplicar(conexion, prediccion.stem, resultado, documento)
    return aplicada, {}, resultado, contextos


_TIPO_DATO = {
    "metricas": "metrica",
    "notas": "nota",
    "atributos": "nota",
    "informe": "informe",
    "factores": "factor",
}


def nulos_llm(
    conexion: sqlite3.Connection, doc_id: str, resultado: Resultado, documento: Documento,
) -> tuple[router.EntradaNull, ...]:
    """Pedidos `null` resueltos como `null_confirmado` o `llm_agotado` para el router (D03)."""
    if resultado.extraccion is None:
        return ()
    pedidos = armar(resultado, documento)
    vigentes = propuestas.vigentes(conexion, doc_id, {p.clave: p.huella for p in pedidos})
    agencia = resultado.extraccion.report.agency
    salida: list[router.EntradaNull] = []
    for p in pedidos:
        prop = vigentes.get(p.clave)
        if not prop or p.origen != "null" or prop["marca"] not in ("null_confirmado", "llm_agotado"):
            continue
        ver = router.version_dato(prop.get("version"), prop.get("perfil_hash"), prop.get("modelo_respondio"))
        salida.append(router.EntradaNull(
            p.clave, p.tipo, _TIPO_DATO[p.tipo], p.campo, prop["marca"], agencia, ver,
        ))
    return tuple(salida)
