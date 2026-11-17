"""Importa anotaciones verificadas de Local al contrato de evaluación.

Uso desde la raíz: uv run --project backend python backend/scripts/convertir_gt_local.py
--source ../OversAIght-Local/ground_truth [--check]. No necesita PDF, red ni LLM.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from oversaight_agent.catalog import BY_ID
from oversaight_agent.evaluation.dataset import escribir_documentos
from oversaight_agent.rutas import RAIZ
from oversaight_agent.schema import Evidence, MetricObservation, RatingObservation, ReportExtraction, Revision

VERIFICADOS = {"SI", "CORREGIDO"}
AGENCIAS = {"FIX_SCR": "FIX SCR", "MOODYS_LOCAL_AR": "Moody's Local AR", "UNTREF_ACR_UP": "UNTREF ACR UP"}
METRICAS = {
    "margen_ebitda": "margen_ebitda", "deuda_ebitda": "deuda_total_ebitda",
    "deuda_neta_ebitda": "deuda_neta_ebitda", "cfo_deuda": "cfo_deuda",
    "ebitda_intereses": "ebitda_intereses", "ventas_netas": "ventas", "ebitda": "ebitda",
    "deuda": "deuda_total", "cfo": "flujo_caja_operativo",
}
PERIODOS = {
    "ANUAL": ("fiscal_year", None), "LTM": ("ltm", None),
    "PARCIAL_ANUALIZADO": ("interim", True), "PARCIAL_NO_ANUALIZADO": ("interim", False),
}
UNIDADES = {
    "porcentaje": ("percent", None, None), "veces": ("times", None, None),
    "millones_ars": ("currency", "ARS", "millones"), "miles_ars": ("currency", "ARS", "miles"),
}
PERSPECTIVAS = {
    "": None, "EST": "estable", "ESTABLE": "estable", "POS": "positiva", "POSITIVA": "positiva",
    "NEG": "negativa", "NEGATIVA": "negativa", "EN_DESARROLLO": "en_desarrollo",
}
WATCH = {
    "RATING WATCH NEGATIVO": "negativa", "RATING WATCH POSITIVO": "positiva",
    "RATING WATCH EN DESARROLLO": "en_desarrollo",
}
ACCIONES = {
    "ASIGNA": "assigned", "MANTIENE": "affirmed", "SUBE": "upgraded", "BAJA": "downgraded",
    "RETIRA": "withdrawn", "INDETERMINADA": "not_stated", "": "not_stated",
}
OBJETOS = {
    "EMISOR_LP": ("Emisor de Largo Plazo", "issuer_long_term", "unspecified"),
    "EMISOR_LP_ML": ("Calificación de emisor en moneda local", "issuer_long_term", "local"),
    "BONO_VERDE": (None, "debt_instrument", "unspecified"),
    "BONO_SOCIAL": (None, "debt_instrument", "unspecified"),
}


class NoConvertible(ValueError):
    """Una fila verificada no puede expresarse fielmente en el contrato."""


def leer_csv(ruta: Path, requeridas: set[str]) -> list[dict[str, str]]:
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        if not requeridas <= set(lector.fieldnames or []):
            faltantes = sorted(requeridas - set(lector.fieldnames or []))
            raise ValueError(f"{ruta.name}: faltan columnas {faltantes}")
        filas = list(lector)
    if any(None in fila or any(v is None for v in fila.values()) for fila in filas):
        raise ValueError(f"{ruta.name}: fila con cantidad incorrecta de columnas")
    return filas


def revision(fila: dict[str, str]) -> Revision:
    return Revision(estado="corregido" if fila["verificado"].strip() == "CORREGIDO" else "confirmado",
                    revisor=fila.get("verificado_por", "").strip() or None)


def convertir_metrica(fila: dict[str, str]) -> MetricObservation:
    tipo = fila["tipo_periodo"].strip()
    # Priorizar el período: también las métricas fuera de catálogo pueden ser puntuales.
    if tipo not in PERIODOS:
        raise NoConvertible(f"periodo_no_representable:{tipo or 'vacio'}")
    indicador = fila["indicador"].strip()
    if indicador not in METRICAS:
        raise NoConvertible(f"indicador_fuera_catalogo:{indicador}")
    unidad = fila["unidad"].strip()
    if unidad not in UNIDADES:
        raise NoConvertible(f"unidad_no_representable:{unidad}")
    kind, moneda, escala = UNIDADES[unidad]
    metrica = METRICAS[indicador]
    if kind != BY_ID[metrica].kind:
        raise NoConvertible("unidad_incompatible_con_indicador")
    periodo, anualizado = PERIODOS[tipo]
    return MetricObservation(
        metric=metrica, label_original=fila["etiqueta_original"], value_raw=fila["valor_literal"],
        value=fila["valor"] if fila["valor"].strip() else None,
        kind=kind, currency=moneda, scale=escala, currency_basis=fila["base_monetaria"] or None,
        period_end=date.fromisoformat(fila["fecha_cierre"]).strftime("%Y-%m"),
        period_months=int(fila["meses"]), period_type=periodo, anualizado=anualizado,
        revision=revision(fila),
        evidence=[Evidence(page=int(fila["pagina"]), quote=fila["etiqueta_original"],
                           row=fila["etiqueta_original"], column=fila["periodo_original"] or None)],
    )


def convertir_rating(fila: dict[str, str]) -> RatingObservation:
    objeto = fila["objeto"].strip()
    if objeto == "SIN_CALIFICACION_DE_EMISOR":
        raise NoConvertible("sin_calificacion_de_emisor")
    if objeto not in OBJETOS:
        raise NoConvertible(f"objeto_no_representable:{objeto}")
    instrumento, tipo, moneda = OBJETOS[objeto]
    perspectiva = fila["perspectiva"].strip().upper()
    anterior = fila["perspectiva_anterior"].strip().upper()
    inferida = fila["anterior_inferida_por_regla"].strip()
    if inferida not in {"SI", "NO"}:
        raise NoConvertible("procedencia_rating_anterior_desconocida")
    return RatingObservation(
        instrument=fila["instrumento"].strip() or instrumento or "",
        instrument_type=tipo, currency_scope=moneda, rating=fila["rating"],
        outlook=None if perspectiva in WATCH else PERSPECTIVAS[perspectiva],
        rating_watch=WATCH.get(perspectiva), action=ACCIONES[fila["accion"].strip()],
        previous_rating=None if inferida == "SI" else fila["rating_anterior"] or None,
        previous_outlook=None if inferida == "SI" else PERSPECTIVAS[anterior],
        revision=revision(fila),
        evidence=[Evidence(page=int(fila["pagina_rating"]), quote=fila["evidencia"])],
    )


def convertir(origen: Path, manifiesto: Path) -> tuple[dict[str, dict], list[dict], Counter]:
    """Valida entradas y convierte en memoria; no modifica ningún archivo."""
    catalogo = leer_csv(manifiesto, {"doc_id", "file_name", "sha256", "issuer", "agency", "report_date"})
    por_id = {fila["doc_id"]: fila for fila in catalogo}
    if len(por_id) != len(catalogo):
        raise ValueError("El manifiesto contiene doc_id duplicados")
    documentos: dict[str, dict] = {}
    rechazadas: list[dict] = []
    conteos: Counter = Counter()
    entradas = [
        ("gt_ratings.csv", "ratings", convertir_rating, {
            "objeto", "instrumento", "rating", "perspectiva", "perspectiva_anterior", "accion",
            "rating_anterior", "anterior_inferida_por_regla", "pagina_rating", "evidencia",
        }),
        ("gt_observaciones.csv", "metrics", convertir_metrica, {
            "obs_id", "indicador", "etiqueta_original", "valor_literal", "valor", "unidad", "base_monetaria",
            "tipo_periodo", "fecha_cierre", "meses", "pagina", "periodo_original",
        }),
    ]
    for nombre, seccion, conversor, columnas in entradas:
        filas = leer_csv(origen / nombre, columnas | {"doc_id", "verificado"})
        for numero, fila in enumerate(filas, 2):
            if fila["verificado"].strip() not in VERIFICADOS:
                conteos[(nombre, "ignoradas")] += 1
                continue
            conteos[(nombre, "verificadas")] += 1
            doc_id = fila["doc_id"]
            if not re.fullmatch(r"[\w-]+", doc_id) or doc_id not in por_id:
                raise ValueError(f"{nombre}:{numero}: doc_id inválido o ausente del manifiesto: {doc_id}")
            documento = documentos.setdefault(doc_id, {
                "ratings": [], "metrics": [], "evidencia": [], "revisores": set(), "notas": [],
                "obs_ids": [], "locales": [],
            })
            if revisor := fila.get("verificado_por", "").strip():
                documento["revisores"].add(revisor)
            if seccion == "ratings":
                # También sirve para informes sin calificación de emisor.
                try:
                    documento["evidencia"].append(
                        Evidence(page=int(fila["pagina_rating"]), quote=fila["evidencia"])
                    )
                except ValueError:
                    pass
                if fila["anterior_inferida_por_regla"].strip() == "SI":
                    documento["notas"].append(
                        "Rating anterior inferido por regla de Local; no se importa como explícito: "
                        + json.dumps(fila, ensure_ascii=False, sort_keys=True)
                    )
            try:
                dato = conversor(fila)
            except (ValueError, KeyError) as error:
                motivo = str(error) if isinstance(error, NoConvertible) else f"dato_invalido:{error}"
                rechazadas.append({"archivo": nombre, "fila": numero, "doc_id": doc_id,
                                   "obs_id": fila.get("obs_id", ""), "motivo": motivo,
                                   "original": json.dumps(fila, ensure_ascii=False, sort_keys=True)})
                conteos[(nombre, "no_convertidas")] += 1
                continue
            documento[seccion].append(dato)
            if seccion == "metrics":
                documento["obs_ids"].append(fila["obs_id"])
                documento["locales"].append({
                    "periodo_original": fila["periodo_original"],
                    "fecha_cierre_original": fila["fecha_cierre"], "notas_locales": fila.get("notas", ""),
                })
            conteos[(nombre, "convertidas")] += 1
    resultados = {}
    for doc_id, documento in sorted(documentos.items()):
        meta = por_id[doc_id]
        evidencia = documento["evidencia"] or [e for m in documento["metrics"] for e in m.evidence][:1]
        ficha = ReportExtraction(
            report={"issuer_name": meta["issuer"], "agency": AGENCIAS.get(meta["agency"], meta["agency"]),
                    "report_date": meta["report_date"] or None,
                    "report_type": meta.get("report_type") or None,
                    "evidence": evidencia[:1]},
            ratings=documento["ratings"], metrics=documento["metrics"],
        )
        if not re.fullmatch(r"[0-9a-fA-F]{64}", meta["sha256"]) or not meta["file_name"]:
            raise ValueError(f"Metadatos incompletos del manifiesto: {doc_id}")
        if meta["report_date"]:
            date.fromisoformat(meta["report_date"])
        resultados[doc_id] = {
            "doc_id": doc_id, "file_name": meta["file_name"], "sha256": meta["sha256"],
            "annotation": {
                "status": "reviewed", "annotators": sorted(documento["revisores"]), "reviewed_at": None,
                "notes": ["Filas verificadas importadas de Local; factores cualitativos fuera de alcance.",
                          *documento["notas"]],
            },
            "extraction": ficha.model_dump(mode="json"), "factor_regions": [], "key_events": [],
            "identificadores": {"metrics": documento["obs_ids"]},
            "datos_locales": {"metrics": documento["locales"]},
        }
    for nombre, *_ in entradas:
        if conteos[(nombre, "verificadas")] != (
            conteos[(nombre, "convertidas")] + conteos[(nombre, "no_convertidas")]
        ):
            raise ValueError(f"No concilia el conteo de {nombre}")
    return resultados, rechazadas, conteos


def escribir(documentos: dict[str, dict], rechazadas: list[dict], destino: Path) -> None:
    """Escribe únicamente los documentos importados y el informe de exclusiones."""
    escribir_documentos(documentos, destino)
    with (destino / "filas_no_convertidas.csv").open("w", encoding="utf-8", newline="") as archivo:
        escritor = csv.DictWriter(archivo,
                                 fieldnames=["archivo", "fila", "doc_id", "obs_id", "motivo", "original"],
                                 lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(rechazadas)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Carpeta con los CSV de Local")
    parser.add_argument("--manifest", type=Path, default=RAIZ / "data/corpus/manifest.csv")
    parser.add_argument("--out", type=Path, default=RAIZ / "data/ground_truth")
    parser.add_argument("--check", action="store_true", help="Validar en memoria sin escribir archivos")
    args = parser.parse_args()
    try:
        documentos, rechazadas, conteos = convertir(args.source, args.manifest)
        if args.check:
            escribir_documentos(documentos, args.out, check=True)
        else:
            escribir(documentos, rechazadas, args.out)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"Error: {error}\n")
    print(f"Documentos validados: {len(documentos)}")
    for nombre in ("gt_ratings.csv", "gt_observaciones.csv"):
        print(f"{nombre}: verificadas={conteos[nombre, 'verificadas']}, "
              f"convertidas={conteos[nombre, 'convertidas']}, "
              f"no convertidas={conteos[nombre, 'no_convertidas']}, ignoradas={conteos[nombre, 'ignoradas']}")
    for motivo, cantidad in sorted(Counter(fila["motivo"] for fila in rechazadas).items()):
        print(f"  {motivo}: {cantidad}")
    print("Comprobación sin escritura." if args.check else f"Salida: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
