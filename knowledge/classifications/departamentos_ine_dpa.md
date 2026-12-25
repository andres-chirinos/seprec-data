---
type: Classification
title: "Departamentos de Bolivia (INE DPA)"
description: "Clasificación territorial oficial de los nueve departamentos de Bolivia (`01` a `09`) tomada como snapshot local de `datos-bo/ine-dpa`."
resource: "/classifications/departamentos_ine_dpa.csv"
tags:
  - classification
  - ine-dpa
  - territorio
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: ine-dpa-upstream
    resource: "https://github.com/andres-chirinos/datos-bo/blob/main/knowledge/bundles/ine-dpa/departamentos.csv"
    title: "Catálogo oficial departamentos.csv en andres-chirinos/datos-bo"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /classifications/datapackage.yaml
      sha256: "0f98bdb73a1c31b7fa633285fb3a554a93ad2ebd2c34f8a6332c5471e19168fa"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /classifications/departamentos_ine_dpa.schema.json
      sha256: "a310324c54a69ba148af90cf89195a16a48da0686ec5d345aa9e742c3064cc36"
      format: json
  distributions:
    - path: /classifications/departamentos_ine_dpa.csv
      ref: "https://raw.githubusercontent.com/andres-chirinos/datos-bo/main/knowledge/bundles/ine-dpa/departamentos.csv"
      sha256: "8016640f22b7396859141910e6c6bf628e71185b6300d22644b6c6445d4f7eb6"
      byte_size: 582
      media_type: text/csv
      format: csv
  relations:
    - predicate: skos:exactMatch
      ref: "ine-dpa:departamentos"
---

# Departamentos de Bolivia (INE DPA)

Instantánea local de los nueve códigos departamentales oficiales (`01` Chuquisaca a `09` Pando) federados desde `andres-chirinos/datos-bo` (`ine-dpa/departamentos.csv`)[^ine-dpa-upstream]. Los datos completos residen en [`departamentos_ine_dpa.csv`](departamentos_ine_dpa.csv) con contrato [`departamentos_ine_dpa.schema.json`](departamentos_ine_dpa.schema.json).

Las consultas analíticas deben leer `codigo_ine` como cadena (`all_varchar=true` en DuckDB) para preservar los ceros a la izquierda (`01`..`09`). La equivalencia desde los IDs internos de SEPREC se declara en [Crosswalk de departamentos SEPREC a INE DPA](../crosswalks/departamentos_seprec_a_ine_dpa.md).

[^ine-dpa-upstream]: Archivo `knowledge/bundles/ine-dpa/departamentos.csv` en `andres-chirinos/datos-bo`.
