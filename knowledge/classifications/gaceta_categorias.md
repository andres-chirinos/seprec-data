---
type: Classification
title: "Categorías de publicación de la Gaceta"
description: "Clasificación de primer nivel (`1`..`4`) utilizada por `POST /api/publicaciones` en la Gaceta Electrónica de Comercio."
resource: "/classifications/gaceta_categorias.csv"
tags:
  - classification
  - gaceta
  - categorias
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
    title: "Conteos verificados de task-34 en reconciliation_report.json"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /classifications/datapackage.yaml
      sha256: "0f98bdb73a1c31b7fa633285fb3a554a93ad2ebd2c34f8a6332c5471e19168fa"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /classifications/gaceta_categorias.schema.json
      sha256: "ab69d6b73665e4ef374c8a9b14cbaefdf16e484aaee03e5428da781d2173bc82"
      format: json
  distributions:
    - path: /classifications/gaceta_categorias.csv
      sha256: "49b77cff80560ffb791a8d3be3f75ed42c8e11bbbfdc8b287f6356141fecc8d1"
      byte_size: 347
      media_type: text/csv
      format: csv
  relations:
    - predicate: skos:related
      path: /classifications/gaceta_subtipos.md
---

# Categorías de publicación de la Gaceta

Enumera las cuatro categorías de primer nivel de `gacetadecomercio.gob.bo`: `1` (`INSTRUMENTOS`, `id_parametrica_categoria=1001`), `2` (`CONVOCATORIAS Y AVISOS`, `id_parametrica_categoria=1002`), `3` (`MEMORIAS`, `id_parametrica_categoria=1003`) y `4` (`BALANCES`, `id_parametrica_categoria=1004`)[^api-gaceta]. La tabla controlada y los conteos históricos observados (`95,721`, `127,485`, `9,402` y `453`, que suman `233,061`) residen en [`gaceta_categorias.csv`](gaceta_categorias.csv) bajo el contrato [`gaceta_categorias.schema.json`](gaceta_categorias.schema.json).

Las categorías `3` (`MEMORIAS`) y `4` (`BALANCES`) cuentan con sus subcatálogos completos de 1 subtipo cada uno (`3000` y `4000`), mientras que `1` y `2` mantienen captura parcial documentada en `reconciliation_report.json`[^reporte-reconciliacion].

[^api-gaceta]: Contrato del servicio `services/gaceta-comercio-api.md`.
[^reporte-reconciliacion]: Totales base verificados en `data/processed/reconciliation_report.json`.
