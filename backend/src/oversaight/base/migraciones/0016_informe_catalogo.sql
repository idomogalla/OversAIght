-- migrar apaga las claves foraneas antes de la transaccion y comprueba las referencias al final.

DROP VIEW v_factor_vigente;
DROP VIEW v_nota_vigente;
DROP VIEW v_hecho_vigente;
DROP VIEW v_pendiente_estado;
DROP VIEW v_informe_vigente;
DROP VIEW v_informe_estado;
DROP VIEW v_historial_notas;

DROP INDEX informe_emisor_fecha;

CREATE TABLE informe_nuevo (
    doc_id            TEXT PRIMARY KEY REFERENCES catalogo (doc_id),
    sha256            TEXT NOT NULL UNIQUE,
    cuit              TEXT REFERENCES emisor (cuit),
    calificadora      TEXT,
    tipo              TEXT,
    nombre_impreso    TEXT,
    fecha_publicacion TEXT,                       -- validada: la impresa si coincide con el doc_id, si no la del doc_id
    fecha_impresa     TEXT,                       -- la que leyeron las reglas
    incorporado_en    TEXT NOT NULL,              -- cuándo entró a la base
    estado            TEXT NOT NULL CHECK (estado IN ('aprobado', 'pendiente')),
    senales           TEXT NOT NULL DEFAULT '[]', -- JSON: por qué el informe quedó pendiente
    run_id            TEXT NOT NULL,
    config_hash       TEXT NOT NULL,
    schema_version    TEXT
) STRICT;

INSERT INTO informe_nuevo SELECT * FROM informe;
DROP TABLE informe;
ALTER TABLE informe_nuevo RENAME TO informe;

CREATE INDEX informe_emisor_fecha ON informe (cuit, fecha_publicacion);

CREATE VIEW v_historial_notas AS
SELECT i.cuit, i.calificadora, i.fecha_publicacion, n.instrumento, n.tipo_instrumento, n.alcance_moneda,
       n.nota, n.perspectiva, n.rating_watch, n.accion, n.nota_anterior, n.doc_id
FROM nota n JOIN informe i USING (doc_id)
WHERE i.estado = 'aprobado';

CREATE VIEW v_informe_estado AS
SELECT i.doc_id,
       i.sha256,
       i.cuit,
       COALESCE(d.campos_corregidos ->> '$.cuit', i.cuit) AS cuit_efectivo,
       i.calificadora,
       i.tipo,
       COALESCE(d.campos_corregidos ->> '$.tipo_informe', i.tipo) AS tipo_efectivo,
       i.nombre_impreso,
       COALESCE(d.campos_corregidos ->> '$.nombre_impreso', e.nombre, i.nombre_impreso) AS nombre_efectivo,
       i.fecha_publicacion,
       COALESCE(d.campos_corregidos ->> '$.fecha_publicacion', i.fecha_publicacion) AS fecha_efectiva,
       i.fecha_impresa,
       i.incorporado_en,
       i.estado,
       i.senales,
       i.run_id,
       i.config_hash,
       i.schema_version,
       d.decision AS accion_humana,
       d.revisor,
       d.revisado_en,
       (SELECT COALESCE(SUM(dx.duracion_seg), 0) FROM decision dx
        WHERE dx.doc_id = i.doc_id AND dx.ronda = 1) AS duracion_total_seg,
       CASE
           WHEN d.decision = 'no_esta' THEN 'excluido'
           WHEN d.decision IN ('confirmar', 'corregir')
                AND COALESCE(d.campos_corregidos ->> '$.fecha_publicacion', i.fecha_publicacion) IS NOT NULL
                AND COALESCE(d.campos_corregidos ->> '$.cuit', i.cuit) IS NOT NULL
                AND NOT (
                    i.estado = 'pendiente'
                    AND d.campos_corregidos ->> '$.cuit' IS NULL
                    AND EXISTS (SELECT 1 FROM json_each(i.senales) WHERE value IN ('sin_cuit', 'cuit_invalido'))
                )
           THEN CASE d.decision WHEN 'corregir' THEN 'corregido' ELSE 'confirmado' END
           WHEN i.estado = 'aprobado' THEN 'aprobado'
           ELSE 'pendiente'
       END AS estado_efectivo,
       (
           COALESCE(d.campos_corregidos ->> '$.fecha_publicacion', i.fecha_publicacion) IS NOT NULL
           AND COALESCE(d.campos_corregidos ->> '$.cuit', i.cuit) IS NOT NULL
           AND COALESCE(d.decision, '') != 'no_esta'
           AND (i.estado = 'aprobado' OR d.decision IN ('confirmar', 'corregir'))
           AND NOT (
               i.estado = 'pendiente'
               AND d.campos_corregidos ->> '$.cuit' IS NULL
               AND EXISTS (SELECT 1 FROM json_each(i.senales) WHERE value IN ('sin_cuit', 'cuit_invalido'))
           )
       ) AS vigente,
       CASE
           WHEN d.id IS NOT NULL AND d.snapshot_extraido IS NOT NULL THEN (
               (d.snapshot_extraido ->> '$.cuit') IS NOT i.cuit
               OR (d.snapshot_extraido ->> '$.fecha_publicacion') IS NOT i.fecha_publicacion
               OR (d.snapshot_extraido ->> '$.fecha_impresa') IS NOT i.fecha_impresa
               OR (d.snapshot_extraido ->> '$.nombre_impreso') IS NOT i.nombre_impreso
               OR (d.snapshot_extraido ->> '$.tipo') IS NOT i.tipo
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT i.fecha_publicacion)
           ELSE 0
       END AS conflicto
FROM informe i
LEFT JOIN v_ultima_decision d ON d.doc_id = i.doc_id AND d.clave = 'informe'
LEFT JOIN emisor e ON e.cuit = COALESCE(d.campos_corregidos ->> '$.cuit', i.cuit);

CREATE VIEW v_informe_vigente AS
SELECT i.doc_id,
       i.sha256,
       v.cuit_efectivo AS cuit,
       i.calificadora,
       v.tipo_efectivo AS tipo,
       COALESCE(d.campos_corregidos ->> '$.nombre_impreso', i.nombre_impreso) AS nombre_impreso,
       v.fecha_efectiva AS fecha_publicacion,
       i.fecha_impresa,
       i.incorporado_en,
       i.estado,
       i.senales,
       i.run_id,
       i.config_hash,
       i.schema_version
FROM informe i
JOIN v_informe_estado v USING (doc_id)
LEFT JOIN v_ultima_decision d ON d.doc_id = i.doc_id AND d.clave = 'informe'
WHERE v.vigente = 1;

CREATE VIEW v_pendiente_estado AS
SELECT p.id, p.doc_id, p.clave, p.tipo_dato, p.ruta, p.dato, p.senales,
       p.metodo_extraccion, p.pagina, p.bloque_ref, p.run_id,
       p.confianza, p.cerrado_candidato, p.puntaje,
       p.motivo, p.grupo, p.version,
       i.cuit_efectivo AS cuit, i.nombre_efectivo AS emisor, i.calificadora,
       i.fecha_efectiva AS fecha_publicacion, i.estado_efectivo AS estado_informe,
       i.vigente AS informe_vigente, i.config_hash,
       CASE WHEN EXISTS (SELECT 1 FROM decision h WHERE h.doc_id = p.doc_id AND h.clave = p.clave
                         AND h.ronda = 1 AND h.revisor != 'calculadora') THEN d.decision END AS accion_humana,
       d.campos_corregidos, d.revisor, d.revisado_en,
       EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida') AS es_rep,
       CASE
           WHEN d.id IS NOT NULL
                AND d.snapshot_extraido IS NOT NULL
                AND EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
           THEN (
               json(d.snapshot_extraido -> '$.candidatos') IS NOT (
                   SELECT json_group_array(json(elem) ORDER BY elem)
                   FROM (
                       SELECT CASE p.tipo_dato
                           WHEN 'metrica' THEN json_array(px.dato ->> '$.value', px.dato ->> '$.value_raw',
                                                          px.dato ->> '$.scale', px.dato ->> '$.kind')
                           WHEN 'nota' THEN json_array(px.dato ->> '$.rating', px.dato ->> '$.outlook',
                                                       px.dato ->> '$.rating_watch', px.dato ->> '$.action')
                           ELSE json_array(px.dato ->> '$.polarity', px.dato ->> '$.statement')
                       END AS elem
                       FROM pendiente px
                       WHERE px.doc_id = p.doc_id AND px.clave = p.clave
                   )
               )
           )
           WHEN d.id IS NOT NULL AND d.snapshot_extraido IS NOT NULL THEN (
               (p.tipo_dato = 'metrica' AND (
                   (d.snapshot_extraido ->> '$.valor') IS NOT (p.dato ->> '$.value')
                   OR (d.snapshot_extraido ->> '$.escala') IS NOT (p.dato ->> '$.scale')
                   OR (d.snapshot_extraido ->> '$.moneda') IS NOT (p.dato ->> '$.currency')
                   OR (d.snapshot_extraido ->> '$.fecha_cierre') IS NOT (p.dato ->> '$.period_end')
                   OR (d.snapshot_extraido ->> '$.meses') IS NOT CAST(p.dato ->> '$.period_months' AS INTEGER)
                   OR (d.snapshot_extraido ->> '$.tipo_periodo') IS NOT (p.dato ->> '$.period_type')))
               OR (p.tipo_dato = 'nota' AND (
                   (d.snapshot_extraido ->> '$.nota') IS NOT (p.dato ->> '$.rating')
                   OR (d.snapshot_extraido ->> '$.instrumento') IS NOT (p.dato ->> '$.instrument')
                   OR (d.snapshot_extraido ->> '$.tipo_instrumento') IS NOT (p.dato ->> '$.instrument_type')
                   OR (d.snapshot_extraido ->> '$.alcance_moneda') IS NOT (p.dato ->> '$.currency_scope')
                   OR (d.snapshot_extraido ->> '$.perspectiva') IS NOT (p.dato ->> '$.outlook')
                   OR (d.snapshot_extraido ->> '$.accion') IS NOT (p.dato ->> '$.action')))
               OR (p.tipo_dato = 'factor' AND (
                   (d.snapshot_extraido ->> '$.tipo') IS NOT (p.dato ->> '$.kind')
                   OR (d.snapshot_extraido ->> '$.categoria') IS NOT (p.dato ->> '$.category')
                   OR (d.snapshot_extraido ->> '$.polaridad') IS NOT (p.dato ->> '$.polarity')
                   OR (d.snapshot_extraido ->> '$.enunciado') IS NOT (p.dato ->> '$.statement'))))
           WHEN d.id IS NOT NULL THEN (
               (p.tipo_dato = 'metrica' AND d.valor_extraido IS NOT (p.dato ->> '$.value'))
               OR (p.tipo_dato = 'nota' AND d.valor_extraido IS NOT (p.dato ->> '$.rating')))
           ELSE 0
       END AS conflicto
FROM pendiente p
JOIN v_informe_estado i ON i.doc_id = p.doc_id
LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato != 'informe';

CREATE VIEW v_hecho_vigente AS
SELECT h.doc_id,
       h.clave,
       h.concepto,
       h.etiqueta_original,
       COALESCE(d.campos_corregidos ->> '$.valor_literal', h.valor_literal) AS valor_literal,
       COALESCE(d.campos_corregidos ->> '$.valor', d.valor_corregido, h.valor) AS valor,
       h.tipo,
       COALESCE(d.campos_corregidos ->> '$.moneda', h.moneda) AS moneda,
       COALESCE(d.campos_corregidos ->> '$.escala', h.escala) AS escala,
       COALESCE(d.campos_corregidos ->> '$.base_monetaria', h.base_monetaria) AS base_monetaria,
       COALESCE(d.campos_corregidos ->> '$.periodo_original', h.periodo_original) AS periodo_original,
       COALESCE(d.campos_corregidos ->> '$.fecha_cierre', h.fecha_cierre) AS fecha_cierre,
       COALESCE(CAST(d.campos_corregidos ->> '$.meses' AS INTEGER), h.meses) AS meses,
       COALESCE(d.campos_corregidos ->> '$.tipo_periodo', h.tipo_periodo) AS tipo_periodo,
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), h.pagina) AS pagina,
       COALESCE(d.campos_corregidos ->> '$.cita', h.cita) AS cita,
       h.bloque_ref,
       CASE
           WHEN d.revisor = 'calculadora' THEN COALESCE(d.campos_corregidos ->> '$.estado_revision', h.estado_revision)
           WHEN d.decision IN ('corregir', 'resolver_duplicado') THEN 'corregido'
           WHEN d.decision = 'confirmar' THEN 'confirmado'
           ELSE h.estado_revision
       END AS estado_revision,
       CASE
           WHEN d.revisor = 'calculadora' THEN h.metodo_extraccion
           WHEN d.decision IN ('corregir', 'resolver_duplicado') THEN 'humano'
           WHEN d.decision = 'confirmar' AND (d.campos_corregidos IS NOT NULL OR d.valor_corregido IS NOT NULL)
           THEN 'humano'
           ELSE h.metodo_extraccion
       END AS metodo_extraccion,
       CASE
           WHEN d.id IS NOT NULL AND d.snapshot_extraido IS NOT NULL THEN (
               (d.snapshot_extraido ->> '$.valor') IS NOT h.valor
               OR (d.snapshot_extraido ->> '$.escala') IS NOT h.escala
               OR (d.snapshot_extraido ->> '$.moneda') IS NOT h.moneda
               OR (d.snapshot_extraido ->> '$.fecha_cierre') IS NOT h.fecha_cierre
               OR (d.snapshot_extraido ->> '$.meses') IS NOT h.meses
               OR (d.snapshot_extraido ->> '$.tipo_periodo') IS NOT h.tipo_periodo
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT h.valor)
           ELSE 0
       END AS conflicto
FROM hecho h
LEFT JOIN v_ultima_decision d ON d.doc_id = h.doc_id AND d.clave = h.clave
WHERE d.decision IS NOT 'no_esta'
UNION ALL
SELECT p.doc_id,
       p.clave,
       p.dato ->> '$.metric',
       p.dato ->> '$.label_original',
       COALESCE(d.campos_corregidos ->> '$.valor_literal', p.dato ->> '$.value_raw'),
       COALESCE(d.campos_corregidos ->> '$.valor', d.valor_corregido, p.dato ->> '$.value'),
       p.dato ->> '$.kind',
       COALESCE(d.campos_corregidos ->> '$.moneda', p.dato ->> '$.currency'),
       COALESCE(d.campos_corregidos ->> '$.escala', p.dato ->> '$.scale'),
       COALESCE(d.campos_corregidos ->> '$.base_monetaria', p.dato ->> '$.currency_basis'),
       COALESCE(d.campos_corregidos ->> '$.periodo_original', p.dato ->> '$.period_raw'),
       COALESCE(d.campos_corregidos ->> '$.fecha_cierre', p.dato ->> '$.period_end'),
       COALESCE(CAST(d.campos_corregidos ->> '$.meses' AS INTEGER), CAST(p.dato ->> '$.period_months' AS INTEGER)),
       COALESCE(d.campos_corregidos ->> '$.tipo_periodo', p.dato ->> '$.period_type'),
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), p.pagina),
       COALESCE(d.campos_corregidos ->> '$.cita', p.dato ->> '$.evidence[0].quote'),
       p.bloque_ref,
       CASE
           WHEN d.revisor = 'calculadora' THEN COALESCE(d.campos_corregidos ->> '$.estado_revision', 'automatico')
           WHEN d.decision = 'corregir' THEN 'corregido'
           WHEN d.decision = 'confirmar' THEN 'confirmado'
           ELSE 'automatico'
       END,
       CASE
           WHEN d.revisor = 'calculadora' THEN p.metodo_extraccion
           WHEN d.decision = 'corregir' THEN 'humano'
           WHEN d.decision = 'confirmar' AND (d.campos_corregidos IS NOT NULL OR d.valor_corregido IS NOT NULL)
           THEN 'humano'
           ELSE p.metodo_extraccion
       END,
       CASE
           WHEN d.id IS NOT NULL AND d.snapshot_extraido IS NOT NULL THEN (
               (d.snapshot_extraido ->> '$.valor') IS NOT (p.dato ->> '$.value')
               OR (d.snapshot_extraido ->> '$.escala') IS NOT (p.dato ->> '$.scale')
               OR (d.snapshot_extraido ->> '$.moneda') IS NOT (p.dato ->> '$.currency')
               OR (d.snapshot_extraido ->> '$.fecha_cierre') IS NOT (p.dato ->> '$.period_end')
               OR (d.snapshot_extraido ->> '$.meses') IS NOT CAST(p.dato ->> '$.period_months' AS INTEGER)
               OR (d.snapshot_extraido ->> '$.tipo_periodo') IS NOT (p.dato ->> '$.period_type')
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT (p.dato ->> '$.value'))
           ELSE 0
       END
FROM pendiente p
JOIN v_informe_estado i ON i.doc_id = p.doc_id
LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato = 'metrica'
  AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
  AND d.decision IS NOT 'no_esta'
  AND (
      (d.decision IN ('confirmar', 'corregir')
       AND EXISTS (SELECT 1 FROM decision h WHERE h.doc_id = p.doc_id AND h.clave = p.clave
                   AND h.ronda = 1 AND h.revisor != 'calculadora'))
      OR (
          i.vigente = 1
          AND COALESCE(p.motivo, 'informe_pendiente') = 'informe_pendiente'
          AND COALESCE(p.dato ->> '$.revision.estado', 'automatico') != 'pendiente'
          AND NOT EXISTS (
              SELECT 1 FROM json_each(COALESCE(p.confianza -> '$.incidencias', '[]'))
              WHERE value ->> '$.severidad' IN ('bloquea', 'revision')
          )
      )
  )
UNION ALL
SELECT p.doc_id,
       p.clave,
       p.dato ->> '$.metric',
       p.dato ->> '$.label_original',
       COALESCE(d.campos_corregidos ->> '$.valor_literal', p.dato ->> '$.value_raw'),
       COALESCE(d.campos_corregidos ->> '$.valor', d.valor_corregido, p.dato ->> '$.value'),
       p.dato ->> '$.kind',
       COALESCE(d.campos_corregidos ->> '$.moneda', p.dato ->> '$.currency'),
       COALESCE(d.campos_corregidos ->> '$.escala', p.dato ->> '$.scale'),
       COALESCE(d.campos_corregidos ->> '$.base_monetaria', p.dato ->> '$.currency_basis'),
       COALESCE(d.campos_corregidos ->> '$.periodo_original', p.dato ->> '$.period_raw'),
       COALESCE(d.campos_corregidos ->> '$.fecha_cierre', p.dato ->> '$.period_end'),
       COALESCE(CAST(d.campos_corregidos ->> '$.meses' AS INTEGER), CAST(p.dato ->> '$.period_months' AS INTEGER)),
       COALESCE(d.campos_corregidos ->> '$.tipo_periodo', p.dato ->> '$.period_type'),
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), p.pagina),
       COALESCE(d.campos_corregidos ->> '$.cita', p.dato ->> '$.evidence[0].quote'),
       p.bloque_ref,
       'corregido',
       'humano',
       (
           json(d.snapshot_extraido -> '$.candidatos') IS NOT (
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
JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE d.decision = 'resolver_duplicado';

CREATE VIEW v_nota_vigente AS
SELECT n.doc_id,
       n.clave,
       COALESCE(d.campos_corregidos ->> '$.instrumento', n.instrumento) AS instrumento,
       COALESCE(d.campos_corregidos ->> '$.tipo_instrumento', n.tipo_instrumento) AS tipo_instrumento,
       COALESCE(d.campos_corregidos ->> '$.alcance_moneda', n.alcance_moneda) AS alcance_moneda,
       COALESCE(d.campos_corregidos ->> '$.nota', d.valor_corregido, n.nota) AS nota,
       COALESCE(d.campos_corregidos ->> '$.perspectiva', n.perspectiva) AS perspectiva,
       COALESCE(d.campos_corregidos ->> '$.rating_watch', n.rating_watch) AS rating_watch,
       COALESCE(d.campos_corregidos ->> '$.accion', n.accion) AS accion,
       n.nota_anterior,
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), n.pagina) AS pagina,
       COALESCE(d.campos_corregidos ->> '$.cita', n.cita) AS cita,
       n.bloque_ref,
       CASE
           WHEN d.decision IN ('corregir', 'resolver_duplicado') THEN 'corregido'
           WHEN d.decision = 'confirmar' THEN 'confirmado'
           ELSE n.estado_revision
       END AS estado_revision,
       CASE
           WHEN d.id IS NOT NULL AND d.snapshot_extraido IS NOT NULL THEN (
               (d.snapshot_extraido ->> '$.nota') IS NOT n.nota
               OR (d.snapshot_extraido ->> '$.instrumento') IS NOT n.instrumento
               OR (d.snapshot_extraido ->> '$.tipo_instrumento') IS NOT n.tipo_instrumento
               OR (d.snapshot_extraido ->> '$.alcance_moneda') IS NOT n.alcance_moneda
               OR (d.snapshot_extraido ->> '$.perspectiva') IS NOT n.perspectiva
               OR (d.snapshot_extraido ->> '$.accion') IS NOT n.accion
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT n.nota)
           ELSE 0
       END AS conflicto
FROM nota n
LEFT JOIN v_ultima_decision d ON d.doc_id = n.doc_id AND d.clave = n.clave
WHERE d.decision IS NOT 'no_esta'
UNION ALL
SELECT p.doc_id,
       p.clave,
       COALESCE(d.campos_corregidos ->> '$.instrumento', p.dato ->> '$.instrument'),
       COALESCE(d.campos_corregidos ->> '$.tipo_instrumento', p.dato ->> '$.instrument_type'),
       COALESCE(d.campos_corregidos ->> '$.alcance_moneda', p.dato ->> '$.currency_scope'),
       COALESCE(d.campos_corregidos ->> '$.nota', d.valor_corregido, p.dato ->> '$.rating'),
       COALESCE(d.campos_corregidos ->> '$.perspectiva', p.dato ->> '$.outlook'),
       COALESCE(d.campos_corregidos ->> '$.rating_watch', p.dato ->> '$.rating_watch'),
       COALESCE(d.campos_corregidos ->> '$.accion', p.dato ->> '$.action'),
       p.dato ->> '$.previous_rating',
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), p.pagina),
       COALESCE(d.campos_corregidos ->> '$.cita', p.dato ->> '$.evidence[0].quote'),
       p.bloque_ref,
       CASE d.decision WHEN 'corregir' THEN 'corregido' WHEN 'confirmar' THEN 'confirmado' ELSE 'automatico' END,
       CASE
           WHEN d.id IS NOT NULL AND d.snapshot_extraido IS NOT NULL THEN (
               (d.snapshot_extraido ->> '$.nota') IS NOT (p.dato ->> '$.rating')
               OR (d.snapshot_extraido ->> '$.instrumento') IS NOT (p.dato ->> '$.instrument')
               OR (d.snapshot_extraido ->> '$.tipo_instrumento') IS NOT (p.dato ->> '$.instrument_type')
               OR (d.snapshot_extraido ->> '$.alcance_moneda') IS NOT (p.dato ->> '$.currency_scope')
               OR (d.snapshot_extraido ->> '$.perspectiva') IS NOT (p.dato ->> '$.outlook')
               OR (d.snapshot_extraido ->> '$.accion') IS NOT (p.dato ->> '$.action')
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT (p.dato ->> '$.rating'))
           ELSE 0
       END
FROM pendiente p
JOIN v_informe_estado i ON i.doc_id = p.doc_id
LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato = 'nota'
  AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
  AND d.decision IS NOT 'no_esta'
  AND (
      d.decision IN ('confirmar', 'corregir')
      OR (
          i.vigente = 1
          AND COALESCE(p.motivo, 'informe_pendiente') = 'informe_pendiente'
          AND COALESCE(p.dato ->> '$.revision.estado', 'automatico') != 'pendiente'
          AND NOT EXISTS (
              SELECT 1 FROM json_each(COALESCE(p.confianza -> '$.incidencias', '[]'))
              WHERE value ->> '$.severidad' IN ('bloquea', 'revision')
          )
      )
  )
UNION ALL
SELECT p.doc_id,
       p.clave,
       COALESCE(d.campos_corregidos ->> '$.instrumento', p.dato ->> '$.instrument'),
       COALESCE(d.campos_corregidos ->> '$.tipo_instrumento', p.dato ->> '$.instrument_type'),
       COALESCE(d.campos_corregidos ->> '$.alcance_moneda', p.dato ->> '$.currency_scope'),
       COALESCE(d.campos_corregidos ->> '$.nota', d.valor_corregido, p.dato ->> '$.rating'),
       COALESCE(d.campos_corregidos ->> '$.perspectiva', p.dato ->> '$.outlook'),
       COALESCE(d.campos_corregidos ->> '$.rating_watch', p.dato ->> '$.rating_watch'),
       COALESCE(d.campos_corregidos ->> '$.accion', p.dato ->> '$.action'),
       p.dato ->> '$.previous_rating',
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), p.pagina),
       COALESCE(d.campos_corregidos ->> '$.cita', p.dato ->> '$.evidence[0].quote'),
       p.bloque_ref,
       'corregido',
       (
           json(d.snapshot_extraido -> '$.candidatos') IS NOT (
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
JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE d.decision = 'resolver_duplicado';

CREATE VIEW v_factor_vigente AS
SELECT f.doc_id,
       f.clave,
       COALESCE(d.campos_corregidos ->> '$.tipo', f.tipo) AS tipo,
       COALESCE(d.campos_corregidos ->> '$.categoria', f.categoria) AS categoria,
       COALESCE(d.campos_corregidos ->> '$.polaridad', f.polaridad) AS polaridad,
       COALESCE(d.campos_corregidos ->> '$.enunciado', f.enunciado) AS enunciado,
       f.origen,
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), f.pagina) AS pagina,
       COALESCE(d.campos_corregidos ->> '$.cita', f.cita) AS cita,
       f.bloque_ref,
       CASE
           WHEN d.decision IN ('corregir', 'resolver_duplicado') THEN 'corregido'
           WHEN d.decision = 'confirmar' THEN 'confirmado'
           ELSE f.estado_revision
       END AS estado_revision,
       CASE
           WHEN d.decision IN ('corregir', 'resolver_duplicado') THEN 'humano'
           WHEN d.decision = 'confirmar' AND (d.campos_corregidos IS NOT NULL OR d.valor_corregido IS NOT NULL)
           THEN 'humano'
           ELSE f.metodo_extraccion
       END AS metodo_extraccion,
       CASE
           WHEN d.id IS NOT NULL AND d.snapshot_extraido IS NOT NULL THEN (
               (d.snapshot_extraido ->> '$.tipo') IS NOT f.tipo
               OR (d.snapshot_extraido ->> '$.categoria') IS NOT f.categoria
               OR (d.snapshot_extraido ->> '$.polaridad') IS NOT f.polaridad
               OR (d.snapshot_extraido ->> '$.enunciado') IS NOT f.enunciado
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT f.enunciado)
           ELSE 0
       END AS conflicto
FROM factor f
LEFT JOIN v_ultima_decision d ON d.doc_id = f.doc_id AND d.clave = f.clave
WHERE d.decision IS NOT 'no_esta'
UNION ALL
SELECT p.doc_id,
       p.clave,
       COALESCE(d.campos_corregidos ->> '$.tipo', p.dato ->> '$.kind'),
       COALESCE(d.campos_corregidos ->> '$.categoria', p.dato ->> '$.category'),
       COALESCE(d.campos_corregidos ->> '$.polaridad', p.dato ->> '$.polarity'),
       COALESCE(d.campos_corregidos ->> '$.enunciado', p.dato ->> '$.statement'),
       p.dato ->> '$.origin',
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), p.pagina),
       COALESCE(d.campos_corregidos ->> '$.cita', p.dato ->> '$.evidence[0].quote'),
       p.bloque_ref,
       CASE d.decision WHEN 'corregir' THEN 'corregido' WHEN 'confirmar' THEN 'confirmado' ELSE 'automatico' END,
       CASE
           WHEN d.decision = 'corregir' THEN 'humano'
           WHEN d.decision = 'confirmar' AND (d.campos_corregidos IS NOT NULL OR d.valor_corregido IS NOT NULL)
           THEN 'humano'
           ELSE p.metodo_extraccion
       END,
       CASE
           WHEN d.id IS NOT NULL AND d.snapshot_extraido IS NOT NULL THEN (
               (d.snapshot_extraido ->> '$.tipo') IS NOT (p.dato ->> '$.kind')
               OR (d.snapshot_extraido ->> '$.categoria') IS NOT (p.dato ->> '$.category')
               OR (d.snapshot_extraido ->> '$.polaridad') IS NOT (p.dato ->> '$.polarity')
               OR (d.snapshot_extraido ->> '$.enunciado') IS NOT (p.dato ->> '$.statement')
           )
           WHEN d.id IS NOT NULL THEN (d.valor_extraido IS NOT (p.dato ->> '$.statement'))
           ELSE 0
       END
FROM pendiente p
JOIN v_informe_estado i ON i.doc_id = p.doc_id
LEFT JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE p.tipo_dato = 'factor'
  AND NOT EXISTS (SELECT 1 FROM json_each(p.senales) WHERE value = 'clave_repetida')
  AND d.decision IS NOT 'no_esta'
  AND (
      d.decision IN ('confirmar', 'corregir')
      OR (
          i.vigente = 1
          AND COALESCE(p.motivo, 'informe_pendiente') = 'informe_pendiente'
          AND COALESCE(p.dato ->> '$.revision.estado', 'automatico') != 'pendiente'
          AND NOT EXISTS (
              SELECT 1 FROM json_each(COALESCE(p.confianza -> '$.incidencias', '[]'))
              WHERE value ->> '$.severidad' IN ('bloquea', 'revision')
          )
      )
  )
UNION ALL
SELECT p.doc_id,
       p.clave,
       COALESCE(d.campos_corregidos ->> '$.tipo', p.dato ->> '$.kind'),
       COALESCE(d.campos_corregidos ->> '$.categoria', p.dato ->> '$.category'),
       COALESCE(d.campos_corregidos ->> '$.polaridad', p.dato ->> '$.polarity'),
       COALESCE(d.campos_corregidos ->> '$.enunciado', p.dato ->> '$.statement'),
       p.dato ->> '$.origin',
       COALESCE(CAST(d.campos_corregidos ->> '$.pagina' AS INTEGER), p.pagina),
       COALESCE(d.campos_corregidos ->> '$.cita', p.dato ->> '$.evidence[0].quote'),
       p.bloque_ref,
       'corregido',
       'humano',
       (
           json(d.snapshot_extraido -> '$.candidatos') IS NOT (
               SELECT json_group_array(json(elem) ORDER BY elem)
               FROM (
                   SELECT json_array(px.dato ->> '$.polarity', px.dato ->> '$.statement') AS elem
                   FROM pendiente px
                   WHERE px.doc_id = p.doc_id AND px.clave = p.clave
               )
           )
       )
FROM (
    SELECT doc_id, clave, MIN(id) AS primer_id
    FROM pendiente
    WHERE tipo_dato = 'factor'
      AND EXISTS (SELECT 1 FROM json_each(senales) WHERE value = 'clave_repetida')
    GROUP BY doc_id, clave
) rep
JOIN pendiente p ON p.id = rep.primer_id
JOIN v_ultima_decision d ON d.doc_id = p.doc_id AND d.clave = p.clave
WHERE d.decision = 'resolver_duplicado';

PRAGMA user_version = 16;
