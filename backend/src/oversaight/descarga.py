"""Descarga de la CNV los informes de calificación de Empresas a la carpeta de PDF y al catálogo.

Recorrido: búsqueda global de calificaciones (de la más nueva a la más vieja, hasta `desde`) → presentaciones
que el catálogo no tiene en `source` → XML embebido en la presentación, con el CUIT y la razón social del
emisor y el GUID del adjunto → clave pública del blob → PDF. El PDF se llama como en el scraper de TT1
(`{cuit}_{AAAA-M-D}_{RAZON_SOCIAL}.pdf`, con la razón social del XML), que es como están los del corpus.
Cada informe y sus fuentes quedan en el catálogo SQLite. Las presentaciones sin informe quedan en
`cnv_salteada` para que la búsqueda siguiente las saltee.
"""
import hashlib
import html
import re
import time
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from oversaight import base, rutas
from oversaight.base import catalogo, escribir

SITIO = "https://www.cnv.gov.ar/SitioWeb/Calificaciones"
AIF = "https://aif2.cnv.gov.ar"
BLOB = "https://blob.cnv.gov.ar/BlobWebService.svc"
POR_PAGINA = 1000
PAUSA_S = 1.0
TIMEOUT_S = 60
# (parte del nombre en la CNV, código de `agency`, sigla del doc_id). Por nombre: el código no lleva CUIT.
CALIFICADORAS = [("FIX", "FIX_SCR", "FIX"), ("MOODY", "MOODYS_LOCAL_AR", "ML"), ("S&P", "SP_GLOBAL", "SP"),
                 ("TRES DE FEBRERO", "UNTREF_ACR_UP", "UNT"), ("PROFESSIONAL", "PROFESSIONAL_RATING", "PRS"),
                 ("EVALUADORA", "EVALUADORA_LATAM", "EVA")]
SIN_DETECTAR = ("SIN_DETECTAR", "SD")
PRESENTACION = re.compile(r"var presentation\s*=\s*'(.*?)';", re.DOTALL)
ADJUNTO = re.compile(r'clave="Adjunto".*?"guid":"([0-9a-f-]{36})"', re.DOTALL)
DOC_ID = re.compile(r"[0-9]{11}-[A-Z0-9]+-[A-Z]+-[0-9]{8}")  # los `_AAAA-MM-DD` no dan EMISOR
# Las descargas desde el corte van a producción. El holdout quedó fijado en docs/particion.md.
HOLDOUT_DESDE = date(2026, 5, 1)
CUIT = re.compile(r'<propiedad id="cuit"[^>]*>([0-9-]{11,13})<')
DENOMINACION = re.compile(r'<propiedad id="denominacion"[^>]*>\s*([^<\s][^<]*)<')


@dataclass(frozen=True)
class Presentacion:
    """Una presentación de la búsqueda global: fecha, nombre de la calificadora y URL; además, para mostrarla,
    el emisor, la nota (la del emisor si la trae, si no la de su primer instrumento) y cuántas calificaciones
    (filas de la búsqueda) tiene."""

    fecha: date
    calificadora: str
    url: str
    emisor: str | None = None
    nota: str | None = None
    calificaciones: int = 1


def sesion() -> requests.Session:
    """Sesión con User-Agent y reintentos (también POST) ante 429 y 5xx, respetando `Retry-After`."""
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (compatible; oversaight)"
    reintentos = Retry(total=3, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504),
                       allowed_methods=None)
    s.mount("https://", HTTPAdapter(max_retries=reintentos))
    return s


def _pedir(s, metodo: str, url: str, **opciones) -> requests.Response:
    """Un pedido con pausa previa y timeout; un estado de error lanza."""
    time.sleep(PAUSA_S)
    respuesta = s.request(metodo, url, timeout=TIMEOUT_S, **opciones)
    respuesta.raise_for_status()
    return respuesta


def presentaciones(s, desde: date | None) -> list[Presentacion]:
    """Las presentaciones de Empresas de la búsqueda global desde `desde` (o todas), una por URL."""
    vistas: dict[str, Presentacion] = {}
    for inicio in range(0, 10**6, POR_PAGINA):
        params = {"busqueda": "Empresas", "draw": 1, "start": inicio, "length": POR_PAGINA}
        filas = _pedir(s, "GET", f"{SITIO}/ResultadosBusquedaGlobal", params=params).json()["data"]
        for fila in filas:
            fecha = datetime.strptime(fila["fechaConsejo"], "%d/%m/%Y").date()
            if desde and fecha < desde:  # vienen de la más nueva a la más vieja
                return list(vistas.values())
            url = fila["formUrl"]
            if fila["descripObjeto"] != "Empresas" or not url:
                continue
            nota = " ".join(str(fila.get("calificacion") or "").rsplit("/", 1)[-1].split()) or None
            if (previa := vistas.get(url)) is None:
                vistas[url] = Presentacion(fecha, fila["razSocCalificadora"], url,
                                           (fila.get("razSocCalificada") or "").strip() or None, nota)
            else:  # la fila del emisor (sin instrumento) da la nota que se muestra
                del_emisor = not str(fila.get("instrumento") or "").strip()
                vistas[url] = replace(previa, calificaciones=previa.calificaciones + 1,
                                      nota=nota if del_emisor and nota else previa.nota)
        if len(filas) < POR_PAGINA:
            break
    return list(vistas.values())


def recientes(s, ruta: Path | None = None, dias: int = 30) -> list[Presentacion]:
    """Las presentaciones de los últimos `dias` que el catálogo (de `ruta` o el del sistema) todavía no vio,
    de la más nueva a la más vieja."""
    vistas = catalogo.fuentes_vistas(ruta)
    return [p for p in presentaciones(s, date.today() - timedelta(days=dias)) if p.url not in vistas]


def buscar(s, url: str, dias: int = 30) -> Presentacion:
    """La presentación de esa URL en la búsqueda global de los últimos `dias` (de ahí salen su fecha y su
    calificadora)."""
    hallada = next((p for p in presentaciones(s, date.today() - timedelta(days=dias)) if p.url == url), None)
    if hallada is None:
        raise ValueError(f"la presentación no está en la búsqueda de la CNV de {dias} días: {url}")
    return hallada


def leer_presentacion(s, url: str) -> tuple[str | None, str, str | None]:
    """`(CUIT, razón social, GUID del PDF)` del XML embebido en `var presentation`; sin CUIT (algunos
    fideicomisos financieros) o sin archivo en el adjunto, `None` en su lugar."""
    embebido = PRESENTACION.search(_pedir(s, "GET", url).text)
    xml = html.unescape(embebido.group(1)) if embebido else ""
    cuit, razon, adjunto = CUIT.search(xml), DENOMINACION.search(xml), ADJUNTO.search(xml)
    if cuit and not razon:
        raise ValueError("la presentación no trae la razón social del emisor")
    return (cuit and cuit.group(1).replace("-", ""), razon and razon.group(1).strip(),
            adjunto and adjunto.group(1))


def pdf(s, guid: str) -> bytes:
    """El PDF del blob: primero la clave pública de descarga y después el POST con esa clave."""
    clave = _pedir(s, "GET", f"{AIF}/api/ValetKeyProvider/GetPublicValetKey/{guid}",
                   params={"operation": "DownloadBlob"}).json()["valetKeyData"]
    contenido = _pedir(s, "POST", f"{BLOB}/DownloadBlob/{guid}", data={"ValetKey": clave}).content
    if not contenido.startswith(b"%PDF"):
        raise ValueError("el blob no devolvió un PDF")
    return contenido


def calificadora(nombre: str) -> tuple[str, str]:
    """`(agency, sigla)` según el nombre de la calificadora en la CNV; `SIN_DETECTAR` si no está."""
    mayusculas = nombre.upper()
    hallada = ((codigo, sigla) for parte, codigo, sigla in CALIFICADORAS if parte in mayusculas)
    return next(hallada, SIN_DETECTAR)


def _limpio(razon_social: str) -> str:
    """La razón social como en el scraper de TT1: mayúsculas y solo `[A-Z0-9_]` (pierde tildes), hasta 50."""
    nombre = re.sub(r"[^A-Z0-9_]", "", razon_social.upper().replace(" ", "_"))
    return re.sub(r"_+", "_", nombre).strip("_")[:50]


def nombre_archivo(cuit: str, razon_social: str, fecha: date) -> str:
    """`{cuit}_{AAAA-M-D}_{RAZON_SOCIAL}.pdf`, con la fecha sin ceros a la izquierda, como en el corpus."""
    return f"{cuit}_{fecha.year}-{fecha.month}-{fecha.day}_{_limpio(razon_social)}.pdf"


class Catalogo:
    """Presentaciones vistas y particiones de los emisores registrados en la base."""

    def __init__(self) -> None:
        filas = catalogo.filas()
        self.fuentes = catalogo.fuentes_vistas()
        self.emisores = {fila["cuit"]: fila["doc_id"].split("-")[1] for fila in filas
                         if DOC_ID.fullmatch(fila["doc_id"])}
        self.particiones = {fila["cuit"]: fila["split"] for fila in filas
                            if fila["split"] in ("dev", "test") and fila["fecha"]
                            and fila["fecha"] < HOLDOUT_DESDE.isoformat()}

    def particion(self, cuit: str, fecha: date) -> str:
        """Antes del corte conserva el grupo del emisor. Los demás informes van a producción."""
        return self.particiones.get(cuit, "produccion") if fecha < HOLDOUT_DESDE else "produccion"

    def doc_id(self, cuit: str, razon_social: str, p: Presentacion) -> str:
        """`CUIT-EMISOR-CAL-AAAAMMDD`: el EMISOR que el CUIT ya usa o, si es nuevo, la primera palabra."""
        emisor = self.emisores.get(cuit) or _limpio(razon_social).split("_")[0]
        return f"{cuit}-{emisor}-{calificadora(p.calificadora)[1]}-{p.fecha:%Y%m%d}"

    def guardar(self, s, p: Presentacion) -> dict:
        """Baja el PDF y suma su fila; lo que devuelve va al evento de fin (con `saltado` si no se guardó)."""
        cuit, razon, guid = leer_presentacion(s, p.url)
        with closing(base.escritura()) as conexion:
            if cuit is None or guid is None:
                motivo = ("la presentación no trae el CUIT del emisor" if cuit is None
                          else "la presentación no trae el PDF adjunto")
                escribir.salteada(conexion, p.url, motivo, date.today().isoformat())
                return {"saltado": motivo}
            doc_id = self.doc_id(cuit, razon, p)
            archivo = nombre_archivo(cuit, razon, p.fecha)
            agencia, sigla = calificadora(p.calificadora)
            fila = {"doc_id": doc_id, "razon_social": razon, "cuit": cuit, "calificadora": agencia,
                    "fecha": p.fecha.isoformat(), "fuentes": [p.url], "split": self.particion(cuit, p.fecha)}
            # Otra descarga puede estar publicando el PDF y su fila en este momento.
            conexion.execute("BEGIN IMMEDIATE")
            fila["archivo"] = self._archivo(conexion, archivo, agencia, sigla)
            resultado = self._existente(conexion, fila, p.url)
            conexion.execute("COMMIT")
            if resultado:
                return resultado
            contenido = pdf(s, guid)
            fila["sha256"] = hashlib.sha256(contenido).hexdigest()
            resultado = self._registrar(conexion, fila, (archivo, sigla), p.url, contenido)
            if "archivo" in resultado:
                self.emisores.setdefault(cuit, doc_id.split("-")[1])
            return resultado

    def _registrar(self, conexion, fila: dict, nombre: tuple[str, str], url: str, contenido: bytes) -> dict:
        """Recomprueba nombre y duplicados bajo el bloqueo de escritura antes de guardar el PDF y su fila;
        `nombre` es `(archivo sin sigla, sigla de la calificadora)`."""
        conexion.execute("BEGIN IMMEDIATE")
        creado = None
        try:
            fila["archivo"] = self._archivo(conexion, nombre[0], fila["calificadora"], nombre[1])
            resultado = self._existente(conexion, fila, url)
            if resultado is None:
                escribir.alta_catalogo(conexion, fila)
                destino = rutas.carpeta_pdf() / fila["archivo"]
                destino.parent.mkdir(parents=True, exist_ok=True)
                if not destino.exists():  # si existe, `_existente` ya comprobó que es el mismo PDF
                    with destino.open("xb") as archivo:
                        creado = destino
                        archivo.write(contenido)
            conexion.execute("COMMIT")
        except BaseException:
            if conexion.in_transaction:
                conexion.execute("ROLLBACK")
            if creado is not None:
                creado.unlink()
            raise
        return resultado or {"informe": fila["doc_id"], "archivo": fila["archivo"]}

    @staticmethod
    def _archivo(conexion, archivo: str, agencia: str, sigla: str) -> str:
        """El nombre del PDF; si ya es de otra calificadora (mismo emisor y día), con `_{CAL}` al final."""
        duena = conexion.execute("SELECT calificadora FROM catalogo WHERE archivo = ?", (archivo,)).fetchone()
        return archivo.removesuffix(".pdf") + f"_{sigla}.pdf" if duena and duena[0] != agencia else archivo

    @staticmethod
    def _existente(conexion, fila: dict, url: str) -> dict | None:
        """Si el informe ya está (por `doc_id`, archivo o hash), suma la URL a sus fuentes y da el motivo del
        salteo. Un PDF en la carpeta sin fila (lo bajó otra base: la carpeta es compartida) se reusa si es el
        mismo que el de la CNV; si es otro, saltea la presentación. Antes de bajarlo (sin `sha256`) no se
        mira."""
        destino = rutas.carpeta_pdf() / fila["archivo"]
        consultas = (("doc_id", "SELECT doc_id FROM catalogo WHERE doc_id = ?"),
                     ("archivo", "SELECT doc_id FROM catalogo WHERE archivo = ?"),
                     ("sha256", "SELECT doc_id FROM catalogo WHERE sha256 = ?"))
        for columna, sql in consultas:
            coincidencia = conexion.execute(sql, (fila.get(columna),)).fetchone()
            if coincidencia:
                escribir.sumar_fuente(conexion, coincidencia[0], url)
                return {"informe": fila["doc_id"], "saltado": f"mismo {columna} que {coincidencia[0]}"}
        if ("sha256" in fila and destino.exists()
                and hashlib.sha256(destino.read_bytes()).hexdigest() != fila["sha256"]):
            motivo = f"ya hay otro PDF con ese nombre fuera del catálogo: {destino.name}"
            escribir.salteada(conexion, url, motivo, date.today().isoformat())
            return {"informe": fila["doc_id"], "saltado": motivo}
        return None
