"""Desglose de una corrida por método: lo de las reglas y lo del LLM, y lo del LLM por origen del pedido y por
calificadora. Es la métrica de evolución del completado (`oversaight completar`).

- Un dato es del LLM si su `metodo_extraccion` es `llm`, o si el LLM lo tocó y no tiene método (los datos del
  informe); si no, de las reglas. Un dato con incidencia sigue siendo de las reglas aunque el LLM lo confirme
  o le complete la clave: su valor es el de ellas.
- Por cada fila: extraídos, correctos y su precisión, y los aciertos con el recall que suman sobre todo lo
  anotado de la partición (cuánto recall suma el LLM sobre las reglas).
- **Métricas de las reglas con incidencia:** separadas en las que el LLM les completó la clave (cierre, meses,
  tipo, escala) y las demás. Sin el LLM, una métrica `pendiente` no acierta: le falta justo la clave que pide
  el evaluador. Los aciertos de «clave completada» son lo que suma el LLM sobre ellas; los de «sin completar»
  tenían la clave entera (una `clave_repetida`, por ejemplo). Las notas no entran: su acierto no depende de lo
  que completa el LLM.
- **Atributos sin aplicar:** la acción, la perspectiva y la nota anterior verificadas sobre una nota que las
  reglas leyeron sin incidencia no se aplican (la nota saldría del registro final). Se miden aparte, como si
  se aplicaran: el recall de hoy, el que daría aplicarlos, y cuántos de los propuestos aciertan.
- Las marcas salen de `completado/<doc_id>.json` de la corrida: cuántos pedidos terminaron con una propuesta
  verificada, `null_confirmado` o `llm_agotado`, por origen. `null_confirmado` y `llm_agotado` no dejan dato
  en la extracción, así que no se puntúan.
"""
import json
from collections import Counter
from pathlib import Path

from oversaight.evaluacion.dataset import ATRIBUTOS_NOTA
from oversaight.evaluacion.matching import COMPLETADA, CONFIANZA, ORIGEN, Dato

METODOS = ("regla", "llm")
ORIGENES = ("null", "incidencia")
MARCAS = ("llm_propuesta_verificada", "null_confirmado", "llm_agotado")
ATRIBUTOS = {"accion": "action", "perspectiva": "outlook", "rating_anterior": "previous_rating"}


def completado(corrida: Path, doc_id: str) -> dict | None:
    """Lo que dejó `completar` para el informe, o `None` si la corrida no lo completó."""
    ruta = corrida / "completado" / f"{doc_id}.json"
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else None


def confianza(corrida: Path, doc_id: str) -> dict | None:
    """Señales de confianza y `cerrado_candidato` dejados por D02, o `None` si la corrida es anterior."""
    ruta = corrida / "confianza" / f"{doc_id}.json"
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else None


def con_confianza(extraccion: dict | None, conf: dict | None) -> dict | None:
    """Inyecta `_confianza` por ruta sobre una copia de `extraccion`."""
    if extraccion is None or conf is None:
        return extraccion
    copia = json.loads(json.dumps(extraccion))
    for ruta, info in (conf.get("datos") or {}).items():
        if ruta == "report":
            copia["report"][CONFIANZA] = info
        elif ruta.startswith(("metrics[", "ratings[", "factors[")):
            lista, pos = ruta.rstrip("]").split("[")
            if int(pos) < len(copia.get(lista, [])):
                copia[lista][int(pos)][CONFIANZA] = info
    return copia


def _dato(copia: dict, ruta: str) -> dict:
    lista, posicion = ruta.rstrip("]").split("[")
    return copia[lista][int(posicion)]


def con_origen(extraccion: dict | None, salida: dict | None) -> dict | None:
    """La extracción con el origen del pedido en cada dato que tocó el LLM y la marca de las incidencias a
    las que les completó la clave (una copia)."""
    if extraccion is None or salida is None:
        return extraccion
    copia = json.loads(json.dumps(extraccion))
    for ruta, origen in salida["origenes"].items():
        if ruta.startswith("report."):  # por campo: lo demás del informe lo leyeron las reglas
            copia["report"].setdefault(ORIGEN, {})[ruta.removeprefix("report.")] = origen
            continue
        _dato(copia, ruta)[ORIGEN] = origen
    for ruta in salida.get("completadas", []):
        _dato(copia, ruta)[COMPLETADA] = True
    return copia


def con_atributos(extraccion: dict | None, salida: dict | None) -> dict | None:
    """La extracción con los atributos sin aplicar puestos donde las reglas no leyeron nada (una copia), o
    `None` si no hay ninguno."""
    if extraccion is None or not (salida or {}).get("sin_aplicar"):
        return None
    copia = json.loads(json.dumps(extraccion))
    for ruta, propuesto in salida["sin_aplicar"].items():
        nota = _dato(copia, ruta)
        for campo in ATRIBUTOS.values():
            vacio = nota.get(campo) is None or (campo == "action" and nota[campo] == "not_stated")
            if vacio and propuesto.get(campo) not in (None, "not_stated"):
                nota[campo] = propuesto[campo]
    return copia


def metodo(dato: Dato) -> str:
    """`llm` o `regla`, según la regla del módulo."""
    return dato.metodo or ("llm" if dato.origen else "regla")


def _fila(datos: list[Dato], anotados: int) -> dict:
    extraidos = [d for d in datos if d.extraido]
    correctos, aciertos = sum(d.correcto for d in extraidos), sum(d.encontrado for d in datos)
    return {"extraidos": len(extraidos), "correctos": correctos,
            "precision": correctos / len(extraidos) if extraidos else None,
            "aciertos": aciertos, "recall": aciertos / anotados if anotados else None}


def _atributos(hoy: list[Dato], aplicados: list[Dato]) -> dict:
    """Por atributo: el recall de hoy, el que daría aplicar lo propuesto, y lo propuesto que acierta."""
    filas = {}
    for variable in ATRIBUTOS:
        antes = _fila([d for d in hoy if d.variable == variable and d.extraido],
                      sum(d.anotado for d in hoy if d.variable == variable))
        despues = _fila([d for d in aplicados if d.variable == variable and d.extraido],
                        sum(d.anotado for d in aplicados if d.variable == variable))
        propuestos = despues["extraidos"] - antes["extraidos"]
        correctos = despues["correctos"] - antes["correctos"]
        filas[variable] = {"recall_hoy": antes["recall"], "recall_aplicados": despues["recall"],
                           "propuestos": propuestos, "correctos": correctos,
                           "precision": correctos / propuestos if propuestos else None}
    return filas


def resumen(datos: list[Dato], calificadoras: dict[str, str | None], marcas: dict[str, Counter],
            aplicados: list[Dato]) -> dict:
    """Por método; lo del LLM por origen y por calificadora; las métricas con incidencia según el LLM les
    haya completado la clave; los atributos sin aplicar (`aplicados`: los datos con ellos puestos); las
    marcas por origen."""
    anotados = sum(d.anotado for d in datos)
    puntuados = [d for d in datos if d.extraido or d.tipo == "encontrado"]
    del_llm = [d for d in puntuados if metodo(d) == "llm"]
    incidencias = [d for d in puntuados if d.extraido and metodo(d) == "regla" and d.origen == "incidencia"
                   and d.variable not in {"notas", *ATRIBUTOS_NOTA}]
    agencias = sorted({calificadoras.get(d.doc_id) or "—" for d in del_llm})
    return {
        "por_metodo": {m: _fila([d for d in puntuados if metodo(d) == m], anotados) for m in METODOS},
        "llm_por_origen": {o: _fila([d for d in del_llm if d.origen == o], anotados) for o in ORIGENES},
        "llm_por_calificadora": {a: _fila([d for d in del_llm if (calificadoras.get(d.doc_id) or "—") == a],
                                          anotados) for a in agencias},
        "incidencias": {"clave completada": _fila([d for d in incidencias if d.completada], anotados),
                        "sin completar": _fila([d for d in incidencias if not d.completada], anotados)},
        "atributos_sin_aplicar": _atributos(datos, aplicados),
        "marcas": {o: {m: marcas.get(o, Counter())[m] for m in MARCAS} for o in ORIGENES},
    }


def contar_marcas(salidas: list[dict]) -> dict[str, Counter]:
    """Las marcas de los pedidos vigentes de cada informe completado, por origen."""
    cuentas: dict[str, Counter] = {o: Counter() for o in ORIGENES}
    for salida in salidas:
        for pedido in salida["marcas"].values():
            cuentas[pedido["origen"]][pedido["marca"]] += 1
    return cuentas


def _pct(valor: float | None) -> str:
    return "—" if valor is None else f"{valor:.1%}"


def _filas(titulo: str, filas: dict[str, dict]) -> list[str]:
    return [f"| {titulo} · {nombre} | {c['extraidos']} | {c['correctos']} | {_pct(c['precision'])} | "
            f"{c['aciertos']} | {_pct(c['recall'])} |" for nombre, c in filas.items()]


def _tabla_atributos(filas: dict[str, dict]) -> list[str]:
    return ["Atributos que el LLM verificó sobre una nota sin incidencia: no se aplican (la nota saldría del "
            "registro final) y se miden como si se aplicaran.", "",
            "| Atributo | Recall hoy | Recall aplicándolos | Propuestos | Correctos | Precisión |",
            "|" + "---|" * 6,
            *[f"| `{v}` | {_pct(c['recall_hoy'])} | {_pct(c['recall_aplicados'])} | {c['propuestos']} | "
              f"{c['correctos']} | {_pct(c['precision'])} |" for v, c in filas.items()], ""]


def markdown(r: dict) -> list[str]:
    """La sección del reporte."""
    lineas = ["## Por método", "",
              "Lo del LLM, también por origen del pedido y por calificadora. El recall es sobre todo lo "
              "anotado de la partición: cuánto suma cada uno. Las métricas con incidencia son de las reglas: "
              "los aciertos con la clave completada son lo que suma el LLM sobre ellas.", "",
              "| Método | Extraídos | Correctos | Precisión | Aciertos | Recall |", "|" + "---|" * 6,
              *_filas("Método", r["por_metodo"]), *_filas("LLM, origen", r["llm_por_origen"]),
              *_filas("LLM, calificadora", r["llm_por_calificadora"]),
              *_filas("Métricas con incidencia", r["incidencias"]), "",
              *_tabla_atributos(r["atributos_sin_aplicar"]),
              "| Origen | " + " | ".join(MARCAS) + " |", "|---|" + "---|" * len(MARCAS)]
    lineas += [f"| {o} | " + " | ".join(str(c[m]) for m in MARCAS) + " |" for o, c in r["marcas"].items()]
    return [*lineas, ""]
