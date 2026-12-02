"""Escritura de un informe en la base: cada dato versionado con su UUID, en una sola transacción.

`preparar` arma el informe sin tocar la base (en `extraer` en paralelo corre en un proceso hijo) y
`guardar_filas` lo escribe con el bloqueo tomado (solo el proceso principal escribe); `guardar` hace las dos.

`guardar` sirve a `extraer` y a `completar`, y compara lo nuevo con lo vigente:
- `extraer` (`comando="extraer"`, también `cargar --run`) abre una ejecución: cada dato recibe un UUID y sus
  versiones `reglas` (`calculo` si es un derivado; `llm` si viene del LLM, en `cargar` de una corrida de
  `completar`) y `ruteo`; reemplaza los fragmentos y deja
  `catalogo.extraccion_id` (la extracción vigente) y `catalogo.fecha_impresa` en esta ejecución.
- `completar` escribe sobre la extracción vigente: a un dato que cambió (el LLM lo completó, o un derivado que
  se recalculó) le agrega su versión `llm` o `calculo` y un `ruteo`; uno nuevo recibe su UUID; a uno igual,
  solo un `ruteo` si el router decide otra cosa y ninguna persona lo revisó.

Cada dato se reconoce por su `ruta`: la posición en la lista de las reglas (`metrics[3]`), que no cambia
aunque el LLM le complete el período; un derivado, por su clave (`derivado|…`); uno que agregó el LLM, por su
lista, su clave y el orden entre los de igual clave (`metrics+…#1`); un `null` del LLM, por su campo
(`null:metrics.ventas`). Si lo que leen hoy las reglas no es lo que se guardó al extraer, `completar` falla:
hay que reextraer.

`router.decidir` da `ruteo` y `motivo`. El informe queda pendiente si falta extracción, CUIT o fecha válidos,
o si la fecha impresa no coincide con la del catálogo: entonces todos sus datos van a revisión con
`informe_pendiente`, con las señales del informe. Dos datos de la misma clave que dicen lo mismo se guardan
una vez; si dicen otra cosa, los dos van a revisión (`duplicado`). Si algo falla, `ROLLBACK`.
"""
import json
import sqlite3
import uuid
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from oversaight import router, secciones
from oversaight.base import catalogo, claves, fragmentos
from oversaight.catalog import POR_ID
from oversaight.confianza import ContextoLLM
from oversaight.documento import Documento
from oversaight.numbers import ESCALAS
from oversaight.ratios.derivados import claves_resueltas
from oversaight.schema import MetricObservation, QualitativeFactor, RatingObservation, ReportExtraction

Comando = Literal["extraer", "completar"]


@dataclass(frozen=True)
class Paquete:
    """Lo que se escribe de un informe: extracción (con lo del LLM), documento ingerido, confianza, contexto
    del LLM por ruta, `null` del LLM y la extracción de las reglas sola (para reconocer cada dato)."""

    extraccion: ReportExtraction | None
    documento: Documento
    confianza: Mapping[str, dict] | None = None
    contextos_llm: Mapping[str, ContextoLLM] | None = None
    nulos_llm: tuple[router.EntradaNull, ...] = ()
    reglas: ReportExtraction | None = None  # sin ella, la extracción misma
    comando: Comando = "extraer"  # `completar` escribe sobre la extracción vigente


Dato = MetricObservation | RatingObservation | QualitativeFactor
_NULOS_ENTEROS = ("metricas", "notas", "factores")  # pedidos `null` de un dato entero
RUTA_NULL = "null:"
_MARCAS = ("llm_propuesta_verificada", "null_confirmado", "llm_agotado")
# Columna de `metrica` -> campo de la métrica del contrato (también las claves de una corrección).
CAMPOS_HECHO = {"concepto": "metric", "etiqueta_original": "label_original", "valor_literal": "value_raw",
                "valor": "value", "tipo": "kind", "moneda": "currency", "escala": "scale",
                "base_monetaria": "currency_basis", "periodo_original": "period_raw",
                "fecha_cierre": "period_end", "meses": "period_months", "tipo_periodo": "period_type",
                "origen": "origin"}
# Lo que una versión nueva de los datos no hereda de la anterior: se rutea y se revisa de nuevo.
_SIN_HEREDAR = {"ruteo": None, "motivo": None, "confianza": "{}", "cerrado_candidato": None, "puntaje": None,
                "decision": None, "autor": None, "notas": None, "duracion_seg": None, "propuesta_id": None}
_PESOS_CUIT = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
_EMISOR = """INSERT INTO emisor (cuit, nombre) VALUES (?, ?)
    ON CONFLICT (cuit) DO UPDATE SET nombre = COALESCE(excluded.nombre, emisor.nombre)"""
_EJECUCION = """INSERT INTO ejecucion (ejecucion_id, comando, commit_git, config_hash, inicio)
    VALUES (?, ?, ?, ?, ?) ON CONFLICT (ejecucion_id) DO NOTHING"""
# Las versiones `ruteo` con autor las escribe la resolución del informe (`revision`).
_RESUELTO = " UNION ALL ".join(
    f"""SELECT 1 FROM {tabla} m JOIN catalogo c ON c.doc_id = m.doc_id AND c.extraccion_id = m.extraccion_id
        WHERE m.doc_id = :doc_id AND m.etapa = 'ruteo' AND m.autor IS NOT NULL"""  # noqa: S608
    for tabla in ("metrica", "calificacion", "factor"))
_FRAGMENTO = """INSERT INTO fragmento
    (doc_id, orden, seccion, seccion_padre, categoria, rotulo, pagina_desde, pagina_hasta, texto, bloque_refs)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""


def fecha_iso(texto: str | None) -> str | None:
    """La fecha ISO si existe en el calendario («2024-02-31» no), si no `None`."""
    try:
        return date.fromisoformat(texto).isoformat() if texto else None
    except ValueError:
        return None


def senales_fecha(fecha: str | None, impresa: str | None) -> list[str]:
    """Las señales de la fecha: la del catálogo (la que vale, y la que corrige una persona) contra la que
    leyeron las reglas en el PDF."""
    valida = fecha_iso(impresa)
    senales = ["fecha_invalida"] if impresa and not valida else []
    if fecha_iso(fecha) is None:
        return [*senales, "sin_fecha"]
    return senales if valida == fecha else [*senales, "fecha_no_coincide"]


def cuit_valido(cuit: str) -> bool:
    """Once dígitos con el dígito verificador correcto (módulo 11; un resto de 10 da 9)."""
    if len(cuit) != 11 or not cuit.isdigit():
        return False
    resto = 11 - sum(int(d) * peso for d, peso in zip(cuit, _PESOS_CUIT, strict=False)) % 11
    return {11: 0, 10: 9}.get(resto, resto) == int(cuit[10])


def _cabecera(fila: dict, extraccion: ReportExtraction | None, resuelto: bool) -> dict:
    """Lo que el informe dice de sí mismo contra su fila del catálogo, con su estado y sus señales. Un
    informe que una persona ya resolvió queda aprobado."""
    reporte, cuit = extraccion.report if extraccion else None, fila["cuit"]
    senales = senales_fecha(fila["fecha"], reporte.report_date if reporte else None)
    senales += ["sin_cuit"] if not cuit else [] if cuit_valido(cuit) else ["cuit_invalido"]
    senales += [] if extraccion else ["sin_extraccion"]
    # Sin emisor leído en el PDF no queda pendiente: el emisor sale del catálogo, que manda.
    senales += [s for s in (reporte.revision.senales if reporte and reporte.revision else [])
                if s != "informe_sin_emisor"]
    senales = [] if resuelto else senales
    return {"doc_id": fila["doc_id"], "cuit": cuit, "calificadora": reporte.agency if reporte else None,
            "nombre_impreso": reporte.issuer_name if reporte else None,
            "fecha_impresa": reporte.report_date if reporte else None,
            "estado": "pendiente" if senales else "aprobado", "senales": senales}


def _hecho(m: MetricObservation) -> dict:
    return {columna: getattr(m, campo) for columna, campo in CAMPOS_HECHO.items()} | {
        "valor": None if m.value is None else str(m.value),
        "anualizado": None if m.anualizado is None else int(m.anualizado)}


def _nota(r: RatingObservation) -> dict:
    return {"instrumento": r.instrument, "tipo_instrumento": r.instrument_type,
            "alcance_moneda": r.currency_scope,
            "nota": r.rating, "perspectiva": r.outlook, "rating_watch": r.rating_watch, "accion": r.action,
            "nota_anterior": r.previous_rating, "perspectiva_anterior": r.previous_outlook}


def _factor(f: QualitativeFactor) -> dict:
    return {"tipo": f.kind, "categoria": f.category, "polaridad": f.polarity, "enunciado": f.statement,
            "origen": f.origin}


# tipo de dato: (lista del contrato, tabla, columna del UUID, clave, columnas propias)
_TIPOS = {"metrica": ("metrics", "metrica", "metrica_id", claves.metrica, _hecho),
          "nota": ("ratings", "calificacion", "calificacion_id", claves.nota, _nota),
          "factor": ("factors", "factor", "factor_id", claves.factor, _factor)}


def _datos(propias, dato: Dato, extras: list[str]) -> dict:
    """Las columnas de datos de una versión: las propias del tipo, método, evidencia, señales y marca."""
    evidencia = dato.evidence[0]
    senales = [*(dato.revision.senales if dato.revision else []), *extras]
    return propias(dato) | {
        "metodo_extraccion": dato.metodo_extraccion, "pagina": evidencia.page, "cita": evidencia.quote,
        "bloque_ref": evidencia.bloque_ref,
        "evidencia": json.dumps([e.model_dump(mode="json") for e in dato.evidence], ensure_ascii=False),
        "senales": json.dumps(senales, ensure_ascii=False),
        "marca": next((marca for marca in _MARCAS if marca in senales), None)}


def _datos_null(nulo: router.EntradaNull, extras: list[str]) -> dict:
    """Un dato entero que el LLM no encontró: sin valor; una métrica lleva concepto y tipo del catálogo."""
    fila = {"metodo_extraccion": "llm", "pagina": None, "cita": None, "bloque_ref": None, "evidencia": "[]",
            "senales": json.dumps(extras), "marca": nulo.marca}
    if nulo.tipo == "metricas":
        metrica = nulo.campo.removeprefix("metrics.")
        fila |= {"concepto": metrica, "tipo": POR_ID[metrica].kind, "valor": None}
    return fila


def _repetidas(datos: list[tuple[str, Dato]]) -> tuple[set[str], set[int]]:
    """Claves con datos que dicen otra cosa, y las posiciones de los que repiten uno anterior (sobran)."""
    vistos: dict[str, set[tuple]] = {}
    sobrantes = set()
    for posicion, (clave, dato) in enumerate(datos):
        contenido = claves.contenido(dato)
        if contenido in vistos.setdefault(clave, set()):
            sobrantes.add(posicion)
        vistos[clave].add(contenido)
    return {clave for clave, contenidos in vistos.items() if len(contenidos) > 1}, sobrantes


def _campos_confianza(confianza: Mapping[str, dict] | None, ruta: str | None, *,
                      duplicada: bool = False) -> dict:
    """Columnas `confianza`, `cerrado_candidato` y `puntaje` de un dato."""
    info = (confianza or {}).get(ruta) if ruta else None
    if not info:
        return {"confianza": "{}", "cerrado_candidato": 0 if duplicada else None, "puntaje": None}
    datos = dict(info)
    candidato = datos.get("cerrado_candidato")
    if duplicada:
        candidato = False
        datos["faltantes"] = [*(f for f in datos.get("faltantes") or [] if f != "clave_repetida"),
                              "clave_repetida"]
    return {"confianza": json.dumps(datos, ensure_ascii=False),
            "cerrado_candidato": None if candidato is None else int(bool(candidato)),
            "puntaje": datos.get("puntaje")}


def _precision_base(m: MetricObservation) -> Decimal:
    """Unidad del último dígito en escala base (menor = mayor precisión)."""
    factor = ESCALAS[m.scale] if m.kind == "currency" and m.scale else Decimal(1)
    exp = min(0, m.value.as_tuple().exponent) if m.value is not None else 0
    return Decimal(1).scaleb(exp) * factor


def _resolver_consistentes(
    metricas: list[MetricObservation],
    datos: list[tuple[str, Dato]],
    repetidas: set[str],
    sobrantes: set[int],
) -> tuple[set[str], set[int]]:
    """Si dos tablas son consistentes en D10 para una clave, guarda solo la de más precisión."""
    for clave in repetidas & claves_resueltas(metricas):
        posiciones = [i for i, (c, _) in enumerate(datos) if c == clave and i not in sobrantes]
        if len({datos[i][1].evidence[0].bloque_ref for i in posiciones}) != len(posiciones):
            continue
        elegida = min(
            posiciones,
            key=lambda i: (
                _precision_base(datos[i][1]),
                1 if (datos[i][1].revision and datos[i][1].revision.estado == "pendiente") else 0,
                i,
            ),
        )
        sobrantes.update(i for i in posiciones if i != elegida)
        repetidas.discard(clave)
    return repetidas, sobrantes


def _entrada_router(doc_id: str, tipo: str, leido: tuple[str, Dato, bool], conf: dict,
                    ctx: ContextoLLM | None) -> router.EntradaDato:
    """`leido`: la clave del dato, el dato y si su clave está repetida con otro contenido."""
    clave, dato, duplicada = leido
    incidencias = tuple(inc["severidad"] for inc in (conf.get("incidencias") or ()) if "severidad" in inc)
    return router.EntradaDato(
        doc_id=doc_id, clave=clave, tipo_dato=tipo, metodo=dato.metodo_extraccion,
        origen_llm=ctx.origen if ctx else None,
        pendiente_extraccion=dato.revision is not None and dato.revision.estado == "pendiente",
        incompleto=tipo == "factor" and (dato.category is None or dato.polarity is None),
        duplicado=duplicada, incidencias_severidad=incidencias,
        sin_cierre=tipo == "metrica" and dato.origin != "derived" and dato.period_end is None)


def _lecturas(extraccion: ReportExtraction, tipo: str) -> Iterator[tuple[int, str, Dato, bool]]:
    """Lecturas que guarda la base, con la posición original y los conflictos entre duplicados."""
    lista, _, _, clave_de, _ = _TIPOS[tipo]
    datos = [(clave_de(dato), dato) for dato in getattr(extraccion, lista)]
    repetidas, sobrantes = _repetidas(datos)
    if tipo == "metrica" and repetidas:
        repetidas, sobrantes = _resolver_consistentes(extraccion.metrics, datos, repetidas, sobrantes)
    for posicion, (clave, dato) in enumerate(datos):
        if posicion not in sobrantes:
            yield posicion, clave, dato, clave in repetidas


def _items(cabecera: dict, paquete: Paquete) -> list[dict]:
    """Cada dato del informe con su `ruta` (identidad), sus columnas de datos, la etapa que lo escribe y lo
    que decidió el router."""
    extraccion, reglas = paquete.extraccion, paquete.reglas or paquete.extraccion
    pendiente = cabecera["estado"] != "aprobado"
    del_informe = cabecera["senales"] if pendiente else []
    items = []
    for tipo, (lista, _, _, _, propias) in _TIPOS.items():
        n_reglas = sum(getattr(dato, "origin", None) != "derived" for dato in getattr(reglas, lista))
        vistas = Counter()
        for posicion, clave, dato, duplicada in _lecturas(extraccion, tipo):
            ruta, derivado = f"{lista}[{posicion}]", getattr(dato, "origin", None) == "derived"
            vistas[clave] += not derivado and posicion >= n_reglas
            identidad = (f"derivado|{clave}" if derivado else ruta if posicion < n_reglas
                         else f"{lista}+{clave}#{vistas[clave]}")
            ctx = (paquete.contextos_llm or {}).get(ruta)
            conf = (paquete.confianza or {}).get(ruta) or {}
            entrada = _entrada_router(cabecera["doc_id"], tipo, (clave, dato, duplicada), conf, ctx)
            llm = ctx is not None or dato.metodo_extraccion == "llm"
            items.append({
                "tipo": tipo, "ruta": identidad,
                "etapa": "calculo" if derivado else "llm" if llm else "reglas",
                "datos": _datos(propias, dato, (["clave_repetida"] if duplicada else []) + del_informe),
                "propuesta_id": ctx.propuesta_id if ctx else None,
                "router": router.decidir(entrada, cabecera["estado"]),
                "sin_informe": router.decidir(entrada, "aprobado") if pendiente else None,
                "confianza": _campos_confianza(paquete.confianza, ruta, duplicada=duplicada)})
    return _con_sin_informe(items + _items_null(paquete.nulos_llm, pendiente, del_informe), del_informe)


def _items_null(nulos: tuple[router.EntradaNull, ...], pendiente: bool, del_informe: list[str]) -> list[dict]:
    """Los `null` de un dato entero que dejó el LLM, todos a revisión."""
    return [{"tipo": nulo.tipo_dato, "ruta": f"{RUTA_NULL}{nulo.campo}", "etapa": "llm",
             "datos": _datos_null(nulo, del_informe), "propuesta_id": nulo.propuesta_id,
             "router": router.ResultadoRouter("revisar", "informe_pendiente") if pendiente
             else router.decidir_null(nulo),
             "sin_informe": router.decidir_null(nulo) if pendiente else None,
             "confianza": _campos_confianza(None, None)}
            for nulo in nulos if nulo.tipo in _NULOS_ENTEROS]


def _con_sin_informe(items: list[dict], del_informe: list[str]) -> list[dict]:
    """Con el informe pendiente, guarda en `confianza` lo que el router decide si el informe está bien
    (`ruteo_sin_informe`: ruteo, motivo y las señales sin las del informe): resolver el informe lo aplica."""
    for item in items:
        if resultado := item.pop("sin_informe"):
            senales = [s for s in json.loads(item["datos"]["senales"]) if s not in del_informe]
            datos = json.loads(item["confianza"]["confianza"]) | {"ruteo_sin_informe": {
                "ruteo": resultado.decision, "motivo": resultado.motivo, "senales": senales}}
            item["confianza"] = item["confianza"] | {"confianza": json.dumps(datos, ensure_ascii=False)}
    return items


def informe_resuelto(conexion: sqlite3.Connection, doc_id: str) -> bool:
    """Si una persona resolvió el informe en su extracción vigente: lo marca una versión `ruteo` con autor."""
    return conexion.execute(_RESUELTO, {"doc_id": doc_id}).fetchone() is not None


def _lectura_original(reglas: ReportExtraction | None) -> dict:
    """Datos y evidencia que habría guardado extraer, antes de aplicar las propuestas del LLM."""
    originales = {}
    if reglas is not None:
        for tipo, (lista, _, _, _, propias) in _TIPOS.items():
            for i, _, dato, _ in _lecturas(reglas, tipo):
                if getattr(dato, "origin", None) != "derived":
                    originales[tipo, f"{lista}[{i}]"] = _datos(propias, dato, [])
    return originales


def _guardados(conexion: sqlite3.Connection, tabla: str, doc_id: str, extraccion_id: str) -> dict[str, dict]:
    """Por `ruta`, de la extracción: la última versión, la vigente (sin `reauditoria`), la primera y la última
    que escribió el programa solo (sin autor: ni una persona ni la `calculadora`, que recalcula un derivado al
    revisar un operando): contra ella se compara lo que se lee hoy."""
    guardados = {}
    for fila in conexion.execute(f"SELECT * FROM {tabla} WHERE doc_id = ? AND extraccion_id = ? "  # noqa: S608
                                 "ORDER BY ruta, version", (doc_id, extraccion_id)):
        actual = guardados.setdefault(fila["ruta"], {"version": 0, "vigente": None, "primera": None,
                                                     "maquina": None})
        actual["version"] = fila["version"]
        if fila["version"] == 1:
            actual["primera"] = dict(fila)
        if fila["etapa"] != "reauditoria":
            actual["vigente"] = dict(fila)
        if fila["autor"] is None:
            actual["maquina"] = dict(fila)
    return guardados


def _comprobar_reglas(originales: dict, guardados: dict[str, dict[str, dict]]) -> None:
    """Compara las lecturas de las reglas con las versiones que escribió la extracción vigente."""
    previas = {}
    for tipo, filas in guardados.items():
        for ruta, versiones in filas.items():
            primera = versiones["primera"]
            if primera["etapa"] == "reglas" and primera["ejecucion_id"] == primera["extraccion_id"]:
                previas[tipo, ruta] = primera
    if previas.keys() != originales.keys():
        raise ValueError("las reglas no leen los mismos datos que al extraer: reextraé")
    for clave, datos in originales.items():
        if any(previas[clave][k] != v for k, v in datos.items() if k not in ("senales", "marca")):
            raise ValueError(f"las reglas no leen lo mismo que al extraer ({clave[1]}): reextraé")


def _insertar(conexion: sqlite3.Connection, tabla: str, fila: dict) -> None:
    columnas = ", ".join(fila)
    conexion.execute(f"INSERT INTO {tabla} ({columnas}) VALUES ({', '.join(':' + c for c in fila)})",  # noqa: S608
                     fila)


def _versiones(item: dict, guardado: dict | None, comun: dict, id_col: str) -> list[tuple[str, dict]]:
    """Las versiones nuevas de un dato: la de sus datos si lo que se lee hoy no es lo que escribió el
    programa la última vez (o es nuevo), y la de `ruteo` (con las señales) si los datos cambiaron o el router
    decide otra cosa sobre un dato que nadie revisó. Un dato cuya vigente es una revisión de una persona o un
    recálculo de la `calculadora` no se toca."""
    vigente = guardado["vigente"] if guardado else None
    if vigente and vigente["autor"] and vigente["etapa"] in ("revision", "calculo"):
        return []  # lo que revisó una persona, o recalculó la `calculadora` a partir de eso, manda
    maquina = guardado["maquina"] if guardado else None
    version = guardado["version"] if guardado else 0
    comun = comun | {id_col: vigente[id_col] if vigente else str(uuid.uuid4()), "ruta": item["ruta"]}
    nuevas = []
    datos = {k: v for k, v in item["datos"].items() if k != "senales"}
    cambio = maquina is None or any(maquina.get(k) != v for k, v in datos.items())
    if cambio:
        version += 1
        vigente = ((vigente or {}) | _SIN_HEREDAR | item["datos"] | comun
                   | {"version": version, "etapa": item["etapa"], "propuesta_id": item["propuesta_id"]})
        nuevas.append(vigente)
    ruteo = {"ruteo": item["router"].decision, "motivo": item["router"].motivo,
             "senales": item["datos"]["senales"], **item["confianza"]}
    if cambio or (vigente["decision"] is None and any(vigente.get(k) != v for k, v in ruteo.items())):
        nuevas.append(vigente | comun | ruteo | {"version": version + 1, "etapa": "ruteo",
                                                 "autor": None, "notas": None, "duracion_seg": None})
    return [(item["tipo"], fila) for fila in nuevas]


def ejecucion(conexion: sqlite3.Connection, ejecucion_id: str, comando: str, config_hash: str | None = None,
              commit_git: str | None = None) -> None:
    """Registra una ejecución (si ya está, no hace nada)."""
    conexion.execute(_EJECUCION, (ejecucion_id, comando, commit_git, config_hash,
                                  datetime.now().isoformat(timespec="seconds")))


def fin_ejecucion(conexion: sqlite3.Connection, ejecucion_id: str) -> None:
    """Anota cuándo terminó una ejecución."""
    conexion.execute("UPDATE ejecucion SET fin = ? WHERE ejecucion_id = ?",
                     (datetime.now().isoformat(timespec="seconds"), ejecucion_id))


def _conteos_router(items: list[dict]) -> dict[str, dict[str, int]]:
    return {"por_decision": dict(Counter(item["router"].decision for item in items)),
            "por_motivo": dict(Counter(item["router"].motivo for item in items if item["router"].motivo))}


def _escribir_router(ruta: Path, doc_id: str, estado: str, conteos: dict, items: list[dict]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    detalle = [{"ruta": item["ruta"], "tipo_dato": item["tipo"], "decision": item["router"].decision,
                "motivo": item["router"].motivo} for item in items]
    ruta.write_text(json.dumps({"doc_id": doc_id, "estado_informe": estado, "conteos": conteos,
                                "datos": detalle}, ensure_ascii=False, indent=2), encoding="utf-8")


def _estado_para_completar(fila: dict, resuelto: bool) -> tuple:
    """Lo que debe seguir igual al escribir las decisiones preparadas para este informe."""
    return fila["extraccion_id"], fila["cuit"], fila["fecha"], resuelto


def _abrir(conexion: sqlite3.Connection, run_id: str, cabecera: dict, comando: Comando) -> str:
    """Dentro de la transacción, con la ejecución ya registrada: devuelve la extracción sobre la que se
    escribe. En `extraer`, la nueva: reemplaza los fragmentos y la deja vigente en el catálogo."""
    doc_id = cabecera["doc_id"]
    if comando == "completar":
        fila = catalogo.fila(conexion, doc_id)
        if fila["extraccion_id"] is None:
            raise ValueError(f"{doc_id} no tiene extracción en la base: corré extraer")
        if _estado_para_completar(fila, informe_resuelto(conexion, doc_id)) != cabecera["estado_preparado"]:
            raise ValueError(f"el informe {doc_id} cambió desde la preparación: volvé a completar")
        return fila["extraccion_id"]
    conexion.execute("DELETE FROM fragmento WHERE doc_id = ?", (doc_id,))
    conexion.executemany(_FRAGMENTO, [
        (doc_id, orden, t.seccion, t.seccion_padre, t.categoria, t.rotulo, *t.paginas, t.texto,
         json.dumps(t.bloque_refs)) for orden, t in enumerate(cabecera["trozos"])])
    conexion.execute("UPDATE catalogo SET extraccion_id = ?, fecha_impresa = ? WHERE doc_id = ?",
                     (run_id, cabecera["fecha_impresa"], doc_id))
    return run_id


def _escribir(conexion: sqlite3.Connection, informe: "FilasInforme", actualizar_nombre: bool) -> int:
    """La transacción de `guardar_filas`; devuelve cuántas versiones escribió."""
    cabecera, items, comando, run_id = informe.cabecera, informe.items, informe.comando, informe.run_id
    doc_id = cabecera["doc_id"]
    conexion.execute("BEGIN IMMEDIATE")
    try:
        previa = conexion.execute("SELECT comando FROM ejecucion WHERE ejecucion_id = ?",
                                  (run_id,)).fetchone()
        if previa and previa[0] != comando:  # p. ej. `cargar --run` de una corrida de `completar`
            raise ValueError(f"{run_id} es una ejecución de {previa[0]}: cargá la de extraer y corré "
                             "completar")
        ejecucion(conexion, run_id, comando, cabecera["config_hash"])
        extraccion_id = _abrir(conexion, run_id, cabecera, comando)
        if cabecera["cuit"] and comando == "extraer":
            nombre = cabecera["nombre_impreso"] if actualizar_nombre else None
            conexion.execute(_EMISOR, (cabecera["cuit"], nombre))
        guardados = {tipo: _guardados(conexion, tabla, doc_id, extraccion_id)
                     for tipo, (_, tabla, _, _, _) in _TIPOS.items()}
        if comando == "completar":
            _comprobar_reglas(cabecera["reglas"], guardados)
        comun = {"doc_id": doc_id, "extraccion_id": extraccion_id, "ejecucion_id": run_id,
                 "creado_en": datetime.now().isoformat(timespec="seconds")}
        nuevas = [version for item in items
                  for version in _versiones(item, guardados[item["tipo"]].get(item["ruta"]), comun,
                                            _TIPOS[item["tipo"]][2])]
        for tipo, fila in nuevas:
            _insertar(conexion, _TIPOS[tipo][1], fila)
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    return len(nuevas)


@dataclass
class FilasInforme:
    """Un informe preparado fuera de la transacción (lo arma un proceso hijo en `extraer` en paralelo): su
    cabecera, cada dato con su `ruta` y lo que decidió el router, y los fragmentos. `guardar_filas` lo compara
    con lo guardado y escribe sus versiones con el bloqueo tomado."""

    run_id: str
    comando: Comando
    cabecera: dict
    items: list[dict]

    def publicar_router(self, ruta: Path) -> None:
        """Escribe las decisiones del router en la corrida, después de confirmar las versiones."""
        _escribir_router(ruta, self.cabecera["doc_id"], self.cabecera["estado"], _conteos_router(self.items),
                         self.items)


def preparar(conexion: sqlite3.Connection, run_id: str, doc_id: str, paquete: Paquete) -> FilasInforme:
    """Arma el informe (catálogo, datos, router y fragmentos) sin modificar la base. `run_id` es la
    ejecución que va a escribir."""
    # El estado del informe sale de lo que leyeron las reglas: lo que el LLM completó no lo aprueba.
    reglas = paquete.reglas or paquete.extraccion
    fila = catalogo.fila(conexion, doc_id)
    resuelto = paquete.comando == "completar" and informe_resuelto(conexion, doc_id)
    cabecera = _cabecera(fila, reglas, resuelto)
    if paquete.comando == "completar":
        cabecera["estado_preparado"] = _estado_para_completar(fila, resuelto)
        cabecera["reglas"] = _lectura_original(reglas)
    items = _items(cabecera, paquete) if paquete.extraccion else []
    cabecera["config_hash"] = paquete.documento.config_hash
    cabecera["trozos"] = (fragmentos.armar(paquete.documento, secciones.cargar(), cabecera["calificadora"])
                          if paquete.comando == "extraer" else [])
    return FilasInforme(run_id, paquete.comando, cabecera, items)


def guardar_filas(conexion: sqlite3.Connection, informe: FilasInforme, *,
                  actualizar_nombre: bool = True) -> dict:
    """Escribe las versiones nuevas del informe preparado en una transacción (ver el módulo) y devuelve
    conteos de lo escrito y del router. Sin `actualizar_nombre`, no pisa el nombre del emisor (lo escribió un
    informe posterior de la misma corrida)."""
    versiones = _escribir(conexion, informe, actualizar_nombre)
    items, conteos = informe.items, _conteos_router(informe.items)
    return {"estado": informe.cabecera["estado"], "versiones": versiones,
            "registro": sum(item["router"].decision == "aprobar" for item in items),
            "pendientes": sum(item["router"].decision != "aprobar" for item in items),
            "fragmentos": len(informe.cabecera["trozos"]),
            "router_decisiones": conteos["por_decision"], "router_motivos": conteos["por_motivo"]}


def guardar(
    conexion: sqlite3.Connection, run_id: str, doc_id: str, paquete: Paquete, *,
    salida_router: Path | None = None,
) -> dict:
    """Prepara y escribe un informe en el mismo proceso (`preparar` y `guardar_filas`)."""
    informe = preparar(conexion, run_id, doc_id, paquete)
    conteos = guardar_filas(conexion, informe)
    if salida_router is not None:
        informe.publicar_router(salida_router)
    return conteos


def alta_catalogo(conexion: sqlite3.Connection, fila: dict) -> None:
    """Incorpora un informe descargado y sus fuentes."""
    conexion.execute(
        """INSERT INTO catalogo
           (doc_id, archivo, sha256, razon_social, cuit, calificadora, fecha, split, fuentes)
           VALUES (:doc_id, :archivo, :sha256, :razon_social, :cuit,
                   :calificadora, :fecha, :split, :fuentes)""",
        {campo: None for campo in ("razon_social", "cuit", "calificadora", "fecha")} | fila
        | {"fuentes": json.dumps(fila.get("fuentes", []), ensure_ascii=False)})


def sumar_fuente(conexion: sqlite3.Connection, doc_id: str, url: str) -> None:
    """Si la URL es nueva para este informe, la agrega sin perder las demás."""
    conexion.execute(
        """UPDATE catalogo SET fuentes = json_insert(fuentes, '$[#]', ?)
           WHERE doc_id = ? AND NOT EXISTS (SELECT 1 FROM json_each(fuentes) WHERE value = ?)""",
        (url, doc_id, url))


def salteada(conexion: sqlite3.Connection, url: str, motivo: str, fecha: str) -> None:
    """Registra una presentación de la CNV que no produjo un informe; si otra descarga ya la registró, no
    hace nada."""
    conexion.execute("""INSERT INTO cnv_salteada (url, motivo, fecha) VALUES (?, ?, ?)
                        ON CONFLICT (url) DO NOTHING""", (url, motivo, fecha))
