"""Puntaje de una corrida: encontrados bien (recall), correctos (precisión) y F1 por variable y por grupo,
errores por tipo, precisión por estado de revisión, costos y el reporte Markdown.

- recall = encontrados bien / anotados; precisión = correctos / extraídos; F1 = 2·P·R / (P+R). Sin datos,
  `null`. Salvo en factores (ver `evaluacion.matching`), encontrados bien y correctos son los aciertos.
- Los totales por grupo van para `dev`, `test` y todos; lo demás (tabla por variable, correctos por
  estado, ámbito de las notas, informes sin predicción, USD sin puntuar, calificadoras sin perfil y costos por
  informe), para la partición pedida.
- La lista de errores es solo de `dev`, aunque se pida `test` o `all`: del benchmark se mira solo el número.
- Costos de `eventos.jsonl`: `duracion_ms`, `tokens_entrada`, `tokens_salida` y `costo_usd`, sumados por
  informe y por corrida, solo de los informes evaluados (nunca del `holdout`). La duración suma solo las
  etapas: una llamada al LLM (evento `llm`) ya está dentro de la etapa del informe. En una corrida de
  `completar` con concurrencia los informes se solapan, y la suma pasa el tiempo de reloj. Un campo que ningún
  evento trae es `null`, nunca cero.
"""
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from oversaight import router
from oversaight.catalog import METRIC_IDS, POR_ID
from oversaight.evaluacion.dataset import ATRIBUTOS_NOTA, DATOS
from oversaight.evaluacion.factores import CLASE
from oversaight.evaluacion.matching import Dato, Procedencia

__all__ = ["Dato", "Procedencia"]

GRUPOS = {"montos": "Montos", "ratios_pct": "Ratios en %", "ratios_veces": "Ratios en veces",
          "atributo_celda": "Atributo de celda", "notas": "Notas", "atributos_nota": "Atributos de nota",
          "datos_informe": "Datos del informe", "factores": "Factores",
          "atributos_factor": "Atributos de factor"}
_KIND = {"currency": "montos", "percent": "ratios_pct", "times": "ratios_veces"}
_GRUPO = {"anualizado": "atributo_celda", "notas": "notas", **dict.fromkeys(ATRIBUTOS_NOTA, "atributos_nota"),
          **dict.fromkeys(DATOS, "datos_informe"), **dict.fromkeys(CLASE.values(), "factores"),
          "categoria": "atributos_factor", "polaridad": "atributos_factor"}
VARIABLES = (*METRIC_IDS, "anualizado", "notas", *ATRIBUTOS_NOTA, *DATOS, *CLASE.values(), "categoria",
             "polaridad")
ERRORES = ("faltante", "valor", "escala", "periodo", "inexistente", "duplicado")
ESTADOS = ("automatico", "pendiente")
PARTICIONES = ("dev", "test", "todos")
COSTOS = ("duracion_ms", "tokens_entrada", "tokens_salida", "costo_usd")


def grupo(variable: str) -> str:
    """El grupo de una variable (`GRUPOS`)."""
    return _KIND[POR_ID[variable].kind] if variable in POR_ID else _GRUPO[variable]


def prf(encontrados: int, anotados: int, correctos: int, extraidos: int) -> dict:
    """Precisión, recall y F1; `null` donde no hay datos para calcularlos (con datos y nada bien, F1 = 0)."""
    precision = correctos / extraidos if extraidos else None
    recall = encontrados / anotados if anotados else None
    f1 = None
    if precision is not None and recall is not None:
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def cuentas(datos: list[Dato]) -> dict:
    """Anotados, extraídos, aciertos (encontrados bien), sus porcentajes y los errores por tipo."""
    anotados, extraidos = sum(d.anotado for d in datos), sum(d.extraido for d in datos)
    aciertos, tipos = sum(d.encontrado for d in datos), Counter(d.tipo for d in datos)
    return {"anotados": anotados, "extraidos": extraidos, "aciertos": aciertos,
            **prf(aciertos, anotados, sum(d.correcto for d in datos), extraidos),
            "errores": {tipo: tipos[tipo] for tipo in ERRORES}}


def _por(datos: list, clave) -> dict[str, list]:
    grupos: dict[str, list] = {}
    for dato in datos:
        grupos.setdefault(clave(dato), []).append(dato)
    return grupos


def por_grupo(datos: list[Dato]) -> dict:
    """Las cuentas de cada grupo."""
    separados = _por(datos, lambda d: grupo(d.variable))
    return {nombre: cuentas(separados.get(nombre, [])) for nombre in GRUPOS}


def _precision_de(puntuados: list[Dato]) -> dict:
    aciertos = sum(d.correcto for d in puntuados)
    return {"puntuados": len(puntuados), "aciertos": aciertos,
            "precision": aciertos / len(puntuados) if puntuados else None}


def por_estado(datos: list[Dato]) -> dict:
    """Por grupo y por estado de revisión de lo extraído: puntuados, aciertos y precisión."""
    extraidos = _por([d for d in datos if d.extraido], lambda d: grupo(d.variable))
    return {nombre: {estado: _precision_de([d for d in extraidos.get(nombre, []) if d.estado == estado])
                     for estado in ESTADOS} for nombre in GRUPOS}


def _sumar(eventos: list[dict]) -> dict:
    sumas = {}
    for campo in COSTOS:
        cuentan = [e for e in eventos if campo != "duracion_ms" or e.get("etapa") != "llm"]
        valores = [e[campo] for e in cuentan if e.get(campo) is not None]
        sumas[campo] = sum(valores) if valores else None
    return sumas


def costos(corrida: Path, evaluados: set[str]) -> dict:
    """Costos por informe y de la corrida, leídos de `eventos.jsonl`, solo de los informes `evaluados`."""
    ruta = corrida / "eventos.jsonl"
    lineas = ruta.read_text(encoding="utf-8").splitlines() if ruta.is_file() else []
    eventos = [e for e in map(json.loads, filter(str.strip, lineas)) if e.get("doc_id") in evaluados]
    por_informe = _por(eventos, lambda e: e["doc_id"])
    return {"por_informe": {doc: _sumar(del_doc) for doc, del_doc in por_informe.items()},
            "corrida": _sumar(eventos)}


def _error(dato: Dato) -> dict:
    campos = {k: v for k, v in asdict(dato).items() if k != "de"}
    return {**campos, "estado": dato.estado, "metodo": dato.metodo, "origen": dato.origen}


def _de(datos: list[Dato], particion: dict[str, str], nombre: str) -> list[Dato]:
    """Los datos de los informes de la partición (`todos` o `all`, todos)."""
    return [d for d in datos if nombre in {"todos", "all"} or particion[d.doc_id] == nombre]


def resumen(datos: list[Dato], particion: dict[str, str], split: str, sin_prediccion: list[str],
            gastos: dict) -> dict:
    """Todo lo que lleva el reporte; `split` es `dev`, `test` o `all`."""
    elegidos = _de(datos, particion, split)
    informes = [doc for doc, parte in particion.items() if split in {"all", parte}]
    variables = _por(elegidos, lambda d: d.variable)
    pares = [d for d in elegidos if d.ambito_exacto is not None]
    sin_costo = _sumar([])
    return {
        "split": split, "informes": len(informes),
        "sin_prediccion": [doc for doc in sin_prediccion if doc in informes],
        "no_puntuadas_usd": sum(d.tipo == "no_puntuada" for d in elegidos),
        "pendientes_puntuados": sum(d.estado == "pendiente" and d.extraido for d in elegidos),
        "por_variable": {v: cuentas(variables.get(v, [])) for v in VARIABLES},
        "por_grupo": {nombre: por_grupo(_de(datos, particion, nombre)) for nombre in PARTICIONES},
        "por_estado": por_estado(elegidos),
        "ambito_notas": {"pares": len(pares), "exactos": sum(d.ambito_exacto for d in pares)},
        "costos": {"por_informe": {doc: gastos["por_informe"].get(doc, sin_costo) for doc in informes},
                   "corrida": gastos["corrida"]},
        "errores": [_error(d) for d in elegidos if d.tipo in ERRORES and particion[d.doc_id] == "dev"],
    }


def _pct(valor: float | None) -> str:
    return "—" if valor is None else f"{valor:.1%}"


def _fila(nombre: str, c: dict) -> str:
    errores = " | ".join(str(c["errores"][t]) for t in ERRORES)
    return (f"| {nombre} | {c['anotados']} | {c['extraidos']} | {c['aciertos']} | {_pct(c['recall'])} | "
            f"{_pct(c['precision'])} | {_pct(c['f1'])} | {errores} |")


_ENCABEZADO = ("| {} | Anotados | Extraídos | Aciertos | Encontrados bien | Correctos | F1 | Faltante | "
               "Valor | Escala | Período | Inexistente | Duplicado |\n|" + "---|" * 13)


def _estados(r: dict) -> list[str]:
    lineas = ["## Correctos por estado de revisión", "",
              "| Grupo | Estado | Puntuados | Aciertos | Correctos |", "|---|---|---|---|---|"]
    lineas += [f"| {GRUPOS[g]} | {e} | {c['puntuados']} | {c['aciertos']} | {_pct(c['precision'])} |"
               for g, estados in r["por_estado"].items() for e, c in estados.items()]
    ambito = r["ambito_notas"]
    return [*lineas, "", f"Ámbito de moneda exacto en las notas emparejadas: {ambito['exactos']} de "
            f"{ambito['pares']}.", ""]


def _costos(r: dict) -> list[str]:
    corrida = r["costos"]["corrida"]
    valores = " | ".join("—" if corrida[c] is None else str(corrida[c]) for c in COSTOS)
    return ["## Costos de la corrida", "", "Solo los informes evaluados de `eventos.jsonl`.", "",
            "| " + " | ".join(COSTOS) + " |", "|" + "---|" * len(COSTOS),
            f"| {valores} |", "",
            "Costos por informe y lista de errores (solo de `dev`): `resultado.json`.", ""]


def markdown(run_id: str, r: dict) -> str:
    """El reporte para leer: tabla por variable, totales por grupo y partición, estados y costos."""
    lineas = [f"# Evaluación de {run_id}", "",
              f"Partición: `{r['split']}`. Informes anotados: {r['informes']}; sin predicción: "
              f"{len(r['sin_prediccion'])}; afuera por calificadora sin perfil: {r['sin_perfil']}. "
              f"Métricas en USD sin puntuar: {r['no_puntuadas_usd']}. Datos "
              f"`pendiente` puntuados: {r['pendientes_puntuados']}.", "", "## Por variable", "",
              f"Cuenta la partición `{r['split']}`. La lista de errores de `resultado.json` es solo "
              "de `dev`.", "", _ENCABEZADO.format("Variable")]
    lineas += [_fila(f"{GRUPOS[grupo(v)]} · `{v}`", c) for v, c in r["por_variable"].items()]
    lineas += ["", "## Por grupo y partición", "", _ENCABEZADO.format("Grupo")]
    lineas += [_fila(f"{GRUPOS[g]} · {parte}", c) for parte, grupos in r["por_grupo"].items()
               for g, c in grupos.items()]
    return "\n".join([*lineas, "", *_estados(r), *_costos(r)])


_ATRIBUTOS = {"anualizado", *ATRIBUTOS_NOTA, "categoria", "polaridad"}


def _tipo_dato(variable: str) -> str:
    if variable in POR_ID:
        return "metrica"
    if variable == "notas":
        return "nota"
    return "factor" if variable in CLASE.values() else "informe"


def _principales_dev(datos: list[Dato], particion: dict[str, str]) -> list[Dato]:
    return [
        d for d in datos
        if particion.get(d.doc_id) == "dev" and d.extraido and d.variable not in _ATRIBUTOS
    ]


def escribir_etiquetas(
    ruta: Path, datos: list[Dato], particion: dict[str, str], calificadoras: dict[str, str | None],
) -> None:
    """Escribe `etiquetas.jsonl` solo con los datos extraídos de `dev` (nunca `test` ni `holdout`)."""
    lineas = [
        json.dumps({
            "doc_id": d.doc_id,
            "clave": d.clave,
            "variable": d.variable,
            "tipo_dato": _tipo_dato(d.variable),
            "veredicto": d.tipo,
            "calificadora": calificadoras.get(d.doc_id),
            "metodo": d.metodo,
            "origen": d.origen,
            "senales": list(d.senales),
            "cerrado_candidato": d.cerrado_candidato,
        }, ensure_ascii=False)
        for d in _principales_dev(datos, particion)
    ]
    ruta.write_text("\n".join(lineas) + ("\n" if lineas else ""), encoding="utf-8")


def _tasa_confianza(items: list[Dato]) -> dict:
    aciertos = sum(d.correcto for d in items)
    return {"total": len(items), "aciertos": aciertos, "precision": aciertos / len(items) if items else None}


def resumen_confianza(
    datos: list[Dato], particion: dict[str, str], calificadoras: dict[str, str | None],
) -> dict:
    """Tabla «¿Las señales sirven?» y desempeño de `cerrado_candidato` por grupo (solo `dev`)."""
    principales = _principales_dev(datos, particion)
    senales = sorted({s for d in principales for s in d.senales})
    por_senal = {
        s: {
            "con": _tasa_confianza([d for d in principales if s in d.senales]),
            "sin": _tasa_confianza([d for d in principales if s not in d.senales]),
        }
        for s in senales
    }
    grupos = _por(
        principales,
        lambda d: router.nombre_grupo(calificadoras.get(d.doc_id), _tipo_dato(d.variable), d.origen),
    )
    cfg = router.cargar_config()
    por_grupo = {}
    for nombre, items in sorted(grupos.items()):
        cands = [d for d in items if d.cerrado_candidato]
        bien = sum(d.correcto for d in cands)
        errores = len(cands) - bien
        por_grupo[nombre] = {
            "total": len(items),
            "candidatos": len(cands),
            "candidatos_bien": bien,
            "errores": errores,
            "precision": bien / len(cands) if cands else None,
            "cobertura": len(cands) / len(items) if items else None,
            "cota": router.cota_error(len(cands), errores),
            "habilitaria": router.habilita(len(cands), errores, cfg.tope_error, cfg.minimo_etiquetas),
        }
    return {"por_senal": por_senal, "por_grupo": por_grupo}


def markdown_confianza(conf: dict) -> list[str]:
    """Sección `## ¿Las señales sirven?` del reporte Markdown (solo `dev`)."""
    lineas = [
        "## ¿Las señales sirven?", "", "Solo `dev`.", "",
        "| Señal | Con señal (n) | Acierto con | Sin señal (n) | Acierto sin |",
        "|---|---|---|---|---|",
    ]
    for s, c in conf["por_senal"].items():
        lineas.append(
            f"| `{s}` | {c['con']['total']} | {_pct(c['con']['precision'])} | "
            f"{c['sin']['total']} | {_pct(c['sin']['precision'])} |"
        )
    lineas += [
        "",
        "| Grupo | Extraídos | Candidatos | Bien | Precisión candidatos | Cobertura | "
        "Cota 95 % | Habilitaría |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for g, c in conf["por_grupo"].items():
        hab = "sí" if c["habilitaria"] else "no"
        lineas.append(
            f"| {g} | {c['total']} | {c['candidatos']} | {c['candidatos_bien']} | "
            f"{_pct(c['precision'])} | {_pct(c['cobertura'])} | {_pct(c['cota'])} | {hab} |"
        )
    return [*lineas, ""]
