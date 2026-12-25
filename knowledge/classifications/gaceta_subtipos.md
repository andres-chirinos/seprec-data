---
type: Classification
title: "Subtipos de publicación de la Gaceta"
description: "Subtipos paramétricos literalmente verificados (`1001..1003`, `2000..2002`, `3000` y `4000`), sin extrapolación de los faltantes."
resource: "/classifications/gaceta_subtipos.csv"
tags:
  - classification
  - gaceta
  - subtipos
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
    title: "Estado de captura parcial de subtipos en reconciliation_report.json"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /classifications/datapackage.yaml
      sha256: "0f98bdb73a1c31b7fa633285fb3a554a93ad2ebd2c34f8a6332c5471e19168fa"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /classifications/gaceta_subtipos.schema.json
      sha256: "7184d4e4598ade0fe31406de69b0ca3bc806c5fb8c10fa9a4e3fc094e055c44d"
      format: json
  distributions:
    - path: /classifications/gaceta_subtipos.csv
      sha256: "e4bdd46317e5053812e6820af6363a3f386ed34be65cd82f42df6c4a9d4246cd"
      byte_size: 1022
      media_type: text/csv
      format: csv
  relations:
    - predicate: skos:broader
      path: /classifications/gaceta_categorias.md
---

# Subtipos de publicación de la Gaceta

Almacena los 8 subtipos paramétricos capturados literalmente desde `POST /publicaciones/catalogos/lista`: `1001`, `1002` y `1003` (categoría `1`), `2000`, `2001` y `2002` (categoría `2`), `3000` (`Memoria Anual`, subcatálogo completo de categoría `3`) y `4000` (`Publicación de Balance Anual para Emisión de Bonos`, subcatálogo completo de categoría `4`)[^api-gaceta]. La tabla reside en [`gaceta_subtipos.csv`](gaceta_subtipos.csv) con contrato [`gaceta_subtipos.schema.json`](gaceta_subtipos.schema.json).

## Alcance incompleto y centinela `SIN_SUBTIPO`

Los 10 subtipos restantes de `INSTRUMENTOS` y los 6 restantes de `CONVOCATORIAS Y AVISOS` **no se inventan**: permanecen pendientes de captura desde una IP autorizada / `SEPREC_RUNNER`, mientras que `MEMORIAS` y `BALANCES` están completos (`1/1` cada una)[^reporte-reconciliacion]. Para publicaciones recuperadas sin atribución de subtipo, el pipeline emplea el código centinela `SIN_SUBTIPO` según [Clasificación explícita `SIN_SUBTIPO`](../rules/clasificacion_sin_subtipo.md).

[^api-gaceta]: Contrato del servicio `services/gaceta-comercio-api.md`.
[^reporte-reconciliacion]: Detalle de elementos capturados y pendientes en `data/processed/reconciliation_report.json`.
