-- Staging: lo que no está aprobado espera acá a un agente o a una persona; las decisiones nunca se borran.
-- `pendiente` se reemplaza con el informe (cascada); `decision` no tiene clave foránea: sobrevive al
-- reproceso y se liga al dato por `doc_id` y la clave natural (base/claves.py).

CREATE TABLE pendiente (
    id                INTEGER PRIMARY KEY,
    doc_id            TEXT NOT NULL REFERENCES informe (doc_id) ON DELETE CASCADE,
    clave             TEXT NOT NULL,
    tipo_dato         TEXT NOT NULL CHECK (tipo_dato IN ('informe', 'metrica', 'nota', 'factor')),
    ruta              TEXT NOT NULL,              -- dónde está en la extracción: metrics[3], ratings[0], report
    dato              TEXT NOT NULL,              -- JSON: el objeto del contrato tal como salió
    senales           TEXT NOT NULL,              -- JSON: lista de señales
    metodo_extraccion TEXT CHECK (metodo_extraccion IN ('regla', 'llm', 'humano')),
    pagina            INTEGER,
    bloque_ref        TEXT,
    run_id            TEXT NOT NULL
) STRICT;

CREATE INDEX pendiente_dato ON pendiente (doc_id, clave);

CREATE TABLE decision (
    id             INTEGER PRIMARY KEY,
    doc_id         TEXT NOT NULL,
    clave          TEXT NOT NULL,
    decision       TEXT NOT NULL CHECK (decision IN ('confirmar', 'corregir', 'no_esta')),
    valor_corregido TEXT,                         -- solo con `corregir`
    valor_extraido TEXT,                          -- el valor que vio el revisor: si cambia al reprocesar, hay conflicto
    revisor        TEXT NOT NULL,
    revisado_en    TEXT NOT NULL,
    notas          TEXT,
    CHECK ((decision = 'corregir') = (valor_corregido IS NOT NULL))
) STRICT;

CREATE INDEX decision_dato ON decision (doc_id, clave, id);

CREATE TRIGGER decision_sin_update BEFORE UPDATE ON decision
BEGIN SELECT RAISE(ABORT, 'decision es solo de alta: se agrega una decisión nueva'); END;

CREATE TRIGGER decision_sin_delete BEFORE DELETE ON decision
BEGIN SELECT RAISE(ABORT, 'decision es solo de alta: se agrega una decisión nueva'); END;

-- La última decisión de cada dato.
CREATE VIEW v_ultima_decision AS
SELECT d.* FROM decision d
WHERE d.id = (SELECT MAX(id) FROM decision x WHERE x.doc_id = d.doc_id AND x.clave = d.clave);

-- Informes vigentes: aprobados, o pendientes que una persona confirmó.
CREATE VIEW v_informe_vigente AS
SELECT i.* FROM informe i
LEFT JOIN v_ultima_decision d ON d.doc_id = i.doc_id AND d.clave = 'informe'
WHERE i.fecha_publicacion IS NOT NULL
  AND (i.estado = 'aprobado' OR d.decision = 'confirmar');

-- Métricas vigentes: las aprobadas, más las pendientes confirmadas o corregidas; sin las `no_esta`.
-- `valor` es el corregido si lo hay; `conflicto` = 1 si el valor extraído ya no es el que vio el revisor.
-- Una decisión sobre una clave repetida (dos datos distintos con la misma clave) no aplica: no se sabe a cuál.
CREATE VIEW v_hecho_vigente AS
SELECT h.doc_id, h.clave, h.concepto, h.etiqueta_original, h.valor_literal,
       COALESCE(d.valor_corregido, h.valor) AS valor, h.tipo, h.moneda, h.escala, h.base_monetaria,
       h.periodo_original, h.fecha_cierre, h.meses, h.tipo_periodo, h.pagina, h.cita, h.bloque_ref,
       CASE d.decision WHEN 'corregir' THEN 'corregido' WHEN 'confirmar' THEN 'confirmado'
            ELSE h.estado_revision END AS estado_revision,
       CASE WHEN d.id IS NULL THEN h.metodo_extraccion WHEN d.decision = 'corregir' THEN 'humano'
            ELSE h.metodo_extraccion END AS metodo_extraccion,
       (d.id IS NOT NULL AND d.valor_extraido IS NOT h.valor) AS conflicto
FROM hecho h
LEFT JOIN v_ultima_decision d ON d.doc_id = h.doc_id AND d.clave = h.clave
WHERE d.decision IS NOT 'no_esta'
UNION ALL
SELECT p.doc_id, p.clave, p.dato ->> '$.metric', p.dato ->> '$.label_original', p.dato ->> '$.value_raw',
       COALESCE(d.valor_corregido, p.dato ->> '$.value'), p.dato ->> '$.kind', p.dato ->> '$.currency',
       p.dato ->> '$.scale', p.dato ->> '$.currency_basis', p.dato ->> '$.period_raw',
       p.dato ->> '$.period_end', p.dato ->> '$.period_months', p.dato ->> '$.period_type', p.pagina,
       p.dato ->> '$.evidence[0].quote', p.bloque_ref,
       CASE d.decision WHEN 'corregir' THEN 'corregido' ELSE 'confirmado' END,
       CASE d.decision WHEN 'corregir' THEN 'humano' ELSE p.metodo_extraccion END,
       d.valor_extraido IS NOT (p.dato ->> '$.value')
FROM pendiente p
JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato = 'metrica' AND d.decision IN ('confirmar', 'corregir')
  AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida');

-- Notas vigentes, con la misma regla.
CREATE VIEW v_nota_vigente AS
SELECT n.doc_id, n.clave, n.instrumento, n.tipo_instrumento, n.alcance_moneda,
       COALESCE(d.valor_corregido, n.nota) AS nota, n.perspectiva, n.rating_watch, n.accion, n.nota_anterior,
       n.pagina, n.cita, n.bloque_ref,
       CASE d.decision WHEN 'corregir' THEN 'corregido' WHEN 'confirmar' THEN 'confirmado'
            ELSE n.estado_revision END AS estado_revision,
       (d.id IS NOT NULL AND d.valor_extraido IS NOT n.nota) AS conflicto
FROM nota n
LEFT JOIN v_ultima_decision d ON d.doc_id = n.doc_id AND d.clave = n.clave
WHERE d.decision IS NOT 'no_esta'
UNION ALL
SELECT p.doc_id, p.clave, p.dato ->> '$.instrument', p.dato ->> '$.instrument_type',
       p.dato ->> '$.currency_scope', COALESCE(d.valor_corregido, p.dato ->> '$.rating'),
       p.dato ->> '$.outlook', p.dato ->> '$.rating_watch', p.dato ->> '$.action',
       p.dato ->> '$.previous_rating', p.pagina, p.dato ->> '$.evidence[0].quote', p.bloque_ref,
       CASE d.decision WHEN 'corregir' THEN 'corregido' ELSE 'confirmado' END,
       d.valor_extraido IS NOT (p.dato ->> '$.rating')
FROM pendiente p
JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato = 'nota' AND d.decision IN ('confirmar', 'corregir')
  AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida');

PRAGMA user_version = 2;
