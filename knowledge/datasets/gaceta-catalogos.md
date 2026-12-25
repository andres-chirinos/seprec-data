---
type: Dataset
title: "Catálogos Paramétricos de la Gaceta"
description: "Subtipos paramétricos verificados devueltos por el endpoint de catálogos de la Gaceta Electrónica de Comercio."
resource: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_catalogos.csv"
tags:
  - dataset
  - gaceta
  - catalogos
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
    title: "Reporte de reconciliación y conteos de catálogos"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /datasets/datapackage.yaml
      sha256: "3b51c4a911f65cdd82247d9d9c4aa669373f8530e0f4acdc2b5ed9a9d640735f"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /datasets/gaceta_catalogos.schema.json
      sha256: "a3a5a98176ed082d43fd5eeae407bf8945023a9f9a60ff9f1b66c68a74fda97a"
      format: json
  distributions:
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_catalogos.csv"
      sha256: "e4bdd46317e5053812e6820af6363a3f386ed34be65cd82f42df6c4a9d4246cd"
      byte_size: 1022
      media_type: text/csv
      format: csv
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_catalogos.parquet"
      sha256: "a1ed44c88b220caf513a8f0f903e10e6f70c13a9f2cb5c5a9fadfbace5f46947"
      byte_size: 2861
      media_type: application/vnd.apache.parquet
      format: parquet
  lineage:
    - relation: prov:wasDerivedFrom
      path: /services/gaceta-comercio-api.md
  relations:
    - predicate: skos:related
      path: /classifications/gaceta_subtipos.md
---

# Catálogos Paramétricos de la Gaceta

Tabla de referencia derivada de `POST /publicaciones/catalogos/lista`[^api-gaceta]. El esquema físico reside en [`gaceta_catalogos.schema.json`](gaceta_catalogos.schema.json) y [`datapackage.yaml`](datapackage.yaml).

Contiene los 8 subtipos literalmente observados (`3` de `13` de `1` `INSTRUMENTOS`, `3` de `9` de `2` `CONVOCATORIAS Y AVISOS`, `1` de `1` de `3` `MEMORIAS` y `1` de `1` de `4` `BALANCES`). No incluye datos personales (`has_personal_data: false`). Los subtipos faltantes de `1` y `2` constan como pendientes en `reconciliation_report.json`[^reporte-reconciliacion].

[^api-gaceta]: Descriptor del servicio `services/gaceta-comercio-api.md`.
[^reporte-reconciliacion]: Auditoría de elementos capturados y pendientes en `data/processed/reconciliation_report.json`.
