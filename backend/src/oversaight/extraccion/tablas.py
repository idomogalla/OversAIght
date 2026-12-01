"""Paso 2, leer las tablas: cada celda de una fila reconocida, con el período de su columna.

La tabla se recorre fila por fila con un estado: el encabezado de cada columna, y la escala, la moneda y la
base vigentes. No se usa la posición en caracteres. Las filas son de cuatro clases:

- **título:** sin valores propios (vacía, o una celda combinada repetida en todas); su texto puede cambiar la
  escala, como «En millones de ARS» a mitad de tabla;
- **dato:** el rótulo es una métrica (alias del catálogo o del perfil); cada celda da un registro crudo;
- **período:** alguna celda trae un período («31/12/23», «Dic-2024», «12 meses», «Año Móvil»). Las filas de
  período seguidas se juntan por columna, y la primera después de otra clase de fila los reemplaza. Su primera
  celda es contexto: una fila «título | períodos» conserva los dos;
- cualquier otra fila se saltea.

La continuación de una tabla llega unida a ella (`ubicar`), así que sigue con sus períodos, escala, moneda y
cierre; donde empieza cada parte, rige la escala, la moneda, la base o el cierre que declare su contexto.

Un año suelto toma el mes de cierre del contexto o de una fila de la tabla («año fiscal finalizado en
Diciembre»), si el perfil lo lee. Un año móvil sin fin propio toma el de la columna interina más cercana
(«Año Móvil» junto a «mar-25 3 meses»).
"""
from dataclasses import dataclass, field

from oversaight.documento import Celda, Tabla
from oversaight.extraccion.crudos import CeldaLeida, Nulo, Periodo, Procedencia
from oversaight.extraccion.ubicar import Ubicada
from oversaight.numbers import contar_numeros, fold, mes, parse_value
from oversaight.perfiles import Variante


@dataclass
class Lectura:
    """Lo leído de una tabla: celdas, datos ausentes («-», «n.a.»), métricas halladas y celdas descartadas."""

    celdas: list[CeldaLeida] = field(default_factory=list)
    ausentes: list[Nulo] = field(default_factory=list)
    encontradas: set[str] = field(default_factory=set)
    descartadas: int = 0


@dataclass
class _Estado:
    unidad: dict
    cierre: int | None
    encabezados: dict[int, str] = field(default_factory=dict)
    en_periodos: bool = False
    fila_periodos: int | None = None  # la última fila de período que armó `encabezados`


def fragmento(filas: tuple[tuple[Celda, ...], ...]) -> str:
    """Las filas como texto, una por línea y las celdas separadas por « | »."""
    return "\n".join(" | ".join(celda.texto for celda in fila) for fila in filas)


def unidad(variante: Variante, texto: str, previa: dict) -> dict:
    """Escala, moneda y base que declara el texto, sobre las que ya regían."""
    resultado = dict(previa)
    for patron in variante.escala:
        for coincidencia in patron.finditer(texto):
            grupos = {k: v for k, v in coincidencia.groupdict().items() if v}
            if "escala" in grupos:
                resultado["escala"] = variante.escalas_texto.get(fold(grupos["escala"]))
            if "moneda" in grupos:
                resultado["moneda"] = variante.monedas.get(fold(grupos["moneda"]))
            if "base" in grupos:
                resultado["base"] = grupos["base"]
    return resultado


def _componentes(variante: Variante, texto: str) -> dict[str, str]:
    """Las partes de período del texto; un mes que no es un mes («Total 12») no cuenta, ni más de 12 meses
    («may-22 meses»: el 22 es el año)."""
    coincidencias = [c for patron in variante.periodo for c in patron.finditer(texto)]
    coincidencias.sort(key=lambda c: c.groupdict().get("mes") is None)  # mes con año antes que un año suelto
    partes: dict[str, str] = {}
    for coincidencia in coincidencias:
        grupos = {k: v for k, v in coincidencia.groupdict().items() if v is not None}
        if "mes" in grupos and mes(grupos["mes"]) is None or int(grupos.get("meses", 0)) > 12:
            continue
        for nombre, valor in grupos.items():
            partes.setdefault(nombre, valor)
    return partes


def periodo(variante: Variante, encabezado: str, cierre: int | None) -> Periodo:
    """Cierre, meses y tipo del encabezado de una columna; lo que no figura queda `None` (no se supone).

    El mes de cierre del ejercicio (`cierre`) completa solo un ejercicio de 12 meses: un interino o un año
    móvil sin mes («2025 6 meses») no termina en el cierre del ejercicio."""
    partes = _componentes(variante, encabezado)
    anio = int(partes["anio"]) if "anio" in partes else None
    if anio is not None and anio < 100:
        anio += 2000
    meses = (int(partes["meses"]) if "meses" in partes else 12 if "movil" in partes
             else 3 * int(partes["trimestre"]) if "trimestre" in partes else None)  # «2T 2022»: 6 meses
    tipo = "ltm" if "movil" in partes else "fiscal_year" if meses == 12 else "interim" if meses else None
    numero_mes = mes(partes["mes"]) if "mes" in partes else cierre if tipo == "fiscal_year" else None
    fin = f"{anio:04d}-{numero_mes:02d}" if anio and numero_mes else None
    return Periodo(fin=fin, meses=meses, tipo=tipo)


def _cierre(variante: Variante, texto: str, previo: int | None) -> int | None:
    """El mes de cierre que declara el texto («año fiscal finalizado en octubre»), o el que ya regía."""
    encontrado = variante.cierre.search(texto) if variante.cierre else None
    return (mes(encontrado.group("mes")) if encontrado else None) or previo


def _fin_interino(variante: Variante, encabezados: dict[int, str], cierre: int | None,
                  columna: int) -> str | None:
    """El fin de la interina más cercana a `columna` (a igual distancia, la más reciente), o `None`."""
    interinas = [(abs(otra - columna), leido.fin) for otra, texto in encabezados.items()
                 if (leido := periodo(variante, texto, cierre)).tipo == "interim" and leido.fin]
    cercania = min((distancia for distancia, _ in interinas), default=None)
    return max((fin for distancia, fin in interinas if distancia == cercania), default=None)


def _por_convencion(variante: Variante, encabezado: str) -> bool:
    """Si el encabezado entero es un ejercicio por la convención del perfil, con un mes que es un mes."""
    ejercicio = variante.ejercicio
    return bool(ejercicio and ejercicio.fullmatch(encabezado) and "mes" in _componentes(variante, encabezado))


def _columna(variante: Variante, encabezados: dict[int, str], cierre: int | None,
             columna: int) -> tuple[Periodo, bool, bool]:
    """El período de una columna, si sale entero del encabezado y si su duración sale de la convención del
    perfil. Un año móvil sin fin toma el de la interina más cercana."""
    encabezado = encabezados.get(columna, "")
    leido = periodo(variante, encabezado, cierre)
    if leido.tipo == "ltm" and leido.fin is None:
        leido = leido.model_copy(update={"fin": _fin_interino(variante, encabezados, cierre, columna)})
    reconocido = None not in (leido.fin, leido.meses, leido.tipo)
    convencion = leido.meses is None and _por_convencion(variante, encabezado)
    if convencion:
        leido = leido.model_copy(update={"meses": 12, "tipo": "fiscal_year"})
    return leido, reconocido, convencion


@dataclass(frozen=True)
class Vigente:
    """Lo que rige en una fila al recorrer la tabla: el encabezado de cada columna (y la fila de período de
    donde sale), el mes de cierre y la unidad (escala, moneda y base, con la que declara el rótulo de la
    fila)."""

    encabezados: dict[int, str]
    fila_periodos: int | None
    cierre: int | None
    unidad: dict

    def periodo(self, variante: Variante, columna: int) -> Periodo:
        """El período de la columna como lo lee `leer`."""
        return _columna(variante, self.encabezados, self.cierre, columna)[0]


def _procedencia(tabla: Tabla, celda: Celda) -> Procedencia:
    """Página de la fila y caja de la celda; sin caja de celda, la del fragmento de la tabla en esa página."""
    pagina = tabla.paginas_por_fila[celda.fila]
    return Procedencia(pagina=pagina, bloque_ref=tabla.bloque_ref,
                       bbox=celda.bbox or dict(tabla.procedencia).get(pagina))


def _datos(fila: tuple[Celda, ...], ubicada: Ubicada, estado: _Estado, variante: Variante,
           lectura: Lectura) -> None:
    """Un registro crudo por celda de valor de una fila reconocida; un literal ausente va a `ausentes`."""
    rotulo, reconocido = fila[0].texto, variante.reconocer(fila[0].texto)
    unidad_fila = unidad(variante, rotulo, estado.unidad)
    lectura.encontradas.add(reconocido.metric)
    for celda in fila[1:]:
        literal, encabezado = celda.texto.strip(), estado.encabezados.get(celda.columna, "")
        if not literal or celda.texto == rotulo:
            lectura.descartadas += 1
        elif parse_value(literal).missing:
            lectura.ausentes.append(Nulo(campo=f"metrics.{reconocido.metric}", periodo=encabezado,
                                         fragmento=fragmento((fila,)), bloque_ref=ubicada.tabla.bloque_ref,
                                         pagina=ubicada.tabla.paginas_por_fila[celda.fila]))
        else:
            leido, reconocido_, convencion = _columna(variante, estado.encabezados, estado.cierre,
                                                      celda.columna)
            lectura.celdas.append(CeldaLeida(
                metric=reconocido.metric, alias=reconocido.alias, coincidencia=reconocido.coincidencia,
                tabla=ubicada.titulo, rotulo=rotulo, encabezado=encabezado, literal=literal,
                numeros_en_celda=contar_numeros(literal), periodo=leido,
                periodo_reconocido=reconocido_,
                periodo_por_convencion=convencion,
                escala=unidad_fila.get("escala"), moneda=unidad_fila.get("moneda"),
                base=unidad_fila.get("base"),
                procedencia=_procedencia(ubicada.tabla, celda)))


def _periodos(fila: tuple[Celda, ...], estado: _Estado) -> None:
    """Suma los textos de una fila de período al encabezado de cada columna (o empieza uno nuevo)."""
    if not estado.en_periodos:
        estado.encabezados = {}
    for celda in fila[1:]:
        if celda.texto.strip() and celda.texto != fila[0].texto:
            previo = estado.encabezados.get(celda.columna)
            estado.encabezados[celda.columna] = f"{previo} {celda.texto}" if previo else celda.texto
    estado.en_periodos, estado.fila_periodos = True, fila[0].fila


def _paso(fila: tuple[Celda, ...], estado: _Estado, variante: Variante) -> bool:
    """Avanza el estado con una fila según su clase; `True` si es una fila de datos."""
    rotulo = fila[0].texto
    estado.cierre = _cierre(variante, rotulo, estado.cierre)
    valores = [c.texto for c in fila[1:] if c.texto.strip() and c.texto != rotulo]
    if not valores:
        estado.unidad, estado.en_periodos = unidad(variante, rotulo, estado.unidad), False
    elif variante.reconocer(rotulo):
        estado.en_periodos = False
        return True
    elif any(_componentes(variante, texto) for texto in valores):
        estado.unidad = unidad(variante, rotulo, estado.unidad)
        _periodos(fila, estado)
    else:
        estado.en_periodos = False
    return False


def _filas(ubicada: Ubicada, variante: Variante, estado: _Estado):
    """Las filas de la tabla en orden, con el estado ya avanzado por cada una; `True` si es de datos. Donde
    empieza una parte unida, rige lo que declara su contexto."""
    cortes = dict(ubicada.cortes)
    for numero, fila in enumerate(ubicada.tabla.filas):
        if numero in cortes:
            estado.unidad = unidad(variante, cortes[numero], estado.unidad)
            estado.cierre, estado.en_periodos = _cierre(variante, cortes[numero], estado.cierre), False
        yield fila, _paso(fila, estado, variante)


def leer(ubicada: Ubicada, variante: Variante) -> Lectura:
    """Lee una tabla ubicada con las reglas de la variante."""
    estado = _Estado(unidad(variante, ubicada.contexto, {}), _cierre(variante, ubicada.contexto, None))
    lectura = Lectura()
    for fila, de_datos in _filas(ubicada, variante, estado):
        if de_datos:
            _datos(fila, ubicada, estado, variante, lectura)
    return lectura


def vigentes(ubicada: Ubicada, variante: Variante) -> list[Vigente]:
    """Lo que rige en cada fila de la tabla, recorrida como en `leer`: la validación y la confianza miran la
    columna de un valor con el encabezado de su bloque, no con el último de la tabla."""
    estado = _Estado(unidad(variante, ubicada.contexto, {}), _cierre(variante, ubicada.contexto, None))
    return [Vigente(dict(estado.encabezados), estado.fila_periodos, estado.cierre,
                    unidad(variante, fila[0].texto, estado.unidad))
            for fila, _ in _filas(ubicada, variante, estado)]
