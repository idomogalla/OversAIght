"""Señales determinísticas de confianza, condición `cerrado_candidato` y puntaje de cola (D02)."""
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

import yaml

from oversaight import catalog, ratios, rutas
from oversaight.documento import Documento, Tabla
from oversaight.escalas import Escala
from oversaight.extraccion import tablas, ubicar
from oversaight.extraccion.crudos import CeldaLeida, Resultado
from oversaight.numbers import contar_numeros, esta, fold, parse_value, token
from oversaight.perfiles import Variante
from oversaight.ratios import comparar
from oversaight.schema import (
    Evidence,
    MetricObservation,
    QualitativeFactor,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
)
from oversaight.validacion import Incidencia, cita_en_bloque, validar

DatoContrato = MetricObservation | RatingObservation | QualitativeFactor | ReportInfo
_SEPARADOR_4_DIGITOS = re.compile(r"^\d+[.,]\d{4}$")
_FALTA_REGLA = {
    "periodo_sin_encabezado", "periodo_sin_cierre", "periodo_sin_meses", "periodo_sin_tipo",
    "monto_sin_escala", "nota_sin_instrumento",
}
_NO_BLOQUEA_LLM = {
    "llm_propuesta_verificada", "null_confirmado", "llm_agotado", "coincide_reglas_llm",
    "difiere_reglas_llm", "periodo_por_convencion",
}
_COMPLETA_PREFIJO = "llm_completo_"
_INCONSISTENTES_D10 = {"difiere_en_otra_tabla", "margen_inconsistente", "deuda_neta_mayor_que_bruta"}
_REVISION_CRITICA = {
    "value_wrong_column", "kind_mismatch", "interim_12m", "short_fiscal_year",
    "nota_fuera_de_escala", "quote_wrong_page",
}

ETIQUETAS: dict[str, tuple[str, bool]] = {
    "alias_exacto": ("alias exacto", True),
    "alias_parcial": ("alias parcial", True),
    "celda_con_un_solo_numero": ("un solo número en la celda", True),
    "periodo_reconocido": ("período reconocido", True),
    "literal_ambiguo": ("literal ambiguo", False),
    "tabla_sospechosa": ("tabla sospechosa", False),
    "celdas_descartadas": ("celdas descartadas en el informe", False),
    "tabla_partida_entre_paginas": ("tabla partida entre páginas", False),
    "ocr_aplicado": ("página con OCR", False),
    "coincide_en_otra_tabla": ("coincide en otra tabla", True),
    "difiere_en_otra_tabla": ("difiere en otra tabla", False),
    "margen_consistente": ("margen consistente", True),
    "margen_inconsistente": ("margen inconsistente", False),
    "deuda_neta_menor_que_bruta": ("deuda neta <= bruta", True),
    "deuda_neta_mayor_que_bruta": ("deuda neta > bruta", False),
    "bloque_existe": ("bloque existente", True),
    "cita_literal_encontrada": ("cita literal encontrada", True),
    "numero_en_cita": ("valor en la cita", True),
    "periodo_en_encabezado": ("período en encabezado", True),
    "escala_en_encabezado": ("escala en encabezado", True),
    "fila_con_alias": ("fila con alias", True),
    "clave_completa": ("clave completa", True),
    "coincide_reglas_llm": ("LLM coincide con reglas", True),
    "difiere_reglas_llm": ("LLM difiere de reglas", False),
    "lecturas_unanimes": ("lecturas unánimes", True),
    "metodo_regla": ("método regla", True),
    "metodo_llm": ("método LLM", True),
    "metodo_humano": ("método humano", True),
}


@dataclass(frozen=True)
class ContextoLLM:
    """Evidencia del completado con LLM asociada a un dato (origen, fragmento, lecturas y versión)."""

    origen: Literal["null", "incidencia"]
    tipo: str
    fragmento: str | None
    lecturas: tuple[dict, ...]
    lecturas_factor: tuple[dict, ...] = ()
    version: str | None = None
    propuesta_id: int | None = None  # la fila de `propuesta_llm` de la que salió


@dataclass(frozen=True)
class ContextoConfianza:
    """Entradas opcionales del pipeline para enriquecer la evaluación de confianza."""

    resultado: Resultado | None = None
    variante: Variante | None = None
    escalas: Mapping[str, Escala] | None = None
    contextos_llm: Mapping[str, ContextoLLM] | None = None


@dataclass(frozen=True)
class ResultadoDato:
    """Resultado de confianza para un dato de la extracción."""

    ruta: str
    tipo_dato: str
    senales: tuple[str, ...]
    cerrado_candidato: bool
    faltantes: tuple[str, ...]
    incidencias: tuple[Incidencia, ...]
    puntaje: float


def _sin_signo_cuerpo(literal: str) -> str:
    texto = re.sub(r"\s", "", literal).lstrip("<>")
    texto = re.sub(r"^(?:u\$s|us\$|\$)", "", texto, flags=re.IGNORECASE).rstrip("xX%")
    if texto.startswith("(") and texto.endswith(")"):
        texto = texto[1:-1]
    return texto.lstrip("+-")


def _literal_ambiguo(literal: str, sin_perfil: bool) -> bool:
    if parse_value(literal).ambiguo:
        return True
    cuerpo = _sin_signo_cuerpo(literal)
    if _SEPARADOR_4_DIGITOS.fullmatch(cuerpo):
        return True
    return sin_perfil and ("." in cuerpo or "," in cuerpo)


def _unidas(contexto: ContextoConfianza) -> list[list[str]]:
    return contexto.resultado.unidas if contexto.resultado else []


def _fila_sospechosa(tabla: Tabla, rotulo: str, regs: list[CeldaLeida]) -> bool:
    if any(c.numeros_en_celda >= 2 for c in regs):
        return True
    for fila in tabla.filas:
        if fold(fila[0].texto) == fold(rotulo):
            return any(contar_numeros(c.texto) >= 2 for c in fila[1:])
    return False


def senales_tabla(
    dato: DatoContrato, ruta: str, documento: Documento, contexto: ContextoConfianza,
) -> list[str]:
    """Señales de la familia de tabla para una métrica (o de OCR/tabla en cualquier dato)."""
    senales: list[str] = []
    ev = dato.evidence[0]
    if any(e.page in documento.paginas_ocr for e in dato.evidence):
        senales.append("ocr_aplicado")
    ubicada = ubicar.de_ref(documento, ev.bloque_ref, _unidas(contexto))
    tabla = ubicada.tabla if ubicada else None
    if contexto.resultado is not None and contexto.resultado.celdas_descartadas > 0:
        senales.append("celdas_descartadas")
    if not isinstance(dato, MetricObservation):
        return senales
    return senales + _senales_celda(dato, ruta, tabla, contexto)


def _senales_celda(
    m: MetricObservation, ruta: str, tabla: Tabla | None, contexto: ContextoConfianza,
) -> list[str]:
    senales: list[str] = []
    res = contexto.resultado
    reg = next((r for r in res.registros if r.ruta == ruta), None) if res else None
    celdas_reg = [r.crudo for r in res.registros if isinstance(r.crudo, CeldaLeida)] if res else []
    if reg is not None and isinstance(reg.crudo, CeldaLeida):
        senales.append("alias_exacto" if reg.crudo.coincidencia == "exacto" else "alias_parcial")
        if reg.crudo.numeros_en_celda == 1:
            senales.append("celda_con_un_solo_numero")
        if reg.crudo.periodo_reconocido:
            senales.append("periodo_reconocido")
    sin_perfil = res is not None and res.perfil is None
    if _literal_ambiguo(m.value_raw, sin_perfil):
        senales.append("literal_ambiguo")
    if tabla is not None:
        mismos = [
            c for c in celdas_reg
            if c.procedencia.bloque_ref == tabla.bloque_ref and fold(c.rotulo) == fold(m.label_original)
        ]
        if _fila_sospechosa(tabla, m.label_original, mismos):
            senales.append("tabla_sospechosa")
    return senales


_MAPA_D10 = {
    ("mismo_dato_dos_tablas", "consistente"): "coincide_en_otra_tabla",
    ("mismo_dato_dos_tablas", "inconsistente"): "difiere_en_otra_tabla",
    ("margen", "consistente"): "margen_consistente",
    ("margen", "inconsistente"): "margen_inconsistente",
    ("deuda_neta_contra_bruta", "consistente"): "deuda_neta_menor_que_bruta",
    ("deuda_neta_contra_bruta", "inconsistente"): "deuda_neta_mayor_que_bruta",
}


def senales_coherencia(extraccion: ReportExtraction) -> dict[str, list[str]]:
    """Señales de coherencia intra-informe (D10) por ruta de métrica; `no_calculable` no deja señal."""
    por_ref: dict[tuple[str, str | None], list[str]] = {}
    comps = (
        comparar.comparar_dos_tablas(extraccion.metrics)
        + comparar.comparar_margen(extraccion.metrics)
        + comparar.comparar_deuda(extraccion.metrics)
    )
    for comp in comps:
        senal = _MAPA_D10.get((comp.comparacion, comp.estado))
        if senal is None:
            continue
        for ref in comp.involucrados:
            por_ref.setdefault((ref.clave, ref.bloque_ref), []).append(senal)
    salida: dict[str, list[str]] = {}
    for idx, m in enumerate(extraccion.metrics):
        clave = (ratios.derivados.clave_metrica(m), m.evidence[0].bloque_ref)
        if senales := por_ref.get(clave):
            salida[f"metrics[{idx}]"] = list(dict.fromkeys(senales))
    return salida


def _bloque_existe(documento: Documento, bloque_ref: str | None) -> bool:
    if not bloque_ref:
        return False
    return ubicar.de_ref(documento, bloque_ref) is not None or any(
        i.bloque_ref == bloque_ref for i in documento.items
    )


def _clave_completa(dato: DatoContrato) -> bool:
    if isinstance(dato, MetricObservation):
        ok_p = None not in (dato.period_end, dato.period_months, dato.period_type, dato.value)
        return ok_p and (dato.kind != "currency" or dato.scale is not None)
    if isinstance(dato, RatingObservation):
        return bool(dato.instrument and dato.instrument_type and dato.rating)
    if isinstance(dato, QualitativeFactor):
        return bool(dato.category and dato.polarity)
    return bool(dato.issuer_name and dato.report_date)


def _reconocer_rotulo(rotulo: str, variante: Variante | None) -> str | None:
    if variante is not None:
        rec = variante.reconocer(rotulo)
        return rec.metric if rec else None
    rec = catalog.reconocer(rotulo, catalog.indice({}))
    return rec.metric if rec else None


def _fila_de_cita(tabla: Tabla, ev: Evidence, valor: str) -> int | None:
    """La fila de la tabla cuyo texto («celda | celda», como el fragmento) tiene la cita y el valor; si
    ninguna tiene los dos, la primera con la cita. Una cita de varias filas (encabezado y dato) da la última
    de sus filas que tiene el valor."""
    lineas = [" | ".join(c.texto for c in fila) for fila in tabla.filas]
    con_cita = [i for i, linea in enumerate(lineas) if esta(ev.quote, linea)]
    if con_cita:
        return next((i for i in con_cita if token(valor, lineas[i])), con_cita[0])
    dentro = [i for i, linea in enumerate(lineas) if esta(linea, ev.quote) and token(valor, linea)]
    return dentro[-1] if dentro else None


def _senales_tabla_evidencia(
    m: MetricObservation, ev: Evidence, documento: Documento,
    contexto: ContextoConfianza, fragmento: str | None,
) -> list[str]:
    """Fila, período y escala del valor citado, con lo que rige en su fila al recorrer la tabla citada como
    la leyeron las reglas, unida a su continuación (el fragmento del LLM son filas de esa tabla). Un fragmento
    que no es una tabla no da estas señales. `tabla_partida_entre_paginas`: el período del valor sale de un
    encabezado de otra página (la tabla la unió la ingesta o las reglas)."""
    ubicada = ubicar.de_ref(documento, ev.bloque_ref, _unidas(contexto))
    if ubicada is None or (fragmento is not None and "|" not in fragmento):
        return []
    tabla, variante = ubicada.tabla, contexto.variante
    indice = _fila_de_cita(tabla, ev, m.value_raw)
    if indice is None:
        return []
    fila = tabla.filas[indice]
    senales = ["fila_con_alias"] if _reconocer_rotulo(fila[0].texto, variante) == m.metric else []
    columnas = [c.columna for c in fila[1:] if token(m.value_raw, c.texto)]
    if variante is None or not columnas:
        return senales
    vigente = tablas.vigentes(ubicada, variante)[indice]
    if vigente.fila_periodos is not None:
        paginas = tabla.paginas_por_fila
        del_encabezado, del_valor = paginas[vigente.fila_periodos], paginas[indice]
        if None not in (del_encabezado, del_valor) and del_encabezado != del_valor:
            senales.append("tabla_partida_entre_paginas")
    esperado = (m.period_end, m.period_months, m.period_type)
    if any((p.fin, p.meses, p.tipo) == esperado for p in (vigente.periodo(variante, c) for c in columnas)):
        senales.append("periodo_en_encabezado")
    if m.kind == "currency" and m.scale is not None and vigente.unidad.get("escala") == m.scale:
        senales.append("escala_en_encabezado")
    return senales


def _cita_encontrada(documento: Documento, ev: Evidence, ctx_llm: ContextoLLM | None,
                     unidas: list[list[str]]) -> bool:
    """La cita, en el bloque citado. Del LLM sobre texto (una sección o la portada), el bloque que guarda la
    evidencia es el primero del fragmento: ahí la cita se busca en el fragmento del pedido."""
    if ctx_llm and ctx_llm.fragmento and ubicar.de_ref(documento, ev.bloque_ref) is None:
        return _bloque_existe(documento, ev.bloque_ref) and esta(ev.quote, ctx_llm.fragmento)
    return cita_en_bloque(documento, ev, unidas)


def senales_evidencia(
    dato: DatoContrato, documento: Documento, contexto: ContextoConfianza,
    ctx_llm: ContextoLLM | None, incidencias: list[Incidencia],
) -> list[str]:
    """Señales de evidencia: bloque, cita literal, valor en cita, posición en tabla y clave completa."""
    ev_principal = (
        dato.evidence[-1]
        if (ctx_llm and ctx_llm.origen == "incidencia" and len(dato.evidence) > 1)
        else dato.evidence[0]
    )
    senales: list[str] = []
    if _bloque_existe(documento, ev_principal.bloque_ref):
        senales.append("bloque_existe")
    fallas_cita = {"quote_not_found", "quote_wrong_page", "page_out_of_range", "evidence_unverifiable"}
    if _cita_encontrada(documento, ev_principal, ctx_llm, _unidas(contexto)) and not any(
            inc.codigo in fallas_cita for inc in incidencias):
        senales.append("cita_literal_encontrada")
    cita_num = (
        dato.value_raw if isinstance(dato, MetricObservation)
        else dato.rating if isinstance(dato, RatingObservation) else None
    )
    if cita_num and token(cita_num, ev_principal.quote):
        senales.append("numero_en_cita")
    if isinstance(dato, MetricObservation):
        frag = ctx_llm.fragmento if ctx_llm else None
        senales.extend(_senales_tabla_evidencia(dato, ev_principal, documento, contexto, frag))
    if _clave_completa(dato):
        senales.append("clave_completa")
    return list(dict.fromkeys(senales))


def _mismo_valor(a: str, b: str) -> bool:
    """El mismo valor normalizado: «2» y «2,0» coinciden, «2» y «2,4» no. Las lecturas citan la misma celda,
    así que no hay redondeo que tolerar (la media unidad del literal más preciso es igualdad)."""
    pa, pb = parse_value(a), parse_value(b)
    return pa.value is not None and pa.value == pb.value and pa.qualifier == pb.qualifier


def _respuesta_metrica(dato: MetricObservation, lectura: dict) -> dict | None:
    """La respuesta de la lectura para la métrica y el período del dato. Si el pedido traía el período, el
    LLM puede devolver solo una parte del encabezado («2.018» de «2.018 12 meses»): con una sola respuesta
    de la métrica, es esa."""
    propias = [r["respuesta"] for r in lectura.get("respuestas", [])
               if r.get("verificada") and r["respuesta"].get("metrica") == dato.metric]
    mismo = [r for r in propias if fold(r.get("periodo") or "") == fold(dato.period_raw or "")]
    return mismo[0] if mismo else propias[0] if len(propias) == 1 else None


def _metricas_unanimes(dato: MetricObservation, lecturas: tuple[dict, ...]) -> bool:
    elegidas = [None if lectura.get("fallo") else _respuesta_metrica(dato, lectura) for lectura in lecturas]
    if None in elegidas:
        return False
    prim = elegidas[0]
    campos = ("cierre", "meses", "tipo_periodo") + (("escala",) if dato.kind == "currency" else ())
    return all(
        _mismo_valor(prim["valor"], r["valor"]) and all(r.get(c) == prim.get(c) for c in campos)
        for r in elegidas[1:]
    )


def _lecturas_unanimes(dato: DatoContrato, ctx_llm: ContextoLLM | None) -> bool:
    if ctx_llm is None or ctx_llm.origen != "null" or len(ctx_llm.lecturas) < 2:
        return False
    if ctx_llm.tipo == "factores":
        if len(ctx_llm.lecturas_factor) != len(ctx_llm.lecturas):
            return False
        pares = {(lf.get("category"), lf.get("polarity")) for lf in ctx_llm.lecturas_factor}
        return len(pares) == 1 and None not in next(iter(pares))
    if ctx_llm.tipo == "metricas" and isinstance(dato, MetricObservation):
        return _metricas_unanimes(dato, ctx_llm.lecturas)
    canon = set()
    for lectura in ctx_llm.lecturas:
        respuesta = None if lectura.get("fallo") else _respuesta_de(dato, lectura)
        if respuesta is None:
            return False
        canon.add(_sin_cita(dato, respuesta))
    return len(canon) == 1


# La perspectiva también: si las lecturas no coinciden en ella, el dato no es unánime.
_NOTA_COMPARADA = ("instrumento", "nota", "tipo_instrumento", "alcance", "perspectiva")


def _respuesta_de(dato: DatoContrato, lectura: dict) -> dict | None:
    """La respuesta verificada de la lectura que corresponde al dato: en una nota, la de su instrumento y su
    nota (el pedido trae todas las de la sección); si no, la única."""
    verificadas = [r["respuesta"] for r in lectura.get("respuestas", []) if r.get("verificada")]
    if isinstance(dato, RatingObservation):
        clave = (fold(dato.instrument or ""), fold(dato.rating))
        return next((r for r in verificadas
                     if (fold(r.get("instrumento") or ""), fold(r.get("nota") or "")) == clave), None)
    return verificadas[0] if len(verificadas) == 1 else None


def _sin_cita(dato: DatoContrato, respuesta: dict) -> str:
    """Lo que se compara entre lecturas, sin las citas (dos lecturas pueden citar tramos distintos)."""
    if isinstance(dato, RatingObservation):
        return "|".join(fold(str(respuesta.get(k) or "")) for k in _NOTA_COMPARADA)
    return json.dumps({k: v for k, v in respuesta.items() if not k.startswith("cita")}, sort_keys=True)


def senales_segunda_lectura(dato: DatoContrato, ctx_llm: ContextoLLM | None) -> list[str]:
    """Señales de coincidencia entre reglas y LLM o unanimidad entre lecturas del LLM."""
    rev_senales = dato.revision.senales if dato.revision else []
    senales = [s for s in rev_senales if s in ("coincide_reglas_llm", "difiere_reglas_llm")]
    if _lecturas_unanimes(dato, ctx_llm):
        senales.append("lecturas_unanimes")
    return senales


def senales_metodo(dato: DatoContrato) -> list[str]:
    """Señal del método de extracción (`metodo_regla`, `metodo_llm`, `metodo_humano`)."""
    metodo = getattr(dato, "metodo_extraccion", None)
    return [f"metodo_{metodo}"] if metodo else []


def _incidencias_revision_dato(
    dato: DatoContrato, senales: set[str], origen: str | None,
) -> list[str]:
    rev = dato.revision.senales if dato.revision else []
    faltantes: list[str] = []
    for sig in rev:
        if sig in _NO_BLOQUEA_LLM or sig.startswith(_COMPLETA_PREFIJO):
            continue
        resuelta = (
            origen == "incidencia"
            and sig in _FALTA_REGLA
            and {"clave_completa", "coincide_reglas_llm"} <= senales
        )
        if not resuelta:
            faltantes.append(sig)
    return faltantes


def _condiciones_por_tipo(
    dato: DatoContrato, senales: set[str], origen: str | None,
) -> list[str]:
    if isinstance(dato, MetricObservation):
        req = [
            "cita_literal_encontrada", "numero_en_cita", "clave_completa",
            "periodo_en_encabezado", "fila_con_alias",
        ]
        if dato.kind == "currency":
            req.append("escala_en_encabezado")
    elif isinstance(dato, RatingObservation):
        req = ["cita_literal_encontrada", "numero_en_cita", "clave_completa"]
    else:
        req = ["cita_literal_encontrada", "clave_completa"]
    faltantes = [c for c in req if c not in senales]
    segunda = "coincide_reglas_llm" if origen == "incidencia" else "lecturas_unanimes"
    if segunda not in senales:
        faltantes.append(segunda)
    return faltantes


def es_cerrado_candidato(
    dato: DatoContrato,
    senales: Iterable[str],
    incidencias: Iterable[Incidencia],
    origen: str | None,
) -> tuple[bool, tuple[str, ...]]:
    """Regla transparente de `cerrado_candidato` y lista de motivos que faltaron."""
    if isinstance(dato, ReportInfo):
        return False, ("no_aplica_informe",)
    es_llm = getattr(dato, "metodo_extraccion", None) == "llm" or origen == "incidencia"
    if not es_llm or getattr(dato, "origin", None) == "derived":
        return False, ("metodo_no_llm",)
    senales = tuple(senales)
    conj = set(senales)
    faltantes = [
        inc.codigo for inc in incidencias
        if inc.severidad == "bloquea" or inc.codigo in _REVISION_CRITICA
    ]
    faltantes.extend(_incidencias_revision_dato(dato, conj, origen))
    faltantes.extend(s for s in senales if s in _INCONSISTENTES_D10)
    faltantes.extend(_condiciones_por_tipo(dato, conj, origen))
    unicas = tuple(dict.fromkeys(faltantes))
    return not unicas, unicas


def cargar_pesos() -> tuple[float, dict[str, float]]:
    """Carga `base` y `pesos` desde `config/sistema/confianza.yaml`."""
    datos = yaml.safe_load(rutas.config_confianza().read_text(encoding="utf-8")) or {}
    return float(datos.get("base", 0.5)), {k: float(v) for k, v in (datos.get("pesos") or {}).items()}


def calcular_puntaje(senales: Iterable[str], base: float, pesos: Mapping[str, float]) -> float:
    """Puntaje 0-1 reproducible derivado de las señales y pesos de configuración."""
    total = base + sum(pesos.get(s, 0.0) for s in dict.fromkeys(senales))  # en orden: la suma es la misma
    return round(max(0.0, min(1.0, total)), 4)


def _evaluar_dato(
    ruta: str, tipo: str, dato: DatoContrato, contexto: ContextoConfianza,
    extras: tuple[Documento, list[str], list[Incidencia], tuple[float, Mapping[str, float]]],
) -> ResultadoDato:
    documento, coh, incs, (base, pesos) = extras
    ctx_llm = (contexto.contextos_llm or {}).get(ruta)
    origen = ctx_llm.origen if ctx_llm else None
    senales = tuple(dict.fromkeys(
        senales_tabla(dato, ruta, documento, contexto)
        + coh
        + senales_evidencia(dato, documento, contexto, ctx_llm, incs)
        + senales_segunda_lectura(dato, ctx_llm)
        + senales_metodo(dato)
    ))
    candidato, faltantes = es_cerrado_candidato(dato, senales, incs, origen)
    puntaje = calcular_puntaje(senales, base, pesos)
    return ResultadoDato(ruta, tipo, senales, candidato, faltantes, tuple(incs), puntaje)


def evaluar_informe(
    extraccion: ReportExtraction, documento: Documento, contexto: ContextoConfianza | None = None,
) -> dict[str, ResultadoDato]:
    """Calcula validación, señales, `cerrado_candidato` y puntaje de todos los datos del informe."""
    ctx = contexto or ContextoConfianza()
    pesos = cargar_pesos()
    incidencias = validar(extraccion, documento, ctx.variante, ctx.escalas, _unidas(ctx))
    coherencia = senales_coherencia(extraccion)
    pares: list[tuple[str, str, DatoContrato]] = [("report", "informe", extraccion.report)]
    pares += [(f"metrics[{i}]", "metrica", m) for i, m in enumerate(extraccion.metrics)]
    pares += [(f"ratings[{i}]", "nota", r) for i, r in enumerate(extraccion.ratings)]
    pares += [(f"factors[{i}]", "factor", f) for i, f in enumerate(extraccion.factors)]
    return {
        ruta: _evaluar_dato(
            ruta, tipo, dato, ctx, (documento, coherencia.get(ruta, []), incidencias.get(ruta, []), pesos),
        )
        for ruta, tipo, dato in pares
    }


def serializar(resultados: Mapping[str, ResultadoDato]) -> dict[str, dict[str, Any]]:
    """Convierte el mapa de resultados a diccionarios JSON-serializables (por ruta)."""
    return {
        ruta: {
            "tipo_dato": r.tipo_dato,
            "senales": list(r.senales),
            "cerrado_candidato": r.cerrado_candidato,
            "faltantes": list(r.faltantes),
            "incidencias": [
                {"codigo": i.codigo, "severidad": i.severidad, "mensaje": i.mensaje} for i in r.incidencias
            ],
            "puntaje": r.puntaje,
        }
        for ruta, r in resultados.items()
    }

# Lo que la bandeja dice de un dato en revisión, en palabras: la primera de estas señales que tenga.
_MOTIVO_SENAL = {
    "periodo_sin_cierre": "Falta el cierre", "monto_sin_escala": "Falta la escala",
    "instrumento_sin_escala": "Falta la escala de la nota", "periodo_sin_meses": "Faltan los meses",
    "periodo_sin_tipo": "Falta el tipo de período", "periodo_sin_encabezado": "Falta el encabezado",
    "periodo_por_convencion": "Período supuesto", "ltm_no_dura_12": "LTM sin 12 meses",
    "nota_sin_instrumento": "Falta el instrumento", "nota_fuera_de_escala": "Nota fuera de escala",
    "nota_con_desde": "Nota con «desde»", "operando_pendiente": "Sale de un dato pendiente",
}


def _por_ia(metodo: str | None, senales: list[str], vacio: bool) -> str | None:
    """Qué hizo el LLM con el dato (las señales las deja `completado.aplicar`): lo encontró donde las reglas
    no leyeron nada, no lo encontró, leyó otro valor, completó campos que faltaban o confirmó las reglas."""
    if metodo == "llm":
        return "No encontrado" if vacio else "Encontrado con IA"
    if "difiere_reglas_llm" in senales:
        return "La IA leyó otro valor"
    if any(s.startswith("llm_completo_") for s in senales):
        return "Corregido con IA"
    return "Validado con IA" if "coincide_reglas_llm" in senales else None


def motivos_legibles(motivo: str, metodo: str | None, senales: Iterable[str],
                     ilegible: bool = False, vacio: bool = False) -> list[tuple[str, str]]:
    """Todos los motivos de revisión de un dato, en palabras simples y con su clase (`ilegible`, `bloqueado`,
    `duplicado`, `informe`, `llm` o `senal`): «Valor ilegible» (el literal no se lee como número),
    «Bloqueada», «Leída dos veces», «Revisiones distintas», «Espera al informe», lo que hizo la IA
    («La IA no lo verificó» con `llm_agotado`; si no, «Encontrado con IA», «Validado con IA», «Corregido con
    IA»…, con `vacio` un dato sin valor, o «Pasó por la IA» con `llm`) y cada señal conocida («Falta el
    cierre»…). Sin ninguno, el nombre de su primera señal o «Para revisar»."""
    senales = list(senales)
    motivos = [("Valor ilegible", "ilegible")] if ilegible else []
    motivos += [m for m, si in ((("Bloqueada", "bloqueado"), motivo == "bloqueado"),
                                (("Leída dos veces", "duplicado"), motivo == "duplicado"),
                                (("Revisiones distintas", "duplicado"), motivo == "conflicto_humano"),
                                (("Espera al informe", "informe"), motivo == "informe_pendiente")) if si]
    agotado = "La IA no lo verificó" if motivo == "llm_agotado" else None
    if ia := agotado or _por_ia(metodo, senales, vacio) or ("Pasó por la IA" if motivo == "llm" else None):
        motivos.append((ia, "llm"))
    motivos += [(_MOTIVO_SENAL[s], "senal") for s in senales if s in _MOTIVO_SENAL]
    if not motivos:
        motivos = [(senales[0].replace("_", " ").capitalize() if senales else "Para revisar", "senal")]
    return list(dict.fromkeys(motivos))


def motivo_legible(motivo: str, metodo: str | None, senales: Iterable[str],
                   ilegible: bool = False) -> tuple[str, str]:
    """El primero de `motivos_legibles`: el que nombra una barra de la bandeja."""
    return motivos_legibles(motivo, metodo, senales, ilegible)[0]


def senales_en_contra(confianza: Mapping[str, Any]) -> list[str]:
    """Las señales de confianza de un dato que juegan en contra, en palabras (sin puntaje)."""
    etiquetas = [ETIQUETAS.get(s, (s.replace("_", " "), True)) for s in confianza.get("senales") or []]
    return [texto for texto, positiva in etiquetas if not positiva]
