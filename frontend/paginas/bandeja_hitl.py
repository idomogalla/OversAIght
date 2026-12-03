"""Bandeja: una lista de tareas en dos pestañas. «Datos»: una fila por dato pendiente (emisor · dato · valor ·
período · motivo); desplegada, los campos del dato y el recorte del PDF, con ✓ (confirma sin cambios o guarda
la corrección) y ✗ (no está en el informe). «Informes»: los pendientes por CUIT o fecha. Cada revisión es una
versión nueva del dato. Solo se dibuja la fila abierta, y escribir en ella no vuelve a dibujar la página."""
import sqlite3
import time
from contextlib import nullcontext

import streamlit as st
from componentes import tarjetas
from componentes.buscador import buscador
from componentes.estado import (
    BaseWeb,
    contar_filas_ui,
    contar_pendientes_ui,
    datos_nuevos,
    error_sqlite,
    exigir_revisor,
    guardar_revision,
    leer_avisos_periodo,
    leer_emisores,
    leer_informes,
    leer_pagina,
    leer_pdf,
    leer_pendientes,
    leer_por_motivo,
    leer_recorte,
    marcar_visto,
    visto,
)
from componentes.formularios import campos_factor, campos_metrica, campos_nota

from oversaight.confianza import motivo_legible, motivos_legibles, senales_en_contra
from oversaight.revision import ResolucionInforme, SolicitudRevision

TAM_PAGINA = 25
TAM_INFORMES = 10
VALOR_EN_LA_FILA = 40  # caracteres del valor en la fila cerrada; completo, al abrirla
MOTIVOS_A_LA_VISTA = 6  # los demás, en «N motivos más»
INVALIDO = object()  # hay cambios, pero no se pueden leer
_FORMULARIOS = {"metrica": campos_metrica, "nota": campos_nota, "factor": campos_factor}
# El color del badge de cada clase de motivo (verde no: es de ✓).
_COLOR = {"ilegible": "red", "bloqueado": "red", "duplicado": "violet", "informe": "gray", "llm": "blue",
          "senal": "orange"}


def _ilegible(item: dict) -> bool:
    """Un monto o ratio cuyo literal no se lee como número (por ejemplo, «12 meses 6.484»)."""
    dato = item["dato"]
    return item["tipo_dato"] == "metrica" and not item["es_null"] and dato["value"] is None \
        and bool(dato["value_raw"])


def _motivo(item: dict, primero: str | None = None) -> str:
    """Los motivos del dato como badges (hasta tres), con el del filtro elegido (`primero`) adelante."""
    motivos = motivos_legibles(item["motivo"], item["metodo_extraccion"], item["senales"], _ilegible(item),
                               item["es_null"])
    motivos.sort(key=lambda m: m[0] != primero)
    return " ".join(f":{_COLOR[clase]}-badge[{texto}]" for texto, clase in motivos[:3])


def _partes(item: dict) -> tuple[str, str, str | None]:
    """Qué dato es, qué valor tiene y de qué período."""
    dato = item["dato"]
    if item["es_null"]:
        return dato["campo"], "vacío", None
    if item["tipo_dato"] == "metrica":
        periodo = dato["period_end"] or dato["period_raw"]
        return dato["label_original"] or dato["metric"], dato["value_raw"], periodo
    if item["tipo_dato"] == "nota":
        return dato["instrument"] or "Nota", dato["rating"], None
    return "Factor", (dato["statement"] or "")[:50], None


def _pagina(item: dict) -> int | None:
    return ((item["dato"].get("evidence") or [{}])[0]).get("page") or item["pagina"]


def _fila(item: dict, emisores: dict[str, str], primero: str | None = None, pendiente: bool = False) -> str:
    """Dos renglones: el emisor en gris; debajo el dato en violeta y negrita, su valor (o los de cada lectura
    de la cifra, cortado si es largo), el período en gris y los motivos; con el catálogo pendiente, un
    candado."""
    nombre, _, periodo = _partes(item)
    valor = " / ".join(str(_partes(lectura)[1]) for lectura in (item, *item["otras"]))
    if len(valor) > VALOR_EN_LA_FILA:
        valor = valor[:VALOR_EN_LA_FILA - 1].rstrip() + "…"
    emisor = emisores.get(item["cuit"]) or item["cuit"] or item["doc_id"]
    candado = " :gray-badge[:material/lock: catálogo pendiente]" if pendiente else ""
    periodo = f" :gray[({periodo})]" if periodo else ""
    return f":gray[{emisor}]  \n:violet[**{nombre}**] · {valor}{periodo} {_motivo(item, primero)}{candado}"


def _duracion(clave: str) -> int:
    ahora = time.monotonic()
    return max(0, round(ahora - st.session_state.setdefault(f"t_{clave}", ahora)))


def _guardar(ruta_str: BaseWeb | str, clave: str, solicitud: SolicitudRevision,
             *otras: SolicitudRevision) -> None:
    """Guarda la revisión (y las de las otras lecturas de la cifra, todas o ninguna), avisa (el aviso
    sobrevive a la recarga) y vuelve a dibujar la página sin el dato. Un botón de un fragmento queda fuera del
    `try` de `app.main`: la base bloqueada se avisa acá."""
    try:
        guardar_revision(ruta_str, solicitud, *otras)
    except (ValueError, LookupError) as error:
        st.error(f"No se pudo guardar: {error}")
        return
    except sqlite3.OperationalError as error:
        st.error(error_sqlite(error))
        return
    st.session_state.pop(f"t_{clave}", None)
    st.toast(f"Guardado: {solicitud.accion}", icon="✅")
    st.rerun()


def _paginar(key: str, pag: int, paginas: int) -> None:
    if paginas <= 1:
        return
    p1, p2, p3 = st.columns([1, 6, 1], vertical_alignment="center")
    if p1.button("Anterior", disabled=pag == 0, key=f"{key}_prev", icon=":material/chevron_left:",
                 type="tertiary"):
        st.session_state[key] = pag - 1
        st.rerun()
    p2.caption(f"Página {pag + 1} de {paginas}")
    if p3.button("Siguiente", disabled=pag + 1 >= paginas, key=f"{key}_next", icon=":material/chevron_right:",
                 icon_position="right", type="tertiary"):
        st.session_state[key] = pag + 1
        st.rerun()


# --- Informes ---

@st.fragment
def _informe(ruta_str: BaseWeb | str, inf: dict) -> None:
    """Un informe pendiente: el catálogo a la izquierda y su PDF a la derecha, página por página."""
    izq, der = st.columns([1, 1.2], gap="medium")
    with izq:
        _catalogo(ruta_str, inf)
    with der:
        _pdf(ruta_str, inf["doc_id"], f"pdfpag_{inf['doc_id']}")


def _catalogo(ruta_str: BaseWeb | str, inf: dict) -> None:
    """✓ confirma el catálogo; con CUIT, fecha o nombre cambiados, «Corregir» los guarda."""
    doc_id = inf["doc_id"]
    _duracion(doc_id)
    st.markdown(" ".join(f":orange-badge[{s.replace('_', ' ')}]" for s in inf["senales"]) or "Sin señales")
    st.caption(f"{inf['datos_pendientes']} dato(s) esperan · fecha impresa {inf['fecha_impresa'] or '—'}")
    nombre = inf["nombre"] or inf["razon_social"] or ""
    iniciales = (inf["cuit"] or "", inf["fecha_publicacion"] or "", nombre)
    c1, c2 = st.columns(2)
    nuevos = (c1.text_input("CUIT", value=iniciales[0], key=f"inf_cuit_{doc_id}", live=True),
              c2.text_input("Fecha", value=iniciales[1], key=f"inf_fec_{doc_id}", help="AAAA-MM-DD",
                            live=True),
              st.text_input("Emisor", value=iniciales[2], key=f"inf_nom_{doc_id}", live=True))
    cambios = {campo: nuevo.strip() for campo, nuevo, inicial in zip(
        ("cuit", "fecha_publicacion", "nombre_impreso"), nuevos, iniciales, strict=True)
        if nuevo.strip() and nuevo.strip() != inicial}
    # La cabecera tal como se ve: si otra persona la cambió mientras tanto, guardar no la pisa.
    comun = {"doc_id": doc_id, "tipo_dato": "informe", "revisor": exigir_revisor(),
             "cabecera_vista": (inf["extraccion_id"], inf["cuit"], inf["fecha_publicacion"], inf["nombre"])}
    b1, b2 = st.columns(2)
    if b1.button("✓ Está bien", key=f"inf_ok_{doc_id}", type="primary", disabled=bool(cambios),
                 width="stretch", help="El catálogo está bien: CUIT, fecha y emisor"):
        solicitud = SolicitudRevision(**comun, accion="confirmar", duracion_seg=_duracion(doc_id))
        _guardar(ruta_str, doc_id, solicitud)
    if b2.button("Corregir", key=f"inf_fix_{doc_id}", disabled=not cambios, width="stretch"):
        try:
            solicitud = SolicitudRevision(**comun, accion="corregir", correccion=ResolucionInforme(**cambios),
                                          duracion_seg=_duracion(doc_id))
        except ValueError as error:
            st.error(str(error))
            return
        _guardar(ruta_str, doc_id, solicitud)


def _pdf(ruta_str: BaseWeb | str, doc_id: str, clave: str) -> bool:
    """El PDF del informe, una página por vez, desde la portada (donde están la fecha y el emisor); `clave`
    guarda la página que se ve. `False` si no está en esta máquina."""
    numero = st.session_state.setdefault(clave, 1)
    pagina = leer_pagina(ruta_str, doc_id, numero)
    if pagina is None:
        st.caption("El PDF de este informe no está en esta máquina.")
        return False
    imagen, total = pagina
    st.image(imagen, width="stretch")
    p1, p2, p3 = st.columns([1, 2, 1], vertical_alignment="center")
    if p1.button("", key=f"{clave}_prev", icon=":material/chevron_left:", disabled=numero == 1,
                 type="tertiary"):
        st.session_state[clave] = numero - 1
        st.rerun(scope="fragment")
    p2.caption(f"Página {numero} de {total}")
    if p3.button("", key=f"{clave}_next", icon=":material/chevron_right:", disabled=numero == total,
                 type="tertiary"):
        st.session_state[clave] = numero + 1
        st.rerun(scope="fragment")
    return True


def _informes(ruta_str: BaseWeb | str, informes: list[dict], destino: str | None) -> None:
    """Los informes pendientes; `destino` (lo pidió un dato con el catálogo pendiente), primero y abierto."""
    if not informes:
        st.caption("No hay informes por revisar.")
        return
    if destino:
        informes = sorted(informes, key=lambda inf: inf["doc_id"] != destino)
        st.session_state["inf_pag"] = 0
        for inf in informes[:1]:
            st.session_state[f"inf_{inf['doc_id']}_{inf['extraccion_id']}"] = inf["doc_id"] == destino
    paginas = (len(informes) - 1) // TAM_INFORMES + 1
    pag = min(st.session_state.setdefault("inf_pag", 0), paginas - 1)
    for inf in informes[pag * TAM_INFORMES:(pag + 1) * TAM_INFORMES]:
        nombre = inf["nombre"] or inf["razon_social"] or inf["cuit"] or "Sin emisor"
        etiqueta = (f"{nombre} · {inf['calificadora'] or '—'} · {inf['fecha_publicacion'] or 'sin fecha'} · "
                    f":gray[{inf['doc_id']}]")
        fila = st.expander(etiqueta, key=f"inf_{inf['doc_id']}_{inf['extraccion_id']}", on_change="rerun")
        if fila.open:
            with fila:
                _informe(ruta_str, inf)
    _paginar("inf_pag", pag, paginas)


# --- Datos ---

def _formulario(item: dict):
    """La corrección del formulario; `None` si no hay cambios y `INVALIDO` si lo cambiado no se lee."""
    try:
        return _FORMULARIOS[item["tipo_dato"]](item, f"frm_{item['dato_id']}")
    except ValueError as error:
        st.error(str(error))
        return INVALIDO


def revisar(ruta_str: BaseWeb | str, item: dict) -> None:
    """El formulario de un dato con su recorte, para volver a revisarlo desde otra página."""
    _dato(ruta_str, item | {"otras": []}, False)


@st.fragment
def _dato(ruta_str: BaseWeb | str, item: dict, pendiente: bool) -> None:
    """Los campos del dato a la izquierda y el recorte del PDF a la derecha. Mientras el informe esté
    pendiente, sus datos se ven pero no se revisan: primero va el catálogo."""
    dato_id, dato = item["dato_id"], item["dato"]
    _duracion(dato_id)
    if pendiente and st.button("Resolver catálogo", key=f"cat_{dato_id}", icon=":material/lock_open:",
                               icon_position="right", help="Abre este informe en «Informes por revisar»"):
        st.session_state["ba_ir_informe"] = item["doc_id"]
        st.rerun(scope="app")
    if item["otras"]:
        _lecturas(ruta_str, item, pendiente)
        return
    izq, der = st.columns([1, 1.3], gap="medium")
    with izq:
        if item["tipo_dato"] == "metrica":
            for aviso in leer_avisos_periodo(ruta_str, item["doc_id"]):
                if dato_id in aviso["operandos"]:
                    st.warning(aviso["mensaje"])
        if item["es_null"]:
            st.caption(f"El informe no trae **{dato['campo']}**: si figura, completalo con página y cita.")
        if _ilegible(item):
            st.caption(f"«{dato['value_raw']}» no se lee como un número: escribí solo el valor.")
        if item.get("autor") == "calculadora":
            st.caption(f"Valor recalculado: **{dato.get('value_raw')}** (cambió un dato del que sale).")
        correccion = _formulario(item)
        if contra := senales_en_contra(item.get("confianza") or {}):
            st.markdown("A revisar: " + " ".join(f":orange-badge[{s}]" for s in contra))
        _botones(ruta_str, item, correccion, pendiente)
    with der:
        _recorte(ruta_str, item)


def _solicitud(item: dict, accion: str, correccion=None, duracion: int | None = None) -> SolicitudRevision:
    """La revisión de la versión que se ve: si cambió mientras tanto, no se guarda."""
    return SolicitudRevision(doc_id=item["doc_id"], tipo_dato=item["tipo_dato"], dato_id=item["dato_id"],
                             revisor=exigir_revisor(), accion=accion, correccion=correccion,
                             duracion_seg=duracion, version_vista=item["version"])


def _botones(ruta_str: BaseWeb | str, item: dict, correccion, pendiente: bool) -> None:
    """✓ confirma sin cambios o guarda la corrección; ✗ dice que no está en el informe. Con el catálogo
    pendiente, los dos esperan."""
    dato_id = item["dato_id"]
    etiqueta = "✓ Confirmar" if correccion is None else "✓ Guardar corrección"
    # Un `null` o un valor ilegible sin corregir no tienen valor que confirmar, y un cambio ilegible no se
    # guarda.
    no_se_guarda = pendiente or correccion is INVALIDO or (correccion is None
                                                           and (item["es_null"] or _ilegible(item)))
    b1, b2 = st.columns(2)
    if b1.button(etiqueta, key=f"ok_{dato_id}", type="primary", width="stretch", disabled=no_se_guarda):
        accion = "confirmar" if correccion is None else "corregir"
        _guardar(ruta_str, dato_id, _solicitud(item, accion, correccion, _duracion(dato_id)))
    if b2.button("✗ No está", key=f"no_{dato_id}", width="stretch", disabled=pendiente,
                 help="No está en el informe"):
        _guardar(ruta_str, dato_id, _solicitud(item, "no_esta", duracion=_duracion(dato_id)))


def _lecturas(ruta_str: BaseWeb | str, item: dict, pendiente: bool) -> None:
    """Una cifra leída más de una vez: se elige la lectura correcta (las demás quedan «no está») o se carga
    otro valor; el recorte es el de la lectura elegida."""
    dato_id, lecturas = item["dato_id"], [item, *item["otras"]]
    otro = len(lecturas)
    izq, der = st.columns([1, 1.4], gap="medium")
    with izq:
        elegida = st.radio(
            "¿Cuál es la lectura correcta?", range(otro + 1), key=f"lect_{dato_id}",
            format_func=lambda i: "Otro valor…" if i == otro else
            f"{_partes(lecturas[i])[1]} · pág. {_pagina(lecturas[i])}")
        correccion = _formulario(item) if elegida == otro else None
        # Una lectura ilegible no se elige como correcta: con «Otro valor…» se escribe el número.
        ilegible = elegida != otro and _ilegible(lecturas[elegida])
        if ilegible:
            st.caption(f"«{lecturas[elegida]['dato']['value_raw']}» no se lee como un número: elegí «Otro "
                       "valor…» y escribí solo el valor.")
        if contra := senales_en_contra(item.get("confianza") or {}):
            st.markdown("A revisar: " + " ".join(f":orange-badge[{s}]" for s in contra))
        b1, b2 = st.columns(2)
        if b1.button("✓ Guardar", key=f"ok_{dato_id}", type="primary", width="stretch",
                     disabled=pendiente or ilegible or (elegida == otro and correccion in (None, INVALIDO)),
                     help="Las demás lecturas quedan como «no está en el informe»."):
            correcta = item if elegida == otro else lecturas[elegida]
            accion = "corregir" if elegida == otro else "confirmar"
            _guardar(ruta_str, dato_id, _solicitud(correcta, accion, correccion, _duracion(dato_id)),
                     *(_solicitud(lectura, "no_esta") for lectura in lecturas if lectura is not correcta))
        if b2.button("✗ Ninguna está", key=f"no_{dato_id}", width="stretch", disabled=pendiente):
            duracion = _duracion(dato_id)  # el tiempo de la revisión, una sola vez: en la primera lectura
            _guardar(ruta_str, dato_id, *(_solicitud(lectura, "no_esta", duracion=None if i else duracion)
                                          for i, lectura in enumerate(lecturas)))
    with der:  # el recorte de cada lectura, en su pestaña
        for pestana, lectura in zip(st.tabs([f"{_partes(lectura)[1]} · pág. {_pagina(lectura)}"
                                              for lectura in lecturas]), lecturas, strict=True):
            with pestana:
                _recorte(ruta_str, lectura)


def _recorte(ruta_str: BaseWeb | str, item: dict) -> None:
    """El recorte de la cita; sin cita (el dato no se encontró), el PDF entero para buscarlo."""
    imagen = leer_recorte(ruta_str, item["tipo_dato"], item["dato_id"], item["version"])
    if imagen is None and (item["es_null"] or not item["dato"].get("evidence")):
        st.caption("Sin cita: el dato no se encontró en el informe. Buscalo en el PDF.")
        if _pdf(ruta_str, item["doc_id"], f"pdfpag_{item['dato_id']}"):
            c1, c2 = st.columns([4, 1], vertical_alignment="center")
            c1.caption(item["doc_id"])
            _descargar(c2, ruta_str, item)
        return
    if imagen is None:
        st.caption("El PDF de este informe no está en esta máquina.")
        return
    st.image(imagen, width="stretch")
    cita = ((item["dato"].get("evidence") or [{}])[0]).get("quote")
    c1, c2 = st.columns([4, 1], vertical_alignment="center")
    c1.caption(f"Página {_pagina(item)}" + (f" · «{cita}»" if cita else ""))
    _descargar(c2, ruta_str, item)


def _descargar(col, ruta_str: BaseWeb | str, item: dict) -> None:
    col.download_button("PDF", data=lambda: leer_pdf(ruta_str, item["doc_id"]),
                        file_name=f"{item['doc_id']}.pdf", mime="application/pdf", on_click="ignore",
                        key=f"pdf_{item['dato_id']}", icon=":material/download:", type="tertiary")


def _barra_motivo(i: int, clave: str, g: dict, maximo: int) -> None:
    """Un renglón: el motivo (tocarlo filtra o, si ya está elegido, lo suelta), una barra proporcional a
    cuántos datos esperan y el número."""
    elegido = st.session_state.get("ba_motivo") == clave
    texto, _ = motivo_legible(g["motivo"], None, [g["senal"]] if g["senal"] else [])
    with st.container(key=f"motivo_{'sel' if elegido else 'fila'}_{i}"):
        c1, c2, c3 = st.columns([2.2, 5, 1], vertical_alignment="center", gap="small")
        if c1.button(texto, key=f"mot_{i}", type="tertiary"):
            st.session_state["ba_motivo"] = None if elegido else clave
            st.session_state["ba_pag"] = 0
            st.rerun()
        with c2:
            tarjetas.mostrar(tarjetas.barra(g["total"] / maximo, elegido))
        with c3:
            tarjetas.mostrar(f'<div class="ov-cuenta">{g["total"]:,}</div>'.replace(",", "."))


def _filtro_motivo(ruta_str: BaseWeb | str, doc_id: str | None,
                   cuit: str | None) -> tuple[str | None, str | None]:
    """Los motivos como barras (cuántos datos esperan por cada uno), de mayor a menor; tocar uno filtra la
    lista. Devuelve `(motivo, señal)` del elegido."""
    filas = leer_por_motivo(ruta_str, doc_id, cuit)
    grupos = {f"{g['motivo']}|{g['senal'] or ''}": g for g in filas}
    if not grupos:
        return None, None
    maximo = max(g["total"] for g in filas)
    claves = list(grupos)
    with st.container(border=True, key="motivos"):
        for i, clave in enumerate(claves[:MOTIVOS_A_LA_VISTA]):
            _barra_motivo(i, clave, grupos[clave], maximo)
        if len(claves) > MOTIVOS_A_LA_VISTA:
            with st.expander(f"{len(claves) - MOTIVOS_A_LA_VISTA} motivos más"):
                for i, clave in enumerate(claves[MOTIVOS_A_LA_VISTA:], start=MOTIVOS_A_LA_VISTA):
                    _barra_motivo(i, clave, grupos[clave], maximo)
    elegido = grupos.get(st.session_state.get("ba_motivo") or "")
    return (elegido["motivo"], elegido["senal"]) if elegido else (None, None)


def _fila_dato(ruta_str: BaseWeb | str, item: dict, emisores: dict, primero: str | None, pendiente: bool,
               nuevo: bool = False) -> None:
    """Un dato como fila plegada; desplegado, sus campos y el recorte. Un dato nuevo va en un contenedor con
    su clave, que `_nuevos` pinta de celeste con la marca «NUEVO» hasta que se despliega. La etiqueta no
    cambia nunca: si cambiara, Streamlit rearmaría el desplegable y se cerraría."""
    with st.container(key=f"nuevo_{item['dato_id']}") if nuevo else nullcontext():
        fila = st.expander(_fila(item, emisores, primero, pendiente), key=f"fila_{item['dato_id']}",
                           on_change="rerun")
        if fila.open:
            with fila:
                _dato(ruta_str, item, pendiente)


def _nuevos(ruta_str: BaseWeb | str, doc_id: str | None, cuit: str | None, motivo: str | None,
            senal: str | None) -> set[str]:
    """Debajo del filtro de motivos, los datos (del motivo elegido) de los informes que entraron por el flujo
    en las últimas horas, por informe; devuelve sus `dato_id` para que la lista de abajo no los repita."""
    emisores, mostrados = leer_emisores(ruta_str), set()
    pendientes = {inf["doc_id"] for inf in leer_informes(ruta_str, cuit)}
    sin_abrir_ids = []
    for informe, items in datos_nuevos(ruta_str, motivo, senal).items():
        items = [i for i in items
                 if (doc_id is None or i["doc_id"] == doc_id) and (cuit is None or i["cuit"] == cuit)]
        if not items:
            continue
        for i in items:
            if st.session_state.get(f"fila_{i['dato_id']}"):  # desplegarlo lo saca de los nuevos
                marcar_visto(("dato", i["dato_id"]))
        sin_abrir_ids += [i["dato_id"] for i in items if not visto(("dato", i["dato_id"]))]
        sin_abrir = sum(not visto(("dato", i["dato_id"])) for i in items)
        emisor = emisores.get(items[0]["cuit"]) or items[0]["cuit"] or informe
        tarjetas.mostrar(tarjetas.grupo(f"Nuevos · {emisor}", sin_abrir, nuevo=True))
        for item in items:
            _fila_dato(ruta_str, item, emisores, None, item["doc_id"] in pendientes, nuevo=True)
            mostrados.add(item["dato_id"])
    if sin_abrir_ids:
        tarjetas.mostrar(tarjetas.sin_abrir(sin_abrir_ids))
    if mostrados:
        tarjetas.mostrar(tarjetas.grupo("Para revisar", None, nuevo=False))
    return mostrados


def datos(ruta_str: BaseWeb | str, doc_id: str | None, cuit: str | None,
          sin_no_encontrados: bool = False, con_nuevos: bool = False) -> None:
    """Los datos de la bandeja como filas, filtrados por motivo y paginados. Con `sin_no_encontrados` (el
    resumen de «En vivo») se omiten los que la IA buscó y tampoco encontró; con `con_nuevos` (la Bandeja),
    los nuevos van primero, debajo del filtro y filtrados por él, y la lista no los repite."""
    motivo, senal = _filtro_motivo(ruta_str, doc_id, cuit)
    total = contar_filas_ui(ruta_str, doc_id, cuit, motivo, senal)  # se pagina por fila, no por dato
    if not total:
        st.caption("No hay datos para revisar.")
        return
    excluir = _nuevos(ruta_str, doc_id, cuit, motivo, senal) if con_nuevos else set()
    paginas = (total - 1) // TAM_PAGINA + 1
    pag = min(st.session_state.setdefault("ba_pag", 0), paginas - 1)
    emisores, vistas = leer_emisores(ruta_str), set()
    pendientes = {inf["doc_id"] for inf in leer_informes(ruta_str, cuit)}
    # el badge del motivo elegido va primero: el mismo texto que su barra
    primero = motivo_legible(motivo, None, [senal] if senal else [])[0] if motivo else None
    for item in leer_pendientes(ruta_str, doc_id, cuit, motivo, senal, TAM_PAGINA, pag * TAM_PAGINA):
        if item["dato_id"] in vistas or item["dato_id"] in excluir:  # ya tiene su fila
            continue
        if sin_no_encontrados and item["es_null"] and item["metodo_extraccion"] == "llm":
            continue
        vistas |= {o["dato_id"] for o in item["otras"]}
        _fila_dato(ruta_str, item, emisores, primero, item["doc_id"] in pendientes)
    _paginar("ba_pag", pag, paginas)


def render(ruta_str: BaseWeb | str) -> None:
    """Dibuja el buscador y las dos pestañas, filtradas por lo que se eligió."""
    elegido = buscador(ruta_str, "ba", "Filtrar por emisor, CUIT o informe")
    cuit = elegido["cuit"] if elegido and elegido["tipo"] == "emisor" else None
    doc_id = elegido["doc_id"] if elegido and elegido["tipo"] == "informe" else None
    informes = leer_informes(ruta_str, (elegido or {}).get("cuit"))
    total = contar_pendientes_ui(ruta_str, doc_id, cuit)
    etiquetas = [f"Datos por revisar ({total})", f"Informes por revisar ({len(informes)})"]
    # La pestaña se recuerda por su etiqueta, que lleva el total: si el total cambió (se guardó algo o se
    # filtró), sigue abierta la misma pestaña con el número nuevo.
    abierta = st.session_state.get("ba_tab")
    if abierta and abierta not in etiquetas:
        st.session_state["ba_tab"] = next(
            (e for e in etiquetas if e.split(" (")[0] == abierta.split(" (")[0]), etiquetas[0])
    if destino := st.session_state.pop("ba_ir_informe", None):
        st.session_state["ba_tab"] = etiquetas[1]
    tab_datos, tab_informes = st.tabs(etiquetas, key="ba_tab", on_change="rerun")
    with tab_datos:
        datos(ruta_str, doc_id, cuit, con_nuevos=True)
    with tab_informes:
        _informes(ruta_str, informes, destino)
