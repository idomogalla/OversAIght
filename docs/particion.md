# Particiones del catálogo de informes

La columna `catalogo.split` de la base SQLite asigna cada informe a un grupo. Se decidió el 2026-11-28 para
iterar el extractor sin medirlo contra lo mismo que se ajusta.

| `split` | Grupo | Qué tiene | Para qué |
|---|---|---|---|
| `dev` | Desarrollo | Informes anteriores al corte de los emisores asignados a desarrollo | Ajustar reglas y prompts. Sus PDF, artefactos y extracciones se miran libremente |
| `test` | Benchmark | 10 emisores del ground truth, en todos sus informes anteriores al 2026-05-01 | `oversaight evaluar` en cada spec |
| `holdout` | Holdout | Los 39 informes sorteados de la lista de abajo | Una sola medición, al cerrar el proyecto |
| `produccion` | Operación | Los demás informes desde el corte y los de emisores nuevos sin partición previa | Revisión y monitoreo |

- **Desarrollo y benchmark se separan por emisor:** los informes de un emisor se parecen mucho entre sí (la misma
  tabla, los mismos rótulos), así que un emisor está entero de un solo lado.
- **El holdout se separa por tiempo:** mide si el sistema aguanta lo que viene después (formatos nuevos) y, en los
  emisores nuevos, si generaliza a emisores que no vio.
- `oversaight descargar` aplica la regla: desde el 2026-05-01 asigna `produccion`. Antes del corte conserva el grupo de
  desarrollo o benchmark del emisor y asigna `produccion` a un emisor nuevo.

**Benchmark (10 emisores):** Asociación de Cooperativas Argentinas, Cresud, Energías Renovables Las Lomas, Fiplasto,
Holcim, IRSA, Molinos Agro, MSU Energy, San Miguel y SPI Energy. Tienen 46 de los informes anotados (31 FIX y
15 Moody's), alrededor del 38 % de las celdas, las notas, los factores y los eventos y de cada año. Cuatro de
ellos no se usaron para ajustar las reglas de D01. Los otros 16 emisores anotados (74 informes) son de desarrollo,
con Camuzzi, Mercado Pago y Aluar. Sus filas están también en el ground truth del sistema
(`data/sistema/ground_truth/`), que es el que lee `evaluar`.

## Reglas de uso

- La base de producción contiene todos los informes. En la web del servidor, la pestaña Producción muestra
  el historial completo sin distinguir el holdout, y Testing lo oculta. En la PC, todas las pestañas lo ocultan. La CLI toma `OVERSAIGHT_ENTORNO`. En desarrollo, la revisión, el monitoreo, el router y
  la vigilancia ocultan los 39, y `monitorear` tampoco corre sobre el benchmark (`test`): solo sobre `dev` y
  `produccion`. Ingesta y extracción recorren las cuatro particiones en ambos entornos.
- El agente ajusta reglas y prompts solo con `dev`. El holdout se mide una sola vez al cierre, a pedido de
  la persona. Quien anota los 39 evita sus revisiones y alertas en producción hasta terminar la anotación
  de cero desde el PDF.
- **El prompt del completado con LLM se ajusta solo con `dev`.** El piloto son unos 250 informes de `dev`: los
  anotados más los sorteados con semilla fija entre los de FIX y Moody's, solo con los metadatos del catálogo. Se
  mide con `evaluar --split dev`; del benchmark, solo el número.
- **Del benchmark se mira solo el número** que da `evaluar`. No se abren sus PDF ni sus extracciones para ajustar,
  tampoco los informes sin anotar de esos 10 emisores. Si un error hay que entenderlo, se busca el mismo caso en
  desarrollo.
- Una diferencia de pocos puntos en el benchmark puede ser azar (son 10 emisores): sirve para ver tendencias. La
  cifra final es la del holdout.

## Pendiente: anotar el holdout

Hay que anotar los 39 informes de la lista antes de cerrar el proyecto. Se sortearon con semilla fija entre los
informes de FIX y Moody's desde el 2026-05-01, solo con los metadatos del catálogo (sin abrir los PDF): uno por
emisor; 13 de emisores con ground truth (7 del benchmark y 6 de desarrollo), 16 de otros emisores conocidos y 10
de emisores nuevos; 23 FIX y 16 Moody's. Quedaron afuera Mercado Pago, Profertil y
VMOS, que se miraron al depurar la descarga.

- Se anotan **de cero, desde el PDF**, con la guía del ground truth
  ([`GUIA_GROUND_TRUTH.md`](../backend/experimentos/GUIA_GROUND_TRUTH.md)): sin partir de la salida del sistema ni de
  un LLM.
- Van en el mismo formato pero en otra carpeta, `data/holdout/ground_truth/`, para que experimentos no la lea.
- Si un informe no se puede anotar (ilegible, sin calificación), se reemplaza por otro del mismo grupo y
  calificadora, y se anota el cambio acá.

| # | `doc_id` | Emisor | Calificadora | Fecha | Tipo de emisor |
|---|---|---|---|---|---|
| 1 | `30715118773-MOLAGRO-FIX-20260505` | Molinos Agro S.A. | FIX | 2026-05-05 | conocido (benchmark) |
| 2 | `30525322749-IRSA-FIX-20260506` | IRSA Inversiones y Representaciones S.A. | FIX | 2026-05-06 | conocido (benchmark) |
| 3 | `30714378402-MSU-FIX-20260508` | MSU ENERGY S.A. | FIX | 2026-05-08 | conocido (benchmark) |
| 4 | `30501111127-HOLCIM-ML-20260728` | Holcim (Argentina) S.A. | Moody's | 2026-07-28 | conocido (benchmark) |
| 5 | `30511190238-SANMIGUEL-FIX-20260806` | S.A. San Miguel A.G.I.C.I. y F. | FIX | 2026-08-06 | conocido (benchmark) |
| 6 | `30500120882-ACA-ML-20260904` | Asociación de Cooperativas Argentinas Coop. Ltda. | Moody's | 2026-09-04 | conocido (benchmark) |
| 7 | `30502112259-FIPLASTO-ML-20261102` | Fiplasto S.A. | Moody's | 2026-11-02 | conocido (benchmark) |
| 8 | `30714128309-YPFEE-FIX-20260506` | YPF ENERGÍA ELÉCTRICA S.A. | FIX | 2026-05-06 | conocido (desarrollo) |
| 9 | `30714814229-PAESA-FIX-20260508` | TANGO ENERGY ARGENTINA S.A. | FIX | 2026-05-08 | conocido (desarrollo) |
| 10 | `30500235566-AESA-FIX-20260526` | Angel Estrada y Cia. | FIX | 2026-05-26 | conocido (desarrollo) |
| 11 | `30501062150-CEL-ML-20260609` | Celulosa Argentina | Moody's | 2026-06-09 | conocido (desarrollo) |
| 12 | `30522780606-ALUAR-FIX-20260624` | Aluar Aluminio Argentino | FIX | 2026-06-24 | conocido (desarrollo) |
| 13 | `30999027489-EPEC-ML-20260819` | EMPRESA PROVINCIAL DE ENERGIA DE CORDOBA SOCIEDAD ANONIMA UNIPERSONAL | Moody's | 2026-08-19 | conocido (desarrollo) |
| 14 | `30587480359-CONSULTATIO-FIX-20260504` | Consultatio Sa | FIX | 2026-05-04 | conocido |
| 15 | `30699542454-DISTRIBUIDORA-FIX-20260505` | Emp. Distribuidora de Electricidad de Mendoza S.A. | FIX | 2026-05-05 | conocido |
| 16 | `30619780635-PROMEDN-ML-20260507` | Promedón S.A. | Moody's | 2026-05-07 | conocido |
| 17 | `30642555274-GEOPARK-FIX-20260507` | GeoPark Argentina SA | FIX | 2026-05-07 | conocido |
| 18 | `30709346268-CROWN-FIX-20260508` | CROWN POINT ENERGIA S.A. | FIX | 2026-05-08 | conocido |
| 19 | `30640285431-INVERSORA-FIX-20260617` | Inversora Juramento S.A. | FIX | 2026-06-17 | conocido |
| 20 | `30690076043-SION-ML-20260713` | SION S.A. | Moody's | 2026-07-13 | conocido |
| 21 | `30658531332-AGROEMPRESA-ML-20260722` | Agroempresa Colón S.A. | Moody's | 2026-07-22 | conocido |
| 22 | `30621181838-DISAL-FIX-20260723` | DISAL S.A. | FIX | 2026-07-23 | conocido |
| 23 | `30622317784-MILICIC-FIX-20260730` | Milicic S.A. | FIX | 2026-07-30 | conocido |
| 24 | `30525346389-MORIXE-FIX-20260804` | Morixe Hnos S.A. | FIX | 2026-08-04 | conocido |
| 25 | `30659151185-HIJOS-FIX-20260806` | HIJOS DE SALVADOR MUÑOZ S.A. | FIX | 2026-08-06 | conocido |
| 26 | `30690633635-EMPRESADISTRIBUIDORA-FIX-20260807` | Empresa Distribuidora de Electricidad de Salta S.A | FIX | 2026-08-07 | conocido |
| 27 | `30578036071-MIRGOR-ML-20260904` | Mirgor | Moody's | 2026-09-04 | conocido |
| 28 | `33650305499-CENTRAL-ML-20261002` | Central Puerto | Moody's | 2026-10-02 | conocido |
| 29 | `30696170580-AEROPUERTOS-ML-20261119` | Aeropuertos Argentina 2000 S.A. | Moody's | 2026-11-19 | conocido |
| 30 | `30500530851-LOMA-FIX-20260504` | Loma Negra  CIASA | FIX | 2026-05-04 | nuevo |
| 31 | `30604456475-LOS-FIX-20260504` | LOS GROBO AGROPECUARIA S.A. | FIX | 2026-05-04 | nuevo |
| 32 | `30501152826-LABORATORIOS-FIX-20260529` | LABORATORIOS RICHMOND SOCIEDAD ANONIMA, COMERCIAL, | FIX | 2026-05-29 | nuevo |
| 33 | `30501250305-LEDESMA-FIX-20260603` | Ledesma S.A. | FIX | 2026-06-03 | nuevo |
| 34 | `33516294189-IEB-ML-20260729` | IEB CONSTRUCCIONES S.A. | Moody's | 2026-07-29 | nuevo |
| 35 | `30692138747-FARMCITY-ML-20260805` | FARMCITY SA | Moody's | 2026-08-05 | nuevo |
| 36 | `30711566771-LIPSA-ML-20260807` | Lipsa SRL | Moody's | 2026-08-07 | nuevo |
| 37 | `30714322938-CNH-FIX-20260807` | CNH INDUSTRIAL CAPITAL ARGENTINA S.A. | FIX | 2026-08-07 | nuevo |
| 38 | `30655992193-CENTRAL-ML-20260909` | CENTRAL DOCK SUD SOCIEDAD ANONIMA | Moody's | 2026-09-09 | nuevo |
| 39 | `33669088499-PRODEMAN-ML-20261125` | Prodeman S.A. | Moody's | 2026-11-25 | nuevo |
