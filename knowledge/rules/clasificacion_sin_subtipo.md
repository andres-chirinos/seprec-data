---
type: Rule
title: "Clasificación explícita `SIN_SUBTIPO` (preservación `1:0`)"
description: "Regla de auditoría que asigna el código centinela `SIN_SUBTIPO` a publicaciones no atribuidas a un subtipo paramétrico, evitando descartes silenciosos."
tags:
  - rule
  - gaceta
  - calidad
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: api-gaceta
    resource: "/services/gaceta-comercio-api.md"
    title: "Comportamiento de POST /publicaciones en la API de la Gaceta"
  - id: reporte-reconciliacion
    resource: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/reconciliation_report.json"
    title: "Reporte de reconciliación semestral y conteos"
---

# Clasificación explícita `SIN_SUBTIPO` (preservación `1:0`)

Las filas devueltas por `POST /api/publicaciones` no incluyen los campos `categoria` ni `tipoPublicacion`[^api-gaceta]. Para enriquecer cada registro sin pérdidas silenciosas:

1. El extractor `seprec-data gaceta` realiza pasadas filtradas por `(semestre, categoria, tipoPublicacion)` para cada subtipo devuelto por `POST /publicaciones/catalogos/lista`.
2. Posteriormente ejecuta una pasada general por categoría (sin filtro `tipoPublicacion`) y realiza `upsert` idempotente por `id`.
3. Toda publicación presente en la pasada general (o en muestras literales de `task-34` sin metadato de consulta) que no haya quedado atribuida a un subtipo concreto recibe `tipo_publicacion_codigo: "SIN_SUBTIPO"` y `tipo_publicacion_nombre: "Sin subtipo asignado en catálogo"`.
4. Si una corrida posterior captura el registro bajo un subtipo real, `upsert_records_by_id` reemplaza `SIN_SUBTIPO` por el subtipo específico, preservando el total auditado en `reconciliation_report.json`[^reporte-reconciliacion].

[^api-gaceta]: Descriptor del servicio `services/gaceta-comercio-api.md`.
[^reporte-reconciliacion]: Auditoría de reconciliación en `data/processed/reconciliation_report.json`.
