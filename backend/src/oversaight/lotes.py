"""Extracción y recarga de predicciones por informe. Solo el principal publica resultados compartidos."""
import json
import os
import signal
import time
import traceback
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from itertools import islice
from multiprocessing import get_context
from pathlib import Path
from threading import Event, current_thread, main_thread

from oversaight import base, confianza, documento, escalas, ingesta, perfiles, ratios, rutas, vigilancia
from oversaight.base import escribir
from oversaight.completado.aplicar import nulos_llm, reaplicar, reaplicar_corrida
from oversaight.extraccion import salida
from oversaight.extraccion.reglas import extraer as extraer_reglas
from oversaight.registro import Corrida


@dataclass(frozen=True)
class Lote:
    """Carpetas absolutas y configuración que usa cada informe de la corrida."""

    carpeta: Path
    base: Path
    origen: Path | None
    reglas: tuple


@dataclass
class Resultado:
    """Etapas terminadas, filas para el escritor y, si falló, traceback del proceso de origen."""

    reglas: dict | None = None
    observaciones: list[dict] = field(default_factory=list)
    reglas_ms: int = 0
    base_ms: int = 0
    filas: escribir.FilasInforme | None = None
    aviso: dict = field(default_factory=dict)
    error: dict | None = None


def _confianza(extraccion, leido, contexto):
    return confianza.serializar(confianza.evaluar_informe(extraccion, leido, contexto)) if extraccion else {}


def _extraer(lote: Lote, doc_id: str, res: Resultado) -> None:
    inicio = time.perf_counter()
    config_hash, leidos, tabla_escalas = lote.reglas
    carpeta = ingesta.carpeta(doc_id, config_hash)
    if not (carpeta / "manifest.json").is_file():
        raise FileNotFoundError(f"sin ingerir con la configuración vigente: {carpeta}")
    leido = documento.leer(carpeta)
    resultado = extraer_reglas(leido, leidos, tabla_escalas)
    variante = perfiles.variante_de(leidos, resultado.perfil, resultado.variante)
    ext_reglas = ratios.agregar_derivados(resultado.extraccion) if resultado.extraccion else None
    res.observaciones = salida.documento(lote.carpeta, doc_id, resultado, config_hash, ext_reglas)
    conf = _confianza(ext_reglas, leido, confianza.ContextoConfianza(resultado, variante, tabla_escalas))
    salida.escribir_confianza(lote.carpeta, doc_id, conf)
    res.reglas = salida.conteos(resultado)
    res.reglas_ms = round((time.perf_counter() - inicio) * 1000)
    with closing(base.lectura(lote.base)) as con:
        extraccion, _, contextos = reaplicar(con, doc_id, resultado, leido)
        if contextos or extraccion != ext_reglas:
            ctx = confianza.ContextoConfianza(resultado, variante, tabla_escalas, contextos)
            conf = _confianza(extraccion, leido, ctx)
        nulos = nulos_llm(con, doc_id, resultado, leido)
        paquete = escribir.Paquete(extraccion, leido, conf, contextos, nulos)
        res.filas = escribir.preparar(con, lote.carpeta.name, doc_id, paquete)


def _cargar(lote: Lote, doc_id: str, res: Resultado) -> None:
    ruta = lote.origen / "predictions" / f"{doc_id}.json"
    prediccion = json.loads(ruta.read_text(encoding="utf-8"))
    leido = documento.leer(ingesta.carpeta(doc_id, prediccion["config_hash"]))
    validada = salida.validar(prediccion["extraction"])
    with closing(base.lectura(lote.base)) as con:
        extraccion, res.aviso, reglas, contextos = reaplicar_corrida(con, ruta, validada, leido)
        if reglas is not None:
            variante = perfiles.variante_de(perfiles.cargar(), reglas.perfil, reglas.variante)
            ctx = confianza.ContextoConfianza(reglas, variante, escalas.cargar(), contextos)
            conf = _confianza(extraccion, leido, ctx)
            nulos = nulos_llm(con, doc_id, reglas, leido)
        else:
            ruta_conf = lote.origen / "confianza" / ruta.name
            conf = (json.loads(ruta_conf.read_text(encoding="utf-8")).get("datos", {})
                    if ruta_conf.is_file() else {})
            nulos = ()
        paquete = escribir.Paquete(extraccion, leido, conf, contextos, nulos)
        res.filas = escribir.preparar(con, lote.origen.name, doc_id, paquete)


def _procesar(lote: Lote, doc_id: str) -> Resultado:
    inicio, res = time.perf_counter(), Resultado()
    try:
        if lote.origen is None:
            _extraer(lote, doc_id, res)
        else:
            _cargar(lote, doc_id, res)
    except Exception as error:
        res.error = {"tipo": type(error).__name__, "mensaje": str(error), "traceback": traceback.format_exc()}
    res.base_ms = round((time.perf_counter() - inicio) * 1000) - res.reglas_ms
    return res


def _iniciar(raiz: Path, variables_clave: tuple[str, ...]) -> None:
    rutas.RAIZ = raiz
    for nombre in variables_clave:
        os.environ.pop(nombre, None)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # el principal cancela la cola y cierra la corrida


@contextmanager
def _interrupcion():
    """Difiere Ctrl+C hasta confirmar también el CSV, el router y el evento del informe recibido."""
    corte = Event()
    if current_thread() is not main_thread():
        yield corte
        return
    anterior = signal.signal(signal.SIGINT, lambda *_: corte.set())
    try:
        yield corte
    finally:
        signal.signal(signal.SIGINT, anterior)


def _repartir(lote: Lote, documentos: Iterable, cantidad: int, recibir: Callable) -> None:
    with _interrupcion() as corte:
        if cantidad > 1:
            _paralelo(lote, documentos, cantidad, recibir, corte)
            return
        for posicion, doc_id in documentos:
            recibir(posicion, doc_id, _procesar(lote, doc_id))
            if corte.is_set():
                raise KeyboardInterrupt


def _paralelo(lote: Lote, documentos: Iterable, cantidad: int, recibir: Callable, corte: Event) -> None:
    from oversaight.llm import PROVEEDORES  # solo el principal necesita conocer los proveedores

    variables = tuple(nombre for _, nombre in PROVEEDORES.values() if nombre)
    with ProcessPoolExecutor(
        cantidad, mp_context=get_context("spawn"), initializer=_iniciar,
        initargs=(rutas.RAIZ.resolve(), variables),
    ) as pool:
        pendientes = {}
        try:
            while not corte.is_set():
                for posicion, doc_id in islice(documentos, cantidad * 2 - len(pendientes)):
                    pendientes[pool.submit(_procesar, lote, doc_id)] = (posicion, doc_id)
                if not pendientes:
                    return
                listos, _ = wait(pendientes, timeout=0.2, return_when=FIRST_COMPLETED)
                for futuro in listos:
                    _entregar(futuro, pendientes, recibir)
            raise KeyboardInterrupt
        except KeyboardInterrupt:
            _cancelar(pendientes, recibir)
            raise


def _cancelar(pendientes: dict, recibir: Callable) -> None:
    iniciados = [futuro for futuro in pendientes if not futuro.cancel()]
    for futuro in iniciados:
        _entregar(futuro, pendientes, recibir)


def _entregar(futuro: Future, pendientes: dict, recibir: Callable) -> None:
    posicion, doc_id = pendientes.pop(futuro)
    try:
        resultado = futuro.result()
    except Exception as error:
        resultado = Resultado(error={"tipo": type(error).__name__, "mensaje": str(error),
                                     "traceback": traceback.format_exc()})
    recibir(posicion, doc_id, resultado)


def _guardar(conexion, corrida, filas, posicion, ultimos_nombres) -> dict:
    cabecera = filas.cabecera
    cuit = cabecera["cuit"]
    ultimo = ultimos_nombres.get(cuit, 0)
    conteos = escribir.guardar_filas(conexion, filas, actualizar_nombre=posicion >= ultimo)
    if cabecera["nombre_impreso"] is not None:
        ultimos_nombres[cuit] = max(ultimo, posicion)
    filas.publicar_router(salida.ruta_router(corrida, cabecera["doc_id"]))
    return conteos


def ejecutar(lote: Lote, corrida: Corrida, conexion, documentos: Iterable, procesos: int) -> list[str]:
    """Escribe al recibir cada informe. Un fallo queda en el registro y se procesan los siguientes."""
    fallidos, ultimos_nombres = [], {}

    def recibir(posicion: int, doc_id: str, res: Resultado) -> None:
        etapa = "base" if lote.origen else "reglas"
        inicio = time.perf_counter() - (res.reglas_ms if res.reglas is not None else res.base_ms) / 1000
        try:
            if res.reglas is not None:
                salida.observaciones(corrida, res.observaciones)
                corrida.fin(doc_id, "reglas", inicio, **res.reglas)
                inicio = time.perf_counter() - res.base_ms / 1000
                etapa = "base"
                corrida.evento(doc_id, etapa, "inicio")
            if res.error:
                corrida.evento(doc_id, etapa, "error", res.base_ms, **res.error)
            else:
                conteos = _guardar(conexion, corrida, res.filas, posicion, ultimos_nombres)
                corrida.fin(doc_id, "base", inicio, **conteos, **res.aviso)
                return
        except Exception as error:
            corrida.fallo(doc_id, etapa, inicio, error)
        fallidos.append(doc_id)

    vigilancia.evaluar_alarma_c(conexion, corrida)
    try:
        _repartir(lote, iter(documentos), procesos, recibir)
    finally:
        try:
            vigilancia.evaluar_alarma_b(conexion, corrida)
        finally:
            base.finalizar(conexion)
    return fallidos
