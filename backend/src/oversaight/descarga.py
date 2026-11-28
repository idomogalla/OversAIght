"""Descarga de la CNV los informes de calificación de Empresas a la carpeta de PDF y al catálogo.

Recorrido: búsqueda global de calificaciones (de la más nueva a la más vieja, hasta `desde`) → presentaciones
que el catálogo no tiene en `source` → XML embebido en la presentación, con el CUIT y la razón social del
emisor y el GUID del adjunto → clave pública del blob → PDF. El PDF se llama como en el scraper de TT1
(`{cuit}_{AAAA-M-D}_{RAZON_SOCIAL}.pdf`, con la razón social del XML), que es como están los del corpus.
Cada informe nuevo suma una fila a `data/corpus/manifest.csv`; una presentación salteada suma su URL al
`source` de la fila que ya tiene ese PDF; si no hay fila (sin CUIT, sin adjunto), la URL va a
`data/corpus/cnv_salteadas.csv`. Así ninguna se vuelve a revisar.
"""
import csv
import hashlib
import html
import os
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from oversaight import rutas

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
# Desde esta fecha, todo informe es `holdout`, sea de un emisor conocido o nuevo (docs/particion.md).
HOLDOUT_DESDE = date(2026, 5, 1)
CUIT = re.compile(r'<propiedad id="cuit"[^>]*>([0-9-]{11,13})<')
DENOMINACION = re.compile(r'<propiedad id="denominacion"[^>]*>\s*([^<\s][^<]*)<')


@dataclass(frozen=True)
class Presentacion:
    """Una presentación de la búsqueda global: fecha, nombre de la calificadora y URL."""

    fecha: date
    calificadora: str
    url: str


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
            if fila["descripObjeto"] == "Empresas" and url:
                vistas.setdefault(url, Presentacion(fecha, fila["razSocCalificadora"], url))
        if len(filas) < POR_PAGINA:
            break
    return list(vistas.values())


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
    """El catálogo `data/corpus/manifest.csv`: presentaciones vistas, PDF y el EMISOR de cada CUIT."""

    def __init__(self) -> None:
        self.ruta = rutas.RAIZ / "data/corpus/manifest.csv"
        with self.ruta.open(encoding="utf-8", newline="") as archivo:
            lector = csv.DictReader(archivo)
            self.filas, self.columnas = list(lector), lector.fieldnames
        self.fuentes = {url for fila in self.filas for url in (fila.get("source") or "").split()}
        self.salteadas = self.ruta.with_name("cnv_salteadas.csv")
        if self.salteadas.is_file():
            with self.salteadas.open(encoding="utf-8", newline="") as archivo:
                self.fuentes |= {fila["url"] for fila in csv.DictReader(archivo)}
        self.emisores = {fila.get("cuit"): fila["doc_id"].split("-")[1] for fila in self.filas
                         if DOC_ID.fullmatch(fila["doc_id"])}
        # Antes del corte, la partición es por emisor (la de sus informes anteriores al corte): un emisor
        # que no estaba en el catálogo va entero a `holdout`. Desde el corte, todo es `holdout`.
        self.particiones = {fila.get("cuit"): fila["split"] for fila in self.filas
                            if fila.get("split") and fila.get("report_date", "") < HOLDOUT_DESDE.isoformat()}

    def particion(self, cuit: str, fecha: date) -> str:
        """`holdout` desde `HOLDOUT_DESDE`; antes, la del emisor (`holdout` si el emisor es nuevo)."""
        if fecha >= HOLDOUT_DESDE:
            return "holdout"
        return self.particiones.setdefault(cuit, "holdout")

    def doc_id(self, cuit: str, razon_social: str, p: Presentacion) -> str:
        """`CUIT-EMISOR-CAL-AAAAMMDD`: el EMISOR que el CUIT ya usa o, si es nuevo, la primera palabra."""
        emisor = self.emisores.get(cuit) or _limpio(razon_social).split("_")[0]
        return f"{cuit}-{emisor}-{calificadora(p.calificadora)[1]}-{p.fecha:%Y%m%d}"

    def guardar(self, s, p: Presentacion) -> dict:
        """Baja el PDF y suma su fila; lo que devuelve va al evento de fin (con `saltado` si no se guardó)."""
        cuit, razon, guid = leer_presentacion(s, p.url)
        if cuit is None:
            return {"saltado": self._salteada(p.url, "la presentación no trae el CUIT del emisor")}
        if guid is None:
            return {"saltado": self._salteada(p.url, "la presentación no trae el PDF adjunto")}
        doc_id = self.doc_id(cuit, razon, p)
        destino = self._destino(cuit, razon, p)
        if any(fila["doc_id"] == doc_id for fila in self.filas):  # mismo emisor, calificadora y día
            return {"informe": doc_id, "saltado": self._vista(p.url, "doc_id", doc_id)}
        if destino.exists():
            return {"informe": doc_id, "saltado": self._vista(p.url, "file_name", destino.name)}
        contenido = pdf(s, guid)
        sha256 = hashlib.sha256(contenido).hexdigest()
        if any(fila.get("sha256") == sha256 for fila in self.filas):
            return {"informe": doc_id, "saltado": self._vista(p.url, "sha256", sha256)}
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(contenido)
        self.filas.append({"doc_id": doc_id, "file_name": destino.name, "sha256": sha256,
                           "issuer": razon, "cuit": cuit, "agency": calificadora(p.calificadora)[0],
                           "report_date": p.fecha.isoformat(), "source": p.url,
                           "split": self.particion(cuit, p.fecha)})
        self.emisores.setdefault(cuit, doc_id.split("-")[1])
        self._escribir(p.url)
        return {"informe": doc_id, "archivo": destino.name}

    def _destino(self, cuit: str, razon: str, p: Presentacion) -> Path:
        """Ruta del PDF; si el nombre es de otra calificadora (mismo emisor y día), con `_{CAL}` al final."""
        destino = rutas.carpeta_pdf() / nombre_archivo(cuit, razon, p.fecha)
        agency, sigla = calificadora(p.calificadora)
        duena = next((fila for fila in self.filas if fila["file_name"] == destino.name), None)
        if duena and duena.get("agency") != agency:
            return destino.with_name(f"{destino.stem}_{sigla}.pdf")
        return destino

    def _vista(self, url: str, columna: str, valor: str) -> str:
        """Suma `url` al `source` de la fila con ese `columna`; devuelve el motivo del salteo."""
        fila = next((fila for fila in self.filas if fila.get(columna) == valor), None)
        if fila is None:
            return self._salteada(url, f"ya hay un PDF con ese nombre fuera del catálogo: {valor}")
        fila["source"] = " ".join(filter(None, [fila.get("source"), url]))
        self._escribir(url)
        return f"mismo {columna} que {fila['doc_id']}"

    def _salteada(self, url: str, motivo: str) -> str:
        """Anota en `cnv_salteadas.csv` una presentación salteada sin fila en el catálogo; da el motivo."""
        nuevo = not self.salteadas.is_file()
        with self.salteadas.open("a", encoding="utf-8", newline="") as archivo:
            escritor = csv.writer(archivo, lineterminator="\n")
            if nuevo:
                escritor.writerow(["url", "motivo", "fecha"])
            escritor.writerow([url, motivo, date.today().isoformat()])
        self.fuentes.add(url)
        return motivo

    def _escribir(self, url: str) -> None:
        """Reescribe el catálogo entero (archivo temporal y reemplazo: un corte no lo deja a medias)."""
        temporal = self.ruta.with_suffix(".csv.tmp")
        with temporal.open("w", encoding="utf-8", newline="") as archivo:
            escritor = csv.DictWriter(archivo, self.columnas, restval="", extrasaction="ignore",
                                      lineterminator="\n")
            escritor.writeheader()
            escritor.writerows(self.filas)
        os.replace(temporal, self.ruta)
        self.fuentes.add(url)
