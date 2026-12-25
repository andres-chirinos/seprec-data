---
type: Variable
title: "ID de estado de matrícula (`id_estado_actualizacion`)"
description: "Identificador numérico interno SEPREC del estado de renovación de matrícula (`16` renovada, `17` no renovada)."
resource: "/datasets/datapackage.yaml#seprec_empresas_resumen/id_estado_actualizacion"
tags:
  - variable
  - seprec
  - matricula
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: dp-datasets
    resource: "/datasets/datapackage.yaml"
    title: "Data Package de datasets procesados"
  - id: cls-estados
    resource: "/classifications/estados_matricula.md"
    title: "Estados de matrícula comercial"
x-odkn:
  relations:
    - predicate: skos:closeMatch
      path: /classifications/estados_matricula.md
---

# ID de estado de matrícula (`id_estado_actualizacion`)

Vincula el estado de actualización declarado en `datapackage.yaml`[^dp-datasets] con los valores verificados en [Estados de matrícula comercial](../classifications/estados_matricula.md)[^cls-estados]. Se declara `skos:closeMatch` mientras el dominio completo de códigos no sea capturado desde la API en vivo.

[^dp-datasets]: Contrato `datasets/datapackage.yaml`.
[^cls-estados]: Clasificación `classifications/estados_matricula.md`.
