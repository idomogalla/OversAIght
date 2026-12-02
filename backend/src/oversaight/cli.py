"""CLI `oversaight`: `descargar`, `ingestar`, `extraer` (escribe en la base), `completar` (con un LLM),
`cargar`, `evaluar`, `monitorear` y `autonomia`.
"""
import json
import logging
from contextlib import closing
from datetime import datetime
from enum import StrEnum
from typing import Annotated

import typer

from oversaight import (
    base,
    confianza,
    descarga,
    documento,
    escalas,
    evaluacion,
    ingesta,
    llm,
    perfiles,
    ratios,
    revision,
    router,
    rutas,
    vigilancia,
)
from oversaight.base import ejecuciones, escribir, leer
from oversaight.completado import corrida as completado
from oversaight.completado.aplicar import nulos_llm, reaplicar, reaplicar_corrida
from oversaight.extraccion import salida
from oversaight.extraccion.reglas import extraer as extraer_reglas
from oversaight.ingesta import Ingesta, cargar_config, hash_config
from oversaight.ingesta.conversion import convertir
from oversaight.monitoreo import recorrido
from oversaight.registro import Corrida

app = typer.Typer(help="Sistema de extracción, historial y alertas para informes de calificación crediticia.",
                  no_args_is_help=True)
log = logging.getLogger(__name__)


@app.callback()
def _principal() -> None:
    """Sin esto, Typer trata al único subcomando como el comando entero."""


DocOpcion = Annotated[list[str] | None, typer.Option(help="doc_id del catálogo (se puede repetir)")]
TodosOpcion = Annotated[bool, typer.Option("--all", help="Todos los documentos del catálogo")]


def _documentos(docs: list[str] | None, todos: bool) -> list[str]:
    """Los `doc_id` pedidos: los del catálogo que se nombran o todos."""
    if todos == bool(docs):
        raise typer.BadParameter("indicá --doc <doc_id> (una o más veces) o --all")
    catalogo = rutas.catalogo()
    if faltan := [doc for doc in docs or [] if doc not in catalogo]:
        raise typer.BadParameter(f"no están en el catálogo: {', '.join(faltan)}")
    return list(catalogo) if todos else list(dict.fromkeys(docs))


@app.command()
def descargar(
    desde: Annotated[datetime | None, typer.Option(formats=["%Y-%m-%d"], help="Desde esta fecha")] = None,
) -> None:
    """Baja de la CNV los informes de Empresas que faltan: PDF en data/corpus/pdf/ y fila en el catálogo."""
    s, catalogo = descarga.sesion(), descarga.Catalogo()
    nuevas = [p for p in descarga.presentaciones(s, desde and desde.date()) if p.url not in catalogo.fuentes]
    fallidos, guardados = [], 0
    with Corrida("descarga") as corrida:
        for posicion, p in enumerate(nuevas, 1):
            presentacion = p.url.rsplit("/", 1)[1]  # el doc_id sale del XML: va como `informe` en el fin
            corrida.documento(presentacion, posicion, len(nuevas))
            try:
                with corrida.etapa(presentacion, "descarga", fuente=p.url) as fin:
                    fin.update(catalogo.guardar(s, p))
                guardados += "archivo" in fin
            except Exception:  # el error ya quedó en eventos.jsonl; sigue la presentación siguiente
                fallidos.append(presentacion)
    typer.echo(f"{len(nuevas)} presentación(es) sin ver, {guardados} guardada(s), {len(fallidos)} con error. "
               f"Log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


@app.command()
def ingestar(
    doc: DocOpcion = None,
    todos: TodosOpcion = False,
    force: Annotated[bool, typer.Option(help="Reconvierte y relee la tipografía aunque esté al día")] = False,
) -> None:
    """Convierte PDF del catálogo con Docling y lee su tipografía (artifacts/ingesta/<doc_id>/)."""
    catalogo, doc_ids = rutas.catalogo(), _documentos(doc, todos)
    fallidos = []
    with Corrida("ingesta") as corrida:
        ingesta = Ingesta(cargar_config(), corrida, convertir)
        for posicion, doc_id in enumerate(doc_ids, 1):
            corrida.documento(doc_id, posicion, len(doc_ids))
            try:
                ingesta.documento(doc_id, catalogo[doc_id], force)
            except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                fallidos.append(doc_id)
    typer.echo(f"{len(doc_ids)} documento(s), {len(fallidos)} con error. Log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


def _confianza_doc(extraccion, leido, ctx: confianza.ContextoConfianza) -> dict:
    return confianza.serializar(confianza.evaluar_informe(extraccion, leido, ctx)) if extraccion else {}


def _extraer_uno(corrida, conexion, doc_id: str, contexto: tuple) -> None:
    config_hash, leidos, tabla_escalas = contexto
    with corrida.etapa(doc_id, "reglas") as fin:
        carpeta = ingesta.carpeta(doc_id, config_hash)
        if not (carpeta / "manifest.json").is_file():
            raise FileNotFoundError(f"sin ingerir con la configuración vigente: {carpeta}")
        leido = documento.leer(carpeta)
        resultado = extraer_reglas(leido, leidos, tabla_escalas)
        salida.documento(corrida, doc_id, resultado, config_hash)
        variante = perfiles.variante_de(leidos, resultado.perfil, resultado.variante)
        ext_reglas = ratios.agregar_derivados(resultado.extraccion) if resultado.extraccion else None
        ctx_r = confianza.ContextoConfianza(resultado, variante, tabla_escalas)
        salida.escribir_confianza(corrida, doc_id, _confianza_doc(ext_reglas, leido, ctx_r))
        fin.update(salida.conteos(resultado))
    with corrida.etapa(doc_id, "base") as fin:
        extraccion, _, contextos = reaplicar(conexion, doc_id, resultado, leido)
        ctx_b = confianza.ContextoConfianza(resultado, variante, tabla_escalas, contextos)
        nulos = nulos_llm(conexion, doc_id, resultado, leido)
        paquete = escribir.Paquete(extraccion, leido, _confianza_doc(extraccion, leido, ctx_b),
                                   contextos, nulos)
        fin.update(escribir.guardar(conexion, corrida.run_id, doc_id, paquete,
                                    salida_router=salida.ruta_router(corrida, doc_id)))


@app.command()
def extraer(
    doc: DocOpcion = None,
    todos: TodosOpcion = False,
    force: Annotated[bool, typer.Option(help="Reextrae los informes que ya están en la base")] = False,
) -> None:
    """Extrae con las reglas lo ya ingerido y escribe en la base cada informe que no está (todos con
    `--force`, que hace falta tras cambiar reglas, perfiles o escalas); log en runs/<run_id>/."""
    doc_ids, inicio = _documentos(doc, todos), datetime.now()
    config_hash, leidos, tabla_escalas = hash_config(cargar_config()), perfiles.cargar(), escalas.cargar()
    perfiles.comprobar_escalas(leidos, set(tabla_escalas))
    fallidos, salteados = [], []
    with Corrida("extraccion") as corrida, closing(base.escritura()) as conexion:
        base.migrar(conexion)
        vigilancia.evaluar_alarma_c(conexion, corrida)
        try:  # la alarma B mira lo ya escrito aunque la corrida se corte
            for posicion, doc_id in enumerate(doc_ids, 1):
                corrida.documento(doc_id, posicion, len(doc_ids))
                if not force and leer.escrito(conexion, doc_id):
                    corrida.evento(doc_id, "reglas", "saltado")
                    salteados.append(doc_id)
                    continue
                try:
                    _extraer_uno(corrida, conexion, doc_id, (config_hash, leidos, tabla_escalas))
                except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                    fallidos.append(doc_id)
        finally:
            vigilancia.evaluar_alarma_b(conexion, corrida)
        salida.meta(corrida, config_hash, len(doc_ids) - len(salteados), inicio)
    typer.echo(f"{len(doc_ids)} documento(s), {len(salteados)} ya en la base, {len(fallidos)} con error. "
               f"Salida y log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


def _cargar_lote(
    conexion, corrida: Corrida, origen: str, archivos: list, es_prediccion: bool,
) -> tuple[list[str], int]:
    fallidos, salteados = [], 0
    if es_prediccion:
        vigilancia.evaluar_alarma_c(conexion, corrida)
    try:  # la alarma B mira lo ya escrito aunque la corrida se corte
        for posicion, ruta in enumerate(archivos, 1):
            corrida.documento(ruta.stem, posicion, len(archivos))
            try:
                with corrida.etapa(ruta.stem, "base", origen=origen) as fin:
                    res = (
                        _cargar_prediccion(conexion, origen, ruta, corrida)
                        if es_prediccion else _cargar_ejecucion(conexion, origen, ruta)
                    )
                    fin.update(res)
                salteados += fin.get("escrito") is False
            except Exception:  # el error ya quedó en eventos.jsonl; sigue el documento siguiente
                fallidos.append(ruta.stem)
    finally:
        if es_prediccion:
            vigilancia.evaluar_alarma_b(conexion, corrida)
    return fallidos, salteados


@app.command()
def cargar(
    run: Annotated[str, typer.Option(help="run_id de una corrida de `extraer` o de `monitorear`")],
) -> None:
    """Recarga en la base los informes de una corrida de `extraer`, sin reextraer, o las ejecuciones de una de
    `monitorear` (saltea las que ya están), sin llamar al LLM; log en runs/<run_id>/."""
    carpeta = rutas.ruta_de_entrada(rutas.carpeta_corridas() / run)
    archivos = sorted((carpeta / "predictions").glob("*.json"))
    es_prediccion = bool(archivos)
    if not archivos:
        archivos = sorted((carpeta / "alertas").glob("*.json"))
    if not archivos:
        raise typer.BadParameter(f"la corrida {run} no tiene predictions/ ni alertas/")
    with Corrida("carga") as corrida, closing(base.escritura()) as conexion:
        base.migrar(conexion)
        fallidos, salteados = _cargar_lote(conexion, corrida, carpeta.name, archivos, es_prediccion)
    typer.echo(f"{len(archivos)} documento(s), {salteados} ya en la base, {len(fallidos)} con error. "
               f"Log: {corrida.carpeta}")
    if fallidos:
        raise typer.Exit(1)


def _cargar_prediccion(conexion, run: str, ruta, corrida: Corrida) -> dict:
    """Un informe de `predictions/`, con su ingesta; si es de `extraer`, con lo del LLM vigente."""
    prediccion = json.loads(ruta.read_text(encoding="utf-8"))
    leido = documento.leer(ingesta.carpeta(ruta.stem, prediccion["config_hash"]))
    validada = salida.validar(prediccion["extraction"])
    extraccion, aviso, res_reglas, contextos = reaplicar_corrida(conexion, ruta, validada, leido)
    if res_reglas is not None:
        variante = perfiles.variante_de(perfiles.cargar(), res_reglas.perfil, res_reglas.variante)
        ctx = confianza.ContextoConfianza(res_reglas, variante, escalas.cargar(), contextos)
        conf_mapa = _confianza_doc(extraccion, leido, ctx)
        nulos = nulos_llm(conexion, ruta.stem, res_reglas, leido)
    else:
        ruta_conf = ruta.parent.parent / "confianza" / ruta.name
        conf_mapa = (
            json.loads(ruta_conf.read_text(encoding="utf-8")).get("datos", {})
            if ruta_conf.is_file() else {}
        )
        nulos = ()
    paquete = escribir.Paquete(extraccion, leido, conf_mapa, contextos, nulos)
    return {**escribir.guardar(conexion, run, ruta.stem, paquete,
                               salida_router=salida.ruta_router(corrida, ruta.stem)), **aviso}


def _cargar_ejecucion(conexion, run: str, ruta) -> dict:  # una ejecución del monitoreo, de `alertas/`
    return ejecuciones.escribir(conexion, run, json.loads(ruta.read_text(encoding="utf-8")))


@app.command()
def completar(doc: DocOpcion = None, todos: TodosOpcion = False) -> None:
    """Completa con un LLM (tiene costo) lo `null` o con incidencia de las reglas, sin aprobar nada; pide solo
    lo nuevo. Log en runs/<run_id>/; modelo, lecturas y tope en config/sistema/agentes/completado.yaml."""
    doc_ids = _documentos(doc, todos)
    corrida, fallidos, entorno = completado.ejecutar(doc_ids, completado.contexto())
    tope = f", tope alcanzado en {len(entorno.sin_tope)} informe(s)" if entorno.sin_tope else ""
    typer.echo(f"{len(doc_ids)} documento(s), {len(fallidos)} con error, USD {entorno.gastado:.4f}{tope}. "
               f"Salida y log: {corrida.carpeta}")
    if fallidos:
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
    except (FileNotFoundError, ValueError) as error:  # sin ground truth, catálogo o fila inválida
        raise typer.BadParameter(str(error)) from None
    typer.echo(f"Reporte: {salida / 'reporte.md'}")


@app.command()
def monitorear(doc: Annotated[str, typer.Option(help="doc_id ya extraído, de dev")]) -> None:
    """Detecta un downgrade del informe contra el anterior y, si lo hay, explica sus causas con un LLM (tiene
    costo); JSON en runs/<run_id>/alertas/, la ejecución en la base y traza en artifacts/mlflow/."""
    if doc not in rutas.catalogo():
        raise typer.BadParameter(f"{doc} no está en el catálogo")
    particion = rutas.particion(doc)
    if particion == "holdout":
        raise typer.BadParameter(f"{doc} es del holdout, que no se usa (docs/particion.md)")
    if particion == "test":
        raise typer.BadParameter(f"{doc} es del benchmark (test): el monitoreo corre solo sobre dev")
    if particion != "dev":
        raise typer.BadParameter(f"{doc} no tiene partición dev en el catálogo (docs/particion.md)")
    sin_extraer = f"{doc} no está en la base: corré antes `oversaight extraer`"
    if not rutas.base().exists():
        raise typer.BadParameter(sin_extraer)
    config = llm.cargar_config("monitoreo")
    with Corrida("monitoreo") as corrida, closing(base.lectura()) as conexion:
        corrida.documento(doc, 1, 1)
        if not leer.escrito(conexion, doc):
            raise typer.BadParameter(sin_extraer)
        datos = recorrido.ejecutar(corrida, conexion, doc, config, lambda: llm.modelo(config))
        escrito = recorrido.guardar(corrida, datos)  # dentro de la corrida: su evento entra en resumen.json
    if not escrito:
        typer.echo(f"{doc}: JSON en {corrida.carpeta}, pero falló la base; sin volver a llamar al LLM: "
                   f"oversaight cargar --run {corrida.run_id}", err=True)
        raise typer.Exit(1)
    estado = f"{len(datos['causas'])} causa(s)" if datos["alerta"] else f"sin alerta, {datos['motivo']}"
    typer.echo(f"{doc}: {estado}. Salida y log: {corrida.carpeta}")


@app.command()
def autonomia() -> None:
    """Muestra el gate, indicadores, ventana y bajadas de autonomía por grupo y versión (sin holdout)."""
    config = router.cargar_config()
    if not rutas.base().exists():
        typer.echo("Sin base SQLite todavía (corré `oversaight extraer`).", err=True)
        raise typer.Exit(1)
    try:
        with closing(base.lectura()) as conexion:
            estados = vigilancia.resumen_autonomia(conexion, config)
            acuerdo = revision.acuerdo_revisores(conexion)
    except (FileNotFoundError, ValueError) as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    if not estados and acuerdo["total"]["n"] == 0:
        typer.echo("Sin etiquetas ni grupos registrados todavía (todos en calibration).")
        return
    for e in estados:
        for linea in vigilancia.formatear_estado(e):
            typer.echo(linea)
    for linea in revision.formatear_acuerdo(acuerdo):
        typer.echo(linea)


def main() -> None:
    """Punto de entrada del comando `oversaight`."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app()
