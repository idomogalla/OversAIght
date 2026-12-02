"""Vigilancia de la autonomía en producción: indicadores sin etiquetas (alarma B),
ventana de auditoría al azar (alarma C) y registro de bajadas en `autonomia_baja` (D03b).
"""
import json
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from oversaight import router, rutas
from oversaight.base import catalogo

VERSION_MINIMA = 14
PISO_LINEA_BASE = 0.01
INDICADORES = (
    ("pedidos_grupo", "pedidos"),
    ("cerrados_candidatos", "candidatos"),
    ("difiere_reglas_llm", "difiere"),
    ("lecturas_no_unanimes", "no_unanimes"),
    ("llm_agotado", "agotado"),
)

_SQL_VENTANA = """
SELECT decision
FROM (
    SELECT doc_id, clave, decision, revisado_en, id
    FROM decision d
    WHERE d.ronda = 1
      AND d.id = (
        SELECT MAX(x.id) FROM decision x
        WHERE x.doc_id = d.doc_id AND x.clave = d.clave AND x.version IS d.version AND x.ronda = 1
    )
      AND d.doc_id NOT IN (SELECT value FROM json_each(:holdout))
      AND d.grupo = :grupo AND d.version = :version
      AND d.motivo = 'auditoria_azar'
      AND d.decision IN ('confirmar', 'corregir', 'no_esta')
      AND (:desde IS NULL OR d.revisado_en >= :desde)
    ORDER BY d.revisado_en DESC, d.id DESC
    LIMIT :ventana
)
"""

_SQL_ULTIMAS_BAJAS = """
SELECT id, grupo, version, alarma, motivo, fecha, run_id
FROM autonomia_baja
ORDER BY fecha ASC, id ASC
"""

_SQL_INSERT_BAJA = """
INSERT INTO autonomia_baja (grupo, version, alarma, motivo, fecha, run_id)
VALUES (:grupo, :version, :alarma, :motivo, :fecha, :run_id)
"""


@dataclass(frozen=True)
class Baja:
    """Registro de una bajada automática a `calibration` persistida en `autonomia_baja`."""

    id: int
    grupo: str
    version: str
    alarma: Literal["B", "C"]
    motivo: str
    fecha: str
    run_id: str


@dataclass(frozen=True)
class NuevaBaja:
    """Datos para registrar una bajada automática en `autonomia_baja`."""

    grupo: str
    version: str
    alarma: Literal["B", "C"]
    motivo: str
    run_id: str
    fecha: str | None = None


@dataclass(frozen=True)
class IndicadoresGrupo:
    """Cinco proporciones sin etiquetas de un `(grupo, version)` sobre una corrida o período."""

    grupo: str
    version: str
    n: int
    total_tipo: int
    pedidos_grupo: float
    cerrados_candidatos: float
    difiere_reglas_llm: float
    lecturas_no_unanimes: float
    llm_agotado: float


@dataclass(frozen=True)
class VentanaAuditoria:
    """Resumen de las últimas auditorías al azar (`auditoria_azar`) para la alarma C."""

    n: int
    errores: int
    cota: float | None


@dataclass(frozen=True)
class EstadoAutonomia:
    """Estado completo de un `(grupo, version)` para `oversaight autonomia`."""

    gate: router.EstadoGate
    modo_yaml: str
    modo_efectivo: str
    indicadores: IndicadoresGrupo | None
    linea_base: router.LineaBase | None
    ventana: VentanaAuditoria
    ventana_tam: int
    baja: Baja | None
    faltan_base: tuple[str, ...] = ()


def _exigir_migrada(conexion: sqlite3.Connection) -> None:
    if conexion.execute("PRAGMA user_version").fetchone()[0] < VERSION_MINIMA:
        raise ValueError(
            f"la base es anterior a la versión {VERSION_MINIMA}: corré `oversaight extraer` o `cargar`"
        )


def ultimas_bajas(conexion: sqlite3.Connection) -> dict[tuple[str, str], Baja]:
    """La última bajada registrada en `autonomia_baja` por cada `(grupo, version)`."""
    _exigir_migrada(conexion)
    filas = conexion.execute(_SQL_ULTIMAS_BAJAS).fetchall()
    return {
        (f["grupo"], f["version"]): Baja(
            id=f["id"], grupo=f["grupo"], version=f["version"], alarma=f["alarma"],
            motivo=f["motivo"], fecha=f["fecha"], run_id=f["run_id"],
        )
        for f in filas
    }


def registrar_baja(conexion: sqlite3.Connection, nueva: NuevaBaja) -> Baja:
    """Inserta una fila solo-alta en `autonomia_baja` dentro de una transacción y la devuelve."""
    _exigir_migrada(conexion)
    fecha = nueva.fecha or datetime.now().isoformat(timespec="seconds")
    datos = {
        "grupo": nueva.grupo, "version": nueva.version, "alarma": nueva.alarma,
        "motivo": nueva.motivo, "fecha": fecha, "run_id": nueva.run_id,
    }
    conexion.execute("BEGIN IMMEDIATE")
    try:
        baja_id = conexion.execute(_SQL_INSERT_BAJA, datos).lastrowid
        conexion.execute("COMMIT")
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    return Baja(id=baja_id, **datos)


def _leer_confianza_fallback(carpeta: Path, nombre: str) -> dict:
    archivo = carpeta / "confianza" / nombre
    if not archivo.is_file():
        return {}
    return json.loads(archivo.read_text(encoding="utf-8")).get("datos", {})


def _senales_item(
    item: dict, conf_lazy: list[dict | None], carpeta: Path, nombre: str,
) -> tuple[bool, bool, bool, bool]:
    if "cerrado_candidato" in item:
        return (
            bool(item["cerrado_candidato"]),
            bool(item.get("difiere_reglas_llm")),
            bool(item.get("lecturas_unanimes")),
            bool(item.get("llm_agotado")),
        )
    if conf_lazy[0] is None:
        conf_lazy[0] = _leer_confianza_fallback(carpeta, nombre)
    ci = conf_lazy[0].get(item["ruta"], {})
    senales = set(ci.get("senales") or ())
    return (
        bool(ci.get("cerrado_candidato")),
        "difiere_reglas_llm" in senales,
        "lecturas_unanimes" in senales,
        False,
    )


def _grupo_valido(
    item: dict, totales: Counter,
) -> tuple[str, str, str] | None:
    grupo, version = item.get("grupo"), item.get("version")
    if not grupo:
        return None
    cal, tipo, origen = grupo.split(" · ")
    totales[(cal, tipo)] += 1
    if origen == "regla" or not version:
        return None
    return grupo, version, origen


def _acumular_router(
    ruta_router: Path, carpeta: Path, totales: Counter, conteos: dict[tuple[str, str], Counter],
) -> None:
    datos = json.loads(ruta_router.read_text(encoding="utf-8"))
    conf_lazy: list[dict | None] = [None]
    for item in datos.get("datos", []):
        if clave := _grupo_valido(item, totales):
            grupo, version, origen = clave
            cand, difiere, unanimes, agotado = _senales_item(item, conf_lazy, carpeta, ruta_router.name)
            c = conteos[(grupo, version)]
            c["n"] += 1
            c["cand"] += int(cand)
            c["difiere"] += int(difiere)
            c["no_unanimes"] += int(origen == "null" and not unanimes)
            c["agotado"] += int(agotado)
    for nul in datos.get("nulos", []):
        if clave := _grupo_valido(nul, totales):
            grupo, version, _ = clave
            c = conteos[(grupo, version)]
            c["n"] += 1
            c["agotado"] += int(nul.get("marca") == "llm_agotado")


def _armar_indicadores(
    conteos: dict[tuple[str, str], Counter], totales: Counter,
) -> dict[tuple[str, str], IndicadoresGrupo]:
    salida: dict[tuple[str, str], IndicadoresGrupo] = {}
    for (grupo, version), c in sorted(conteos.items()):
        cal, tipo, _ = grupo.split(" · ")
        n, total_tipo = c["n"], totales[(cal, tipo)]
        salida[(grupo, version)] = IndicadoresGrupo(
            grupo=grupo, version=version, n=n, total_tipo=total_tipo,
            pedidos_grupo=(n / total_tipo) if total_tipo else 0.0,
            cerrados_candidatos=c["cand"] / n,
            difiere_reglas_llm=c["difiere"] / n,
            lecturas_no_unanimes=c["no_unanimes"] / n,
            llm_agotado=c["agotado"] / n,
        )
    return salida


def _agregar_archivos(
    archivos: list[tuple[Path, Path]], holdout: set[str],
) -> dict[tuple[str, str], IndicadoresGrupo]:
    totales: Counter = Counter()
    conteos: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for ruta_router, carpeta in archivos:
        if ruta_router.stem in holdout:
            continue
        _acumular_router(ruta_router, carpeta, totales, conteos)
    return _armar_indicadores(conteos, totales)


def indicadores_corrida(
    carpeta: Path, conexion: sqlite3.Connection,
) -> dict[tuple[str, str], IndicadoresGrupo]:
    """Calcula los cinco indicadores por `(grupo, version)` desde `runs/<run_id>/router/` (sin holdout)."""
    router_dir = carpeta / "router"
    if not router_dir.is_dir():
        return {}
    archivos = [(p, carpeta) for p in sorted(router_dir.glob("*.json"))]
    return _agregar_archivos(archivos, catalogo.ocultos(conexion))


def fuera_de_banda(valor: float, base: float, factor: float = 2.0) -> bool:
    """Verdadero si `valor` alcanza o supera el doble o cae a la mitad respecto de `base`. Con base menor a
    1 % se compara contra 1 % y solo hacia arriba (salta al llegar a 2 %): la mitad de una base casi nula
    saltaría con cualquier corrida limpia."""
    eps = 1e-9
    if base < PISO_LINEA_BASE:
        return valor >= PISO_LINEA_BASE * factor - eps
    return valor >= base * factor - eps or valor <= base / factor + eps


def evaluar_bandas(
    indicadores: IndicadoresGrupo, linea_base: router.LineaBase, config: router.ConfigAutonomia,
) -> list[str]:
    """Devuelve motivos legibles de los indicadores fuera de banda, o `[]` si `n < minimo_datos_corrida`."""
    if indicadores.n < config.minimo_datos_corrida:
        return []
    desvios = []
    for campo, etiqueta in INDICADORES:
        base = getattr(linea_base, campo)
        actual = getattr(indicadores, campo)
        if fuera_de_banda(actual, base, config.factor_banda):
            ref = max(base, PISO_LINEA_BASE)
            desvios.append(f"{etiqueta} {actual:.1%} (base {base:.1%}, ref {ref:.1%})")
    return desvios


def ventana_auditoria(
    conexion: sqlite3.Connection,
    grupo: str,
    version: str,
    ventana: int = 150,
    desde: str | None = None,
) -> VentanaAuditoria:
    """Últimas `ventana` decisiones `auditoria_azar` de `(grupo, version)` sin holdout."""
    params = {
        "holdout": catalogo.ocultos_json(conexion),
        "grupo": grupo,
        "version": version,
        "ventana": ventana,
        "desde": desde,
    }
    filas = conexion.execute(_SQL_VENTANA, params).fetchall()
    n = len(filas)
    errores = sum(f["decision"] in ("corregir", "no_esta") for f in filas)
    return VentanaAuditoria(n=n, errores=errores, cota=router.cota_error(n, errores))


def _autonomo_declarado(cfg_g: router.ConfigGrupo | None, version: str | None) -> bool:
    return (
        cfg_g is not None
        and cfg_g.modo == "autonomous"
        and bool(version)
        and not version.endswith("|respondio -")
        and cfg_g.version == version
    )


def _desde(cfg_g: router.ConfigGrupo, baja: Baja | None) -> str | None:
    """Desde cuándo cuenta la ventana de auditoría: la `fecha` del yaml (en el formato de
    `decision.revisado_en`) si el grupo se volvió a soltar después de una bajada; si no, desde siempre."""
    if baja is None or not cfg_g.fecha or router.baja_vigente(cfg_g.fecha, baja.fecha):
        return None
    return router.instante(cfg_g.fecha).isoformat(timespec="seconds")


def _activos_autonomos(
    conexion: sqlite3.Connection, config: router.ConfigAutonomia,
) -> list[tuple[str, router.ConfigGrupo, Baja | None]]:
    bajas = ultimas_bajas(conexion)
    activos = []
    for grupo, cfg_g in sorted(config.grupos.items()):
        if not _autonomo_declarado(cfg_g, cfg_g.version) or router.faltantes_linea_base(cfg_g):
            continue
        baja = bajas.get((grupo, cfg_g.version))
        if baja and router.baja_vigente(cfg_g.fecha, baja.fecha):
            continue
        activos.append((grupo, cfg_g, baja))
    return activos


def _combinar_indicadores(
    principal: IndicadoresGrupo | None, sin_respuesta: IndicadoresGrupo | None,
) -> IndicadoresGrupo | None:
    if principal is None or sin_respuesta is None:
        return principal or sin_respuesta
    p, s = principal, sin_respuesta
    n = p.n + s.n
    return IndicadoresGrupo(
        grupo=p.grupo, version=p.version, n=n, total_tipo=p.total_tipo,
        pedidos_grupo=(n / p.total_tipo) if p.total_tipo else 0.0,
        cerrados_candidatos=(p.cerrados_candidatos * p.n + s.cerrados_candidatos * s.n) / n,
        difiere_reglas_llm=(p.difiere_reglas_llm * p.n + s.difiere_reglas_llm * s.n) / n,
        lecturas_no_unanimes=(p.lecturas_no_unanimes * p.n + s.lecturas_no_unanimes * s.n) / n,
        llm_agotado=(p.llm_agotado * p.n + s.llm_agotado * s.n) / n,
    )


def _con_variante(
    inds: dict[tuple[str, str], IndicadoresGrupo], clave: tuple[str, str],
) -> IndicadoresGrupo | None:
    """Indicadores de `(grupo, version)` sumando su variante `|respondio -` (los `llm_agotado` en los que el
    proveedor no respondió ninguna lectura): así los mide la alarma B y así se muestra la línea de base."""
    grupo, version = clave
    sin_resp = version.rsplit("|respondio ", 1)[0] + "|respondio -"
    extra = inds.get((grupo, sin_resp)) if sin_resp != version else None
    return _combinar_indicadores(inds.get(clave), extra)


def evaluar_alarma_b(
    conexion: sqlite3.Connection, corrida, config: router.ConfigAutonomia | None = None,
) -> list[Baja]:
    """Evalúa bandas sin etiquetas al cierre de una corrida y registra bajas por alarma B."""
    cfg = config or router.cargar_config()
    activos = _activos_autonomos(conexion, cfg)
    if not activos:
        return []
    inds = indicadores_corrida(corrida.carpeta, conexion)
    nuevas: list[Baja] = []
    for grupo, cfg_g, _ in activos:
        ind = _con_variante(inds, (grupo, cfg_g.version))
        if ind is None:
            continue
        if desvios := evaluar_bandas(ind, cfg_g.linea_base, cfg):
            motivo = f"alarma B (n={ind.n}): {', '.join(desvios)}"
            baja = registrar_baja(conexion, NuevaBaja(grupo, cfg_g.version, "B", motivo, corrida.run_id))
            corrida.evento("_vigilancia", "vigilancia", "baja", alarma="B", grupo=grupo,
                           version=cfg_g.version, motivo=motivo, fecha=baja.fecha)
            nuevas.append(baja)
    return nuevas


def evaluar_alarma_c(
    conexion: sqlite3.Connection, corrida, config: router.ConfigAutonomia | None = None,
) -> list[Baja]:
    """Evalúa la ventana de auditoría al inicio de una corrida y registra bajas por alarma C."""
    cfg = config or router.cargar_config()
    nuevas: list[Baja] = []
    for grupo, cfg_g, baja_previa in _activos_autonomos(conexion, cfg):
        vent = ventana_auditoria(conexion, grupo, cfg_g.version, cfg.ventana_auditoria,
                                 _desde(cfg_g, baja_previa))
        if vent.n < cfg.ventana_auditoria or vent.cota is None or vent.cota <= cfg.tope_error:
            continue
        motivo = (
            f"alarma C: {vent.errores}/{vent.n} errores en auditoria_azar "
            f"(cota {vent.cota:.1%} > {cfg.tope_error:.1%})"
        )
        baja = registrar_baja(conexion, NuevaBaja(grupo, cfg_g.version, "C", motivo, corrida.run_id))
        corrida.evento("_vigilancia", "vigilancia", "baja", alarma="C", grupo=grupo,
                       version=cfg_g.version, motivo=motivo, fecha=baja.fecha)
        nuevas.append(baja)
    return nuevas


def _corridas_con_router(carpeta_corridas: Path) -> list[Path]:
    if not carpeta_corridas.is_dir():
        return []
    return sorted(
        (c for c in carpeta_corridas.iterdir() if c.is_dir() and (c / "router").is_dir()),
        key=lambda p: p.name,
    )


def _indicadores_calibracion(
    corridas: list[Path], holdout: set[str],
) -> dict[tuple[str, str], IndicadoresGrupo]:
    por_doc: dict[str, tuple[Path, Path]] = {}
    for corrida in corridas:
        for ruta_router in sorted((corrida / "router").glob("*.json")):
            if ruta_router.stem not in holdout:
                por_doc[ruta_router.stem] = (ruta_router, corrida)
    return _agregar_archivos([por_doc[doc] for doc in sorted(por_doc)], holdout)


def _indicadores_autonomo(
    conexion: sqlite3.Connection,
    clave: tuple[str, str], corridas: list[Path], cache: dict[Path, dict[tuple[str, str], IndicadoresGrupo]],
) -> IndicadoresGrupo | None:
    for corrida in reversed(corridas):
        if corrida not in cache:
            cache[corrida] = indicadores_corrida(corrida, conexion)
        if ind := _con_variante(cache[corrida], clave):
            return ind
    return None


def _armar_estado(
    gate: router.EstadoGate, cfg: router.ConfigAutonomia, bajas: dict[tuple[str, str], Baja],
    extras: tuple[sqlite3.Connection, dict[tuple[str, str], IndicadoresGrupo], list[Path], dict],
) -> EstadoAutonomia:
    conexion, ind_cal, corridas, cache = extras
    cfg_g = cfg.grupos.get(gate.grupo)
    autonomo_yaml = _autonomo_declarado(cfg_g, gate.version)
    faltan = tuple(router.faltantes_linea_base(cfg_g)) if autonomo_yaml else ()
    baja = bajas.get((gate.grupo, gate.version)) if autonomo_yaml else None
    baja_activa = baja if (baja and router.baja_vigente(cfg_g.fecha, baja.fecha)) else None
    suelto = autonomo_yaml and not faltan and baja_activa is None
    vent = ventana_auditoria(conexion, gate.grupo, gate.version, cfg.ventana_auditoria,
                             _desde(cfg_g, baja) if autonomo_yaml else None)
    clave = (gate.grupo, gate.version)
    ind = (_indicadores_autonomo(conexion, clave, corridas, cache) if autonomo_yaml
           else _con_variante(ind_cal, clave))
    return EstadoAutonomia(
        gate=gate, modo_yaml="autonomous" if autonomo_yaml else "calibration",
        modo_efectivo="autonomous" if suelto else "calibration", indicadores=ind,
        linea_base=cfg_g.linea_base if autonomo_yaml else None,
        ventana=vent, ventana_tam=cfg.ventana_auditoria, baja=baja_activa, faltan_base=faltan,
    )


def resumen_autonomia(
    conexion: sqlite3.Connection,
    config: router.ConfigAutonomia | None = None,
    carpeta_corridas: Path | None = None,
) -> list[EstadoAutonomia]:
    """Estado completo (gate, modo del yaml, modo efectivo, indicadores, ventana y bajada) por grupo."""
    _exigir_migrada(conexion)
    cfg = config or router.cargar_config()
    bajas = ultimas_bajas(conexion)
    corridas = _corridas_con_router(carpeta_corridas or rutas.carpeta_corridas())
    ind_cal = _indicadores_calibracion(corridas, catalogo.ocultos(conexion))
    cache: dict[Path, dict[tuple[str, str], IndicadoresGrupo]] = {}
    estados = router.gate_desde_base(conexion, cfg)
    return [_armar_estado(g, cfg, bajas, (conexion, ind_cal, corridas, cache)) for g in estados]


def _texto_indicadores(ind: IndicadoresGrupo | None, linea_base: router.LineaBase | None) -> str:
    if ind is None:
        return "  indicadores: sin corridas"
    partes = []
    for campo, etiqueta in INDICADORES:
        val = getattr(ind, campo)
        base = getattr(linea_base, campo) if linea_base else None
        suf = f" (base {base:.1%})" if base is not None else ""
        partes.append(f"{etiqueta}={val:.1%}{suf}")
    return f"  indicadores (n={ind.n}): " + " | ".join(partes)


def formatear_estado(estado: EstadoAutonomia) -> list[str]:
    """Líneas legibles de `oversaight autonomia` para un grupo y versión."""
    g, v = estado.gate, estado.ventana
    cob = "—" if g.cobertura is None else f"{g.cobertura:.1%}"
    cota = "—" if g.cota is None else f"{g.cota:.1%}"
    hab = "sí" if g.habilitado else "no"
    lineas = [
        f"{g.grupo} | yaml={estado.modo_yaml} | efectivo={estado.modo_efectivo} | "
        f"n={g.n} | errores={g.errores} | cobertura={cob} | cota={cota} | habilitado={hab} | "
        f"ventana={v.n}/{estado.ventana_tam} (err={v.errores}) | {g.version}",
        _texto_indicadores(estado.indicadores, estado.linea_base),
    ]
    if estado.faltan_base:
        lineas.append(f"  sin línea de base completa (falta {', '.join(estado.faltan_base)}): queda en "
                      "calibration hasta copiar los cinco indicadores a `linea_base`")
    if estado.baja is not None:
        b = estado.baja
        lineas.append(f"  bajada: alarma {b.alarma} | {b.fecha} | {b.run_id} | {b.motivo}")
        lineas.append(f"  para volver a soltar: `fecha` posterior a {b.fecha} en autonomia.yaml "
                      "(una fecha sin hora cuenta como sus 00:00)")
    return lineas
