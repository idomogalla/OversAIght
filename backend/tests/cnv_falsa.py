"""Sitio de la CNV falso para los tests de `descarga`: HTML, JSON y XML con la forma que tienen los reales."""
import html
import json
import uuid

CUIT_A = "30" + "7" * 9
CUIT_B = "33" + "5" * 9
PDF = b"%PDF-1.4 informe"


def url(numero: int) -> str:
    """URL de una presentación; su último tramo es también el GUID del adjunto."""
    return f"https://aif2.cnv.gov.ar/Presentations/publicview/{uuid.UUID(int=numero)}"


def guid(numero: int) -> str:
    return url(numero).rsplit("/", 1)[1]


class Respuesta:
    """Lo que usa `descarga` de una respuesta de `requests`."""

    def __init__(self, cuerpo: str | bytes) -> None:
        self.content = cuerpo if isinstance(cuerpo, bytes) else cuerpo.encode("utf-8")
        self.text = self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        """Las respuestas falsas nunca son un error HTTP."""


def _fila(fecha, calificadora, enlace, objeto="Empresas") -> dict:
    return {"fechaConsejo": fecha, "razSocCalificada": "Emisor", "descripObjeto": objeto, "instrumento": "ON",
            "razSocCalificadora": calificadora, "calificacion": "LARGO / NACIONAL / A", "formUrl": enlace}


def _presentacion(cuit: str, razon: str, adjunto: str | None) -> str:
    archivos = f'[{{"nombreArchivo":"informe.pdf","guid":"{adjunto}"}}]' if adjunto else ""
    con_guiones = f"{cuit[:2]}-{cuit[2:10]}-{cuit[10]}" if cuit else ""
    xml = (f'<modeloDatos><entidad id="1" clave="Sociedad"><propiedad id="cuit">{con_guiones}</propiedad>'
           f'<propiedad id="denominacion">{razon} </propiedad></entidad>'
           f'<entidad id="2" clave="Adjunto"><propiedad id="informe">'
           f"{archivos}</propiedad></entidad></modeloDatos>")
    return f"<script>var presentation = '{html.escape(xml)}';</script>"


class SitioFalso:
    """Responde como la CNV. `filas`: la búsqueda global, de la más nueva a la más vieja, como
    `(fecha d/m/AAAA, calificadora, url, cuit, razón social)`; `pdfs`: por GUID, el contenido del blob (sin
    entrada: la presentación no trae adjunto)."""

    def __init__(self, filas, pdfs) -> None:
        self.filas, self.pdfs, self.pedidos = filas, pdfs, []

    def request(self, metodo, direccion, timeout, params=None, data=None) -> Respuesta:
        self.pedidos.append(direccion)
        params, final = params or {}, direccion.rsplit("/", 1)[1]
        if final == "ResultadosBusquedaGlobal":
            pagina = self.filas[params["start"]:params["start"] + params["length"]]
            return Respuesta(json.dumps({"data": [_fila(*fila[:3]) for fila in pagina]}))
        if "/publicview/" in direccion:
            cuit, razon = next(fila[3:] for fila in self.filas if fila[2] == direccion)
            return Respuesta(_presentacion(cuit, razon, final if final in self.pdfs else None))
        if "/GetPublicValetKey/" in direccion:
            return Respuesta(json.dumps({"valetKeyData": "clave-" + final}))
        assert (metodo, data) == ("POST", {"ValetKey": "clave-" + final}), "el blob va por POST con la clave"
        return Respuesta(self.pdfs[final])

    def cuenta(self, tramo: str) -> int:
        """Cuántos pedidos fueron a una dirección que contiene `tramo`."""
        return sum(tramo in pedido for pedido in self.pedidos)
