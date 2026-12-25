---
type: Variable
title: "Matrícula comercial vigente (`matricula`)"
description: "Identificador registral comercial actual preservado como cadena para enlazar Gaceta y Directorio SEPREC."
resource: "/datasets/datapackage.yaml#gaceta_publicaciones/matricula"
tags:
  - variable
  - seprec
  - gaceta
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: dp-datasets
    resource: "/datasets/datapackage.yaml"
    title: "Data Package de datasets procesados"
  - id: concepto-matricula
    resource: "/concepts/matricula-comercial.md"
    title: "Concepto de Matrícula Comercial"
x-odkn:
  relations:
    - predicate: skos:related
      path: /concepts/matricula-comercial.md
---

# Matrícula comercial vigente (`matricula`)

Clave principal de vinculación entre [Publicaciones de la Gaceta Electrónica de Comercio](../datasets/gaceta-publicaciones.md) y [Resumen del Directorio de Empresas SEPREC](../datasets/seprec-empresas-resumen.md)[^dp-datasets]. Su semántica registral se define en [Matrícula Comercial](../concepts/matricula-comercial.md)[^concepto-matricula].

El tipo físico reside exclusivamente en `gaceta_publicaciones.schema.json`. Puede presentarse vacía en registros históricos antiguos, en cuyo caso debe recurrirse a `matricula_anterior` mediante `LEFT JOIN`.

[^dp-datasets]: Contrato `datasets/datapackage.yaml`.
[^concepto-matricula]: Concepto `concepts/matricula-comercial.md`.
