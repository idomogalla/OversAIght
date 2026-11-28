-- Esquema complementario de revisión humana (HITL), sin claves foráneas hacia `informe`.
-- Sobrevive al reproceso de `oversaight extraer` y `oversaight cargar --run`.

CREATE TABLE IF NOT EXISTS revision_humana (
    id                INTEGER PRIMARY KEY,
    doc_id            TEXT NOT NULL,
    clave             TEXT NOT NULL,
    tipo_dato         TEXT NOT NULL CHECK (tipo_dato IN ('informe', 'metrica', 'nota', 'factor')),
    accion            TEXT NOT NULL CHECK (accion IN ('confirmar', 'corregir', 'no_esta', 'resolver_duplicado')),
    campos_corregidos TEXT,
    snapshot_extraido TEXT NOT NULL,
    senales_vistas    TEXT NOT NULL DEFAULT '[]',
    revisor           TEXT NOT NULL,
    revisado_en       TEXT NOT NULL,
    duracion_seg      INTEGER CHECK (duracion_seg IS NULL OR duracion_seg >= 0),
    notas             TEXT,
    CHECK ((accion IN ('corregir', 'resolver_duplicado')) = (campos_corregidos IS NOT NULL))
) STRICT;

CREATE INDEX IF NOT EXISTS revision_humana_dato ON revision_humana (doc_id, clave, id);

CREATE TRIGGER IF NOT EXISTS revision_humana_sin_update BEFORE UPDATE ON revision_humana
BEGIN SELECT RAISE(ABORT, 'revision_humana es solo de alta: registrá una nueva revisión'); END;

CREATE TRIGGER IF NOT EXISTS revision_humana_sin_delete BEFORE DELETE ON revision_humana
BEGIN SELECT RAISE(ABORT, 'revision_humana es solo de alta: registrá una nueva revisión'); END;

CREATE VIEW IF NOT EXISTS v_ultima_revision_humana AS
SELECT r.* FROM revision_humana r
WHERE r.id = (SELECT MAX(id) FROM revision_humana x WHERE x.doc_id = r.doc_id AND x.clave = r.clave);

CREATE VIEW IF NOT EXISTS v_hitl_informe AS
SELECT i.doc_id,
       i.sha256,
       i.cuit,
       COALESCE(rh.campos_corregidos ->> '$.cuit', i.cuit) AS cuit_efectivo,
       i.calificadora,
       i.tipo,
       i.nombre_impreso,
       COALESCE(rh.campos_corregidos ->> '$.nombre_impreso', e.nombre, i.nombre_impreso) AS nombre_efectivo,
       i.fecha_publicacion,
       COALESCE(rh.campos_corregidos ->> '$.fecha_publicacion', i.fecha_publicacion) AS fecha_efectiva,
       i.fecha_impresa,
       i.incorporado_en,
       i.estado,
       i.senales,
       i.run_id,
       i.config_hash,
       i.schema_version,
       COALESCE(rh.accion, d.decision) AS accion_humana,
       COALESCE(rh.revisor, d.revisor) AS revisor,
       COALESCE(rh.revisado_en, d.revisado_en) AS revisado_en,
       CASE
           WHEN COALESCE(rh.accion, d.decision) = 'no_esta' THEN 'excluido'
           WHEN i.estado = 'aprobado' THEN 'aprobado'
           WHEN COALESCE(rh.accion, d.decision) IN ('confirmar', 'corregir')
                AND COALESCE(rh.campos_corregidos ->> '$.fecha_publicacion', i.fecha_publicacion) IS NOT NULL
                AND COALESCE(rh.campos_corregidos ->> '$.cuit', i.cuit) IS NOT NULL
                AND NOT (
                    rh.campos_corregidos ->> '$.cuit' IS NULL
                    AND EXISTS (SELECT 1 FROM json_each(i.senales) WHERE value IN ('sin_cuit', 'cuit_invalido'))
                )
           THEN CASE COALESCE(rh.accion, d.decision) WHEN 'corregir' THEN 'corregido' ELSE 'confirmado' END
           ELSE 'pendiente'
       END AS estado_efectivo,
       (
           COALESCE(rh.campos_corregidos ->> '$.fecha_publicacion', i.fecha_publicacion) IS NOT NULL
           AND COALESCE(rh.campos_corregidos ->> '$.cuit', i.cuit) IS NOT NULL
           AND COALESCE(rh.accion, d.decision, '') != 'no_esta'
           AND (
               i.estado = 'aprobado'
               OR COALESCE(rh.accion, d.decision) IN ('confirmar', 'corregir')
           )
           AND NOT (
               i.estado = 'pendiente'
               AND rh.campos_corregidos ->> '$.cuit' IS NULL
               AND EXISTS (SELECT 1 FROM json_each(i.senales) WHERE value IN ('sin_cuit', 'cuit_invalido'))
           )
       ) AS vigente,
       CASE
           WHEN rh.id IS NOT NULL THEN (
               (rh.snapshot_extraido ->> '$.cuit') IS NOT i.cuit
               OR (rh.snapshot_extraido ->> '$.fecha_publicacion') IS NOT i.fecha_publicacion
               OR (rh.snapshot_extraido ->> '$.fecha_impresa') IS NOT i.fecha_impresa
               OR (rh.snapshot_extraido ->> '$.nombre_impreso') IS NOT i.nombre_impreso
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT i.fecha_publicacion)
           ELSE 0
       END AS conflicto
FROM informe i
LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = i.doc_id AND rh.clave = 'informe'
LEFT JOIN v_ultima_decision d ON d.doc_id = i.doc_id AND d.clave = 'informe'
LEFT JOIN emisor e ON e.cuit = COALESCE(rh.campos_corregidos ->> '$.cuit', i.cuit);

CREATE VIEW IF NOT EXISTS v_hitl_hecho_vigente AS
SELECT h.doc_id,
       h.clave,
       h.concepto,
       h.etiqueta_original,
       COALESCE(rh.campos_corregidos ->> '$.valor_literal', h.valor_literal) AS valor_literal,
       COALESCE(rh.campos_corregidos ->> '$.valor', d.valor_corregido, h.valor) AS valor,
       h.tipo,
       COALESCE(rh.campos_corregidos ->> '$.moneda', h.moneda) AS moneda,
       COALESCE(rh.campos_corregidos ->> '$.escala', h.escala) AS escala,
       COALESCE(rh.campos_corregidos ->> '$.base_monetaria', h.base_monetaria) AS base_monetaria,
       COALESCE(rh.campos_corregidos ->> '$.periodo_original', h.periodo_original) AS periodo_original,
       COALESCE(rh.campos_corregidos ->> '$.fecha_cierre', h.fecha_cierre) AS fecha_cierre,
       COALESCE(CAST(rh.campos_corregidos ->> '$.meses' AS INTEGER), h.meses) AS meses,
       COALESCE(rh.campos_corregidos ->> '$.tipo_periodo', h.tipo_periodo) AS tipo_periodo,
       h.anualizado,
       h.origen,
       h.pagina,
       h.cita,
       h.bloque_ref,
       CASE COALESCE(rh.accion, d.decision)
           WHEN 'corregir' THEN 'corregido'
           WHEN 'confirmar' THEN 'confirmado'
           ELSE h.estado_revision
       END AS estado_revision,
       CASE WHEN COALESCE(rh.accion, d.decision) = 'corregir' THEN 'humano' ELSE h.metodo_extraccion END AS metodo_extraccion,
       CASE
           WHEN rh.id IS NOT NULL THEN (
               (rh.snapshot_extraido ->> '$.valor') IS NOT h.valor
               OR (rh.snapshot_extraido ->> '$.escala') IS NOT h.escala
               OR (rh.snapshot_extraido ->> '$.moneda') IS NOT h.moneda
               OR (rh.snapshot_extraido ->> '$.fecha_cierre') IS NOT h.fecha_cierre
               OR (rh.snapshot_extraido ->> '$.meses') IS NOT h.meses
               OR (rh.snapshot_extraido ->> '$.tipo_periodo') IS NOT h.tipo_periodo
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT h.valor)
           ELSE 0
       END AS conflicto
FROM hecho h
LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = h.doc_id AND rh.clave = h.clave
LEFT JOIN v_ultima_decision d ON d.doc_id = h.doc_id AND d.clave = h.clave
WHERE COALESCE(rh.accion, d.decision, '') != 'no_esta'
UNION ALL
SELECT p.doc_id,
       p.clave,
       p.dato ->> '$.metric',
       p.dato ->> '$.label_original',
       COALESCE(rh.campos_corregidos ->> '$.valor_literal', p.dato ->> '$.value_raw'),
       COALESCE(rh.campos_corregidos ->> '$.valor', d.valor_corregido, p.dato ->> '$.value'),
       p.dato ->> '$.kind',
       COALESCE(rh.campos_corregidos ->> '$.moneda', p.dato ->> '$.currency'),
       COALESCE(rh.campos_corregidos ->> '$.escala', p.dato ->> '$.scale'),
       COALESCE(rh.campos_corregidos ->> '$.base_monetaria', p.dato ->> '$.currency_basis'),
       COALESCE(rh.campos_corregidos ->> '$.periodo_original', p.dato ->> '$.period_raw'),
       COALESCE(rh.campos_corregidos ->> '$.fecha_cierre', p.dato ->> '$.period_end'),
       COALESCE(CAST(rh.campos_corregidos ->> '$.meses' AS INTEGER), CAST(p.dato ->> '$.period_months' AS INTEGER)),
       COALESCE(rh.campos_corregidos ->> '$.tipo_periodo', p.dato ->> '$.period_type'),
       CAST(p.dato ->> '$.anualizado' AS INTEGER),
       p.dato ->> '$.origin',
       p.pagina,
       p.dato ->> '$.evidence[0].quote',
       p.bloque_ref,
       CASE COALESCE(rh.accion, d.decision)
           WHEN 'corregir' THEN 'corregido'
           WHEN 'confirmar' THEN 'confirmado'
           ELSE COALESCE(p.dato ->> '$.revision.estado', 'automatico')
       END,
       CASE WHEN COALESCE(rh.accion, d.decision) = 'corregir' THEN 'humano' ELSE p.metodo_extraccion END,
       CASE
           WHEN rh.id IS NOT NULL THEN (
               (rh.snapshot_extraido ->> '$.valor') IS NOT (p.dato ->> '$.value')
               OR (rh.snapshot_extraido ->> '$.escala') IS NOT (p.dato ->> '$.scale')
               OR (rh.snapshot_extraido ->> '$.moneda') IS NOT (p.dato ->> '$.currency')
               OR (rh.snapshot_extraido ->> '$.fecha_cierre') IS NOT (p.dato ->> '$.period_end')
               OR (rh.snapshot_extraido ->> '$.meses') IS NOT CAST(p.dato ->> '$.period_months' AS INTEGER)
               OR (rh.snapshot_extraido ->> '$.tipo_periodo') IS NOT (p.dato ->> '$.period_type')
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT (p.dato ->> '$.value'))
           ELSE 0
       END
FROM pendiente p
JOIN v_hitl_informe i ON i.doc_id = p.doc_id
LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato = 'metrica'
  AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
  AND COALESCE(rh.accion, d.decision, '') != 'no_esta'
  AND (
      COALESCE(rh.accion, d.decision) IN ('confirmar', 'corregir')
      OR (i.vigente = 1 AND COALESCE(p.dato ->> '$.revision.estado', 'automatico') != 'pendiente')
  )
UNION ALL
SELECT p.doc_id,
       p.clave,
       p.dato ->> '$.metric',
       p.dato ->> '$.label_original',
       COALESCE(rh.campos_corregidos ->> '$.valor_literal', p.dato ->> '$.value_raw'),
       COALESCE(rh.campos_corregidos ->> '$.valor', p.dato ->> '$.value'),
       p.dato ->> '$.kind',
       COALESCE(rh.campos_corregidos ->> '$.moneda', p.dato ->> '$.currency'),
       COALESCE(rh.campos_corregidos ->> '$.escala', p.dato ->> '$.scale'),
       COALESCE(rh.campos_corregidos ->> '$.base_monetaria', p.dato ->> '$.currency_basis'),
       COALESCE(rh.campos_corregidos ->> '$.periodo_original', p.dato ->> '$.period_raw'),
       COALESCE(rh.campos_corregidos ->> '$.fecha_cierre', p.dato ->> '$.period_end'),
       COALESCE(CAST(rh.campos_corregidos ->> '$.meses' AS INTEGER), CAST(p.dato ->> '$.period_months' AS INTEGER)),
       COALESCE(rh.campos_corregidos ->> '$.tipo_periodo', p.dato ->> '$.period_type'),
       CAST(p.dato ->> '$.anualizado' AS INTEGER),
       p.dato ->> '$.origin',
       p.pagina,
       p.dato ->> '$.evidence[0].quote',
       p.bloque_ref,
       'corregido',
       'humano',
       (
           json(rh.snapshot_extraido -> '$.candidatos') IS NOT (
               SELECT json_group_array(json(elem) ORDER BY elem)
               FROM (
                   SELECT json_array(
                       px.dato ->> '$.value',
                       px.dato ->> '$.value_raw',
                       px.dato ->> '$.scale',
                       px.dato ->> '$.kind'
                   ) AS elem
                   FROM pendiente px
                   WHERE px.doc_id = p.doc_id AND px.clave = p.clave
               )
           )
       )
FROM (
    SELECT doc_id, clave, MIN(id) AS primer_id
    FROM pendiente
    WHERE tipo_dato = 'metrica'
      AND EXISTS (SELECT 1 FROM json_each(senales) WHERE value = 'clave_repetida')
    GROUP BY doc_id, clave
) rep
JOIN pendiente p ON p.id = rep.primer_id
JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
WHERE rh.accion = 'resolver_duplicado';

CREATE VIEW IF NOT EXISTS v_hitl_nota_vigente AS
SELECT n.doc_id,
       n.clave,
       COALESCE(rh.campos_corregidos ->> '$.instrumento', n.instrumento) AS instrumento,
       COALESCE(rh.campos_corregidos ->> '$.tipo_instrumento', n.tipo_instrumento) AS tipo_instrumento,
       COALESCE(rh.campos_corregidos ->> '$.alcance_moneda', n.alcance_moneda) AS alcance_moneda,
       COALESCE(rh.campos_corregidos ->> '$.nota', d.valor_corregido, n.nota) AS nota,
       COALESCE(rh.campos_corregidos ->> '$.perspectiva', n.perspectiva) AS perspectiva,
       COALESCE(rh.campos_corregidos ->> '$.rating_watch', n.rating_watch) AS rating_watch,
       COALESCE(rh.campos_corregidos ->> '$.accion', n.accion) AS accion,
       n.nota_anterior,
       n.perspectiva_anterior,
       n.pagina,
       n.cita,
       n.bloque_ref,
       CASE COALESCE(rh.accion, d.decision)
           WHEN 'corregir' THEN 'corregido'
           WHEN 'confirmar' THEN 'confirmado'
           ELSE n.estado_revision
       END AS estado_revision,
       CASE WHEN COALESCE(rh.accion, d.decision) = 'corregir' THEN 'humano' ELSE n.metodo_extraccion END AS metodo_extraccion,
       CASE
           WHEN rh.id IS NOT NULL THEN (
               (rh.snapshot_extraido ->> '$.nota') IS NOT n.nota
               OR (rh.snapshot_extraido ->> '$.instrumento') IS NOT n.instrumento
               OR (rh.snapshot_extraido ->> '$.tipo_instrumento') IS NOT n.tipo_instrumento
               OR (rh.snapshot_extraido ->> '$.alcance_moneda') IS NOT n.alcance_moneda
               OR (rh.snapshot_extraido ->> '$.perspectiva') IS NOT n.perspectiva
               OR (rh.snapshot_extraido ->> '$.accion') IS NOT n.accion
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT n.nota)
           ELSE 0
       END AS conflicto
FROM nota n
LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = n.doc_id AND rh.clave = n.clave
LEFT JOIN v_ultima_decision d ON d.doc_id = n.doc_id AND d.clave = n.clave
WHERE COALESCE(rh.accion, d.decision, '') != 'no_esta'
UNION ALL
SELECT p.doc_id,
       p.clave,
       COALESCE(rh.campos_corregidos ->> '$.instrumento', p.dato ->> '$.instrument'),
       COALESCE(rh.campos_corregidos ->> '$.tipo_instrumento', p.dato ->> '$.instrument_type'),
       COALESCE(rh.campos_corregidos ->> '$.alcance_moneda', p.dato ->> '$.currency_scope'),
       COALESCE(rh.campos_corregidos ->> '$.nota', d.valor_corregido, p.dato ->> '$.rating'),
       COALESCE(rh.campos_corregidos ->> '$.perspectiva', p.dato ->> '$.outlook'),
       COALESCE(rh.campos_corregidos ->> '$.rating_watch', p.dato ->> '$.rating_watch'),
       COALESCE(rh.campos_corregidos ->> '$.accion', p.dato ->> '$.action'),
       p.dato ->> '$.previous_rating',
       p.dato ->> '$.previous_outlook',
       p.pagina,
       p.dato ->> '$.evidence[0].quote',
       p.bloque_ref,
       CASE COALESCE(rh.accion, d.decision)
           WHEN 'corregir' THEN 'corregido'
           WHEN 'confirmar' THEN 'confirmado'
           ELSE COALESCE(p.dato ->> '$.revision.estado', 'automatico')
       END,
       CASE WHEN COALESCE(rh.accion, d.decision) = 'corregir' THEN 'humano' ELSE p.metodo_extraccion END,
       CASE
           WHEN rh.id IS NOT NULL THEN (
               (rh.snapshot_extraido ->> '$.nota') IS NOT (p.dato ->> '$.rating')
               OR (rh.snapshot_extraido ->> '$.instrumento') IS NOT (p.dato ->> '$.instrument')
               OR (rh.snapshot_extraido ->> '$.tipo_instrumento') IS NOT (p.dato ->> '$.instrument_type')
               OR (rh.snapshot_extraido ->> '$.alcance_moneda') IS NOT (p.dato ->> '$.currency_scope')
               OR (rh.snapshot_extraido ->> '$.perspectiva') IS NOT (p.dato ->> '$.outlook')
               OR (rh.snapshot_extraido ->> '$.accion') IS NOT (p.dato ->> '$.action')
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT (p.dato ->> '$.rating'))
           ELSE 0
       END
FROM pendiente p
JOIN v_hitl_informe i ON i.doc_id = p.doc_id
LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato = 'nota'
  AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
  AND COALESCE(rh.accion, d.decision, '') != 'no_esta'
  AND (
      COALESCE(rh.accion, d.decision) IN ('confirmar', 'corregir')
      OR (i.vigente = 1 AND COALESCE(p.dato ->> '$.revision.estado', 'automatico') != 'pendiente')
  )
UNION ALL
SELECT p.doc_id,
       p.clave,
       COALESCE(rh.campos_corregidos ->> '$.instrumento', p.dato ->> '$.instrument'),
       COALESCE(rh.campos_corregidos ->> '$.tipo_instrumento', p.dato ->> '$.instrument_type'),
       COALESCE(rh.campos_corregidos ->> '$.alcance_moneda', p.dato ->> '$.currency_scope'),
       COALESCE(rh.campos_corregidos ->> '$.nota', p.dato ->> '$.rating'),
       COALESCE(rh.campos_corregidos ->> '$.perspectiva', p.dato ->> '$.outlook'),
       COALESCE(rh.campos_corregidos ->> '$.rating_watch', p.dato ->> '$.rating_watch'),
       COALESCE(rh.campos_corregidos ->> '$.accion', p.dato ->> '$.action'),
       p.dato ->> '$.previous_rating',
       p.dato ->> '$.previous_outlook',
       p.pagina,
       p.dato ->> '$.evidence[0].quote',
       p.bloque_ref,
       'corregido',
       'humano',
       (
           json(rh.snapshot_extraido -> '$.candidatos') IS NOT (
               SELECT json_group_array(json(elem) ORDER BY elem)
               FROM (
                   SELECT json_array(
                       px.dato ->> '$.rating',
                       px.dato ->> '$.outlook',
                       px.dato ->> '$.rating_watch',
                       px.dato ->> '$.action'
                   ) AS elem
                   FROM pendiente px
                   WHERE px.doc_id = p.doc_id AND px.clave = p.clave
               )
           )
       )
FROM (
    SELECT doc_id, clave, MIN(id) AS primer_id
    FROM pendiente
    WHERE tipo_dato = 'nota'
      AND EXISTS (SELECT 1 FROM json_each(senales) WHERE value = 'clave_repetida')
    GROUP BY doc_id, clave
) rep
JOIN pendiente p ON p.id = rep.primer_id
JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
WHERE rh.accion = 'resolver_duplicado';

CREATE VIEW IF NOT EXISTS v_hitl_factor_vigente AS
SELECT f.doc_id,
       f.clave,
       COALESCE(rh.campos_corregidos ->> '$.tipo', f.tipo) AS tipo,
       COALESCE(rh.campos_corregidos ->> '$.categoria', f.categoria) AS categoria,
       COALESCE(rh.campos_corregidos ->> '$.polaridad', f.polaridad) AS polaridad,
       COALESCE(rh.campos_corregidos ->> '$.enunciado', f.enunciado) AS enunciado,
       f.origen,
       f.pagina,
       f.cita,
       f.bloque_ref,
       CASE COALESCE(rh.accion, d.decision)
           WHEN 'corregir' THEN 'corregido'
           WHEN 'confirmar' THEN 'confirmado'
           ELSE f.estado_revision
       END AS estado_revision,
       CASE WHEN COALESCE(rh.accion, d.decision) = 'corregir' THEN 'humano' ELSE f.metodo_extraccion END AS metodo_extraccion,
       CASE
           WHEN rh.id IS NOT NULL THEN (
               (rh.snapshot_extraido ->> '$.polaridad') IS NOT f.polaridad
               OR (rh.snapshot_extraido ->> '$.enunciado') IS NOT f.enunciado
           )
           ELSE 0
       END AS conflicto
FROM factor f
LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = f.doc_id AND rh.clave = f.clave
LEFT JOIN v_ultima_decision d ON d.doc_id = f.doc_id AND d.clave = f.clave
WHERE COALESCE(rh.accion, d.decision, '') != 'no_esta'
UNION ALL
SELECT p.doc_id,
       p.clave,
       COALESCE(rh.campos_corregidos ->> '$.tipo', p.dato ->> '$.kind'),
       COALESCE(rh.campos_corregidos ->> '$.categoria', p.dato ->> '$.category'),
       COALESCE(rh.campos_corregidos ->> '$.polaridad', p.dato ->> '$.polarity'),
       COALESCE(rh.campos_corregidos ->> '$.enunciado', p.dato ->> '$.statement'),
       p.dato ->> '$.origin',
       p.pagina,
       p.dato ->> '$.evidence[0].quote',
       p.bloque_ref,
       CASE COALESCE(rh.accion, d.decision)
           WHEN 'corregir' THEN 'corregido'
           WHEN 'confirmar' THEN 'confirmado'
           ELSE COALESCE(p.dato ->> '$.revision.estado', 'automatico')
       END,
       CASE WHEN COALESCE(rh.accion, d.decision) = 'corregir' THEN 'humano' ELSE p.metodo_extraccion END,
       CASE
           WHEN rh.id IS NOT NULL THEN (
               (rh.snapshot_extraido ->> '$.polaridad') IS NOT (p.dato ->> '$.polarity')
               OR (rh.snapshot_extraido ->> '$.enunciado') IS NOT (p.dato ->> '$.statement')
           )
           ELSE 0
       END
FROM pendiente p
JOIN v_hitl_informe i ON i.doc_id = p.doc_id
LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato = 'factor'
  AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
  AND COALESCE(rh.accion, d.decision, '') != 'no_esta'
  AND (
      COALESCE(rh.accion, d.decision) IN ('confirmar', 'corregir')
      OR (i.vigente = 1 AND COALESCE(p.dato ->> '$.revision.estado', 'automatico') != 'pendiente')
  );

CREATE VIEW IF NOT EXISTS v_hitl_pendiente_base AS
SELECT p.id, p.doc_id, p.clave, p.tipo_dato, p.ruta, p.dato, p.senales,
       p.metodo_extraccion, p.pagina, p.bloque_ref, p.run_id,
       i.cuit_efectivo AS cuit, i.nombre_efectivo AS emisor, i.calificadora,
       i.fecha_efectiva AS fecha_publicacion, i.estado_efectivo AS estado_informe,
       i.vigente AS informe_vigente, i.config_hash,
       rh.accion AS accion_humana, rh.campos_corregidos, rh.revisor, rh.revisado_en,
       d.decision AS decision_legado,
       EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida') AS es_rep,
       CASE
           WHEN rh.id IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
           THEN ((p.tipo_dato = 'metrica' AND (
                   (rh.snapshot_extraido ->> '$.valor') IS NOT (p.dato ->> '$.value')
                   OR (rh.snapshot_extraido ->> '$.escala') IS NOT (p.dato ->> '$.scale')
                   OR (rh.snapshot_extraido ->> '$.fecha_cierre') IS NOT (p.dato ->> '$.period_end')))
               OR (p.tipo_dato = 'nota' AND (
                   (rh.snapshot_extraido ->> '$.nota') IS NOT (p.dato ->> '$.rating')
                   OR (rh.snapshot_extraido ->> '$.instrumento') IS NOT (p.dato ->> '$.instrument'))))
           WHEN d.id IS NOT NULL THEN (
               (p.tipo_dato = 'metrica' AND d.valor_extraido IS NOT (p.dato ->> '$.value'))
               OR (p.tipo_dato = 'nota' AND d.valor_extraido IS NOT (p.dato ->> '$.rating')))
           ELSE 0
       END AS conflicto
FROM pendiente p
JOIN v_hitl_informe i ON i.doc_id = p.doc_id
LEFT JOIN v_ultima_revision_humana rh ON rh.doc_id = p.doc_id AND rh.clave = p.clave
LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato != 'informe';
