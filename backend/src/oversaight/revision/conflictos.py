"""Alternativas que debe comparar una tercera persona cuando dos revisiones discrepan."""
import json
import sqlite3

from oversaight.revision.modelos import SolicitudRevision

# tipo de dato -> (tabla, columna del UUID, vista de lo vigente)
TABLAS = {"metrica": ("metrica", "metrica_id", "v_metrica_vigente"),
          "nota": ("calificacion", "calificacion_id", "v_calificacion_vigente"),
          "factor": ("factor", "factor_id", "v_factor_vigente")}


def grupo(conexion: sqlite3.Connection, tipo: str, fila: dict) -> dict[str, dict]:
    """Última revisión humana y versión suspendida de cada UUID del conflicto, incluida la seleccionada."""
    if fila["etapa"] != "ruteo" or fila["motivo"] != "conflicto_humano":
        return {}
    tabla, columna, vista = TABLAS[tipo]
    ids = [fila[columna], *json.loads(fila["confianza"])["conflicto_con"]]
    consulta = f"""SELECT h.*, v.version AS version_suspendida FROM {vista} v
        JOIN {tabla} h ON h.{columna} = v.{columna}
        WHERE v.doc_id = ? AND v.{columna} IN (SELECT value FROM json_each(?))
          AND v.estado = 'pendiente' AND v.motivo = 'conflicto_humano'
          AND h.version = (SELECT MAX(x.version) FROM {tabla} x
                           WHERE x.{columna} = v.{columna} AND x.etapa = 'revision')
        ORDER BY v.ruta, v.{columna}"""  # noqa: S608
    return {f[columna]: dict(f) for f in conexion.execute(consulta, (fila["doc_id"], json.dumps(ids)))}


def exigir(solicitud: SolicitudRevision, alternativas: dict[str, dict]) -> None:
    """Adjudicar exige haber visto las mismas versiones y ser una persona ajena a esas decisiones."""
    if not alternativas and solicitud.conflicto_visto is None:
        return
    actuales = {uuid: dato["version_suspendida"] for uuid, dato in alternativas.items()}
    if not actuales or solicitud.conflicto_visto != actuales:
        raise ValueError("el conflicto cambió; actualizá la bandeja y revisá todas las alternativas")
    if any(d["autor"].casefold() == solicitud.revisor.casefold() for d in alternativas.values()):
        raise ValueError("el conflicto requiere una tercera persona ajena a las revisiones anteriores")
    if solicitud.accion == "no_esta":
        raise ValueError("elegí la lectura que queda o corregí la diferencia entre las lecturas")
