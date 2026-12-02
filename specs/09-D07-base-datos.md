# D07 · Base de datos: hechos y texto para la consulta

- **Archivos:**
  - `backend/src/oversaight/base/`: conexión, esquema y escritura y lectura de hechos;
  - migraciones versionadas;
  - un `compose` para el entorno dev con PostgreSQL y pgvector;
  - `Dockerfile` (etapa `dev`, si hace falta);
  - `pyproject.toml` (driver con cota);
  - `.github/workflows/ci.yml` (si los tests usan un servicio);
  - tests unitarios y de funcionamiento;
  - `ARCHITECTURE.md`, `SPECS.md`, `README.md` (cómo levantar la base) y `AGENTS.md` (comando).
- **Depende de:** D01 (contrato), D02 y D03 (señales, puntaje y decisión por dato).
- **Va después de:** 08e-D0n.
- **Aviso:** no borrar este archivo hasta que pase entera la Verificación y su fila de `specs/CHANGELOG.md` diga
  `cerrada`.

> **Aviso de D07b (2026-11-26):** cada fragmento lleva una categoría de sección (`config/sistema/secciones.yaml`, tabla
> en `SPECS.md`, «Categorías de sección»), y `base.leer.buscar` saltea el texto fijo (`metodologia_glosario` y
> `administrativo`) si no se le pide una categoría. En FIX, la categoría `calificaciones` (17,3 % del texto) es casi
> todo el anexo del dictamen, que trae las definiciones de las notas («La Perspectiva de una calificación indica…»,
> «A1(arg): indica una muy sólida capacidad de pago…»), y la búsqueda no lo saltea. Antes de indexar con embeddings,
> decidir si esas definiciones se separan con una regla aparte (por ejemplo, a `metodologia_glosario`) para que no
> tapen los resultados.

> **Aviso de D07a (2026-11-26): hecho y por revisar.** La persona decidió **SQLite, no PostgreSQL**, y adelantó una
> parte de esta spec en D07a (fila 03b de `specs/CHANGELOG.md`). Al retomarla, reescribir Archivos, Cambios, criterios y
> Verificación para SQLite: sin compose, sin servicio en el CI, sin `docker compose up` ni marca de base.
> - **Ya hecho:**
>   - el archivo único (`OVERSAIGHT_BASE` o `artifacts/base/oversaight.sqlite`);
>   - migraciones `.sql` con `user_version`, en `backend/src/oversaight/base/migraciones/`;
>   - tablas `informe`, `emisor`, `hecho`, `nota` y `factor` (registro final), `pendiente` y `decision`
>     (staging) y `fragmento` más `fragmento_fts` (FTS5);
>   - vistas `v_hecho_vigente`, `v_nota_vigente` y `v_historial_notas`;
>   - decimales en `TEXT`, que se devuelven como `Decimal` (en lugar de `NUMERIC`);
>   - lectura `mode=ro` + `query_only` (en lugar del rol);
>   - escritura de un informe en una transacción;
>   - lectura por emisor y fecha de corte;
>   - carga automática desde `extraer` y `oversaight cargar --run`.
> - **Decisiones respondidas allí:**
>   - 1: el emisor es el CUIT del catálogo, y la fecha impresa vale si coincide con la del `doc_id`; si no, la del
>     `doc_id` con `fecha_no_coincide`, y el informe va a staging;
>   - 2: SQL propio;
>   - 3: SQLite en `tmp_path`;
>   - 5: no hay servidor;
>   - 6: se reemplaza la extracción y se conservan las decisiones humanas, con `conflicto` si cambió el valor;
>   - 7: lo pendiente va a `pendiente`;
>   - 8: no se migra.
> - **Queda acá:**
>   - embeddings con sqlite-vec y búsqueda híbrida con RRF (decisiones 4 y 11: verificar la versión vigente de
>     sqlite-vec y su carga en Windows);
>   - decisiones del router (después de D03) y alertas (D12);
>   - descarte de las páginas de descargo legal, si D07b (03c) no lo resuelve; la categoría normalizada de sección
>     pasó a D07b;
>   - decisiones 9 y 10;
>   - la referencia a Rule 17g-7, que no aparece en `assets/` (verificarla).
> - **Revisar según lo que cambie D06:** el reparto entre registro final y `pendiente` lo decide el router
>   de D03 (`router.decidir`, desde `base/escribir.py`), con `motivo`, `grupo` y `version` en `pendiente` y en
>   `decision` (migración `0011`); las columnas de confianza de D02 están en la `0010`. D05 (2026-12-02) sumó las
>   filas `null` en `pendiente` (`ruta` `null:<campo>`) y la `0013`: lo pendiente se aprueba solo con una decisión
>   humana, y la de la `calculadora` (derivados) no es etiqueta. D05b (2026-12-02) sumó `ronda` (`0014`): solo
>   `ronda = 1` entra a lo vigente.

*Aviso de D01b (2026-11-30):* lo del LLM ya está en la base: tabla `propuesta_llm` (migración 0008), de solo alta y sin clave foránea a `informe`, con la clave del pedido, la huella, la versión, la marca, los datos, las lecturas crudas, tokens y costo. `extraer` y `cargar` la reaplican sin llamar al LLM. Esta spec no la crea otra vez; si cambia cómo se reemplaza un informe, tiene que conservar esa reaplicación (criterio 16 de D01b).

*Aviso de D02 (2026-12-01):* las columnas de confianza de `pendiente` van en la migración `0010` (no en la `0004`
de arriba). **Decisión nueva de la persona, para la decisión 6 (reproceso):** hoy reextraer borra el informe y lo
escribe de nuevo (`base.escribir.guardar_filas`, en la transacción del principal), y solo sobreviven `decision` y `propuesta_llm`. Si el EBITDA pasa de
67.363 a 67.363.141, no queda en la base que antes era otro valor ni qué corrida lo cambió (solo en `runs/`, que
no llega al servidor). Se pide:
- reemplazar solo lo que cambió;
- que cada cambio deje historia (dato, valor de antes y de después, corrida, fecha y motivo), **también en el
  registro final** (`hecho`, `nota`, `factor`), no solo en `pendiente`;
- que las señales de confianza cuenten como parte de lo que cambió.

Para qué: trazar métricas históricas de cómo evoluciona el sistema según quién cerró cada dato (las reglas, el
LLM o una persona). En un buen sistema, la persona revisa poco y nada. Lo consume 10b · D13. Cambia el criterio 8.

*Aviso de D0j (2026-11-29):* las alertas del monitoreo ya tienen tablas en la base SQLite (`monitoreo` y `monitoreo_causa`, migración 7, spec 03l). Esta spec no las crea otra vez.

## Objetivo

Una sola base PostgreSQL donde vive el **registro final**. Va antes que staging (D05) y que la revisión (D06), para que
lo aprobado se escriba una sola vez y en su lugar definitivo.
- **Hechos**, al estilo XBRL: concepto, entidad, período (cierre, meses y tipo), unidad o moneda, escala y la fuente
  (informe, página, cita, `bloque_ref`). Los valores van en `NUMERIC`, nunca en `REAL`.
- **Notas** con su historia por instrumento. Como referencia sirve la taxonomía XBRL que la SEC de Estados Unidos
  publica para las historias de calificaciones (Rule 17g-7): cada acción de calificación es una fila con fecha,
  instrumento, nota y acción.
- **Alertas**, con su evidencia (las escribe D12).
- **Fragmentos:** el texto narrativo de Docling con metadatos (emisor, calificadora, fecha, sección, página) en
  pgvector, más `tsvector` para lo léxico. La búsqueda híbrida se hace en SQL.
- **Fechas:** cuatro fechas distintas: publicación, cierre del período, incorporación al sistema y revisión.
  `NULL` no es cero.
- **Seguridad:** SQL siempre parametrizado, y una conexión de solo lectura para todo lo que consulta.

Resultado esperado a primera vista:
- la base se levanta con un comando en el entorno dev;
- un informe procesado escribe sus datos aprobados como hechos y sus fragmentos;
- una lectura por emisor y fecha de corte devuelve solo lo publicado antes de esa fecha.

## Revisión previa

Qué consultar en experimentos: `store.py`. Tiene SQLite con `report`, `extraction_run`, `rating_obs`, `metric_obs`,
`factor_obs` y `alert`, los decimales como TEXT y `status` como texto libre. No guarda `revision`,
`metodo_extraccion` ni `anualizado`, y no tiene cómo registrar una revisión.

Sección del diseño: 6.2. Decisiones de la persona:
1. **Identidad y tiempo.** Las usan D11, D12 y D09, pero se fijan acá porque definen el esquema:
   - de dónde sale la fecha de publicación de un informe: la validada por el sistema, el catálogo o el nombre de
     archivo, nunca el LLM sin validar. Un informe sin fecha no entra a las series;
   - la clave del emisor: el CUIT del nombre de archivo o el nombre normalizado, y qué pasa si los dos no coinciden.
     *Aviso de D01 (2026-11-26):* el `doc_id` del catálogo ya es `CUIT-EMISOR-CAL-AAAAMMDD`, con el CUIT del
     nombre del PDF (`cuit_fecha_nombre.pdf`), y la tabla `catalogo` tiene la columna `cuit`.
2. **Migraciones:** SQL versionado propio o una herramienta. Se elige la más simple que deje la historia del
   esquema.
3. **Tests sin servidor.** El CI hoy no tiene base. Opciones:
   - servicio de PostgreSQL en el CI y tests marcados que se saltean sin servidor en local;
   - solo tests de funcionamiento contra el compose, que corre la persona.

   Ningún test simula la base para hacer pasar una consulta.
4. **Embeddings.** Hay que elegir el modelo (local o por API) y resolver el uso de red. La imagen de producción hoy
   corre sin red, así que un embedding por API cambia esa regla. Los tests usan un embedder falso determinístico
   (el mismo texto da el mismo vector), declarado acá.
5. **Base en producción:** dónde corre PostgreSQL fuera del entorno dev y cómo la alcanza la imagen de producción
   (que hoy corre «sin red»).
6. **Reproceso:** al volver a procesar un informe ya escrito, ¿se reemplaza, se versiona o se rechaza? ¿Sobreviven
   las correcciones humanas?
7. **Estado de cada dato en la base.** ¿Aprobado, pendiente y bloqueado en la misma tabla con su estado, o el
   registro final solo con lo aprobado y lo demás en staging (D05)? Esto define D05.
   *Respondida (2026-11-26):* el registro final guarda solo lo aprobado; lo demás espera en staging (D05).
8. **Datos de experimentos:** ¿se migra el SQLite de experimentos? Por defecto no: el sistema arranca vacío.
9. **Período como figura (aviso de D01, 2026-11-26).** El contrato del sistema 0.2 trae `period_raw` («2T 2022»,
   «2022») y deja opcionales cierre, meses y tipo: un hecho puede no tener cierre hasta que lo complete el agente
   o una persona. ¿El cierre es condición para aprobarlo y pasarlo al registro final? La entrada es
   `runs/<run_id>/observaciones.csv` (y `predictions/`).
10. **Tipo de período sin proyección ni estimado (aviso de D01).** El tipo del contrato (fiscal_year, interim,
    ltm) no puede marcar una proyección. No apareció en los 126; si aparece en el corpus grande, ¿cambio de
    contrato antes del esquema?
11. **Versiones:** verificar en la documentación vigente las versiones de pgvector (búsqueda iterativa desde la
   0.8.0) y del driver, y fijar sus cotas.

Riesgos a tener en cuenta:
- con filtros muy selectivos, HNSW puede devolver pocos resultados (hay que medirlo con datos propios);
- `pg_search` (BM25) entra solo si `tsvector` no alcanza;
- para miles de informes no hace falta una base vectorial aparte.

## Cambios

1. Servicio de PostgreSQL con pgvector en el `compose` del entorno dev. La conexión se lee del entorno.
2. Esquema inicial por migración: informes, hechos, notas, factores, fragmentos, decisiones del router y alertas,
   con las cuatro fechas.
3. Escritura: un informe con sus datos y decisiones, en una transacción.
4. Lectura de solo lectura por emisor, calificadora y fecha de corte, filtrando por fecha de publicación.
5. Comando para levantar la base y aplicar las migraciones.

## Criterios de aceptación

1. El esquema declara `NUMERIC` para los valores, y el módulo devuelve el `Decimal` exacto que recibió (por
   ejemplo, `101978.5`).
2. Desde una base vacía, la carga inicial del catálogo y las migraciones llevan al esquema vigente.
   Volver a ejecutar las migraciones sobre esa base conserva los datos.
3. La búsqueda híbrida (`tsvector` + pgvector con el embedder falso) devuelve primero el fragmento que coincide
   por texto y por vector, filtrado por emisor y fecha.
4. Toda consulta usa parámetros. Un test con un emisor que contiene comillas no altera la consulta.
5. La conexión de lectura no puede escribir: un `INSERT` por esa conexión falla.
6. La lectura a una fecha de corte no devuelve datos publicados después de esa fecha.
7. Un informe que falla a mitad de la escritura no deja datos parciales.
8. Reprocesar un informe ya escrito da el resultado decidido (reemplazo, versión o rechazo), sin perder las
   correcciones humanas si se decidió conservarlas.
9. Funcionamiento: procesar la fixture y escribirla, y la lectura devuelve hechos y fragmentos con su fuente.

## Verificación

El agente corre:
```powershell
uv run ruff check
uv run pytest -q
```
La persona corre (levanta el servicio):
```powershell
docker compose up -d
uv run pytest -q -m <marca de base>
```
Revisión independiente con subagentes (checklist de `specs/README.md`), con foco en SQL parametrizado, rol de solo
lectura y claves fuera de logs.

## Fuera de alcance

- La capa de consulta y el validador de SQL generado (D09).
- Staging (D05).
- Migrar los datos de experimentos.
