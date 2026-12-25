---
type: Attested Computation
title: "Dinámica societaria por tipo de acto"
description: "Consulta DuckDB sancionada que clasifica publicaciones en constituciones, aumentos/transferencias de capital, disoluciones, memorias y balances."
runtime: "duckdb"
parameters:
  - name: semestre_desde
    type: string
    required: false
    description: "Límite inferior opcional en formato YYYY-H1 o YYYY-H2."
  - name: semestre_hasta
    type: string
    required: false
    description: "Límite superior opcional en formato YYYY-H1 o YYYY-H2."
tags:
  - computation
  - duckdb
  - gaceta
  - sociedades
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
---

# Dinámica societaria por tipo de acto

Agrupa los registros de [Publicaciones de la Gaceta Electrónica de Comercio](../datasets/gaceta-publicaciones.md)[^ds-publicaciones] en familias analíticas de dinámica empresarial (`CONSTITUCION`, `AUMENTO_CAPITAL`, `TRANSFERENCIA_CAPITAL`, `DISOLUCION_LIQUIDACION`, `FUSION`, `ESCISION`, `TRANSFORMACION`, `MODIFICACION`, `CONVOCATORIA_AVISO`, `MEMORIA_ANUAL`, `BALANCE_FINANCIERO`, `OTRO_ACTO_CATALOGO` y `OTRO_SIN_CLASIFICAR`).

Las categorías oficiales `3` (`MEMORIA_ANUAL`), `4` (`BALANCE_FINANCIERO`) y `2` (`CONVOCATORIA_AVISO`, incluidos sus subtipos verificados `2000..2002`) prevalecen sobre el cajón genérico `OTRO_ACTO_CATALOGO`, que queda reservado para subtipos catalogados de otras categorías sin mapeo específico (ej. futuros códigos de categoría `1` distintos de `1001..1003`). El campo `origen_clasificacion` distingue tres niveles de evidencia: `CATALOGO_OFICIAL` únicamente cuando el par `(categoria_codigo, tipo_publicacion_codigo)` coincide con una fila real deduplicada de [Subtipos de publicación de la Gaceta](../classifications/gaceta_subtipos.md)[^cls-subtipos] (`1001..1003`, `2000..2002`); `CATEGORIA_OFICIAL` cuando la fila carece de subtipo en catálogo pero pertenece a las categorías oficiales `2`, `3` o `4`; y `TITULO_RESUMEN_PENDIENTE` cuando se recurre a heurística textual normalizada (`UPPER(strip_accents(nfc_normalize(...)))` para NFC y NFD) priorizando `titulo` sobre `resumen`, actos específicos antes que `CONSTITUCION` y expresiones regulares con límites de palabra (`\bBALANCE(S)?\b`). Todos los `TRIM()` eliminan explícitamente espacio ASCII, tabulador, saltos de línea y espacio duro (`E' \t\n\r' || chr(160)`).

*Sin firma ni ejecutor atestado en este borrador (`status: draft`); `validate.py --strict` emite únicamente el aviso informativo `I205`.*

# Computation

```sql
WITH pubs AS (
  SELECT
    TRIM(semestre, E' \t\n\r' || chr(160)) AS semestre,
    TRIM(categoria_codigo, E' \t\n\r' || chr(160)) AS categoria_codigo,
    COALESCE(NULLIF(TRIM(tipo_publicacion_codigo, E' \t\n\r' || chr(160)), ''), 'SIN_SUBTIPO') AS tipo_publicacion_codigo,
    UPPER(strip_accents(nfc_normalize(COALESCE(TRIM(titulo, E' \t\n\r' || chr(160)), '')))) AS titulo_norm,
    UPPER(strip_accents(nfc_normalize(COALESCE(TRIM(resumen, E' \t\n\r' || chr(160)), '')))) AS resumen_norm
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
),
clasificacion_texto AS (
  SELECT
    p.semestre,
    p.categoria_codigo,
    p.tipo_publicacion_codigo,
    s.codigo_parametrica AS matched_subtipo_codigo,
    CASE
      WHEN regexp_matches(p.titulo_norm, '\bTRANSFERENCIA\b') AND regexp_matches(p.titulo_norm, '\b(CUOTAS|CAPITAL)\b') THEN 'TRANSFERENCIA_CAPITAL'
      WHEN regexp_matches(p.titulo_norm, '\bAUMENTO\b') AND regexp_matches(p.titulo_norm, '\bCAPITAL\b') THEN 'AUMENTO_CAPITAL'
      WHEN regexp_matches(p.titulo_norm, '\b(DISOLUCION|LIQUIDACION)\b') THEN 'DISOLUCION_LIQUIDACION'
      WHEN regexp_matches(p.titulo_norm, '\bFUSION\b') THEN 'FUSION'
      WHEN regexp_matches(p.titulo_norm, '\bESCISION\b') THEN 'ESCISION'
      WHEN regexp_matches(p.titulo_norm, '\bTRANSFORMACION\b') THEN 'TRANSFORMACION'
      WHEN regexp_matches(p.titulo_norm, '\bMODIFICACION\b') THEN 'MODIFICACION'
      WHEN regexp_matches(p.titulo_norm, '\bMEMORIA\s+ANUAL\b') THEN 'MEMORIA_ANUAL'
      WHEN regexp_matches(p.titulo_norm, '\bBALANCE(S)?\b') THEN 'BALANCE_FINANCIERO'
      WHEN regexp_matches(p.titulo_norm, '\bCONSTITUCION\b') THEN 'CONSTITUCION'
      ELSE NULL
    END AS familia_titulo,
    CASE
      WHEN regexp_matches(p.resumen_norm, '\bTRANSFERENCIA\b') AND regexp_matches(p.resumen_norm, '\b(CUOTAS|CAPITAL)\b') THEN 'TRANSFERENCIA_CAPITAL'
      WHEN regexp_matches(p.resumen_norm, '\bAUMENTO\b') AND regexp_matches(p.resumen_norm, '\bCAPITAL\b') THEN 'AUMENTO_CAPITAL'
      WHEN regexp_matches(p.resumen_norm, '\b(DISOLUCION|LIQUIDACION)\b') THEN 'DISOLUCION_LIQUIDACION'
      WHEN regexp_matches(p.resumen_norm, '\bFUSION\b') THEN 'FUSION'
      WHEN regexp_matches(p.resumen_norm, '\bESCISION\b') THEN 'ESCISION'
      WHEN regexp_matches(p.resumen_norm, '\bTRANSFORMACION\b') THEN 'TRANSFORMACION'
      WHEN regexp_matches(p.resumen_norm, '\bMODIFICACION\b') THEN 'MODIFICACION'
      WHEN regexp_matches(p.resumen_norm, '\bMEMORIA\s+ANUAL\b') THEN 'MEMORIA_ANUAL'
      WHEN regexp_matches(p.resumen_norm, '\bBALANCE(S)?\b') THEN 'BALANCE_FINANCIERO'
      WHEN regexp_matches(p.resumen_norm, '\bCONSTITUCION\b') THEN 'CONSTITUCION'
      ELSE NULL
    END AS familia_resumen
  FROM pubs AS p
  LEFT JOIN subtipos AS s
    ON p.categoria_codigo = s.categoria_codigo
   AND p.tipo_publicacion_codigo = s.codigo_parametrica
),
clasificado AS (
  SELECT
    semestre,
    CASE
      WHEN matched_subtipo_codigo IS NOT NULL AND categoria_codigo = '1' AND tipo_publicacion_codigo IN ('1002', '1003') THEN 'CONSTITUCION'
      WHEN matched_subtipo_codigo IS NOT NULL AND categoria_codigo = '1' AND tipo_publicacion_codigo = '1001' THEN 'AUMENTO_CAPITAL'
      WHEN categoria_codigo = '3' THEN 'MEMORIA_ANUAL'
      WHEN categoria_codigo = '4' THEN 'BALANCE_FINANCIERO'
      WHEN categoria_codigo = '2' THEN 'CONVOCATORIA_AVISO'
      WHEN matched_subtipo_codigo IS NOT NULL THEN 'OTRO_ACTO_CATALOGO'
      ELSE COALESCE(familia_titulo, familia_resumen, 'OTRO_SIN_CLASIFICAR')
    END AS familia_acto,
    CASE
      WHEN matched_subtipo_codigo IS NOT NULL THEN 'CATALOGO_OFICIAL'
      WHEN categoria_codigo IN ('2', '3', '4') THEN 'CATEGORIA_OFICIAL'
      ELSE 'TITULO_RESUMEN_PENDIENTE'
    END AS origen_clasificacion
  FROM clasificacion_texto
)
SELECT
  semestre,
  familia_acto,
  origen_clasificacion,
  COUNT(*) AS total_publicaciones
FROM clasificado
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;
```

[^ds-publicaciones]: Dataset `datasets/gaceta-publicaciones.md`.
[^cls-subtipos]: Clasificación `classifications/gaceta_subtipos.md`.
