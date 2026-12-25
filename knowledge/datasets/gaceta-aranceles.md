---
type: Dataset
title: "Aranceles de Publicación de la Gaceta"
description: "Esquema tarifario oficial de publicaciones mercantiles de la Gaceta Electrónica de Comercio (actualmente sin filas por bloqueo Cloudflare)."
resource: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_aranceles.csv"
tags:
  - dataset
  - gaceta
  - aranceles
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
    title: "Reporte de reconciliación (estado de aranceles)"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /datasets/datapackage.yaml
      sha256: "3b51c4a911f65cdd82247d9d9c4aa669373f8530e0f4acdc2b5ed9a9d640735f"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /datasets/gaceta_aranceles.schema.json
      sha256: "878475e7435d4df7117fb8ffa8a1e578735d9c229105267c9570e99685d93da2"
      format: json
  distributions:
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_aranceles.csv"
      sha256: "916245809ffa364758ea3eef0f629641de71823410c9866e3dc895d3c1a89ca9"
      byte_size: 72
      media_type: text/csv
      format: csv
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_aranceles.parquet"
      sha256: "6007f30ff44538ab9c028f2c36a69f99183f5eb3a35926599b7e4d2777048692"
      byte_size: 1016
      media_type: application/vnd.apache.parquet
      format: parquet
  lineage:
    - relation: prov:wasDerivedFrom
      path: /services/gaceta-comercio-api.md
---

# Aranceles de Publicación de la Gaceta

Esquema contractual para las tarifas devueltas por `GET /publicaciones/aranceles/lista?limite=50`[^api-gaceta]. La especificación física de columnas reside en [`gaceta_aranceles.schema.json`](gaceta_aranceles.schema.json) y [`datapackage.yaml`](datapackage.yaml).

El archivo materializado en `data/processed/` contiene **0 filas de datos** (solo cabecera) porque el endpoint devolvió respuesta vacía/bloqueada en `task-34` y la sonda M1 recibió `HTTP 403` (`cf-mitigated: challenge`) antes de llegar a este recurso.[^reporte-reconciliacion] No contiene datos personales (`has_personal_data: false`).

[^api-gaceta]: Descriptor del servicio `services/gaceta-comercio-api.md`.
[^reporte-reconciliacion]: Auditoría de pendientes en `data/processed/reconciliation_report.json`.
