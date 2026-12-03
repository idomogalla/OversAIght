"""Un informe de `oversaight completar`, en tres pasos que corren en el hilo principal: preparar (reglas en
memoria y pedidos nuevos), guardar cada grupo en cuanto terminan sus lecturas y cerrar (el informe reescrito
con lo vigente). Las lecturas, lo único que sale a la red, las corre `completado.corrida` en paralelo.

Solo se pregunta lo que no tiene respuesta con la misma huella y la misma versión (modelo, proveedor de
destino, esfuerzo, semilla, lecturas y prompt): cada pedido se paga una vez por versión.

Deja en `runs/<run_id>/`: `predictions/<doc_id>.json` (reglas más LLM), `completado/<doc_id>.json`
(pedidos, marca vigente de cada uno, propuestas nuevas con sus lecturas y el origen de cada dato que tocó el
LLM) y, en `eventos.jsonl`, un evento `llm` por llamada (modelo pedido y el que respondió, prompt, tokens,
costo y duración; sin texto).
"""
import hashlib
import json
import sqlite3
from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from oversaight import confianza, documento, ingesta, perfiles, rutas
from oversaight.base import escribir, propuestas
from oversaight.completado.aplicar import nulos_llm, reaplicar
from oversaight.completado.lecturas import Contexto, Lectura
from oversaight.completado.marcas import Propuesta, combinar
from oversaight.completado.pedidos import VERIFICADA, Pedido, armar, grupos
from oversaight.extraccion import salida
from oversaight.extraccion.reglas import extraer as extraer_reglas
from oversaight.registro import Corrida
from oversaight.schema import ReportExtraction

SISTEMA = "reglas+llm"


@dataclass
class Entorno:
    """Lo que comparte la corrida: registro, base, contexto del LLM, reglas y lo gastado contra el tope."""

    corrida: Corrida
    conexion: sqlite3.Connection
    contexto: Contexto
    reglas: tuple  # perfiles, escalas y hash de la configuración de la ingesta
    gastado: Decimal | None = Decimal(0)
    sin_tope: list[str] = field(default_factory=list)  # informes con pedidos que el tope dejó sin preguntar
    sin_respuesta: list[str] = field(default_factory=list)  # pendientes por falla del proveedor
    aviso_cierre: str | None = None  # si la hora de fin no quedó en la base (`cierres.cerrar`)

    def version_de(self, tipo: str) -> str:
        """Lo que, si cambia, obliga a volver a preguntar un pedido de `tipo`."""
        c = self.contexto.config
        etiqueta = "prompt_factores" if tipo == "factores" else "prompt"
        return (f"{c.proveedor}:{c.modelo}|destino {','.join(c.proveedor_destino)}|esfuerzo "
                f"{c.reasoning_effort}|seed {c.seed}|lecturas {c.lecturas}"
                f"|{etiqueta} {self.contexto.prompt_de(tipo).version}")

    @property
    def version(self) -> str:
        """Lo que, si cambia, obliga a volver a preguntar los pedidos de D01b."""
        return self.version_de("metricas")


@dataclass
class Informe:
    """Un informe en curso: lo que dejaron las reglas, los grupos por lanzar y los lanzados con sus lecturas
    (una `Future` por lectura), y lo ya guardado."""

    doc_id: str
    inicio: float  # `time.perf_counter()` al empezar: la duración de su etapa
    leido: object
    resultado: object
    pedidos: list[Pedido]
    perfil: str | None
    pendientes: deque[list[Pedido]]
    lanzados: list[tuple[list[Pedido], list[Future]]] = field(default_factory=list)
    filas: list[dict] = field(default_factory=list)
    sin_pedido: list[dict] = field(default_factory=list)
    error: BaseException | None = None

    def listo(self) -> bool:
        """Sin grupos por lanzar ni lecturas en vuelo."""
        return not self.pendientes and not self.lanzados


def perfil_hash(nombre: str | None) -> str | None:
    """Hash del YAML del perfil de la calificadora (los perfiles no tienen campo de versión)."""
    if nombre is None:
        return None
    contenido = (rutas.config_perfiles() / f"{nombre}.yaml").read_bytes()
    return hashlib.sha256(contenido).hexdigest()[:12]


def _pendientes(entorno: Entorno, doc_id: str, pedidos: list[Pedido]) -> list[Pedido]:
    versiones = {p.tipo: entorno.version_de(p.tipo) for p in pedidos}
    respondidas = {v: propuestas.respondidas(entorno.conexion, doc_id, v) for v in set(versiones.values())}
    return [p for p in pedidos if (p.clave, p.huella) not in respondidas[versiones[p.tipo]]]


def preparar(entorno: Entorno, doc_id: str, inicio: float) -> Informe:
    """Las reglas en memoria sobre el artefacto vigente y los grupos de pedidos que todavía no tienen
    respuesta con esta versión; `inicio` (`time.perf_counter()`) es el de su etapa."""
    perfiles_c, escalas, config_hash = entorno.reglas
    carpeta = ingesta.carpeta(doc_id, config_hash)
    if not (carpeta / "manifest.json").is_file():
        raise FileNotFoundError(f"sin ingerir con la configuración vigente: {carpeta}")
    leido = documento.leer(carpeta)
    resultado = extraer_reglas(leido, perfiles_c, escalas)
    escribir.comprobar_extraccion(entorno.conexion, doc_id, resultado.extraccion)
    pedidos = armar(resultado, leido)
    nuevos = _pendientes(entorno, doc_id, pedidos)
    return Informe(doc_id, inicio, leido, resultado, pedidos, perfil_hash(resultado.perfil),
                   deque(grupos(nuevos)))


def costo(lecturas: list[Lectura], acumulado: Decimal | None) -> Decimal | None:
    """Acumula las respuestas recibidas. Si a una le falta el costo, el total es desconocido."""
    for lectura in lecturas:
        for llamada in lectura.llamadas:
            if acumulado is None or llamada["costo_usd"] is None:
                return None
            acumulado += Decimal(str(llamada["costo_usd"]))
    return acumulado


def _registrar(entorno: Entorno, doc_id: str, llamadas: list[dict]) -> None:
    """Un evento `llm` por llamada."""
    config = entorno.contexto.config
    for llamada in llamadas:
        datos = {k: v for k, v in llamada.items() if k != "duracion_ms"}
        entorno.corrida.evento(doc_id, "llm", "fin", llamada["duracion_ms"], modelo=config.modelo, **datos)


def _repartir(llamadas: list[dict], campo: str, pedidos: int) -> Decimal | None:
    valores = [llamada[campo] for llamada in llamadas if llamada[campo] is not None]
    return Decimal(str(sum(valores))) / pedidos if valores else None


def _parte(llamadas: list[dict], pedidos: int) -> dict:
    """La parte de tokens, costo y duración de las llamadas de un grupo que le toca a cada pedido."""
    partes = {c: _repartir(llamadas, c, pedidos) for c in ("tokens_entrada", "tokens_salida", "duracion_ms")}
    costo_ = (_repartir(llamadas, "costo_usd", pedidos)
              if all(ll["costo_usd"] is not None for ll in llamadas) else None)
    modelos = sorted({ll["modelo_respondio"] for ll in llamadas if ll.get("modelo_respondio")})
    return {**{k: None if v is None else round(v) for k, v in partes.items()},
            "costo_usd": None if costo_ is None else str(costo_),
            "modelo_respondio": ",".join(modelos) if modelos else None}


def pagar(entorno: Entorno, doc_id: str, lecturas: list[Lectura]) -> None:
    """Las llamadas de unas lecturas terminadas, al registro y a lo gastado contra el tope."""
    _registrar(entorno, doc_id, [llamada for lectura in lecturas for llamada in lectura.llamadas])
    entorno.gastado = costo(lecturas, entorno.gastado)


def guardar(entorno: Entorno, informe: Informe, grupo: list[Pedido], lecturas: list[Lectura]) -> None:
    """Las propuestas de un grupo cuyas lecturas terminaron, a la base en cuanto terminan: si otro grupo
    falla después, lo ya pagado queda y no se vuelve a pedir."""
    pagar(entorno, informe.doc_id, lecturas)
    llamadas = [llamada for lectura in lecturas for llamada in lectura.llamadas]
    parte = _parte(llamadas, len(grupo))
    filas = [_fila(entorno, informe, combinar(pedido, lecturas), parte) for pedido in grupo]
    propuestas.guardar(entorno.conexion, filas)
    informe.filas += filas
    informe.sin_pedido += [{"claves": [p.clave for p in grupo], "lectura": lectura.indice, **suelta}
                           for lectura in lecturas for suelta in lectura.sueltas]


def _fila(entorno: Entorno, informe: Informe, propuesta: Propuesta, parte: dict) -> dict:
    pedido = propuesta.pedido
    return {"doc_id": informe.doc_id, "clave": pedido.clave, "huella": pedido.huella,
            "version": entorno.version_de(pedido.tipo), "perfil_hash": informe.perfil,
            "origen": pedido.origen, "tipo": pedido.tipo, "campo": pedido.campo, "marca": propuesta.marca,
            "datos": propuesta.datos, "lecturas": propuesta.lecturas, "motivo": propuesta.motivo, **parte,
            "run_id": entorno.corrida.run_id, "creado_en": datetime.now().isoformat(timespec="seconds")}


def escribir_json(ruta, datos: dict) -> None:
    """Un JSON de la corrida, en UTF-8 y legible."""
    ruta.parent.mkdir(exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")


_CLAVE = ("period_end", "period_months", "period_type")  # la clave de una métrica que exige `evaluar`


def _clave(extraccion: ReportExtraction, ruta: str) -> tuple:
    """La clave de la métrica de `ruta`: período y, en un monto, escala."""
    metrica = extraccion.metrics[int(ruta.removeprefix("metrics[").rstrip("]"))]
    escala = (metrica.scale,) if metrica.kind == "currency" else ()
    return tuple(getattr(metrica, campo) for campo in _CLAVE) + escala


def _completadas(reglas: ReportExtraction, aplicada: ReportExtraction, origenes: dict) -> list[str]:
    """Las rutas de las métricas con incidencia a las que el LLM les completó la clave (cierre, meses, tipo o
    escala): lo que las vuelve puntuables. Las notas no entran: su acierto no depende de lo que completa."""
    return [ruta for ruta, origen in origenes.items()
            if origen == "incidencia" and ruta.startswith("metrics[")
            and _clave(reglas, ruta) != _clave(aplicada, ruta)]


def _sin_aplicar(pedidos: list[Pedido], vigentes: dict, origenes: dict) -> dict:
    """Los atributos verificados que no se aplicaron (la nota no estaba `pendiente`), por ruta: `evaluar` los
    mide aparte."""
    return {p.ruta: vigentes[p.clave]["datos"][0] for p in pedidos
            if p.tipo == "atributos" and p.ruta not in origenes and p.clave in vigentes
            and vigentes[p.clave]["marca"] == VERIFICADA}


def _completado(entorno: Entorno, informe: Informe, aplicada: ReportExtraction | None,
                origenes: dict, vigentes: dict) -> None:
    """Pedidos, la marca vigente de cada uno (de esta corrida o de una anterior), las propuestas nuevas con
    sus lecturas, el origen de cada dato que tocó el LLM, las incidencias a las que les completó la clave, los
    atributos que no se aplicaron y lo que respondió que no fue de ningún pedido."""
    pedidos, reglas = informe.pedidos, informe.resultado.extraccion
    completadas = _completadas(reglas, aplicada, origenes) if reglas and aplicada else []
    escribir_json(entorno.corrida.carpeta / "completado" / f"{informe.doc_id}.json", {
        "doc_id": informe.doc_id, "version": entorno.version,
        "version_factores": entorno.version_de("factores"), "prompt": entorno.contexto.prompt.version,
        "prompt_factores": entorno.contexto.prompt_factores.version,
        "pedidos": [{"clave": p.clave, "huella": p.huella, "origen": p.origen, "tipo": p.tipo,
                     "campo": p.campo, "periodo": p.periodo, "ruta": p.ruta} for p in pedidos],
        "marcas": {p.clave: {"origen": p.origen, "marca": vigentes[p.clave]["marca"]}
                   for p in pedidos if p.clave in vigentes},
        "propuestas": [{k: f[k] for k in ("clave", "origen", "marca", "datos", "lecturas", "motivo")}
                       for f in informe.filas],
        "origenes": origenes, "completadas": completadas,
        "sin_aplicar": _sin_aplicar(pedidos, vigentes, origenes), "sin_pedido": informe.sin_pedido})


def _reporte_confianza(entorno: Entorno, informe: Informe, extraccion: ReportExtraction | None,
                       contextos: dict) -> dict:
    if extraccion is None:
        return {}
    perfiles_c, escalas_c, _ = entorno.reglas
    variante = perfiles.variante_de(perfiles_c, informe.resultado.perfil, informe.resultado.variante)
    ctx = confianza.ContextoConfianza(informe.resultado, variante, escalas_c, contextos)
    return confianza.serializar(confianza.evaluar_informe(extraccion, informe.leido, ctx))


def cerrar(entorno: Entorno, informe: Informe) -> dict:
    """Las versiones nuevas del informe (lo que completó el LLM, con su ruteo) sobre la extracción vigente y
    su salida en la corrida; devuelve los conteos de su etapa (sin texto del informe)."""
    doc_id, resultado = informe.doc_id, informe.resultado
    huellas = {p.clave: p.huella for p in informe.pedidos}
    vigentes = propuestas.vigentes(entorno.conexion, doc_id, huellas)
    aplicadas = {clave: (huella, vigentes.get(clave, {}).get("id")) for clave, huella in huellas.items()}
    extraccion, origenes, contextos = reaplicar(resultado, informe.pedidos, vigentes)
    reporte_conf = _reporte_confianza(entorno, informe, extraccion, contextos)
    escribir_json(entorno.corrida.carpeta / "predictions" / f"{doc_id}.json", {
        "doc_id": doc_id, "system": SISTEMA, "parser": "docling", "config_hash": entorno.reglas[2],
        "extraction": extraccion and extraccion.model_dump(mode="json")})
    salida.escribir_confianza(entorno.corrida.carpeta, doc_id, reporte_conf)
    _completado(entorno, informe, extraccion, origenes, vigentes)
    nulos = nulos_llm(informe.pedidos, vigentes)
    terminado = not _pendientes(entorno, doc_id, informe.pedidos)
    if not terminado and doc_id not in entorno.sin_tope:
        entorno.sin_respuesta.append(doc_id)
    guardado = escribir.guardar(
        entorno.conexion, entorno.corrida.run_id, doc_id,
        escribir.Paquete(extraccion, informe.leido, reporte_conf, contextos, nulos, resultado.extraccion,
                         "completar", pedidos_llm=aplicadas, terminado=terminado),
        salida_router=salida.ruta_router(entorno.corrida, doc_id),
    )
    marcas = [fila["marca"] for fila in informe.filas]
    return {"perfil": resultado.perfil, "pedidos": len(informe.pedidos), "preguntados": len(informe.filas),
            "router_decisiones": guardado["router_decisiones"], "router_motivos": guardado["router_motivos"],
            **{marca: marcas.count(marca) for marca in dict.fromkeys(marcas)}}
