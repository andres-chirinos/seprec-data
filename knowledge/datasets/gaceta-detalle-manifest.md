---
type: Dataset
title: "Manifiesto de Detalle y PDF de la Gaceta"
description: "Registro tabular de metadatos extendidos y control de integridad de documentos PDF obtenidos bajo demanda desde la Gaceta Electrónica."
resource: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_detalle_manifest.csv"
tags:
  - dataset
  - gaceta
  - pdf
  - manifest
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
    title: "Reporte de reconciliación y manifiesto de muestras"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /datasets/datapackage.yaml
      sha256: "3b51c4a911f65cdd82247d9d9c4aa669373f8530e0f4acdc2b5ed9a9d640735f"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /datasets/gaceta_detalle_manifest.schema.json
      sha256: "1ecfce48068c2cc728c701e5d46bcb3566fc949e577b42e6bea2c6306350bec1"
      format: json
  distributions:
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_detalle_manifest.csv"
      sha256: "6eefb28f46966a244ab579c44109eced2d53e7bfcc3a4d4e8ba6d678d1e95559"
      byte_size: 601
      media_type: text/csv
      format: csv
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_detalle_manifest.parquet"
      sha256: "0ec6fb090b0868f2df9acbebc5166fa3781d4ed8d36681c106ba0eed9dd717ab"
      byte_size: 6033
      media_type: application/vnd.apache.parquet
      format: parquet
  lineage:
    - relation: prov:wasDerivedFrom
      path: /services/gaceta-comercio-api.md
  relations:
    - predicate: skos:related
      path: /datasets/gaceta-publicaciones.md
---

# Manifiesto de Detalle y PDF de la Gaceta

Registra el resultado del subcomando `seprec-data gaceta-detail` sobre `GET /publicaciones/{id}`[^api-gaceta]. Los binarios `.pdf` decodificados se almacenan exclusivamente en `data/raw/pdfs/` (ignorado en Git). La definición técnica de columnas y tipos reside en [`gaceta_detalle_manifest.schema.json`](gaceta_detalle_manifest.schema.json) y [`datapackage.yaml`](datapackage.yaml).

La muestra actual contiene la metadata observada en `task-34` para `id=233224` (`tiene_pdf=true`, `base64_length=8039832`); los campos `pdf_path`, `sha256_pdf` y `bytes_pdf` permanecen vacíos porque los bytes binarios del PDF no están en disco ni fueron recuperables tras el bloqueo Cloudflare 403.[^reporte-reconciliacion]

Por incluir campos de texto completo y denominaciones que pueden involucrar personas naturales, declara `has_personal_data: true` y `allow_external_llm_context: false`.

[^api-gaceta]: Descriptor del servicio `services/gaceta-comercio-api.md`.
[^reporte-reconciliacion]: Estado de captura pendiente en `data/processed/reconciliation_report.json`.
