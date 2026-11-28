"""Paso 3, construir: cada registro crudo pasa al contrato del sistema, con sus señales.

Acá se convierten número, período, unidad y escala. Todo entra: lo que el informe no dice queda `null`, y lo
incompleto o incoherente (período sin cierre, monto sin escala, año móvil que no dura 12 meses, nota sin
instrumento o fuera de la escala vigente en la fecha del informe, informe sin emisor) entra igual, con
`revision.estado = "pendiente"` y el motivo en `revision.senales`, para el agente o la revisión humana. Una
convención del perfil deja su señal (`periodo_por_convencion`) sin volver pendiente el dato. Cada dato lleva
`metodo_extraccion="regla"`, su página, su cita literal, `bloque_ref` y `bbox`. Lo que ni así se puede
representar (una cita de menos de 3 caracteres) no se descarta: `intentar` devuelve el error para dejarlo
pendiente.
"""
from collections.abc import Callable
from datetime import date

from pydantic import ValidationError

from oversaight.catalog import POR_ID
from oversaight.escalas import Escala, en_escala
from oversaight.extraccion.crudos import CampoLeido, CeldaLeida, Cita, NotaLeida
from oversaight.schema import Agency, MetricObservation, RatingObservation, ReportInfo, Revision


def _evidencia(cita: Cita, **extra: str | None) -> dict:
    procedencia = cita.procedencia
    return {"page": procedencia.pagina, "quote": cita.texto, "bloque_ref": procedencia.bloque_ref,
            "bbox": procedencia.bbox, **extra}


def _revision(senales: list[str], avisos: list[str] = ()) -> Revision | None:
    """Pendiente si hay señales; con solo avisos (una convención), automática pero a la vista."""
    if not senales and not avisos:
        return None
    return Revision(estado="pendiente" if senales else "automatico", senales=[*senales, *avisos])


def senales_metrica(celda: CeldaLeida) -> list[str]:
    """Lo que le falta o no cierra a una celda: período, escala de un monto, duración del año móvil."""
    periodo, monto = celda.periodo, POR_ID[celda.metric].kind == "currency"
    faltan = {"periodo_sin_encabezado": not celda.encabezado, "periodo_sin_cierre": periodo.fin is None,
              "periodo_sin_meses": periodo.meses is None, "periodo_sin_tipo": periodo.tipo is None,
              "monto_sin_escala": monto and celda.escala is None,
              "ltm_no_dura_12": periodo.tipo == "ltm" and periodo.meses not in (None, 12)}
    return [senal for senal, aplica in faltan.items() if aplica]


def metrica(celda: CeldaLeida) -> MetricObservation:
    """El valor de una celda en el contrato. La cita es el rótulo de la fila, literal en su celda."""
    kind = POR_ID[celda.metric].kind
    cita = Cita(texto=celda.rotulo, procedencia=celda.procedencia)
    avisos = ["periodo_por_convencion"] if celda.periodo_por_convencion else []
    return MetricObservation.model_validate({
        "metric": celda.metric, "label_original": celda.rotulo, "value_raw": celda.literal, "kind": kind,
        "currency": celda.moneda, "scale": celda.escala if kind == "currency" else None,
        "currency_basis": celda.base, "period_raw": celda.encabezado or None, "period_end": celda.periodo.fin,
        "period_months": celda.periodo.meses, "period_type": celda.periodo.tipo, "origin": "extracted",
        "metodo_extraccion": "regla", "revision": _revision(senales_metrica(celda), avisos),
        "evidence": [_evidencia(cita, table=celda.tabla, row=celda.rotulo, column=celda.encabezado or None)]})


def _senales_escala(leida: NotaLeida, fecha: date | None, escalas: dict[str, Escala]) -> list[str]:
    """Lo que impide comprobar la nota contra su escala vigente, o que no está en ella."""
    if not leida.instrumento:
        return ["nota_sin_instrumento"]
    if not leida.escalas:
        return ["instrumento_sin_escala"]
    if fecha is None:
        return ["sin_fecha_del_informe"]
    vigente = en_escala(leida.nota, leida.escalas, escalas, fecha)
    return [] if vigente is not None else ["nota_fuera_de_escala"]


def senales_nota(leida: NotaLeida, fecha: date | None, escalas: dict[str, Escala]) -> list[str]:
    """Las señales de la lectura («nota_con_desde») y lo que no cierra contra la escala vigente."""
    return [*leida.senales, *_senales_escala(leida, fecha, escalas)]


def nota(leida: NotaLeida, fecha: date | None, escalas: dict[str, Escala]) -> RatingObservation:
    """Una calificación en el contrato, marcada si no se pudo comprobar contra la escala vigente."""
    return RatingObservation.model_validate({
        "instrument": leida.instrumento or None, "instrument_type": leida.instrument_type,
        "currency_scope": leida.currency_scope, "rating": leida.nota, "outlook": leida.perspectiva,
        "action": leida.accion, "previous_rating": leida.anterior,
        "previous_outlook": leida.perspectiva_anterior, "metodo_extraccion": "regla",
        "revision": _revision(senales_nota(leida, fecha, escalas)),
        "evidence": [_evidencia(c) for c in leida.citas]})


def informe(campos: list[CampoLeido], agencia: Agency) -> ReportInfo:
    """Los datos del informe en el contrato; sin emisor, marcado `informe_sin_emisor`."""
    valores = {campo.campo: campo.valor for campo in campos}
    senales = [] if "issuer_name" in valores else ["informe_sin_emisor"]
    return ReportInfo.model_validate({**valores, "agency": agencia, "revision": _revision(senales),
                                      "evidence": [_evidencia(c.cita) for c in campos]})


def intentar[T](fabricar: Callable[[], T]) -> tuple[T | None, str | None]:
    """El objeto construido y `None`, o `None` y el error del contrato."""
    try:
        return fabricar(), None
    except ValidationError as error:
        return None, "; ".join(f"{'.'.join(map(str, e['loc'])) or 'registro'}: {e['msg']}"
                               for e in error.errors())
    except ValueError as error:
        return None, str(error)
