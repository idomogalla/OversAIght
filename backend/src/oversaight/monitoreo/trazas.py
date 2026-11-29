"""Trazas de MLflow, locales, en `artifacts/mlflow/` (base SQLite `mlflow.db` y carpeta `artefactos/`).

Cada ejecución es un run del experimento `monitoreo`. Lleva como parámetros el informe, el modelo fijo y las
versiones de prompt y skills, y como métricas el resultado y el uso. `mlflow.langchain.autolog()` traza el
grafo de LangGraph con cada nodo, cada tool y cada llamada al LLM, con entrada y salida. Por eso la carpeta
queda fuera de git: trae texto de los informes. La telemetría de MLflow se apaga antes de importarlo, así que
no sale nada a la red. La UI se abre con `uv run mlflow ui --backend-store-uri
sqlite:///artifacts/mlflow/mlflow.db`.
"""
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from oversaight import rutas

EXPERIMENTO = "monitoreo"


def _mlflow():
    """MLflow, importado después de apagar su telemetría y su aviso de skills."""
    os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
    os.environ.setdefault("DO_NOT_TRACK", "true")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    import mlflow  # después de las variables de entorno: MLflow las lee al importarse
    import mlflow.langchain

    return mlflow


def metricas(datos: dict) -> dict[str, float]:
    """Las métricas numéricas de un JSON de la salida."""
    notches = [n["notches"] for n in datos["nuevo"]["notas"] if n["notches"] is not None]
    valores = {"alerta": float(datos["alerta"]), "notches": float(max(notches, default=0))}
    if "causas" in datos:
        uso = datos["uso"]
        valores |= {"causas_propuestas": datos["causas_propuestas"], "causas_aceptadas": len(datos["causas"]),
                    "causas_descartadas": len(datos["causas_descartadas"]),
                    "rondas_de_control": datos["rondas_de_control"], "llamadas_llm": uso["llamadas"],
                    "resumen_llm": float(datos["resumen"]["origen"] == "llm")}
        valores |= {campo: float(uso[campo]) for campo in ("tokens_entrada", "tokens_salida", "costo_usd")
                    if uso[campo] is not None}
    return {clave: float(valor) for clave, valor in valores.items()}


@contextmanager
def run(doc_id: str, parametros: dict) -> Iterator[str]:
    """Un run de MLflow con sus parámetros y la traza automática de LangChain y LangGraph; da su id."""
    mlflow, carpeta = _mlflow(), rutas.carpeta_mlflow()
    carpeta.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(carpeta / 'mlflow.db').as_posix()}")
    if mlflow.get_experiment_by_name(EXPERIMENTO) is None:
        mlflow.create_experiment(EXPERIMENTO, artifact_location=(carpeta / "artefactos").as_uri())
    mlflow.set_experiment(EXPERIMENTO)
    mlflow.langchain.autolog(silent=True)
    with mlflow.start_run(run_name=doc_id) as activo:
        mlflow.log_params(parametros)
        yield activo.info.run_id


def registrar(datos: dict, ruta_json: Path) -> None:
    """Métricas, latencia (la `duracion_s` del JSON) y el JSON del run activo."""
    mlflow = _mlflow()
    mlflow.log_metrics(metricas(datos) | {"latencia_s": datos["duracion_s"]})
    mlflow.log_artifact(str(ruta_json))
