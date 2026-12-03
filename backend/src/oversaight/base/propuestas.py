"""Propuestas del completado con LLM en la base (`propuesta_llm`): alta en una transacción y lecturas.

La tabla es de solo alta y no tiene clave foránea al catálogo: sobrevive a la reextracción. Una propuesta
vale para un pedido mientras su huella (lo que vio el LLM) sea la del pedido actual; vale la última, de
cualquier versión, hasta que `completar` pida de nuevo con la versión vigente. Un agotado por falla del
proveedor (límite, conexión) no es una respuesta: no reemplaza la anterior.
"""
import json
import sqlite3

_ALTA = """INSERT INTO propuesta_llm
    (doc_id, clave, huella, version, perfil_hash, modelo_respondio, origen, tipo, campo, marca, datos,
     lecturas, motivo, tokens_entrada, tokens_salida, costo_usd, duracion_ms, run_id, creado_en)
    VALUES (:doc_id, :clave, :huella, :version, :perfil_hash, :modelo_respondio, :origen, :tipo, :campo,
     :marca, :datos, :lecturas, :motivo, :tokens_entrada, :tokens_salida, :costo_usd, :duracion_ms,
     :run_id, :creado_en)"""


def guardar(conexion: sqlite3.Connection, filas: list[dict]) -> None:
    """Agrega las propuestas (`datos` y `lecturas` como listas); si algo falla, no queda ninguna."""
    conexion.execute("BEGIN IMMEDIATE")
    try:
        conexion.executemany(
            _ALTA,
            [{
                **fila,
                "modelo_respondio": fila.get("modelo_respondio"),
                "datos": json.dumps(fila["datos"], ensure_ascii=False),
                "lecturas": json.dumps(fila["lecturas"], ensure_ascii=False),
            } for fila in filas],
        )
    except BaseException:
        if conexion.in_transaction:
            conexion.execute("ROLLBACK")
        raise
    conexion.execute("COMMIT")


def _por_falla(fila: sqlite3.Row) -> bool:
    """Un `llm_agotado` en el que alguna lectura no tuvo respuesta (límite, conexión, rechazo)."""
    return fila["marca"] == "llm_agotado" and any(
        lectura.get("sin_respuesta") for lectura in json.loads(fila["lecturas"]))


def respondidas(conexion: sqlite3.Connection, doc_id: str, version: str) -> set[tuple[str, str]]:
    """Los pedidos `(clave, huella)` del informe que el modelo ya respondió con esa versión: un agotado por
    falla del proveedor se vuelve a pedir."""
    filas = conexion.execute("SELECT clave, huella, marca, lecturas FROM propuesta_llm "
                             "WHERE doc_id = ? AND version = ? ORDER BY id", (doc_id, version))
    ultima = {(fila["clave"], fila["huella"]): fila for fila in filas}
    return {par for par, fila in ultima.items() if not _por_falla(fila)}


def vigentes(conexion: sqlite3.Connection, doc_id: str, huellas: dict[str, str]) -> dict[str, dict]:
    """La última propuesta (marca, datos y versión) de cada pedido `clave → huella` cuya huella sigue siendo
    esa. Un agotado por falla del proveedor no reemplaza una respuesta anterior: vale solo si no hay otra."""
    filas = conexion.execute(
        "SELECT id, clave, huella, version, perfil_hash, modelo_respondio, marca, datos, lecturas "
        "FROM propuesta_llm WHERE doc_id = ? ORDER BY id",
        (doc_id,),
    )
    respondidas, por_falla = {}, {}
    for fila in filas:
        if huellas.get(fila["clave"]) == fila["huella"]:
            respondida = not _por_falla(fila)
            destino = respondidas if respondida else por_falla
            destino[fila["clave"]] = {
                "id": fila["id"],
                "respondida": respondida,
                "marca": fila["marca"],
                "datos": json.loads(fila["datos"]),
                "lecturas": json.loads(fila["lecturas"]),
                "version": fila["version"],
                "perfil_hash": fila["perfil_hash"],
                "modelo_respondio": fila["modelo_respondio"],
            }
    return {**por_falla, **respondidas}
