"""Fixture del monitoreo: informes inventados de un emisor ficticio en una base de `tmp_path`, y un LLM falso.

`cargar` escribe cada informe con `base.escribir.informe` (como `extraer`), con su nota de emisor de largo
plazo, y deja su `documento.md` en la carpeta del artefacto. `LLMFalso` devuelve respuestas fijas, en orden, y
guarda los mensajes que recibió: sirve para probar el grafo sin red ni costo.
"""
import shutil
from contextlib import closing

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from oversaight import base, rutas
from oversaight.base import escribir
from oversaight.documento import Documento
from oversaight.schema import (
    Evidence,
    MetricObservation,
    RatingObservation,
    ReportExtraction,
    ReportInfo,
    Revision,
)

CONFIG = rutas.config_secciones().parent
CUIT = "30500000003"
CONFIG_HASH = "c0nf1g"
AGENCIAS = {"FIX": "FIX SCR", "ML": "Moody's Local AR"}


def doc_id(fecha: str, cal: str = "FIX", emisor: str = "EMISOR") -> str:
    return f"{CUIT}-{emisor}-{cal}-{fecha.replace('-', '')}"


def preparar(repo, doc_ids: list[str], split: str = "dev") -> None:
    """Catálogo con esos `doc_id` y la configuración real del sistema dentro del repo de prueba."""
    filas = ["doc_id,file_name,cuit,split"] + [f"{d},{d}.pdf,{CUIT},{split}" for d in doc_ids]
    (repo / "data/corpus").mkdir(parents=True, exist_ok=True)
    (repo / "data/corpus/manifest.csv").write_text("\n".join(filas) + "\n", encoding="utf-8")
    shutil.copytree(CONFIG, repo / "config/sistema", dirs_exist_ok=True)


def paginas(*textos: str) -> str:
    """Un documento.md con una marca de página antes de cada texto."""
    return "".join(f"<!-- página {n} -->\n\n{texto}\n\n" for n, texto in enumerate(textos, 1))


def _nota(nota: str, estado: str) -> RatingObservation:
    revision = Revision(estado=estado, senales=["nota_fuera_de_escala"] if estado == "pendiente" else [])
    return RatingObservation(instrument="Emisor de largo plazo", instrument_type="issuer_long_term",
                             currency_scope="local", rating=nota, outlook="estable", revision=revision,
                             metodo_extraccion="regla", evidence=[Evidence(page=1, quote=f"Emisor {nota}")])


def _apalancamiento(valor: str) -> MetricObservation:
    evidencia = [Evidence(page=2, quote=f"Deuda total / EBITDA {valor}")]
    return MetricObservation(metric="deuda_total_ebitda", label_original="Deuda total / EBITDA",
                             value_raw=valor,
                             kind="times", period_end="2023-12", period_months=12, period_type="fiscal_year",
                             metodo_extraccion="regla", evidence=evidencia)


def cargar(repo, doc: str, nota: str | None, texto: str, estado_nota: str = "automatico",
           impresa: str | None = "doc_id") -> None:
    """Escribe el informe en la base y su documento.md; `impresa` es la fecha impresa (la del `doc_id`)."""
    fecha = impresa if impresa != "doc_id" else f"{doc[-8:-4]}-{doc[-4:-2]}-{doc[-2:]}"
    informe = ReportInfo(issuer_name="Emisor Ficticio SA", agency=AGENCIAS[doc.split("-")[2]],
                         report_date=fecha, evidence=[Evidence(page=1, quote="Emisor Ficticio SA")])
    extraccion = ReportExtraction(report=informe, ratings=[_nota(nota, estado_nota)] if nota else [],
                                  metrics=[_apalancamiento("3,2x")])
    with closing(base.escritura()) as conexion:
        base.migrar(conexion)
        escribir.informe(conexion, "run-fixture", doc, extraccion, Documento(doc.ljust(64, "0"), CONFIG_HASH,
                                                                             (), (), ()))
    carpeta = repo / "artifacts/ingesta" / doc / CONFIG_HASH
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "documento.md").write_text(texto, encoding="utf-8")


def llamada(tool: str, numero: int, **args) -> AIMessage:
    """Una respuesta del modelo que pide una tool, con uso de tokens y el modelo que respondió."""
    return AIMessage("", tool_calls=[{"name": tool, "args": args, "id": f"c{numero}", "type": "tool_call"}],
                     usage_metadata={"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100},
                     response_metadata={"model_name": "openai/gpt-6-luna-20260101"})


class LLMFalso(BaseChatModel):
    """Modelo de chat con respuestas fijas; `recibidos` guarda los mensajes de cada llamada."""

    respuestas: list[AIMessage]
    recibidos: list[list] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "falso"

    def bind_tools(self, tools, **kwargs) -> "LLMFalso":
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.recibidos.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=self.respuestas[len(self.recibidos) - 1])])
