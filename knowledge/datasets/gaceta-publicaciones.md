---
type: Dataset
title: "Publicaciones de la Gaceta Electrónica de Comercio"
description: "Serie semestral de publicaciones mercantiles extraídas de gacetadecomercio.gob.bo con atribución de categoría, subtipo (`SIN_SUBTIPO`) y vínculo por matrícula."
resource: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_publicaciones.csv"
tags:
  - dataset
  - gaceta
  - seprec
  - comercio
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: api-gaceta
    resource: "/services/gaceta-comercio-api.md"
    title: "API de la Gaceta Electrónica de Comercio"
  - id: reporte-reconciliacion
    resource: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/reconciliation_report.json"
    title: "Reporte de reconciliación y cobertura (reconciliation_report.json)"
x-odkn:
  coverage:
    temporal:
      start: "2017-06-14"
      end: "2026-12-24"
      accrual_periodicity: "P6M"
  metadata:
    - standard: datapackage/2.0
      path: /datasets/datapackage.yaml
      sha256: "3b51c4a911f65cdd82247d9d9c4aa669373f8530e0f4acdc2b5ed9a9d640735f"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /datasets/gaceta_publicaciones.schema.json
      sha256: "3f04af3fe240046a98ca0edf7bbd3ae442b21eacbf131517b5ef497c69276976"
      format: json
  distributions:
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_publicaciones.csv"
      sha256: "14bff1bb9665926087c81610090500b3b472b7575e59f42117d963de4554dff5"
      byte_size: 934
      media_type: text/csv
      format: csv
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_publicaciones.parquet"
      sha256: "8c1d12ae38da8b95620c4045782d7609f8624c9f4475683845e6b5f8d1f4cf3f"
      byte_size: 5721
      media_type: application/vnd.apache.parquet
      format: parquet
  lineage:
    - relation: prov:wasDerivedFrom
      path: /services/gaceta-comercio-api.md
  relations:
    - predicate: skos:related
      path: /datasets/seprec-empresas-resumen.md
    - predicate: skos:related
      path: /classifications/gaceta_subtipos.md
---

# Publicaciones de la Gaceta Electrónica de Comercio

Almacena las publicaciones comerciales obtenidas de [API de la Gaceta Electrónica de Comercio](../services/gaceta-comercio-api.md)[^api-gaceta] en `data/processed/gaceta_publicaciones.{csv,parquet}` (fuera de `knowledge/`). La definición técnica de columnas y restricciones reside en [`gaceta_publicaciones.schema.json`](gaceta_publicaciones.schema.json) y [`datapackage.yaml`](datapackage.yaml).

## Cobertura y estado actual

La muestra materializada contiene únicamente las dos filas literales verificadas en `task-34` (`id=233224`, `2026-12-24`, y `id=39241`, `2017-06-14`), marcadas con `SIN_SUBTIPO` conforme a la regla [Clasificación explícita `SIN_SUBTIPO`](../rules/clasificacion_sin_subtipo.md). El universo reportado por la API (`233,054` publicaciones totales; `14,175` en `2026-H2`) y el bloqueo `HTTP 403` (`cf-mitigated: challenge`) de la sonda M1 constan en `reconciliation_report.json`[^reporte-reconciliacion].

## Privacidad

Dado que la Gaceta también publica actos de empresas unipersonales, el hint de gobernanza declara `has_personal_data: true` y `allow_external_llm_context: false` bajo clasificación pública `TLP:CLEAR`.

[^api-gaceta]: Descriptor del servicio `services/gaceta-comercio-api.md`.
[^reporte-reconciliacion]: Auditoría de reconciliación y totales base en `data/processed/reconciliation_report.json`.
