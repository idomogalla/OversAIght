"""`oversaight completar` sobre varios informes a la vez, con hasta `concurrencia` lecturas en vuelo.

Solo las lecturas (las llamadas al LLM, `leer`) corren en hilos; la base, el registro y los archivos de la
corrida, en el hilo principal (`completado.informe`). Los informes se preparan en orden y sus grupos se lanzan
mientras haya lugar; cada grupo se guarda en cuanto terminan sus lecturas, y cada informe se cierra cuando no
le queda nada por lanzar ni en vuelo. Con `concurrencia: 1` el orden es grupo por grupo, informe por informe.

Antes de lanzar cada grupo se mira el tope contra lo gastado, con lo de las lecturas ya terminadas: alcanzado,
no se lanza nada más y lo que falta queda para la corrida siguiente. Lo que ya estaba en vuelo termina y se
paga: con más de una lectura en vuelo, el tope se puede pasar en lo que cuesten esas lecturas.
"""
import time
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import closing
from datetime import datetime

from oversaight import base, escalas, ingesta, llm, perfiles
from oversaight.base import escribir
from oversaight.completado import informe
from oversaight.completado.informe import SISTEMA, Entorno, Informe, perfil_hash
from oversaight.completado.lecturas import PROMPT_FACTORES, Contexto, cargar_prompt, leer
from oversaight.registro import Corrida, commit

__all__ = ["SISTEMA", "Entorno", "contexto", "ejecutar", "leer"]


def contexto() -> Contexto:
    """El contexto de `config/sistema/agentes/completado.yaml`."""
    config = llm.cargar_config("completado", llm.ConfigCompletado)
    return Contexto(config, cargar_prompt(), lambda lectura: llm.estructurado(config, lectura),
                    cargar_prompt(PROMPT_FACTORES))


def _futuros(cola: list[Informe]) -> list[Future]:
    return [futuro for actual in cola for _, futuros in actual.lanzados for futuro in futuros]


def _sin_presupuesto(entorno: Entorno, cola: list[Informe]) -> bool:
    """Cuenta también las respuestas terminadas que todavía no se guardaron."""
    tope = entorno.contexto.config.tope_usd
    if tope is None:
        return False
    terminadas = [f.result() for f in _futuros(cola)
                  if f.done() and not f.cancelled() and f.exception() is None]
    visto = informe.costo(terminadas, entorno.gastado)
    return visto is None or visto >= tope


def _lanzar(entorno: Entorno, cola: list[Informe], hilos: ThreadPoolExecutor) -> None:
    """Lanza los grupos por lanzar, en orden, mientras haya lugar y no se alcance el tope."""
    config = entorno.contexto.config
    for actual in cola:
        while actual.pendientes:
            if sum(not f.done() for f in _futuros(cola)) >= config.concurrencia:
                return
            if _sin_presupuesto(entorno, cola):
                actual.pendientes.clear()
                entorno.sin_tope.append(actual.doc_id)
                break
            grupo = actual.pendientes.popleft()
            veces = config.lecturas if grupo[0].origen == "null" else 1
            futuros = [hilos.submit(leer, grupo, indice, entorno.contexto) for indice in range(veces)]
            actual.lanzados.append((grupo, futuros))


def _guardar(entorno: Entorno, cola: list[Informe]) -> None:
    """Guarda cada grupo cuyas lecturas terminaron. Un grupo que falla no deja lanzar más de su informe, pero
    lo que ya está en vuelo se guarda igual: está pagado. Si una lectura del grupo lanza un error (inesperado:
    las fallas del proveedor vuelven como `Lectura`), el grupo no se guarda y se vuelve a pedir, pero lo que
    costaron las otras queda en el registro y en lo gastado."""
    for actual in cola:
        for lanzado in [par for par in actual.lanzados if all(f.done() for f in par[1])]:
            actual.lanzados.remove(lanzado)
            grupo, futuros = lanzado
            terminadas = [futuro.result() for futuro in futuros if futuro.exception() is None]
            falla = next((f.exception() for f in futuros if f.exception() is not None), None)
            try:
                if falla is not None:
                    informe.pagar(entorno, actual.doc_id, terminadas)
                    raise falla
                informe.guardar(entorno, actual, grupo, terminadas)
            except Exception as error:  # queda en el registro al cerrar el informe
                actual.error = actual.error or error
                actual.pendientes.clear()


def _cerrar(entorno: Entorno, cola: list[Informe], fallidos: list[str]) -> None:
    """Cierra los informes sin nada por lanzar ni en vuelo; un error queda en el log y sigue la corrida."""
    for actual in [actual for actual in cola if actual.listo()]:
        cola.remove(actual)
        try:
            if actual.error is not None:
                raise actual.error
            entorno.corrida.fin(actual.doc_id, "completado", actual.inicio, **informe.cerrar(entorno, actual))
        except Exception as error:
            entorno.corrida.fallo(actual.doc_id, "completado", actual.inicio, error)
            fallidos.append(actual.doc_id)


def _avanzar(entorno: Entorno, cola: list[Informe], hilos: ThreadPoolExecutor, fallidos: list[str],
             hasta: int) -> None:
    """Guarda, lanza y cierra hasta que queden menos de `hasta` lecturas en vuelo."""
    while True:
        _guardar(entorno, cola)
        _lanzar(entorno, cola, hilos)
        _cerrar(entorno, cola, fallidos)
        if any(all(f.done() for f in futuros) for actual in cola for _, futuros in actual.lanzados):
            continue  # un grupo terminó mientras tanto: se guarda antes de esperar
        en_vuelo = [futuro for futuro in _futuros(cola) if not futuro.done()]
        if len(en_vuelo) < hasta:
            return
        wait(en_vuelo, return_when=FIRST_COMPLETED)


def _meta(entorno: Entorno, inicio: datetime, documentos: int) -> None:
    perfiles_usados = {p.nombre: perfil_hash(p.nombre) for p in entorno.reglas[0]}
    informe.escribir_json(entorno.corrida.carpeta / "meta.json", {
        "system": SISTEMA, "run_id": entorno.corrida.run_id, "version": entorno.version,
        "version_factores": entorno.version_de("factores"), "modelo": entorno.contexto.config.modelo,
        "prompt": entorno.contexto.prompt.version,
        "prompt_factores": entorno.contexto.prompt_factores.version,
        "perfiles": perfiles_usados, "config_hash": entorno.reglas[2], "documents": documentos,
        "costo_usd": None if entorno.gastado is None else str(entorno.gastado),
        "sin_respuesta": entorno.sin_respuesta,
        "tope_usd": entorno.contexto.config.model_dump(mode="json")["tope_usd"],
        "concurrencia": entorno.contexto.config.concurrencia,
        "sin_preguntar_por_tope": entorno.sin_tope, "started_at": inicio.isoformat(),
        "finished_at": datetime.now().isoformat()})


def _recorrer(entorno: Entorno, doc_ids: list[str], hilos: ThreadPoolExecutor) -> list[str]:
    """Prepara cada informe en orden, avanza mientras haya lugar y al final espera lo que quede en vuelo."""
    fallidos, cola, corrida = [], [], entorno.corrida
    for posicion, doc_id in enumerate(doc_ids, 1):
        corrida.documento(doc_id, posicion, len(doc_ids))
        corrida.evento(doc_id, "completado", "inicio")
        inicio = time.perf_counter()
        try:
            cola.append(informe.preparar(entorno, doc_id, inicio))
        except Exception as error:  # el error queda en eventos.jsonl; sigue el documento siguiente
            corrida.fallo(doc_id, "completado", inicio, error)
            fallidos.append(doc_id)
            continue
        _avanzar(entorno, cola, hilos, fallidos, entorno.contexto.config.concurrencia)
    _avanzar(entorno, cola, hilos, fallidos, 1)
    return fallidos


def ejecutar(doc_ids: list[str], contexto: Contexto) -> tuple[Corrida, list[str], Entorno]:
    """Completa los informes en una corrida nueva; un informe que falla queda en el log y sigue el
    siguiente. Devuelve la corrida, los que fallaron y el entorno (gasto e informes cortados por el tope).
    Si se interrumpe, no se lanza nada más: lo que estaba en vuelo termina y lo ya guardado no se vuelve a
    pedir en la corrida siguiente."""
    if doc_ids:
        contexto.fabricar(0)  # verifica las credenciales antes de empezar el primer informe
    reglas = (perfiles.cargar(), escalas.cargar(), ingesta.hash_config(ingesta.cargar_config()))
    inicio = datetime.now()
    with Corrida("completado") as corrida, closing(base.escritura()) as conexion:
        base.migrar(conexion)
        escribir.ejecucion(conexion, corrida.run_id, "completar", reglas[2], commit())
        entorno = Entorno(corrida, conexion, contexto, reglas)
        hilos = ThreadPoolExecutor(contexto.config.concurrencia, thread_name_prefix="lectura")
        try:
            fallidos = _recorrer(entorno, doc_ids, hilos)
        finally:  # los hilos solo leen al LLM: lo escrito en la base y en router/ ya está, aunque se corte
            hilos.shutdown(wait=False, cancel_futures=True)
            entorno.aviso_cierre = escribir.cerrar_ejecucion(conexion, corrida.run_id)
        _meta(entorno, inicio, len(doc_ids))
    return corrida, fallidos, entorno
