---
type: Variable
title: "Código de subtipo de publicación (`tipo_publicacion_codigo`)"
description: "Código paramétrico del acto publicado o centinela `SIN_SUBTIPO` cuando el registro carece de atribución en catálogo."
resource: "/datasets/datapackage.yaml#gaceta_publicaciones/tipo_publicacion_codigo"
tags:
  - variable
  - gaceta
  - subtipos
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: dp-datasets
    resource: "/datasets/datapackage.yaml"
    title: "Data Package de datasets procesados"
  - id: cls-subtipos
    resource: "/classifications/gaceta_subtipos.md"
    title: "Subtipos de publicación de la Gaceta"
x-odkn:
  relations:
    - predicate: skos:closeMatch
      path: /classifications/gaceta_subtipos.md
---

# Código de subtipo de publicación (`tipo_publicacion_codigo`)

Enlaza cada publicación en `datapackage.yaml`[^dp-datasets] con los códigos paramétricos observados en [Subtipos de publicación de la Gaceta](../classifications/gaceta_subtipos.md)[^cls-subtipos].

Se utiliza `skos:closeMatch` (no `skos:exactMatch`) porque solo se han capturado literalmente 6 de los 22+ subtipos reportados en `task-34` y el campo admite el valor centinela `SIN_SUBTIPO` conforme a la regla [Clasificación explícita `SIN_SUBTIPO`](../rules/clasificacion_sin_subtipo.md).

[^dp-datasets]: Contrato `datasets/datapackage.yaml`.
[^cls-subtipos]: Clasificación `classifications/gaceta_subtipos.md`.
