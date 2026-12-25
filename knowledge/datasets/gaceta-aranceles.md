---
type: Dataset
title: "Aranceles de Publicación de la Gaceta"
description: "Tarifario oficial de publicaciones mercantiles de la Gaceta Electrónica de Comercio (2 tarifas literales capturadas en INSTRUMENTOS)."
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
      sha256: "5406d89304c55cff307340bc2475e37f4c1be56ed6ded936fea187e9ad50959b"
      byte_size: 334
      media_type: text/csv
      format: csv
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/gaceta_aranceles.parquet"
      sha256: "51ee070c312c52fcb0e268f28c50beb79376ca245568c9210a49e68a6128dfcb"
      byte_size: 2083
      media_type: application/vnd.apache.parquet
      format: parquet
  lineage:
    - relation: prov:wasDerivedFrom
      path: /services/gaceta-comercio-api.md
---

# Aranceles de Publicación de la Gaceta

Esquema contractual para las tarifas devueltas por `GET /publicaciones/aranceles/lista?limite=50`[^api-gaceta]. La especificación física de columnas reside en [`gaceta_aranceles.schema.json`](gaceta_aranceles.schema.json) y [`datapackage.yaml`](datapackage.yaml).

El archivo materializado en `data/processed/` contiene **2 tarifas oficiales literales** (`192.00 BOB` para `Aumento de Capital Social` y para `Constitución de Sociedad Comercial S.A., Sociedad en Comandita por Acciones Constituidas por Acto Único o por Suscripción Pública de Acciones` dentro de `INSTRUMENTOS`) capturadas el `2026-12-25` antes del bloqueo `HTTP 403` (`cf-mitigated: challenge`).[^reporte-reconciliacion] No contiene datos personales (`has_personal_data: false`).

[^api-gaceta]: Descriptor del servicio `services/gaceta-comercio-api.md`.
[^reporte-reconciliacion]: Auditoría de pendientes en `data/processed/reconciliation_report.json`.
