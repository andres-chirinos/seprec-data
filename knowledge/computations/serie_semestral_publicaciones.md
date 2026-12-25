---
type: Attested Computation
title: "Serie semestral de publicaciones por categoría y subtipo"
description: "Consulta DuckDB sancionada que agrega publicaciones por semestre (`YYYY-H1`/`YYYY-H2`), categoría y subtipo incluyendo explícitamente `SIN_SUBTIPO`."
runtime: "duckdb"
parameters:
  - name: semestre_desde
    type: string
    required: false
    description: "Límite inferior opcional en formato YYYY-H1 o YYYY-H2 (ej. 2017-H1)."
  - name: semestre_hasta
    type: string
    required: false
    description: "Límite superior opcional en formato YYYY-H1 o YYYY-H2 (ej. 2026-H2)."
tags:
  - computation
  - duckdb
  - gaceta
  - semestral
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: ds-publicaciones
    resource: "/datasets/gaceta-publicaciones.md"
    title: "Publicaciones de la Gaceta Electrónica de Comercio"
  - id: cls-subtipos
    resource: "/classifications/gaceta_subtipos.md"
    title: "Subtipos de publicación de la Gaceta"
  - id: regla-sin-subtipo
    resource: "/rules/clasificacion_sin_subtipo.md"
    title: "Clasificación explícita SIN_SUBTIPO"
---

# Serie semestral de publicaciones por categoría y subtipo

Agrega [Publicaciones de la Gaceta Electrónica de Comercio](../datasets/gaceta-publicaciones.md)[^ds-publicaciones] por `semestre`, categoría y subtipo paramétrico, leyendo todas las columnas como texto (`all_varchar=true`) para preservar códigos con ceros a la izquierda y conservando el centinela `SIN_SUBTIPO` mediante `LEFT JOIN` deduplicado por `(categoria_codigo, codigo_parametrica)` hacia [Subtipos de publicación de la Gaceta](../classifications/gaceta_subtipos.md)[^cls-subtipos] según la [regla `SIN_SUBTIPO`](../rules/clasificacion_sin_subtipo.md)[^regla-sin-subtipo]. Los códigos no vacíos ausentes del catálogo local se etiquetan de forma diferenciada (`Subtipo pendiente de catálogo`) respecto de `SIN_SUBTIPO`, y los parámetros opcionales vacíos o con solo espacios en blanco (`E' \t\n\r' || chr(160)`) se tratan como sin filtro.

*Sin firma ni ejecutor atestado en este borrador (`status: draft`); `validate.py --strict` emite únicamente el aviso informativo `I205`.*

# Computation

```sql
WITH pubs AS (
  SELECT
    TRIM(semestre, E' \t\n\r' || chr(160)) AS semestre,
    COALESCE(NULLIF(TRIM(categoria_codigo, E' \t\n\r' || chr(160)), ''), 'SIN_CATEGORIA') AS categoria_codigo,
    COALESCE(NULLIF(TRIM(categoria_nombre, E' \t\n\r' || chr(160)), ''), 'Sin categoría atribuida') AS categoria_nombre,
    COALESCE(NULLIF(TRIM(tipo_publicacion_codigo, E' \t\n\r' || chr(160)), ''), 'SIN_SUBTIPO') AS tipo_publicacion_codigo,
    TRIM(tipo_publicacion_nombre, E' \t\n\r' || chr(160)) AS tipo_publicacion_nombre
  FROM read_csv('data/processed/gaceta_publicaciones.csv', header=true, all_varchar=true)
  WHERE (NULLIF(TRIM($semestre_desde, E' \t\n\r' || chr(160)), '') IS NULL OR TRIM(semestre, E' \t\n\r' || chr(160)) >= TRIM($semestre_desde, E' \t\n\r' || chr(160)))
    AND (NULLIF(TRIM($semestre_hasta, E' \t\n\r' || chr(160)), '') IS NULL OR TRIM(semestre, E' \t\n\r' || chr(160)) <= TRIM($semestre_hasta, E' \t\n\r' || chr(160)))
),
subtipos AS (
  SELECT
    TRIM(categoria_codigo, E' \t\n\r' || chr(160)) AS categoria_codigo,
    TRIM(codigo_parametrica, E' \t\n\r' || chr(160)) AS codigo_parametrica,
    TRIM(nombre_parametrica, E' \t\n\r' || chr(160)) AS nombre_parametrica
  FROM read_csv('knowledge/classifications/gaceta_subtipos.csv', header=true, all_varchar=true)
  WHERE NULLIF(TRIM(categoria_codigo, E' \t\n\r' || chr(160)), '') IS NOT NULL
    AND NULLIF(TRIM(codigo_parametrica, E' \t\n\r' || chr(160)), '') IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY TRIM(categoria_codigo, E' \t\n\r' || chr(160)), TRIM(codigo_parametrica, E' \t\n\r' || chr(160))
    ORDER BY
      CASE WHEN NULLIF(TRIM(nombre_parametrica, E' \t\n\r' || chr(160)), '') IS NOT NULL THEN 0 ELSE 1 END,
      TRY_CAST(TRIM(id_parametrica, E' \t\n\r' || chr(160)) AS BIGINT) NULLS LAST,
      TRIM(id_parametrica, E' \t\n\r' || chr(160)),
      TRIM(nombre_parametrica, E' \t\n\r' || chr(160))
  ) = 1
)
SELECT
  p.semestre,
  p.categoria_codigo,
  p.categoria_nombre,
  p.tipo_publicacion_codigo,
  CASE
    WHEN NULLIF(s.nombre_parametrica, '') IS NOT NULL THEN s.nombre_parametrica
    WHEN p.tipo_publicacion_codigo = 'SIN_SUBTIPO' THEN 'Sin subtipo asignado en catálogo'
    ELSE COALESCE(NULLIF(p.tipo_publicacion_nombre, ''), 'Subtipo pendiente de catálogo')
  END AS tipo_publicacion_etiqueta,
  COUNT(*) AS total_publicaciones
FROM pubs AS p
LEFT JOIN subtipos AS s
  ON p.categoria_codigo = s.categoria_codigo
 AND p.tipo_publicacion_codigo = s.codigo_parametrica
GROUP BY 1, 2, 3, 4, 5
ORDER BY 1, 2, 4;
```

[^ds-publicaciones]: Dataset `datasets/gaceta-publicaciones.md`.
[^cls-subtipos]: Clasificación `classifications/gaceta_subtipos.md`.
[^regla-sin-subtipo]: Regla `rules/clasificacion_sin_subtipo.md`.
