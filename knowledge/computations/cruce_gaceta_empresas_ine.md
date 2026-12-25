---
type: Attested Computation
title: "Cruce longitudinal Gaceta y Empresas SEPREC con INE DPA"
description: "Consulta DuckDB sancionada con `LEFT JOIN` que enlaza publicaciones con empresas por `matricula`/`matricula_anterior` preservando registros `1:0` y armonizando departamentos a INE DPA."
runtime: "duckdb"
parameters:
  - name: ine_dpa_filtro
    type: string
    required: false
    description: "Código departamental INE DPA opcional ('01'..'09' o 'SIN_DEPARTAMENTO'); vacío o espacios desactivan el filtro."
tags:
  - computation
  - duckdb
  - crosswalk
  - ine-dpa
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: ds-publicaciones
    resource: "/datasets/gaceta-publicaciones.md"
    title: "Publicaciones de la Gaceta Electrónica de Comercio"
  - id: ds-empresas
    resource: "/datasets/seprec-empresas-resumen.md"
    title: "Resumen del Directorio de Empresas SEPREC"
  - id: cw-departamentos
    resource: "/crosswalks/departamentos_seprec_a_ine_dpa.md"
    title: "Crosswalk de departamentos SEPREC a INE DPA"
  - id: cls-ine
    resource: "/classifications/departamentos_ine_dpa.md"
    title: "Departamentos de Bolivia (INE DPA)"
---

# Cruce longitudinal Gaceta y Empresas SEPREC con INE DPA

Une [Publicaciones de la Gaceta Electrónica de Comercio](../datasets/gaceta-publicaciones.md)[^ds-publicaciones] con [Resumen del Directorio de Empresas SEPREC](../datasets/seprec-empresas-resumen.md)[^ds-empresas] mediante `LEFT JOIN` en dos pasos (`matricula` vigente primero y `matricula_anterior` como respaldo, aplicando `TRIM(..., E' \t\n\r' || chr(160))` y `NULLIF()` para impedir uniones entre vacíos o espacios ASCII/Unicode), preservando íntegramente las publicaciones sin coincidencia en el directorio (`SOLO_GACETA_1_0`). Las empresas sin publicaciones (`0:1`) no aparecen en esta vista al tratarse de un `LEFT JOIN` anclado en la Gaceta; los empates de matrícula se resuelven de forma determinística con `TRY_CAST(id AS BIGINT)` previo al orden lexicográfico, y la deduplicación de traslapes del crosswalk usa un identificador sustituto `_pub_row_id` para no descartar filas duplicadas o sin `id` en CSVs no validados.

Los códigos internos de departamento se resuelven con prioridad explícita: si la fila coincidente del directorio ya trae `emp.ine_dpa_codigo` no vacío tras `TRIM(..., E' \t\n\r' || chr(160))`, se conserva ese valor; únicamente cuando está vacío o en blanco se aplica el [Crosswalk de departamentos SEPREC a INE DPA](../crosswalks/departamentos_seprec_a_ine_dpa.md)[^cw-departamentos] (`cardinality IN ('1:1', 'N:1')`) evaluando el intervalo semiabierto `[valid_from, valid_to)` contra la fecha de publicación (`pub_date`, extraída de `fecha_publicacion` o `fecha_publicacion_formato`, sin respaldo `CURRENT_DATE`: cuando `pub_date` es nula o inválida, solo coinciden filas abiertas con `valid_from` y `valid_to` vacíos/nulos) y deduplicando posibles traslapes por `_pub_row_id` (vigencia más reciente primero), para luego enlazar las etiquetas de [Departamentos de Bolivia (INE DPA)](../classifications/departamentos_ine_dpa.md)[^cls-ine] con `all_varchar=true`.

*Sin firma ni ejecutor atestado en este borrador (`status: draft`); `validate.py --strict` emite únicamente el aviso informativo `I205`.*

# Computation

```sql
WITH pubs AS (
  SELECT
    ROW_NUMBER() OVER () AS _pub_row_id,
    TRIM(id, E' \t\n\r' || chr(160)) AS id,
    TRIM(semestre, E' \t\n\r' || chr(160)) AS semestre,
    TRIM(matricula, E' \t\n\r' || chr(160)) AS matricula,
    TRIM(matricula_anterior, E' \t\n\r' || chr(160)) AS matricula_anterior,
    TRIM(razon_social, E' \t\n\r' || chr(160)) AS razon_social,
    COALESCE(
      TRY_CAST(NULLIF(regexp_extract(TRIM(fecha_publicacion, E' \t\n\r' || chr(160)), '^([0-9]{4}-[0-9]{2}-[0-9]{2})', 1), '') AS DATE),
      TRY_CAST(REPLACE(NULLIF(regexp_extract(TRIM(fecha_publicacion_formato, E' \t\n\r' || chr(160)), '^([0-9]{4}[-/][0-9]{2}[-/][0-9]{2})', 1), ''), '/', '-') AS DATE)
    ) AS pub_date
  FROM read_csv('data/processed/gaceta_publicaciones.csv', header=true, all_varchar=true)
),
emp AS (
  SELECT
    TRIM(id, E' \t\n\r' || chr(160)) AS id,
    TRIM(id_establecimiento, E' \t\n\r' || chr(160)) AS id_establecimiento,
    TRIM(matricula, E' \t\n\r' || chr(160)) AS matricula,
    TRIM(matricula_anterior, E' \t\n\r' || chr(160)) AS matricula_anterior,
    TRIM(nombre_tipo_unidad_economica, E' \t\n\r' || chr(160)) AS nombre_tipo_unidad_economica,
    TRIM(nombre_estado_actualizacion, E' \t\n\r' || chr(160)) AS nombre_estado_actualizacion,
    TRIM(id_direccion_departamento, E' \t\n\r' || chr(160)) AS id_direccion_departamento,
    TRIM(ine_dpa_codigo, E' \t\n\r' || chr(160)) AS ine_dpa_codigo
  FROM read_csv('data/processed/seprec_empresas_resumen.csv', header=true, all_varchar=true)
),
emp_por_mat AS (
  SELECT *
  FROM emp
  WHERE NULLIF(matricula, '') IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY matricula
    ORDER BY
      TRY_CAST(id AS BIGINT) NULLS LAST,
      id,
      TRY_CAST(id_establecimiento AS BIGINT) NULLS LAST,
      id_establecimiento
  ) = 1
),
emp_por_mat_ant AS (
  SELECT *
  FROM emp
  WHERE NULLIF(matricula_anterior, '') IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY matricula_anterior
    ORDER BY
      TRY_CAST(id AS BIGINT) NULLS LAST,
      id,
      TRY_CAST(id_establecimiento AS BIGINT) NULLS LAST,
      id_establecimiento
  ) = 1
),
cw_depto AS (
  SELECT
    TRIM(source_code, E' \t\n\r' || chr(160)) AS source_code,
    TRIM(target_code, E' \t\n\r' || chr(160)) AS target_code,
    NULLIF(TRIM(valid_from, E' \t\n\r' || chr(160)), '') AS valid_from,
    NULLIF(TRIM(valid_to, E' \t\n\r' || chr(160)), '') AS valid_to
  FROM read_csv('knowledge/crosswalks/departamentos_seprec_a_ine_dpa.csv', header=true, all_varchar=true)
  WHERE TRIM(cardinality, E' \t\n\r' || chr(160)) IN ('1:1', 'N:1')
    AND NULLIF(TRIM(source_code, E' \t\n\r' || chr(160)), '') IS NOT NULL
    AND NULLIF(TRIM(target_code, E' \t\n\r' || chr(160)), '') IS NOT NULL
),
ine AS (
  SELECT
    TRIM(codigo_ine, E' \t\n\r' || chr(160)) AS codigo_ine,
    TRIM(departamento, E' \t\n\r' || chr(160)) AS departamento
  FROM read_csv('knowledge/classifications/departamentos_ine_dpa.csv', header=true, all_varchar=true)
),
enriquecido AS (
  SELECT
    p.id AS publicacion_id,
    p.semestre,
    p.matricula,
    p.matricula_anterior,
    p.razon_social AS razon_social_gaceta,
    COALESCE(e1.id, e2.id) AS empresa_id,
    COALESCE(e1.nombre_tipo_unidad_economica, e2.nombre_tipo_unidad_economica) AS tipo_ue,
    COALESCE(e1.nombre_estado_actualizacion, e2.nombre_estado_actualizacion) AS estado_matricula,
    COALESCE(
      NULLIF(e1.ine_dpa_codigo, ''),
      NULLIF(e2.ine_dpa_codigo, ''),
      cw.target_code
    ) AS ine_dpa_codigo,
    CASE
      WHEN e1.id IS NOT NULL THEN 'MATCH_MATRICULA'
      WHEN e2.id IS NOT NULL THEN 'MATCH_MATRICULA_ANTERIOR'
      ELSE 'SOLO_GACETA_1_0'
    END AS estado_cruce
  FROM pubs AS p
  LEFT JOIN emp_por_mat AS e1
    ON NULLIF(p.matricula, '') = e1.matricula
  LEFT JOIN emp_por_mat_ant AS e2
    ON e1.id IS NULL AND NULLIF(p.matricula_anterior, '') = e2.matricula_anterior
  LEFT JOIN cw_depto AS cw
    ON NULLIF(COALESCE(e1.id_direccion_departamento, e2.id_direccion_departamento), '') = cw.source_code
   AND (
     (p.pub_date IS NULL AND cw.valid_from IS NULL AND cw.valid_to IS NULL)
     OR (
       p.pub_date IS NOT NULL
       AND (cw.valid_from IS NULL OR p.pub_date >= TRY_CAST(cw.valid_from AS DATE))
       AND (cw.valid_to IS NULL OR p.pub_date < TRY_CAST(cw.valid_to AS DATE))
     )
   )
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY p._pub_row_id
    ORDER BY
      CASE WHEN e1.id IS NOT NULL THEN 0 WHEN e2.id IS NOT NULL THEN 1 ELSE 2 END,
      TRY_CAST(cw.valid_from AS DATE) DESC NULLS LAST,
      cw.valid_from DESC NULLS LAST,
      cw.target_code ASC NULLS LAST
  ) = 1
)
SELECT
  en.publicacion_id,
  en.semestre,
  en.matricula,
  en.matricula_anterior,
  en.razon_social_gaceta,
  en.empresa_id,
  en.tipo_ue,
  en.estado_matricula,
  COALESCE(en.ine_dpa_codigo, 'SIN_DEPARTAMENTO') AS ine_dpa_codigo,
  COALESCE(i.departamento, 'Sin departamento mapeado') AS departamento_ine,
  en.estado_cruce
FROM enriquecido AS en
LEFT JOIN ine AS i
  ON en.ine_dpa_codigo = i.codigo_ine
WHERE (
  NULLIF(TRIM($ine_dpa_filtro, E' \t\n\r' || chr(160)), '') IS NULL
  OR COALESCE(en.ine_dpa_codigo, 'SIN_DEPARTAMENTO') = TRIM($ine_dpa_filtro, E' \t\n\r' || chr(160))
)
ORDER BY en.semestre, TRY_CAST(en.publicacion_id AS BIGINT) NULLS LAST, en.publicacion_id;
```

[^ds-publicaciones]: Dataset `datasets/gaceta-publicaciones.md`.
[^ds-empresas]: Dataset `datasets/seprec-empresas-resumen.md`.
[^cw-departamentos]: Crosswalk `crosswalks/departamentos_seprec_a_ine_dpa.md`.
[^cls-ine]: Clasificación `classifications/departamentos_ine_dpa.md`.
