-- Migración 10: columnas de confianza en `pendiente` y actualización de `v_pendiente_estado` (D02).

ALTER TABLE pendiente ADD COLUMN confianza TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(confianza));
ALTER TABLE pendiente ADD COLUMN cerrado_candidato INTEGER CHECK (cerrado_candidato IS NULL OR cerrado_candidato IN (0, 1));
ALTER TABLE pendiente ADD COLUMN puntaje REAL CHECK (puntaje IS NULL OR (puntaje >= 0.0 AND puntaje <= 1.0));

DROP VIEW IF EXISTS v_pendiente_estado;

CREATE VIEW v_pendiente_estado AS
SELECT p.id, p.doc_id, p.clave, p.tipo_dato, p.ruta, p.dato, p.senales,
       p.metodo_extraccion, p.pagina, p.bloque_ref, p.run_id,
       p.confianza, p.cerrado_candidato, p.puntaje,
       i.cuit_efectivo AS cuit, i.nombre_efectivo AS emisor, i.calificadora,
       i.fecha_efectiva AS fecha_publicacion, i.estado_efectivo AS estado_informe,
       i.vigente AS informe_vigente, i.config_hash,
       d.decision AS accion_humana, d.campos_corregidos, d.revisor, d.revisado_en,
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

PRAGMA user_version = 10;
