"""Tools del analista: leer un informe permitido, consultar el historial aprobado, cargar una skill, entregar.

Los informes permitidos son el nuevo y sus previos (los de la detección): `leer_informe` con otro `doc_id`
devuelve un error y no abre ningún archivo, así el analista no ve informes posteriores ni de otro emisor. El
historial sale de consultas fijas sobre la conexión de solo lectura, con solo lo vigente (aprobado o
confirmado). Cada métrica dice si es `calculada`: un ratio que el programa calculó con otras cifras del
mismo informe (`origin="derived"`); su página y su cita son las de un operando, no las del ratio.
"""
import json
from collections.abc import Callable
from dataclasses import dataclass, field

from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool, tool

from oversaight import ingesta
from oversaight.base import leer
from oversaight.monitoreo.control import AnalisisDowngrade
from oversaight.monitoreo.deteccion import Deteccion
from oversaight.monitoreo.skills import Skill

ENTREGAR = "entregar_analisis"
_NOTA = ("instrumento", "tipo_instrumento", "alcance_moneda", "nota", "perspectiva", "rating_watch", "accion",
         "nota_anterior", "pagina", "cita")
_HECHO = ("concepto", "etiqueta_original", "valor_literal", "tipo", "moneda", "escala", "periodo_original",
          "fecha_cierre", "meses", "tipo_periodo", "pagina", "cita")


@dataclass
class Contexto:
    """Lo que ven las tools: los informes permitidos (del más nuevo al más viejo), historial y skills."""

    informes: list[dict]
    historial: list[dict]
    skills: dict[str, Skill]
    usadas: list[str] = field(default_factory=list)
    al_responder: Callable[[AIMessage, float], None] = lambda mensaje, segundos: None  # respuesta y segundos
    antes_de_llamar: Callable[[], None] = lambda: None

    def texto(self, doc_id: str) -> str | None:
        """El `documento.md` del artefacto con el que se extrajo el informe; `None` si no está."""
        informe = next(i for i in self.informes if i["doc_id"] == doc_id)
        ruta = ingesta.carpeta(doc_id, informe["config_hash"]) / "documento.md"
        return ruta.read_text(encoding="utf-8") if ruta.is_file() else None

    def sin_texto(self) -> list[str]:
        """Los informes permitidos cuyo `documento.md` no está."""
        return [i["doc_id"] for i in self.informes if self.texto(i["doc_id"]) is None]


def historial(conexion, deteccion: Deteccion) -> list[dict]:
    """Notas y métricas vigentes del nuevo y de sus previos, con página y cita (vacías si no está vigente)."""
    return [{"doc_id": i["doc_id"], "fecha_publicacion": i["fecha_publicacion"], "estado": i["estado"],
             "notas": [{c: n[c] for c in _NOTA} for n in leer.notas(conexion, i["doc_id"])],
             "metricas": [{c: h[c] for c in _HECHO} | {"calculada": h["origen"] == "derived"}
                          for h in leer.hechos_de(conexion, i["doc_id"])]}
            for i in (deteccion.nuevo, *deteccion.previos)]


def armar(contexto: Contexto) -> list[BaseTool]:
    """Las tools del analista sobre el contexto de una ejecución."""
    permitidos = [i["doc_id"] for i in contexto.informes]

    @tool
    def leer_informe(doc_id: str) -> str:
        """El texto completo de un informe de la lista, en Markdown, con <!-- página N --> por página."""
        if doc_id not in permitidos:
            return f"Error: {doc_id} no es uno de los informes permitidos ({', '.join(permitidos)})."
        texto = contexto.texto(doc_id)
        return texto if texto is not None else f"Error: {doc_id} no tiene documento.md (falta su artefacto)."

    @tool
    def consultar_historial() -> str:
        """Las notas y métricas aprobadas del informe nuevo y de sus previos, con página y cita. Una
        métrica con `calculada: true` la calculó el programa: el informe no la publica y su cita es la de
        un operando."""
        return json.dumps(contexto.historial, ensure_ascii=False, default=str)

    @tool
    def cargar_skill(nombre: str) -> str:
        """Las instrucciones de una skill de la lista."""
        if nombre not in contexto.skills:
            return f"Error: no hay una skill {nombre!r}; las que hay son {', '.join(contexto.skills)}."
        contexto.usadas.append(nombre)
        return contexto.skills[nombre].cuerpo

    @tool(ENTREGAR, args_schema=AnalisisDowngrade)
    def entregar_analisis(causas: list, resumen: str) -> str:
        """Entrega las causas del downgrade (cada una con doc_id, página y cita literal) y el resumen."""
        return "Recibido: el programa controla las citas y las cifras."

    return [leer_informe, consultar_historial, cargar_skill, entregar_analisis]
