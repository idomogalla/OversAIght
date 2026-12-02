"""Helpers puros de normalización y formato para `tarjetas_alerta.py`.

Convierte dicts, `Mapping`, `sqlite3.Row` o modelos Pydantic en estructuras uniformes sin tocar Streamlit ni
SQLite, tolerando tanto la salida de `oversaight.revision.listar_alertas` como filas directas de
`v_ultimo_monitoreo` o JSON de `monitoreo/salida.py`.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

ALCANCE_ETIQUETA: dict[str, str] = {
    "local": "moneda local",
    "foreign": "moneda extranjera",
    "unspecified": "sin alcance",
}

ORIGEN_RESUMEN: dict[str, tuple[str, str]] = {
    "llm": ("LLM verificado", "blue"),
    "plantilla": ("Plantilla determinística", "gray"),
}

MOTIVO_LEIBLE: dict[str, str] = {
    "downgrade": "Baja de calificación detectada",
    "sin_cambio": "Sin cambio respecto del informe anterior",
    "upgrade": "Suba de calificación (sin alerta de baja)",
    "sin_anterior": "Primer informe registrado del emisor para esta calificadora",
    "anterior_sin_nota_aprobada": "El informe anterior no tiene nota de emisor vigente aprobada",
    "nota_nueva_sin_aprobar": "La nota de emisor del informe nuevo aún espera revisión humana",
    "sin_nota_de_emisor": "El informe no incluye calificación de emisor de largo plazo",
    "nota_fuera_de_escala": "Calificación fuera de la escala vigente para comparar",
    "sin_fecha": "El informe no tiene fecha de publicación válida",
    "sin_cuit": "El informe no tiene CUIT válido para cruzar historial",
    "sin_calificadora": "No se identificó la calificadora del informe",
}


def como_dict(objeto: Any) -> dict[str, Any]:
    """Convierte un modelo Pydantic, `Mapping` o `sqlite3.Row` en un `dict` plano."""
    if objeto is None:
        return {}
    if isinstance(objeto, dict):
        return dict(objeto)
    if hasattr(objeto, "model_dump") and callable(objeto.model_dump):
        return dict(objeto.model_dump())
    if isinstance(objeto, Mapping):
        return dict(objeto)
    if hasattr(objeto, "keys"):
        return dict(objeto)
    raise TypeError(f"Tipo no soportado para tarjeta de alerta: {type(objeto).__name__}")


def _parsear_json(valor: Any) -> Any:
    """Decodifica un texto JSON si viene serializado desde SQLite; si no, lo devuelve tal cual."""
    if not isinstance(valor, str):
        return valor
    texto = valor.strip()
    if not texto:
        return None
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        return valor


def extraer_comparaciones(datos: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista de comparaciones normalizadas desde `bajas`, `comparaciones` o campos planos."""
    crudo = _parsear_json(datos.get("comparaciones"))
    if isinstance(crudo, list) and crudo:
        return [como_dict(item) for item in crudo]
    bajas = _parsear_json(datos.get("bajas"))
    if isinstance(bajas, list) and bajas:
        return [como_dict(item) for item in bajas]
    if datos.get("nota_anterior") and datos.get("nota_nueva"):
        return [{
            "alcance_moneda": datos.get("alcance_moneda") or "local",
            "anterior": {"nota": datos["nota_anterior"]},
            "nueva": {"nota": datos["nota_nueva"]},
            "notches": datos.get("notches", datos.get("notches_max")),
        }]
    return []


def extraer_bajas(datos: dict[str, Any]) -> list[dict[str, Any]]:
    """Comparaciones con baja efectiva (`notches > 0`), tolerando `bajas` o `comparaciones`."""
    bajas = _parsear_json(datos.get("bajas"))
    if isinstance(bajas, list) and bajas:
        return [como_dict(item) for item in bajas]
    return [c for c in extraer_comparaciones(datos) if (c.get("notches") or 0) > 0]


def notches_maximos(datos: dict[str, Any], bajas: list[dict[str, Any]]) -> int | None:
    """Magnitud máxima de la baja en notches (entero positivo) o `None`."""
    valor = datos.get("notches_max")
    if valor is None:
        valor = datos.get("notches")
    if valor is not None:
        return abs(int(valor))
    candidatos = [abs(int(b["notches"])) for b in bajas if b.get("notches") is not None]
    return max(candidatos) if candidatos else None


def formatear_notches(cantidad: int | None) -> str:
    """Formatea una baja en notches con signo negativo (ej. `-2 notches`, `-1 notch`)."""
    if cantidad is None:
        return "—"
    magnitud = abs(int(cantidad))
    unidad = "notch" if magnitud == 1 else "notches"
    return f"-{magnitud} {unidad}" if magnitud > 0 else "0 notches"


def es_alerta_activa(datos: dict[str, Any]) -> bool:
    """Indica si una ejecución de monitoreo corresponde a una alerta de baja."""
    bandera = datos.get("alerta")
    if bandera is not None:
        return bool(bandera)
    if datos.get("motivo") == "downgrade":
        return True
    bajas = extraer_bajas(datos)
    return bool(bajas) or (notches_maximos(datos, bajas) or 0) > 0


def extraer_resumen(datos: dict[str, Any]) -> tuple[str | None, str | None]:
    """Devuelve `(texto_resumen, origen)` desde columnas de BD o el objeto JSON de salida."""
    resumen = datos.get("resumen")
    origen = datos.get("resumen_origen")
    if isinstance(resumen, Mapping):
        texto = resumen.get("texto")
        origen = origen or resumen.get("origen")
        return (str(texto).strip() or None) if texto else None, origen
    texto = str(resumen).strip() if resumen is not None else ""
    return texto or None, origen


def separar_causas(
    datos: dict[str, Any],
    causas: Sequence[Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Separa causas aceptadas y descartadas desde el argumento `causas` o campos embebidos."""
    fuente = list(causas) if causas is not None else list(datos.get("causas") or [])
    aceptadas: list[dict[str, Any]] = []
    descartadas: list[dict[str, Any]] = []
    for item in fuente:
        fila = como_dict(item)
        bandera = fila.get("aceptada")
        if bandera is False or bandera == 0 or (bandera is None and fila.get("error")):
            descartadas.append(fila)
        else:
            aceptadas.append(fila)
    for item in datos.get("causas_descartadas") or []:
        fila = como_dict(item)
        if fila not in descartadas:
            descartadas.append(fila)
    aceptadas.sort(key=lambda c: (c.get("orden") is None, c.get("orden") or 0))
    descartadas.sort(key=lambda c: (c.get("ronda") or 0, c.get("posicion") or 0, c.get("orden") or 0))
    return aceptadas, descartadas


def etiqueta_emisor(datos: dict[str, Any]) -> str:
    """Nombre legible del emisor sin duplicar el CUIT cuando coincide con el nombre."""
    nombre = str(datos.get("nombre") or datos.get("razon_social") or "").strip()
    cuit = str(datos.get("cuit") or "").strip()
    if nombre and cuit and nombre != cuit:
        return f"{nombre} ({cuit})"
    return nombre or cuit or "Emisor sin identificar"


def notas_vigentes_texto(datos: dict[str, Any]) -> list[str]:
    """Resumen textual de las calificaciones vigentes para ejecuciones sin alerta."""
    lineas: list[str] = []
    for comp in extraer_comparaciones(datos):
        crudo_alc = str(comp.get("alcance_moneda") or "")
        alcance = ALCANCE_ETIQUETA.get(crudo_alc, crudo_alc)
        nota_ant = (comp.get("anterior") or {}).get("nota")
        nota_nva = (comp.get("nueva") or {}).get("nota")
        prefijo = f"{alcance}: " if alcance else ""
        if nota_ant and nota_nva and nota_ant != nota_nva:
            lineas.append(f"{prefijo}`{nota_ant}` → `{nota_nva}`")
        elif nota_nva:
            lineas.append(f"{prefijo}`{nota_nva}`")
    if lineas:
        return lineas
    nota_directa = datos.get("nota_vigente") or datos.get("nota")
    if nota_directa:
        return [f"`{nota_directa}`"]
    nuevo = datos.get("nuevo")
    if isinstance(nuevo, Mapping):
        return [
            f"`{n['nota']}`"
            for n in nuevo.get("notas") or []
            if isinstance(n, Mapping) and n.get("nota")
        ]
    return []


def formatear_costo(valor: Any) -> str | None:
    """Formatea un costo en USD con 4 decimales sin notación científica."""
    if valor is None or valor == "":
        return None
    try:
        monto = Decimal(str(valor))
    except InvalidOperation:
        return str(valor)
    return f"USD {monto:.4f}"


def formatear_duracion(ms: Any = None, segundos: Any = None) -> str | None:
    """Convierte milisegundos o segundos a una cadena legible en segundos."""
    if ms is not None:
        return f"{float(ms) / 1000:.1f} s"
    if segundos is not None:
        return f"{float(segundos):.1f} s"
    return None


def extraer_modelo(datos: dict[str, Any]) -> str | None:
    """Nombre del modelo LLM ya sea string (BD) o dict (`monitoreo/salida.py`)."""
    modelo = datos.get("modelo")
    if isinstance(modelo, Mapping):
        return str(modelo.get("modelo") or "").strip() or None
    return str(modelo).strip() or None if modelo is not None else None


def extraer_eventos(datos: dict[str, Any]) -> list[dict[str, Any]]:
    """Lista de eventos observables si el caller los incluyó en el payload."""
    crudo = datos.get("eventos_observables")
    if crudo is None:
        crudo = datos.get("eventos")
    if not isinstance(crudo, Sequence) or isinstance(crudo, (str, bytes)):
        return []
    return [como_dict(item) for item in crudo]
