"""Monitoreo por extracción vigente. Cada informe se lee desde una instantánea de SQLite."""
import json
import time
from contextlib import closing
from dataclasses import dataclass, field
from functools import partial

from oversaight import base, escalas, perfiles, rutas
from oversaight.base import catalogo, ejecuciones
from oversaight.monitoreo import recorrido
from oversaight.monitoreo.deteccion import detectar


def comprobar(lectura, doc: str) -> None:
    """Precondiciones del monitoreo solicitado por identificador."""
    fila = catalogo.fila(lectura, doc)
    if not rutas.produccion():
        if fila["split"] == "holdout":
            raise ValueError(f"{doc} es del holdout, oculto en este entorno (docs/particion.md)")
        if fila["split"] == "test":
            raise ValueError(f"{doc} es del benchmark (test): en desarrollo el monitoreo no corre sobre él")
    if fila.get("extraccion_id") is None:
        raise ValueError(f"{doc} no está en la base: corré antes `oversaight extraer`")


@dataclass
class Resultado:
    """Datos para la consola y para meta.json, también cuando se corta la corrida."""

    presupuesto: recorrido.Presupuesto
    terminados: int = 0
    fallidos: list[str] = field(default_factory=list)
    por_tope: list[str] = field(default_factory=list)
    esperando: list[str] = field(default_factory=list)
    recuperar: bool = False
    detalle: str = ""

    def meta(self, corrida) -> None:
        """Deja el presupuesto efectivo y el costo, incluidos los informes inconclusos."""
        datos = {"run_id": corrida.run_id, "tope_usd": self.presupuesto.tope,
                 "costo_usd": self.presupuesto.gastado, "terminados": self.terminados,
                 "fallidos": self.fallidos, "sin_preguntar_por_tope": self.por_tope,
                 "esperando_antecedentes": self.esperando}
        (corrida.carpeta / "meta.json").write_text(json.dumps(datos, default=str, indent=2), encoding="utf-8")

    def guardar(self, corrida, escritura, datos) -> None:
        """Persiste cada análisis y conserva el estado para el resumen de la CLI."""
        if recorrido.guardar(corrida, escritura, datos):
            self.terminados += 1
            self.detalle = (f"{len(datos['causas'])} causa(s)" if datos["alerta"]
                            else f"sin alerta, {datos['motivo']}")
        else:
            self.fallidos.append(datos["doc_id"])
            self.recuperar = True


def _firma(motivo: str, anterior: str | None, comparaciones) -> tuple:
    """Lo que decide la detección: motivo, informe anterior y, por alcance, notches, notas y perspectivas."""
    return motivo, anterior, sorted(
        repr((c["alcance_moneda"], c["notches"], c["nueva"]["nota"], c["nueva"]["perspectiva"],
              c["anterior"]["nota"], c["anterior"]["perspectiva"])) for c in comparaciones)


def _sigue_pendiente(lectura, doc: str, esperar_previos: int | None, config, reglas: tuple) -> bool:
    """Sin monitoreo de la extracción vigente, o una revisión cambió lo que decide la detección (sin LLM)."""
    if ejecuciones.pendientes(lectura, esperar_previos, doc):
        return True
    ultimo = ejecuciones.monitoreadas(lectura, esperar_previos, doc).get(doc)
    if ultimo is None:
        return False
    deteccion = detectar(lectura, doc, config.previos, *reglas)
    anterior = deteccion.previos[0]["doc_id"] if deteccion.previos else None
    return _firma(deteccion.motivo, anterior, deteccion.comparaciones) != _firma(*ultimo)


def _candidatos(escritura, doc: str | None, esperar_previos: int | None) -> tuple[list, list, list]:
    """Las extracciones sin monitoreo, las ya monitoreadas (se vuelven a detectar) y, en la tarea, las
    extraídas que esperan su completado o el de sus antecedentes. Con --doc, solo ese informe."""
    if doc is not None:
        return [doc], [], []
    nuevos = ejecuciones.pendientes(escritura, esperar_previos)
    vistos = [d for d in ejecuciones.monitoreadas(escritura, esperar_previos) if d not in nuevos]
    esperando = ([] if esperar_previos is None
                 else [d for d in ejecuciones.pendientes(escritura, None) if d not in nuevos])
    return nuevos, vistos, esperando


def ejecutar(corrida, escritura, config, doc: str | None, solo_completados: bool) -> Resultado:
    """En lote un error deja pendiente el informe y permite continuar. Con --doc se propaga. Un informe que no
    hace falta monitorear no deja eventos: en cada lote se vuelven a detectar todos los ya monitoreados."""
    esperar_previos = config.previos if solo_completados else None
    nuevos, vistos, esperando = _candidatos(escritura, doc, esperar_previos)
    documentos = nuevos + vistos
    resultado = Resultado(recorrido.Presupuesto(config.tope_usd), esperando=esperando)
    pendiente = partial(_sigue_pendiente, esperar_previos=esperar_previos, config=config,
                        reglas=(perfiles.cargar(), escalas.cargar()))  # una vez por lote
    try:
        for indice, actual in enumerate(documentos):
            inicio = time.perf_counter()
            try:
                with closing(base.lectura()) as lectura:
                    lectura.execute("BEGIN")
                    if doc is None and not pendiente(lectura, actual):
                        continue
                    corrida.documento(actual, indice + 1, len(documentos))
                    if doc is not None:
                        comprobar(lectura, actual)
                    datos = recorrido.ejecutar(corrida, lectura, actual, config, resultado.presupuesto)
            except Exception as error:
                resultado.fallidos.append(actual)
                corrida.fallo(actual, "monitoreo", inicio, error)
                if doc is not None:
                    raise
                continue
            if datos is None:
                resultado.por_tope = [actual, *(d for d in documentos[indice + 1:] if d in nuevos)]
                break
            resultado.guardar(corrida, escritura, datos)
    finally:
        resultado.meta(corrida)
    return resultado
