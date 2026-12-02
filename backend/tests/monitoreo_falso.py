"""Fixture del monitoreo: informes inventados de un emisor ficticio en una base de `tmp_path`,
y respuestas del LLM falso.

`cargar` escribe cada informe con `base.escribir.guardar` (como `extraer`), con su nota de emisor de largo
plazo, y deja su `documento.md` en la carpeta del artefacto. `llamada` arma una respuesta del LLM falso
(`oversaight.llm.LLMFalso`) que pide una tool: sirve para probar el grafo sin red ni costo.
"""
import shutil
import uuid
from contextlib import closing

from base_falsa import fila_catalogo, sembrar
from langchain_core.messages import AIMessage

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
CATALOGO = {"FIX": "FIX_SCR", "ML": "MOODYS_LOCAL_AR"}  # la calificadora como la guarda el catálogo


def doc_id(fecha: str, cal: str = "FIX", emisor: str = "EMISOR") -> str:
    return f"{CUIT}-{emisor}-{cal}-{fecha.replace('-', '')}"


def preparar(repo, doc_ids: list[str], split: str = "dev") -> None:
    """Catálogo con esos `doc_id` y la configuración real del sistema dentro del repo de prueba."""
    sembrar(*(fila_catalogo(d, cuit=CUIT, split=split, calificadora=CATALOGO[d.split("-")[2]])
              for d in doc_ids))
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
    """Extrae el informe en la base (una ejecución nueva cada vez, como `extraer --force`) y deja su
    documento.md; `impresa` es la fecha impresa (la del `doc_id`)."""
    fecha = impresa if impresa != "doc_id" else f"{doc[-8:-4]}-{doc[-4:-2]}-{doc[-2:]}"
    informe = ReportInfo(issuer_name="Emisor Ficticio SA", agency=AGENCIAS[doc.split("-")[2]],
                         report_date=fecha, evidence=[Evidence(page=1, quote="Emisor Ficticio SA")])
    extraccion = ReportExtraction(report=informe, ratings=[_nota(nota, estado_nota)] if nota else [],
                                  metrics=[_apalancamiento("3,2x")])
    with closing(base.escritura()) as conexion:
        base.migrar(conexion)
        documento = Documento(doc.ljust(64, "0"), CONFIG_HASH, (), (), ())
        escribir.guardar(conexion, f"run-{uuid.uuid4().hex[:8]}", doc,
                         escribir.Paquete(extraccion, documento))
    carpeta = repo / "artifacts/ingesta" / doc / CONFIG_HASH
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "documento.md").write_text(texto, encoding="utf-8")


def llamada(tool: str, numero: int, **args) -> AIMessage:
    """Una respuesta del modelo que pide una tool, con uso de tokens y el modelo que respondió."""
    return AIMessage("", tool_calls=[{"name": tool, "args": args, "id": f"c{numero}", "type": "tool_call"}],
                     usage_metadata={"input_tokens": 1000, "output_tokens": 100, "total_tokens": 1100},
                     response_metadata={"model_name": "openai/gpt-6-luna-20260101"})
