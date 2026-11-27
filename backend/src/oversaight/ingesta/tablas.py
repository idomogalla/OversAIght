"""Tablas que Docling parte entre páginas: qué fragmentos forman una misma tabla.

Una tabla continúa a la anterior del documento si empieza en la página siguiente, tiene el mismo ancho y
ninguna celda se lee como período: la continuación no repite la fila de períodos. Es la regla de
experimentos con otro reconocedor de períodos: suma «31/12/23» y deja de tomar «Margen 2023» como período.
"""
import re

from docling_core.types.doc import DoclingDocument, TableItem

_MESES = ("ene(?:ro)?|feb(?:rero)?|mar(?:zo)?|abr(?:il)?|may(?:o)?|jun(?:io)?|jul(?:io)?|ago(?:sto)?"
          "|sep(?:t|tiembre)?|set(?:iembre)?|oct(?:ubre)?|nov(?:iembre)?|dic(?:iembre)?"
          "|jan(?:uary)?|apr(?:il)?|aug(?:ust)?|dec(?:ember)?")  # los meses en inglés que difieren
# «31/12/23», «30/06/2024», «dic-23», «Dic. 2024», «septiembre/24», «Dec-23»; no «Margen 2023».
PERIODO = re.compile(rf"\b\d{{1,2}}/\d{{1,2}}/\d{{2,4}}\b|\b(?:{_MESES})\.?[-/ ]*\d{{2,4}}\b", re.IGNORECASE)


def _pagina(tabla: TableItem) -> int | None:
    return tabla.prov[0].page_no if tabla.prov else None


def _continua(anterior: TableItem, tabla: TableItem) -> bool:
    pagina = _pagina(anterior)
    return (pagina is not None and _pagina(tabla) == pagina + 1
            and tabla.data.num_cols == anterior.data.num_cols
            and not any(PERIODO.search(celda.text) for celda in tabla.data.table_cells))


def agrupar_tablas_partidas(doc: DoclingDocument) -> list[list[str]]:
    """`self_ref` de los fragmentos de cada tabla, en orden; una tabla sin partir es un grupo de uno."""
    grupos: list[list[TableItem]] = []
    for tabla in doc.tables:
        if grupos and _continua(grupos[-1][-1], tabla):
            grupos[-1].append(tabla)
        else:
            grupos.append([tabla])
    return [[tabla.self_ref for tabla in grupo] for grupo in grupos]
