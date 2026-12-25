---
type: Variable
title: "Código departamental INE DPA (`ine_dpa_codigo`)"
description: "Código territorial oficial boliviano (`01`..`09`) enlazado exactamente al clasificador federado INE DPA."
resource: "/datasets/datapackage.yaml#seprec_empresas_resumen/ine_dpa_codigo"
tags:
  - variable
  - ine-dpa
  - territorio
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: dp-datasets
    resource: "/datasets/datapackage.yaml"
    title: "Data Package de datasets procesados"
  - id: cls-ine
    resource: "/classifications/departamentos_ine_dpa.md"
    title: "Departamentos de Bolivia (INE DPA)"
x-odkn:
  relations:
    - predicate: dct:conformsTo
      path: /classifications/departamentos_ine_dpa.md
    - predicate: skos:exactMatch
      path: /classifications/departamentos_ine_dpa.md
---

# Código departamental INE DPA (`ine_dpa_codigo`)

Representa el departamento de radicación de cada unidad económica según la codificación oficial de dos dígitos definida en [Departamentos de Bolivia (INE DPA)](../classifications/departamentos_ine_dpa.md)[^cls-ine] y declarada en `datapackage.yaml`[^dp-datasets].

Cuando el registro original solo expone el ID interno de SEPREC, la equivalencia verificada proviene de [Crosswalk de departamentos SEPREC a INE DPA](../crosswalks/departamentos_seprec_a_ine_dpa.md) (`420` → `02`, `421` → `03`).

[^dp-datasets]: Contrato `datasets/datapackage.yaml`.
[^cls-ine]: Clasificación `classifications/departamentos_ine_dpa.md`.
