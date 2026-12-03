"""Edición de un dato desde la bandeja o desde su historia en la ficha."""
from time import monotonic

import streamlit as st
from componentes.estado import BaseWeb, exigir_revisor, guardar_revision, leer_informes
from componentes.formularios import campos_factor, campos_metrica, campos_nota

from oversaight.revision import ResultadoRevision, SolicitudRevision


def iniciar_formulario(clave_notas: str) -> None:
    # Streamlit quita la clave del widget cuando deja de mostrarse, incluso al cambiar de página.
    if clave_notas not in st.session_state:
        st.session_state["inicio_revision"] = monotonic()


def guardar(ruta_str: BaseWeb | str, **campos) -> ResultadoRevision | None:
    try:
        duracion = round(monotonic() - st.session_state.inicio_revision)
        solicitud = SolicitudRevision(**campos, duracion_seg=duracion)
        return guardar_revision(ruta_str, solicitud)
    except Exception as error:
        st.error(f"No se pudo guardar: {error}")
        return None


def avisar_sin_revisor(revisor: str | None) -> None:
    if not revisor:
        st.warning("Ingresá tu nombre en «Revisor» en la barra lateral para guardar decisiones.")


def _botones_dato(ruta_str: BaseWeb | str, item: dict, corr, editado: bool, notas: str | None,
                  key_base: str) -> ResultadoRevision | None:
    revisor = exigir_revisor()
    avisar_sin_revisor(revisor)
    comun = {"doc_id": item["doc_id"], "tipo_dato": item["tipo_dato"], "dato_id": item["dato_id"],
             "revisor": revisor, "version_vista": item["version"], "notas": notas}
    # El backend no acepta revisar ningún dato de un informe pendiente, sea cual sea su motivo.
    informe = leer_informes(ruta_str, None, None, None, None, 1, 0, item["doc_id"])
    pendiente = not informe or informe[0]["estado"] == "pendiente"
    bloqueado = not revisor or pendiente
    alternativas = item["conflicto"]
    if alternativas:
        comun["conflicto_visto"] = {a["dato_id"]: a["version"] for a in alternativas}
        bloqueado |= any(a["revisor"].casefold() == (revisor or "").casefold() for a in alternativas)
    if pendiente:
        st.info("Resolvé primero el catálogo en «Informes pendientes».")
    b1, b2, b3 = st.columns(3)
    sin_calculo = item["dato"].get("origin") == "derived" and item["dato"].get("value") is None
    if sin_calculo:
        st.info("El derivado no tiene un valor calculado que confirmar.")
    confirmar = b1.form_submit_button("Elegir esta lectura" if alternativas else "Confirmar",
                                      disabled=bloqueado or item["es_null"] or sin_calculo,
                                      key=f"{key_base}_ok", width="stretch")
    corregir = b2.form_submit_button("Guardar corrección", disabled=bloqueado, key=f"{key_base}_fix",
                                     width="stretch")
    descartar = not alternativas and b3.form_submit_button("No está", disabled=bloqueado,
                                                          key=f"{key_base}_no", width="stretch")
    if corregir and corr is not None:
        return guardar(ruta_str, **comun, accion="corregir", correccion=corr)
    elif corregir and not editado:
        st.warning("Editá al menos un campo para guardar una corrección.")
    elif confirmar or descartar:
        if editado:
            st.warning("Hay campos editados. Usá «Guardar corrección» o restablecé los valores originales.")
        else:
            return guardar(ruta_str, **comun, accion="confirmar" if confirmar else "no_esta")
    return None


def formulario_dato(ruta_str: BaseWeb | str, item: dict) -> ResultadoRevision | None:
    """Edita la versión vista. Al guardar, devuelve el comprobante para la página que lo abrió."""
    key_base = f"frm_{item['dato_id']}_{item['version']}"
    clave_notas = f"{key_base}_notas"
    iniciar_formulario(clave_notas)
    formulario = {"metrica": campos_metrica, "nota": campos_nota, "factor": campos_factor}[item["tipo_dato"]]
    with st.form(key_base, enter_to_submit=False):
        try:
            corr = formulario(item, key_base)
            editado = corr is not None
        except ValueError as error:
            st.error(str(error))
            corr, editado = None, True
        notas = st.text_area("Notas", key=clave_notas, height=68).strip() or None
        return _botones_dato(ruta_str, item, corr, editado, notas, key_base)
