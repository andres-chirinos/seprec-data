---
type: Variable
title: "ID de tipo de unidad económica (`id_tipo_unidad_economica`)"
description: "Identificador interno SEPREC de la forma jurídica societaria o unipersonal (`18` verificado para EMPRESA UNIPERSONAL)."
resource: "/datasets/datapackage.yaml#seprec_empresas_resumen/id_tipo_unidad_economica"
tags:
  - variable
  - seprec
  - empresas
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: dp-datasets
    resource: "/datasets/datapackage.yaml"
    title: "Data Package de datasets procesados"
  - id: cls-tipo-ue
    resource: "/classifications/tipos_unidad_economica.md"
    title: "Tipos de unidad económica"
x-odkn:
  relations:
    - predicate: skos:closeMatch
      path: /classifications/tipos_unidad_economica.md
---

# ID de tipo de unidad económica (`id_tipo_unidad_economica`)

Referencia la forma jurídica de la unidad económica en `datapackage.yaml`[^dp-datasets] frente a [Tipos de unidad económica](../classifications/tipos_unidad_economica.md)[^cls-tipo-ue]. Se mantiene `skos:closeMatch` porque únicamente `18` (`EMPRESA UNIPERSONAL`) cuenta con identificador numérico observado en JSON real.

[^dp-datasets]: Contrato `datasets/datapackage.yaml`.
[^cls-tipo-ue]: Clasificación `classifications/tipos_unidad_economica.md`.
