"""E1 · Evaluación de la ingesta: ¿Docling recupera lo que el ground truth necesita, y dónde lo deja?

Solo se juzga lo que el ground truth anota, con `estado_revision` confirmado o corregido y `valor`.

El dato que se busca es lo impreso en el PDF: `valor_literal`, leído con las mismas reglas de formato que
las celdas de Docling («(0.8)», «1.002.061», «$10.087,85»). `valor` solo se usa si el literal no es un número.

- Presencia (por observación): un mismo ítem de Docling (párrafo o tabla) de la página del ground truth tiene
  la etiqueta y el valor. Exigir la etiqueta evita aciertos por azar en páginas con muchos números chicos.
- Procedencia (por observación): de los ítems de todo el documento con etiqueta y valor, si alguno está en la
  página del ground truth (PAGINA_OK) o solo en otras (OTRA_PAGINA). NO_ENCONTRADO no entra en la tasa.
- Fidelidad de celda (por observación), buscando la celda fila(`etiqueta_original`) x
  columna(período) en las tablas de la página (una tabla que la ingesta unió entre páginas cuenta en todas las
  suyas; `tabla_unida` dice si el CELDA_OK salió de una de esas):

  | Resultado        | Cuándo                                                       | Tipo           |
  |------------------|--------------------------------------------------------------|----------------|
  | `CELDA_OK`       | la celda esperada tiene el valor y ningún otro número        | acierto        |
  | `CELDA_MEZCLADA` | la celda esperada tiene el valor junto con otros números     | falso positivo |
  | `OTRA_CELDA`     | el valor está en otra celda (precede a VALOR_DISTINTO)       | falso negativo |
  | `VALOR_DISTINTO` | la celda esperada tiene otro contenido y el valor no está    | falso positivo |
  | `AUSENTE`        | el valor no está y la celda esperada no existe o está vacía  | negativo       |
  | `ERROR_INGESTA`  | Docling falló al convertir el documento                      | negativo       |

  Precedencia: CELDA_OK > CELDA_MEZCLADA > OTRA_CELDA > VALOR_DISTINTO > AUSENTE. CELDA_MEZCLADA es una
  celda que Docling fusionó (p. ej. «-7,8 -3,4»): contiene el valor pero no se puede leer como ese dato.
  Fila: la primera celda contiene la etiqueta canónica (para VALOR_DISTINTO manda la fila exacta si existe).
  Columna, en dos pasos:
  1. Texto: el encabezado contiene las palabras de `periodo_original` (las fechas «31/12/21» quedan enteras).
     Si el nombre de alguna columna las contiene, solo esas; si no, el nombre más las celdas de esa columna
     arriba de la fila (encabezados de varias filas).
  2. Clave, solo si el texto no casó ninguna columna: el mes de cierre que `parse_period_label` lee del
     encabezado es `period_end` y, si el encabezado declara meses («6 Meses», «3M»), son `period_months`.
     Es más amplia que el texto: puede tomar una columna comparativa del mismo mes.
- Encabezados (por período distinto de cada página): alguna tabla de la página tiene una columna del período,
  con la misma regla; `encabezado_por` dice qué paso la encontró.
- Nota de anualización (por página con observaciones parciales anualizadas): el texto de la página la
  menciona.
- Rating presente (por rating): el símbolo está en su página (PAGINA_OK), solo en otra (OTRA_PAGINA) o en
  ninguna (NO_ENCONTRADO).

Las observaciones y ratings de documentos sin manifest, interrumpidos o sin PDF (no se pudieron procesar: no
es una falla de Docling) quedan fuera de las métricas y se cuentan en `obs_sin_ingesta`.
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

import pandas as pd

from oversaight_experimentos import rutas
from oversaight_experimentos.evaluation.dataset import GTRecord, load_ground_truth, load_manifest
from oversaight_experimentos.ingesta import CARPETA_ARTEFACTOS, ERROR, INTERRUMPIDO, OK, leer_manifest
from oversaight_experimentos.numbers import fold, normalize_text, parse_period_label, valores_posibles
from oversaight_experimentos.ratings import simbolo_en_texto

CELDA_OK, CELDA_MEZCLADA = "CELDA_OK", "CELDA_MEZCLADA"
OTRA_CELDA, VALOR_DISTINTO = "OTRA_CELDA", "VALOR_DISTINTO"
AUSENTE, ERROR_INGESTA = "AUSENTE", "ERROR_INGESTA"
TIPO_RESULTADO = {CELDA_OK: "acierto", CELDA_MEZCLADA: "falso_positivo", OTRA_CELDA: "falso_negativo",
                  VALOR_DISTINTO: "falso_positivo", AUSENTE: "negativo", ERROR_INGESTA: "negativo"}
PAGINA_OK, OTRA_PAGINA, NO_ENCONTRADO = "PAGINA_OK", "OTRA_PAGINA", "NO_ENCONTRADO"
SIN_MANIFEST, SIN_PDF = "SIN_MANIFEST", "SIN_PDF"
NO_INGESTADOS = {SIN_MANIFEST, SIN_PDF, INTERRUMPIDO}
POR_TEXTO, POR_CLAVE = "texto", "clave"
REVISADOS = {"confirmado", "corregido"}
MARCA_ANUALIZACION = "anualizad"   # «anualizado(s)», «anualizada(s)» ya normalizado
CARPETA_REPORTES = rutas.RAIZ / "reports"

_NOTA = re.compile(r"\(\s*[1-9]\s*\)")
_NUMERO = re.compile(r"\(?[-−–]?\s?\d[\d.,]*\)?")
_TOKEN = re.compile(r"[a-z0-9/]+")
_ETIQUETA_HTML = re.compile(r"<[^>]+>")
_MESES = re.compile(r"(\d{1,2})\s*m(?:eses)?\b")


# --- Texto y números -------------------------------------------------------------------------

def _normalizar(texto: str) -> str:
    """`fold` sin marcas de nota (1)…(9)."""
    return re.sub(r"\s+", " ", _NOTA.sub(" ", fold(texto))).strip()


def _etiqueta_canonica(texto: str) -> str:
    """«Deuda Total / EBITDA ***» y «Deuda Total/EBITDA» quedan iguales: «deuda total/ebitda»."""
    texto = re.sub(r"\s*/\s*", "/", _normalizar(texto).replace("*", " "))
    return re.sub(r"\s+", " ", texto).strip()


def _tokens(texto: str) -> set[str]:
    """Palabras, con las fechas enteras: «31/03/22 Año Móvil» → {31/03/22, ano, movil}."""
    return set(_TOKEN.findall(_normalizar(texto)))


def _texto_plano(texto: str) -> str:
    """Sin etiquetas HTML (las tablas de items.jsonl vienen como HTML) y con las entidades decodificadas."""
    return html.unescape(_ETIQUETA_HTML.sub(" ", texto))


def _valor_en_texto(valores: set, texto: str) -> bool:
    """True si algún número escrito en `texto` puede leerse como alguno de `valores`."""
    return any(v in valores for m in _NUMERO.finditer(normalize_text(texto))
               for v in valores_posibles(m.group(0)))


def _cantidad_de_numeros(texto: str) -> int:
    """Números escritos en `texto`, sin las marcas de nota: «-7,8 -3,4» → 2, «15,3%» → 1."""
    return sum(1 for m in _NUMERO.finditer(_normalizar(texto)) if valores_posibles(m.group(0)))


# --- Artefactos de un documento --------------------------------------------------------------

class Documento:
    """Artefactos de un documento ingestado (items.jsonl y tablas), leídos una sola vez."""

    def __init__(self, carpeta: Path) -> None:
        self.carpeta = Path(carpeta)
        self.items: list[tuple[int | None, str]] = []
        with (self.carpeta / "items.jsonl").open(encoding="utf-8") as f:
            for linea in f:
                item = json.loads(linea)
                if item["texto"]:
                    self.items.append((item["pagina"], _texto_plano(item["texto"])))
        self._indice = json.loads((self.carpeta / "tables_index.json").read_text(encoding="utf-8"))
        self._tablas: dict[int, list[pd.DataFrame]] = {}

    def texto(self, pagina: int | None = None) -> str:
        """Texto plano de una página (o de todo el documento)."""
        return "\n".join(t for p, t in self.items if pagina is None or p == pagina)

    def tablas(self, pagina: int) -> list[pd.DataFrame]:
        """Tablas que tocan la página; una tabla unida entre páginas está en todas las suyas."""
        if pagina not in self._tablas:
            self._tablas[pagina] = [df for t in self._indice if pagina in t["paginas"]
                                    if (df := self._leer_tabla(t)) is not None]
        return self._tablas[pagina]

    def _leer_tabla(self, entrada: dict) -> pd.DataFrame | None:
        """CSV de la tabla, con `attrs["unida"]` si la forman varios fragmentos de Docling."""
        try:
            df = pd.read_csv(self.carpeta / "tables" / f"{entrada['tabla']}.csv", dtype=str,
                             keep_default_na=False)
        except pd.errors.EmptyDataError:
            return None
        df.attrs["unida"] = entrada["fragmentos"] > 1
        return df


# --- Presencia, procedencia y ratings --------------------------------------------------------

def paginas_con_dato(doc: Documento, etiqueta: str, valores: set) -> set[int | None]:
    """Páginas de los ítems que contienen la etiqueta canónica y alguno de los valores."""
    buscada = _etiqueta_canonica(etiqueta)
    return {p for p, t in doc.items
            if buscada and buscada in _etiqueta_canonica(t) and _valor_en_texto(valores, t)}


def procedencia(paginas: set[int | None], pagina_gt: int) -> str:
    if not paginas:
        return NO_ENCONTRADO
    return PAGINA_OK if pagina_gt in paginas else OTRA_PAGINA


def clasificar_rating(doc: Documento, simbolo: str, pagina_gt: int) -> str:
    """PAGINA_OK, OTRA_PAGINA o NO_ENCONTRADO para un símbolo de calificación."""
    return procedencia({p for p, t in doc.items if simbolo_en_texto(simbolo, t)}, pagina_gt)


def nota_anualizacion_presente(doc: Documento, pagina: int) -> bool:
    return MARCA_ANUALIZACION in _normalizar(doc.texto(pagina))


# --- Celdas y encabezados --------------------------------------------------------------------

def _encabezado(df: pd.DataFrame, fila: int, col: int) -> str:
    """Nombre de la columna y celdas de esa columna arriba de la fila."""
    return " ".join([str(df.columns[col])] + [df.iat[i, col] for i in range(fila)])


def _misma_clave(encabezado: str, clave: tuple[str, int]) -> bool:
    """El encabezado cierra en `period_end` y, si declara meses, son `period_months`."""
    fin, meses = clave
    if parse_period_label(encabezado) != fin:
        return False
    declarados = _MESES.search(fold(encabezado))
    return declarados is None or int(declarados.group(1)) == meses


def columnas_del_periodo(df: pd.DataFrame, fila: int, periodo: set[str],
                         clave: tuple[str, int] | None = None) -> tuple[set[int], str]:
    """Columnas (sin la primera) del período y el paso que las encontró (`texto`, `clave` o "").

    En cada paso, si el nombre de alguna columna casa, solo esas: una celda suelta arriba de la fila (p. ej.
    un encabezado mal armado por Docling) no debe sumar una columna equivocada.
    """
    columnas = range(1, df.shape[1])
    pasos = []
    if periodo:
        pasos.append((POR_TEXTO, lambda texto: periodo <= _tokens(texto)))
    if clave is not None:
        pasos.append((POR_CLAVE, lambda texto: _misma_clave(texto, clave)))
    for paso, casa in pasos:
        por_nombre = {j for j in columnas if casa(str(df.columns[j]))}
        encontradas = por_nombre or {j for j in columnas if casa(_encabezado(df, fila, j))}
        if encontradas:
            return encontradas, paso
    return set(), ""


def clasificar_celda(tablas: list[pd.DataFrame], etiqueta: str, periodo: str, valores: set,
                     clave: tuple[str, int] | None = None) -> str:
    """CELDA_OK, CELDA_MEZCLADA, OTRA_CELDA, VALOR_DISTINTO o AUSENTE (ver docstring del módulo)."""
    buscada, periodo_t = _etiqueta_canonica(etiqueta), _tokens(periodo)
    mezclada = en_otra = esperada_distinta = False
    for df in tablas:
        if df.shape[1] < 2 or not buscada:
            continue
        primeras = [_etiqueta_canonica(df.iat[i, 0]) for i in range(len(df))]
        contienen = {i for i, t in enumerate(primeras) if buscada in t}
        # Para VALOR_DISTINTO, si hay una fila con la etiqueta exacta se usa solo esa
        # («EBITDA» no debe tomar la fila «Margen EBITDA (%)»).
        exactas = {i for i, t in enumerate(primeras) if t == buscada} or contienen
        for i in range(len(df)):
            esperadas = columnas_del_periodo(df, i, periodo_t, clave)[0] if i in contienen else set()
            for j in range(1, df.shape[1]):
                celda = df.iat[i, j]
                if _valor_en_texto(valores, celda):
                    if j not in esperadas:
                        en_otra = True
                    elif _cantidad_de_numeros(celda) > 1:
                        mezclada = True
                    else:
                        return CELDA_OK
                elif j in esperadas and i in exactas and celda.strip():
                    esperada_distinta = True
    if mezclada:
        return CELDA_MEZCLADA
    if en_otra:
        return OTRA_CELDA
    return VALOR_DISTINTO if esperada_distinta else AUSENTE


def acierto_en_tabla_unida(tablas: list[pd.DataFrame], etiqueta: str, periodo: str, valores: set,
                           clave: tuple[str, int] | None = None) -> bool:
    """True si la tabla donde `clasificar_celda` da CELDA_OK (la primera en orden) es una tabla unida."""
    tabla = next((df for df in tablas
                  if clasificar_celda([df], etiqueta, periodo, valores, clave) == CELDA_OK), None)
    return tabla is not None and tabla.attrs.get("unida", False)


def encabezado_del_periodo(tablas: list[pd.DataFrame], periodo: str,
                           clave: tuple[str, int] | None = None) -> str:
    """`texto` o `clave` si alguna tabla tiene una columna del período (prefiere `texto`); "" si ninguna."""
    periodo_t = _tokens(periodo)
    pasos = {columnas_del_periodo(df, len(df), periodo_t, clave)[1] for df in tablas if df.shape[1] >= 2}
    return next((p for p in (POR_TEXTO, POR_CLAVE) if p in pasos), "")


# --- Ground truth ----------------------------------------------------------------------------

COLUMNAS_GT = ["obs_id", "doc_id", "indicador", "etiqueta_original", "periodo_original", "valor_literal",
               "valor", "pagina", "period_end", "period_months", "anualizado_parcial"]


def _revisado(dato) -> bool:
    return dato.revision is not None and dato.revision.estado in REVISADOS


def observaciones_gt(gt: dict[str, GTRecord]) -> pd.DataFrame:
    """Observaciones revisadas y con `valor` (sin él no hay respaldo si el literal no es un número)."""
    filas = []
    for doc_id, registro in gt.items():
        for obs_id, m in zip(registro.obs_ids, registro.extraction.metrics, strict=True):
            if not _revisado(m) or m.value is None:
                continue
            evidencia = m.evidence[0]
            filas.append({"obs_id": obs_id, "doc_id": doc_id, "indicador": m.metric,
                          "etiqueta_original": m.label_original, "periodo_original": evidencia.column or "",
                          "valor_literal": m.value_raw, "valor": m.value, "pagina": evidencia.page,
                          "period_end": m.period_end, "period_months": m.period_months,
                          "anualizado_parcial": m.period_type == "interim" and bool(m.anualizado)})
    return pd.DataFrame(filas, columns=COLUMNAS_GT)


def ratings_gt(gt: dict[str, GTRecord]) -> pd.DataFrame:
    filas = [{"doc_id": doc_id, "rating": r.rating, "pagina_rating": r.evidence[0].page}
             for doc_id, registro in gt.items() for r in registro.extraction.ratings if _revisado(r)]
    return pd.DataFrame(filas, columns=["doc_id", "rating", "pagina_rating"])


def estado_documento(manifest: dict | None) -> str:
    """OK, ERROR (Docling falló), INTERRUMPIDO (el proceso se cortó), SIN_PDF o SIN_MANIFEST (sin ingesta)."""
    if manifest is None:
        return SIN_MANIFEST
    if manifest["estado"] != OK and manifest.get("sha256") is None:
        return SIN_PDF
    return manifest["estado"]


# --- Evaluación por unidad -------------------------------------------------------------------

COLUMNAS_OBS = COLUMNAS_GT[:8] + ["presencia", "procedencia", "paginas_encontradas", "encabezado",
                                  "encabezado_por", "celda", "tipo", "tabla_unida"]
COLUMNAS_NOTAS = ["doc_id", "pagina", "nota_presente"]
COLUMNAS_RATINGS = ["doc_id", "rating", "pagina_rating", "resultado"]


def valores_buscados(o: pd.Series) -> set:
    """Lo impreso en el PDF (`valor_literal`); `valor` como respaldo si el literal no es un número."""
    return valores_posibles(str(o["valor_literal"])) or {o["valor"]}


def evaluar_observaciones(obs: pd.DataFrame, estados: dict[str, str],
                          docs: dict[str, Documento]) -> pd.DataFrame:
    """Una fila por observación de un documento ingestado (OK o ERROR)."""
    filas = []
    for _, o in obs.iterrows():
        celda, por, paginas, unida = ERROR_INGESTA, "", set(), False
        if estados[o["doc_id"]] == OK:
            doc, valores = docs[o["doc_id"]], valores_buscados(o)
            tablas, clave = doc.tablas(o["pagina"]), (o["period_end"], o["period_months"])
            celda = clasificar_celda(tablas, o["etiqueta_original"], o["periodo_original"], valores, clave)
            unida = celda == CELDA_OK and acierto_en_tabla_unida(
                tablas, o["etiqueta_original"], o["periodo_original"], valores, clave)
            por = encabezado_del_periodo(tablas, o["periodo_original"], clave)
            paginas = paginas_con_dato(doc, o["etiqueta_original"], valores)
        proc = procedencia(paginas, o["pagina"])
        filas.append({**{c: o[c] for c in COLUMNAS_GT[:8]}, "presencia": proc == PAGINA_OK,
                      "procedencia": proc,
                      "paginas_encontradas": ";".join(str(p) for p in sorted(paginas, key=str)),
                      "encabezado": bool(por), "encabezado_por": por, "celda": celda,
                      "tipo": TIPO_RESULTADO[celda], "tabla_unida": unida})
    return pd.DataFrame(filas, columns=COLUMNAS_OBS)


def evaluar_notas(obs: pd.DataFrame, estados: dict[str, str],
                  docs: dict[str, Documento]) -> pd.DataFrame:
    """Una fila por (documento, página) con observaciones parciales anualizadas."""
    paginas = obs[obs["anualizado_parcial"]][["doc_id", "pagina"]].drop_duplicates()
    filas = [{"doc_id": d, "pagina": p,
              "nota_presente": estados[d] == OK and nota_anualizacion_presente(docs[d], p)}
             for d, p in paginas.itertuples(index=False)]
    return pd.DataFrame(filas, columns=COLUMNAS_NOTAS)


def evaluar_ratings(ratings: pd.DataFrame, estados: dict[str, str],
                    docs: dict[str, Documento]) -> pd.DataFrame:
    filas = [{"doc_id": r.doc_id, "rating": r.rating, "pagina_rating": r.pagina_rating,
              "resultado": (clasificar_rating(docs[r.doc_id], r.rating, r.pagina_rating)
                            if estados[r.doc_id] == OK else ERROR_INGESTA)}
             for r in ratings.itertuples()]
    return pd.DataFrame(filas, columns=COLUMNAS_RATINGS)


# --- Agregación ------------------------------------------------------------------------------

TASAS = {  # tasa: (numerador, denominador)
    "tasa_presencia": ("presencia_ok", "observaciones"),
    "tasa_procedencia": ("presencia_ok", "encontradas"),
    "tasa_celda_ok": ("celda_ok", "observaciones"),
    "tasa_encabezados": ("encabezados_ok", "encabezados"),
    "tasa_notas": ("notas_ok", "notas"),
    "tasa_rating": ("rating_ok", "ratings"),
}


def _sumar_por_doc(df: pd.DataFrame, columnas: dict[str, pd.Series]) -> pd.DataFrame:
    """Suma por doc_id de cada serie booleana (alineada con `df`)."""
    datos = pd.DataFrame({n: s.astype(int) for n, s in columnas.items()}, index=df.index)
    return datos.groupby(df["doc_id"]).sum()


def conteos_por_doc(detalle: pd.DataFrame, notas: pd.DataFrame, ratings: pd.DataFrame) -> pd.DataFrame:
    proc = detalle["procedencia"]
    obs = _sumar_por_doc(detalle, {
        "observaciones": proc.notna(), "presencia_ok": proc == PAGINA_OK,
        "otra_pagina": proc == OTRA_PAGINA, "encontradas": proc != NO_ENCONTRADO,
        **{r.lower(): detalle["celda"] == r for r in TIPO_RESULTADO},
        "encabezado_por_texto": detalle["encabezado_por"] == POR_TEXTO,
        "encabezado_por_clave": detalle["encabezado_por"] == POR_CLAVE,
        "celda_ok_en_tabla_unida": detalle["tabla_unida"] == True})  # noqa: E712
    unicos = detalle.drop_duplicates(["doc_id", "pagina", "periodo_original"])
    encabezados = _sumar_por_doc(unicos, {"encabezados": unicos["encabezado"].notna(),
                                          "encabezados_ok": unicos["encabezado"] == True})  # noqa: E712
    notas_doc = _sumar_por_doc(notas, {"notas": notas["nota_presente"].notna(),
                                       "notas_ok": notas["nota_presente"] == True})  # noqa: E712
    res = ratings["resultado"]
    ratings_doc = _sumar_por_doc(ratings, {"ratings": res.notna(), "rating_ok": res == PAGINA_OK,
                                           "rating_otra_pagina": res == OTRA_PAGINA})
    return pd.concat([obs, encabezados, notas_doc, ratings_doc], axis=1)


def _agregar_tasas(df: pd.DataFrame) -> pd.DataFrame:
    for tasa, (num, den) in TASAS.items():
        df[tasa] = (df[num] / df[den].where(df[den] > 0)).round(3)
    return df


def por_documento(filas_manifest, gt: dict[str, GTRecord], manifests: dict[str, dict | None],
                  conteos: pd.DataFrame, sin_ingesta: pd.Series) -> pd.DataFrame:
    """Una fila por documento del catálogo. `sin_ingesta`: observaciones excluidas por doc_id.

    La calificadora sale del ground truth (nombre canónico del contrato); si el documento no está anotado,
    del catálogo.
    """
    filas = []
    for r in filas_manifest:
        m = manifests.get(r.doc_id) or {}
        paginas, segundos = m.get("paginas"), m.get("segundos")
        calificadora = gt[r.doc_id].extraction.report.agency if r.doc_id in gt else r.agency
        filas.append({"doc_id": r.doc_id, "lote": r.lote, "split": r.split, "calificadora": calificadora,
                      "fecha_informe": r.report_date, "estado": estado_documento(manifests.get(r.doc_id)),
                      "ocr_aplicado": m.get("ocr_aplicado"),
                      "advertencias": ";".join(m.get("advertencias", [])), "paginas": paginas,
                      "tablas": m.get("tablas"), "tablas_unidas": m.get("tablas_unidas"),
                      "celdas_descartadas": m.get("celdas_descartadas"), "segundos": segundos,
                      "segundos_por_pagina": round(segundos / paginas, 3) if paginas else None})
    df = pd.DataFrame(filas).set_index("doc_id")
    enteras = ["paginas", "tablas", "tablas_unidas", "celdas_descartadas"]
    numericas = enteras + ["segundos", "segundos_por_pagina"]
    df[numericas] = df[numericas].apply(pd.to_numeric)
    df[enteras] = df[enteras].astype("Int64")
    df = df.join(conteos)
    df["obs_sin_ingesta"] = sin_ingesta
    for c in list(conteos.columns) + ["obs_sin_ingesta"]:
        df[c] = df[c].fillna(0).astype(int)
    return _agregar_tasas(df).reset_index()


def por_calificadora(docs: pd.DataFrame, conteos: list[str]) -> pd.DataFrame:
    def agregar(g: pd.DataFrame) -> dict:
        ok = g[g["estado"] == OK]
        return {"documentos": len(g), "paginas": int(ok["paginas"].sum()),
                "errores": int((g["estado"] == ERROR).sum()),
                "sin_pdf": int((g["estado"] == SIN_PDF).sum()),
                "sin_manifest": int((g["estado"] == SIN_MANIFEST).sum()),
                "interrumpidos": int((g["estado"] == INTERRUMPIDO).sum()),
                "con_ocr": int((ok["ocr_aplicado"] == True).sum()),  # noqa: E712 (columna con None)
                "celdas_descartadas": int(ok["celdas_descartadas"].fillna(0).sum()),
                "tablas_unidas": int(ok["tablas_unidas"].fillna(0).sum()),
                "segundos_por_pdf": round(ok["segundos"].mean(), 2) if len(ok) else None,
                "segundos_por_pagina": (round(ok["segundos"].sum() / ok["paginas"].sum(), 2)
                                        if ok["paginas"].sum() else None),
                **{c: int(g[c].sum()) for c in conteos}}

    filas = [{"calificadora": nombre, **agregar(g)} for nombre, g in docs.groupby("calificadora")]
    filas.append({"calificadora": "TOTAL", **agregar(docs)})
    return _agregar_tasas(pd.DataFrame(filas))


# --- Reporte ---------------------------------------------------------------------------------

def tabla_md(df: pd.DataFrame) -> str:
    """Tabla Markdown simple (sin depender de `tabulate`)."""
    cols = list(df.columns)
    lineas = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, fila in df.iterrows():
        celdas = ["" if pd.isna(v) else str(v).replace("|", "\\|").replace("\n", " ") for v in fila]
        lineas.append("| " + " | ".join(celdas) + " |")
    return "\n".join(lineas)


def seccion(titulo: str, df: pd.DataFrame, columnas: list[str], vacio: str = "Ninguno.") -> list[str]:
    return [f"## {titulo} ({len(df)})", "", tabla_md(df[columnas]) if len(df) else vacio, ""]


def reporte_md(calificadoras: pd.DataFrame, docs: pd.DataFrame, detalle: pd.DataFrame,
               notas: pd.DataFrame, ratings: pd.DataFrame) -> str:
    tipos = [f"| `{r}` | {t.replace('_', ' ')} |" for r, t in TIPO_RESULTADO.items()]
    rendimiento = ["calificadora", "documentos", "paginas", "errores", "sin_pdf", "sin_manifest",
                   "interrumpidos", "con_ocr", "celdas_descartadas", "segundos_por_pdf",
                   "segundos_por_pagina"]
    metricas = ["calificadora", "observaciones", "tasa_presencia", "tasa_procedencia", "tasa_celda_ok",
                "celda_ok", "celda_mezclada", "otra_celda", "valor_distinto", "ausente", "error_ingesta",
                "tasa_encabezados", "encabezado_por_texto", "encabezado_por_clave", "tasa_notas",
                "tasa_rating", "obs_sin_ingesta"]
    obs_cols = ["obs_id", "doc_id", "indicador", "pagina", "etiqueta_original", "periodo_original",
                "valor_literal", "valor"]
    partes = [
        "# E1 · Ingesta con Docling", "",
        "Alcance: observaciones y ratings del ground truth con `estado_revision` confirmado o corregido. "
        "Definiciones en `backend/experimentos/src/oversaight_experimentos/evaluation/e1_ingesta.py`. "
        "Resultados de celda:", "",
        "| Resultado | Tipo |", "|---|---|", *tipos, "",
        "Las observaciones de documentos sin manifest, interrumpidos o sin PDF no se pudieron procesar y "
        f"quedan fuera de las métricas: {int(docs['obs_sin_ingesta'].sum())} en "
        f"{int((docs['obs_sin_ingesta'] > 0).sum())} documentos.", "",
        "Se busca lo impreso en el PDF (`valor_literal`); `valor` solo si el literal no es un número. "
        "Las observaciones sin `obs_id` se identifican por `doc_id`, `indicador` y `periodo_original`.", "",
        "## Rendimiento por calificadora", "", tabla_md(calificadoras[rendimiento]), "",
        "## Métricas por calificadora", "", tabla_md(calificadoras[metricas]), "",
        *seccion("Documentos con OCR aplicado", docs[docs["ocr_aplicado"] == True],  # noqa: E712
                  ["doc_id", "calificadora", "paginas", "segundos", "advertencias"]),
        *seccion("Documentos con celdas descartadas por TableFormer",
                  docs[docs["celdas_descartadas"].fillna(0) > 0],
                  ["doc_id", "calificadora", "tablas", "celdas_descartadas", "observaciones"]),
        *seccion("Tablas unidas entre páginas", docs[docs["tablas_unidas"].fillna(0) > 0],
                  ["doc_id", "calificadora", "tablas", "tablas_unidas", "celda_ok",
                   "celda_ok_en_tabla_unida"]),
        *seccion("Documentos con error, interrumpidos, sin PDF o sin manifest", docs[docs["estado"] != OK],
                  ["doc_id", "calificadora", "estado"]),
        "# Para revisar a mano", "",
        *seccion("Celdas que no son CELDA_OK", detalle[detalle["celda"] != CELDA_OK],
                  obs_cols + ["encabezado_por", "celda", "tipo"], "Ninguna."),
        *seccion("Presencia: etiqueta y valor no están juntos en la página del ground truth",
                  detalle[detalle["procedencia"] != PAGINA_OK],
                  obs_cols + ["procedencia", "paginas_encontradas"], "Ninguna."),
        *seccion("Encabezados de período no encontrados",
                  detalle[~detalle["encabezado"].astype(bool)].drop_duplicates(
                      ["doc_id", "pagina", "periodo_original"]),
                  ["doc_id", "pagina", "periodo_original"]),
        *seccion("Notas de anualización no encontradas", notas[notas["nota_presente"] == False],  # noqa: E712
                  COLUMNAS_NOTAS, "Ninguna."),
        *seccion("Ratings fuera de su página o no encontrados", ratings[ratings["resultado"] != PAGINA_OK],
                  COLUMNAS_RATINGS),
    ]
    return "\n".join(partes)


def evaluar(carpeta_artefactos: Path | str = CARPETA_ARTEFACTOS,
            carpeta_reportes: Path | str = CARPETA_REPORTES, *,
            carpeta_gt: Path | str, manifest: Path | str) -> dict[str, Path]:
    """Corre E1 sobre el catálogo `manifest` y escribe sus salidas. Devuelve {nombre: ruta}."""
    carpeta_artefactos, carpeta_reportes = Path(carpeta_artefactos), Path(carpeta_reportes)
    filas_manifest = load_manifest(manifest)
    gt = load_ground_truth(carpeta_gt)
    manifests = {r.doc_id: leer_manifest(carpeta_artefactos / r.doc_id) for r in filas_manifest}
    estados = {d: estado_documento(m) for d, m in manifests.items()}
    docs = {d: Documento(carpeta_artefactos / d) for d, e in estados.items() if e == OK}

    obs, ratings = observaciones_gt(gt), ratings_gt(gt)
    ingestadas = ~obs["doc_id"].map(estados).fillna(SIN_MANIFEST).isin(NO_INGESTADOS)
    obs, sin_ingesta = obs[ingestadas], obs[~ingestadas].groupby("doc_id").size()
    ratings = ratings[~ratings["doc_id"].map(estados).fillna(SIN_MANIFEST).isin(NO_INGESTADOS)]

    detalle = evaluar_observaciones(obs, estados, docs)
    notas = evaluar_notas(obs, estados, docs)
    ratings_det = evaluar_ratings(ratings, estados, docs)
    conteos = conteos_por_doc(detalle, notas, ratings_det)
    por_doc = por_documento(filas_manifest, gt, manifests, conteos, sin_ingesta)
    calificadoras = por_calificadora(por_doc, list(conteos.columns) + ["obs_sin_ingesta"])

    tablas = carpeta_reportes / "tablas"
    tablas.mkdir(parents=True, exist_ok=True)
    salidas = {"por_documento": tablas / "e1_por_documento.csv",
               "por_calificadora": tablas / "e1_por_calificadora.csv",
               "celdas_detalle": tablas / "e1_celdas_detalle.csv",
               "notas_detalle": tablas / "e1_notas_detalle.csv",
               "ratings_detalle": tablas / "e1_ratings_detalle.csv",
               "reporte": carpeta_reportes / "e1_ingesta.md"}
    por_doc.to_csv(salidas["por_documento"], index=False)
    calificadoras.to_csv(salidas["por_calificadora"], index=False)
    detalle.to_csv(salidas["celdas_detalle"], index=False)
    notas.to_csv(salidas["notas_detalle"], index=False)
    ratings_det.to_csv(salidas["ratings_detalle"], index=False)
    salidas["reporte"].write_text(reporte_md(calificadoras, por_doc, detalle, notas, ratings_det),
                                  encoding="utf-8")
    return salidas
