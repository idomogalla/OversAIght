"""CLI `oversaight`: `descargar`, `ingestar`, `extraer` (escribe en la base), `completar` (con un LLM),
`cargar`, `evaluar`, `monitorear`, `flujo` (los cinco pasos para un informe) y `autonomia`.
"""
import json
import logging
import os
import sqlite3
from contextlib import closing, contextmanager, suppress
from dataclasses import replace
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Annotated

import typer
from typer.core import TyperGroup

from oversaight import (
    base,
    descarga,
    escalas,
    evaluacion,
    llm,
    lotes,
    perfiles,
    registro,
    router,
    rutas,
    vigilancia,
)
from oversaight.base import catalogo, ejecuciones, escribir, leer, respaldo
from oversaight.completado import corrida as completado
from oversaight.extraccion import salida
from oversaight.ingesta import Ingesta, cargar_config, hash_config
from oversaight.ingesta.conversion import convertir
from oversaight.monitoreo import lote as monitoreo
from oversaight.registro import Corrida, commit


class Comandos(TyperGroup):
    """Presenta los errores de catálogo con la indicación de recuperación en la consola."""

    def invoke(self, ctx):
        """Ejecuta el comando y presenta el error de catálogo, si ocurre."""
        try:
            return super().invoke(ctx)
        except base.CatalogoError as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from None


app = typer.Typer(cls=Comandos, no_args_is_help=True,
                  help="Sistema de extracción, historial y alertas para informes de calificación crediticia.")
log = logging.getLogger(__name__)


@app.callback()
def _principal() -> None:
    """Sin esto, Typer trata al único subcomando como el comando entero."""


DocOpcion = Annotated[list[str] | None, typer.Option(help="doc_id del catálogo (se puede repetir)")]
TodosOpcion = Annotated[bool, typer.Option("--all", help="Todos los documentos del catálogo")]
PendientesOpcion = Annotated[bool, typer.Option("--pendientes", help="Informes pendientes de esta etapa")]
TopeOpcion = Annotated[str | None, typer.Option("--tope-usd", help="Presupuesto en USD para esta corrida")]
SinTopeOpcion = Annotated[bool, typer.Option("--sin-tope", help="Procesar sin límite de gasto en USD")]


def _con_tope(config, tope_usd: str | None, sin_tope: bool):
    if tope_usd is None:
        return config.model_copy(update={"tope_usd": None}) if sin_tope else config
    if sin_tope:
        raise typer.BadParameter("--tope-usd y --sin-tope son excluyentes")
    try:
        tope = Decimal(tope_usd)
    except InvalidOperation:
        tope = Decimal("NaN")
    if not tope.is_finite() or tope <= 0:
        raise typer.BadParameter("--tope-usd debe ser un número finito mayor que cero")
    return config.model_copy(update={"tope_usd": tope})


def _seleccion(doc, todos, pendientes, etapa="extraccion"):
    if pendientes and (todos or doc):
        raise typer.BadParameter("elegí una opción: --doc, --all o --pendientes")
    if pendientes:
        # Estos comandos se pueden ejecutar directamente sobre una copia anterior al deploy.
        with closing(base.escritura()) as con:
            catalogo.exigir(con)
            base.migrar(con)
    pdfs = catalogo.pdfs(etapa if pendientes else None)
    return _documentos(doc, todos or pendientes, pdfs), pdfs


def _documentos(docs: list[str] | None, todos: bool, disponibles: dict) -> list[str]:
    """Los `doc_id` pedidos: los del catálogo que se nombran o todos."""
    if todos == bool(docs):
        raise typer.BadParameter("indicá --doc <doc_id> (una o más veces) o --all")
    if faltan := [doc for doc in docs or [] if doc not in disponibles]:
        raise typer.BadParameter(f"no están en el catálogo: {', '.join(faltan)}")
    return list(disponibles) if todos else list(dict.fromkeys(docs))


@contextmanager
def _ejecucion(corrida: Corrida, comando: str, config_hash: str | None = None):
    """Registra la corrida antes de trabajar y su fin incluso si el comando se corta."""
    with closing(base.escritura()) as conexion:
        base.migrar(conexion)
        escribir.ejecucion(conexion, corrida.run_id, comando, config_hash, commit())
        try:
            yield conexion
        finally:  # un fallo al cerrar no tapa el error de la corrida: solo se avisa
            if aviso := escribir.cerrar_ejecucion(conexion, corrida.run_id):
                typer.echo(aviso, err=True)
            if comando == "extraer":
                with suppress(sqlite3.OperationalError):  # el próximo checkpoint truncará el WAL
                    base.finalizar(conexion)
        if aviso:
            raise typer.Exit(1)


@app.command()
def descargar(
    desde: Annotated[datetime | None, typer.Option(formats=["%Y-%m-%d"], help="Desde esta fecha")] = None,
) -> None:
    """Baja de la CNV los informes de Empresas que faltan: PDF en data/corpus/pdf/ y fila en el catálogo."""
    catalogo = descarga.Catalogo()
    fallidos, guardados = [], 0
    with Corrida("descarga") as corrida, _ejecucion(corrida, "descargar"):
        s = descarga.sesion()
        presentaciones = descarga.presentaciones(s, desde and desde.date())
        nuevas = [p for p in presentaciones if p.url not in catalogo.fuentes]
        for posicion, p in enumerate(nuevas, 1):
            presentacion = p.url.rsplit("/", 1)[1]  # el doc_id sale del XML: va como `informe` en el fin
            corrida.documento(presentacion, posicion, len(nuevas))
            try:
                with corrida.etapa(presentacion, "descarga", fuente=p.url) as fin:
                    fin.update(catalogo.guardar(s, p))
                guardados += "archivo" in fin
            except Exception:  # el error ya quedó en eventos.jsonl; sigue la presentación siguiente
                fallidos.append(presentacion)
        if not os.getenv("OVERSAIGHT_BASE"):  # una base aparte no pisa el respaldo del repo
            with corrida.etapa("catalogo", "exportar") as fin:
                fin.update(respaldo.exportar())
    typer.echo(f"{len(nuevas)} presentación(es) sin ver, {guardados} guardada(s), {len(fallidos)} con error. "
               f"Log: {corrida.carpeta}")
    if os.getenv("OVERSAIGHT_BASE"):
        typer.echo("OVERSAIGHT_BASE apunta a otra base: no se regeneraron los CSV de data/corpus/.")
    if fallidos:
        raise typer.Exit(1)


@app.command()
def ingestar(
    doc: DocOpcion = None,
    todos: TodosOpcion = False,
    force: Annotated[bool, typer.Option(help="Reconvierte y relee la tipografía aunque esté al día")] = False,
    pendientes: PendientesOpcion = False,
) -> None:
    """Convierte PDF del catálogo con Docling y lee su tipografía (artifacts/ingesta/<doc_id>/)."""
    doc_ids, pdfs = _seleccion(doc, todos, pendientes)
    fallidos = []
    with Corrida("ingesta") as corrida:
        ingesta = Ingesta(cargar_config(), corrida, convertir)
        for posicion, doc_id in enumerate(doc_ids, 1):
            corrida.documento(doc_id, posicion, len(doc_ids))
            try:
                ingesta.documento(doc_id, pdfs[doc_id], force)
            except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                fallidos.append(doc_id)
    typer.echo(f"{len(doc_ids)} documento(s), {len(fallidos)} con error. Log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


ProcesosOpcion = Annotated[int | None, typer.Option(min=1, help="Procesos para preparar informes")]


def _procesos(opcion: int | None, cantidad: int) -> int:
    try:
        return min(rutas.procesos(opcion), cantidad)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error


@app.command()
def extraer(
    doc: DocOpcion = None,
    todos: TodosOpcion = False,
    force: Annotated[bool, typer.Option(help="Reextrae los informes que ya están en la base")] = False,
    procesos: ProcesosOpcion = None,
    pendientes: PendientesOpcion = False,
) -> None:
    """Extrae con las reglas lo ya ingerido y escribe en la base cada informe que no está (todos con
    `--force`, que hace falta tras cambiar reglas, perfiles o escalas); log en runs/<run_id>/."""
    doc_ids, _ = _seleccion(doc, todos, pendientes)
    inicio = datetime.now()
    config_hash, leidos, tabla_escalas = hash_config(cargar_config()), perfiles.cargar(), escalas.cargar()
    perfiles.comprobar_escalas(leidos, set(tabla_escalas))
    with Corrida("extraccion") as corrida, _ejecucion(corrida, "extraer", config_hash) as conexion:
        trabajos = []
        for posicion, doc_id in enumerate(doc_ids, 1):
            if force or not leer.escrito(conexion, doc_id):
                trabajos.append((posicion, doc_id))
            else:
                corrida.documento(doc_id, posicion, len(doc_ids))
                corrida.evento(doc_id, "reglas", "saltado")
        cantidad = _procesos(procesos, len(trabajos))
        reglas = (config_hash, leidos, tabla_escalas)
        lote = lotes.Lote(corrida.carpeta.resolve(), rutas.base().resolve(), None, reglas)
        documentos = _anunciar(corrida, trabajos, len(doc_ids), "reglas")
        try:
            fallidos = lotes.ejecutar(lote, corrida, conexion, documentos, cantidad)
        finally:
            procesados = sum(corrida.ultima.get(doc, {}).get("evento") in {"fin", "error"}
                             for _, doc in trabajos)
            salida.meta(corrida, config_hash, procesados, inicio, cantidad)
    salteados = len(doc_ids) - len(trabajos)
    typer.echo(f"{len(doc_ids)} documento(s), {salteados} ya en la base, {len(fallidos)} con error. "
               f"Salida y log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


def _anunciar(corrida, trabajos, total, etapa, **datos):
    for posicion, doc_id in trabajos:
        corrida.documento(doc_id, posicion, total)
        corrida.evento(doc_id, etapa, "inicio", **datos)
        yield posicion, doc_id


def _cargar_lote(conexion, corrida: Corrida, carpeta, archivos, procesos) -> tuple[list[str], int]:
    if archivos[0].parent.name == "predictions":
        cantidad = _procesos(procesos, len(archivos))
        lote = lotes.Lote(corrida.carpeta.resolve(), rutas.base().resolve(), carpeta.resolve(), ())
        trabajos = enumerate((ruta.stem for ruta in archivos), 1)
        documentos = _anunciar(corrida, trabajos, len(archivos), "base", origen=carpeta.name)
        cambios = conexion.total_changes
        try:
            fallidos = lotes.ejecutar(lote, corrida, conexion, documentos, cantidad)
            if (meta := carpeta / "meta.json").is_file():
                datos = json.loads(meta.read_text(encoding="utf-8"))
                escribir.cerrar_importada(conexion, carpeta.name, datos)
            return fallidos, sum(ultima["evento"] == "saltado" for ultima in corrida.ultima.values())
        finally:
            if conexion.total_changes != cambios:
                base.finalizar(conexion)
    fallidos, salteados = [], 0
    for posicion, ruta in enumerate(archivos, 1):
        corrida.documento(ruta.stem, posicion, len(archivos))
        try:
            with corrida.etapa(ruta.stem, "base", origen=carpeta.name) as fin:
                fin.update(_cargar_ejecucion(conexion, carpeta.name, ruta))
            salteados += fin.get("escrito") is False
        except Exception:  # la etapa ya registró el error
            fallidos.append(ruta.stem)
    return fallidos, salteados


def _respaldo(operacion) -> None:
    with Corrida("catalogo") as corrida, corrida.etapa("catalogo", operacion.__name__) as fin:
        fin.update(operacion())
        typer.echo(f"{fin['informes']} informes ({fin['holdout']} holdout), {fin['salteadas']} salteadas.")


@app.command()
def respaldar(
    inicial: Annotated[bool, typer.Option("--inicial", help="Conservar la primera copia")] = False,
    pruebas: Annotated[bool, typer.Option("--pruebas", help="Regenerar Testing desde el respaldo")] = False,
) -> None:
    """Guarda una copia completa de producción y conserva los últimos siete respaldos."""
    try:
        archivo = base.respaldar(inicial=inicial, pruebas=pruebas)
    except (ValueError, OSError, sqlite3.Error) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Respaldo: {archivo}")
    if pruebas:
        typer.echo(f"Testing regenerada: {rutas.base_pruebas()}")


@app.command()
def exportar(catalogo: Annotated[bool, typer.Option("--catalogo")] = False) -> None:
    """Regenera los dos CSV de respaldo desde el catálogo SQLite."""
    if not catalogo:
        raise typer.BadParameter("indicá --catalogo")
    _respaldo(respaldo.exportar)


@app.command()
def cargar(
    run: Annotated[str | None, typer.Option(help="run_id de extracción o monitoreo")] = None,
    catalogo: Annotated[bool, typer.Option("--catalogo", help="Restaurar el catálogo vacío")] = False,
    procesos: ProcesosOpcion = None,
) -> None:
    """Con `--run`, carga en la base las predicciones de una corrida de `extraer`, sin reextraer, como la
    extracción vigente de cada informe (con el `run_id` de esa corrida), o las ejecuciones de una de
    `monitorear` (saltea las que ya están), sin llamar al LLM; log en runs/<run_id>/.
    Con `--catalogo`, restaura el catálogo vacío desde los CSV de data/corpus/."""
    if catalogo == bool(run):
        raise typer.BadParameter("indicá --run <run_id> o --catalogo")
    if catalogo:
        _respaldo(respaldo.importar)
        return
    carpeta = rutas.ruta_de_entrada(rutas.carpeta_corridas() / run)
    archivos = sorted((carpeta / "predictions").glob("*.json"))
    if archivos:
        try:
            escribir.exigir_extraccion(carpeta.name)
        except ValueError as error:
            raise typer.BadParameter(str(error)) from None
    if not archivos:
        archivos = sorted((carpeta / "alertas").glob("*.json"))
    if not archivos:
        raise typer.BadParameter(f"la corrida {run} no tiene predictions/ ni alertas/")
    with Corrida("carga") as corrida, closing(base.escritura()) as conexion:
        base.migrar(conexion)
        fallidos, salteados = _cargar_lote(conexion, corrida, carpeta, archivos, procesos)
    typer.echo(f"{len(archivos)} documento(s), {salteados} ya en la base, {len(fallidos)} con error. "
               f"Log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


def _cargar_ejecucion(conexion, run: str, ruta) -> dict:  # una ejecución del monitoreo, de `alertas/`
    return ejecuciones.escribir(conexion, run, json.loads(ruta.read_text(encoding="utf-8")))


@app.command()
def completar(doc: DocOpcion = None, todos: TodosOpcion = False, pendientes: PendientesOpcion = False,
              tope_usd: TopeOpcion = None, sin_tope: SinTopeOpcion = False) -> None:
    """Completa con un LLM (tiene costo) lo `null` o con incidencia de las reglas, sin aprobar nada; pide solo
    lo nuevo. Log en runs/<run_id>/; modelo, lecturas y tope en config/sistema/agentes/completado.yaml."""
    contexto = completado.contexto()
    contexto = replace(contexto, config=_con_tope(contexto.config, tope_usd, sin_tope))
    doc_ids, _ = _seleccion(doc, todos, pendientes, "completado")
    corrida, fallidos, entorno = completado.ejecutar(doc_ids, contexto)
    tope = f", tope alcanzado en {len(entorno.sin_tope)} informe(s)" if entorno.sin_tope else ""
    costo = "costo desconocido" if entorno.gastado is None else f"USD {entorno.gastado:.4f}"
    typer.echo(f"{len(doc_ids)} documento(s), {len(fallidos)} con error, {costo}{tope}. "
               f"Salida y log: {corrida.carpeta}")
    if entorno.aviso_cierre:
        typer.echo(entorno.aviso_cierre, err=True)
    if entorno.sin_respuesta:
        typer.echo(f"{len(entorno.sin_respuesta)} informe(s) pendientes por falla del proveedor.", err=True)
    if fallidos or entorno.aviso_cierre or ((pendientes or sin_tope) and entorno.sin_respuesta):
        raise typer.Exit(1)


class Particion(StrEnum):
    """Informes de todo salvo los totales por grupo (la lista de errores es siempre solo de `dev`)."""

    dev = "dev"
    test = "test"
    all = "all"


@app.command()
def evaluar(
    run: Annotated[str, typer.Option(help="run_id de una corrida de `extraer`")],
    split: Annotated[
        Particion,
        typer.Option(help="Partición de todo salvo los totales por grupo (la lista de errores, solo de dev)"),
    ] = Particion.all,
) -> None:
    """Mide la corrida contra el ground truth, sin red ni LLM; reporte en runs/<run_id>/evaluacion/."""
    carpeta = rutas.ruta_de_entrada(rutas.carpeta_corridas() / run)
    if not (carpeta / "predictions").is_dir():
        raise typer.BadParameter(f"la corrida {run} no tiene predictions/")
    try:
        salida = evaluacion.evaluar(carpeta, split.value, {p.agencia for p in perfiles.cargar()})
    except base.CatalogoError:  # lo presenta `Comandos`, con la indicación de recuperación
        raise
    except (FileNotFoundError, ValueError) as error:  # sin ground truth o fila inválida
        raise typer.BadParameter(str(error)) from None
    typer.echo(f"Reporte: {salida / 'reporte.md'}")


@app.command()
def monitorear(doc: Annotated[str | None, typer.Option(help="Un informe ya extraído")] = None,
               todos: TodosOpcion = False, pendientes: PendientesOpcion = False,
               tope_usd: TopeOpcion = None, sin_tope: SinTopeOpcion = False) -> None:
    """Detecta bajas de nota y analiza sus causas con un LLM. --all omite extracciones ya monitoreadas, salvo
    si una revisión cambió su detección; --pendientes toma las ya completadas. JSON en
    runs/<run_id>/alertas/ y trazas en artifacts/mlflow/."""
    if sum([doc is not None, todos, pendientes]) != 1:
        raise typer.BadParameter("indicá una opción: --doc, --all o --pendientes")
    with closing(base.lectura()) as conexion:
        catalogo.exigir(conexion)  # su error sale como en los demás comandos, no como opción inválida
        if doc is not None:
            try:
                monitoreo.comprobar(conexion, doc)
            except ValueError as error:
                raise typer.BadParameter(str(error)) from None
    config = _con_tope(llm.cargar_config("monitoreo"), tope_usd, sin_tope)
    with Corrida("monitoreo") as corrida, _ejecucion(corrida, "monitorear") as escritura:
        resultado = monitoreo.ejecutar(corrida, escritura, config, doc, pendientes)
        if resultado.recuperar:
            typer.echo(f"Para recuperar los JSON que no se guardaron, ejecutá oversaight cargar --run "
                       f"{corrida.run_id}", err=True)
        if resultado.presupuesto.gastado is None:
            typer.echo("Costo total desconocido: falta el costo de al menos una llamada.", err=True)
        detalle = f"{doc}: {resultado.detalle}. " if doc and resultado.detalle else ""
        typer.echo(f"{detalle}{resultado.terminados} informe(s), {len(resultado.fallidos)} con error, "
                   f"{len(resultado.por_tope)} pendiente(s) por tope. Salida y log: {corrida.carpeta}")
        if resultado.fallidos:
            raise typer.Exit(1)


@app.command()
def flujo(url: Annotated[str | None, typer.Option(help="URL de una presentación nueva de la CNV")] = None,
          doc: Annotated[str | None, typer.Option(help="Un informe ya descargado")] = None) -> None:
    """Corre para un informe la descarga, la ingesta, la extracción, el completado con el LLM (tiene costo)
    y el monitoreo; un paso que falla frena los siguientes. Un flujo a la vez. Log en runs/<run_id>/."""
    if (url is None) == (doc is None):
        raise typer.BadParameter("indicá --url o --doc")
    with registro.candado_flujo() as libre:
        if not libre:
            typer.echo("Hay otro flujo en curso: esperá a que termine.", err=True)
            raise typer.Exit(1)
        corrida = Corrida("flujo")
        try:
            with corrida:
                with corrida.etapa(doc or url.rsplit("/", 1)[1], "descarga") as fin:
                    fin.update(_bajar(url) if url else _descargado(doc))
                doc = fin["informe"]
                pasos = (("ingesta", ingestar, {"doc": [doc]}), ("extraccion", extraer, {"doc": [doc]}),
                         ("llm", completar, {"doc": [doc]}), ("monitoreo", monitorear, {"doc": doc}))
                for nombre, comando, opciones in pasos:
                    with corrida.etapa(doc, nombre):
                        _paso(comando, **opciones)
        except Exception:  # el paso ya registró su error en eventos.jsonl
            typer.echo(f"El flujo se cortó. Log: {corrida.carpeta}", err=True)
            raise typer.Exit(1) from None
    typer.echo(f"{doc}: flujo completo. Log: {corrida.carpeta}")


def _bajar(url: str) -> dict:
    s = descarga.sesion()
    fin = descarga.Catalogo().guardar(s, descarga.buscar(s, url))
    if "archivo" not in fin:
        raise ValueError(f"no se descargó: {fin.get('saltado')}")
    return fin


def _descargado(doc: str) -> dict:
    if doc not in catalogo.pdfs():
        raise ValueError(f"no está en el catálogo: {doc}")
    return {"informe": doc, "saltado": "ya descargado"}


def _paso(comando, **opciones) -> None:
    """Corre un comando de esta CLI; su salida con error se vuelve una excepción con un mensaje legible."""
    try:
        comando(**opciones)
    except typer.Exit as salida:
        if salida.exit_code:
            raise RuntimeError("terminó con error: el detalle está en su propia corrida, en runs/") from None


@app.command()
def autonomia() -> None:
    """Muestra el gate, indicadores, ventana y bajadas de autonomía para los informes visibles."""
    if not router.cargar_config().activa:
        typer.echo("La autonomía por grupo está desactivada (config/sistema/autonomia.yaml): "
                   "todo lo que toca el LLM va a revisión.")
        return
    try:
        with closing(base.lectura()) as conexion:
            estados = vigilancia.resumen_autonomia(conexion)
    except (FileNotFoundError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    if not estados:
        typer.echo("Sin etiquetas ni grupos registrados todavía (todos en calibration).")
        return
    for e in estados:
        for linea in vigilancia.formatear_estado(e):
            typer.echo(linea)


def main() -> None:
    """Punto de entrada del comando `oversaight`."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app()
