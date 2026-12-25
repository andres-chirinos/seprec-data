---
type: Variable
title: "Matrícula comercial anterior (`matricula_anterior`)"
description: "Identificador registral histórico de 8 dígitos preservado como cadena con ceros a la izquierda."
resource: "/datasets/datapackage.yaml#gaceta_publicaciones/matricula_anterior"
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

# Matrícula comercial anterior (`matricula_anterior`)

Conserva la matrícula histórica previa (ej. `"00029556"`, `"00144389"`, `"00321046"`) descrita en [Matrícula Comercial](../concepts/matricula-comercial.md)[^concepto-matricula] y declarada en `datapackage.yaml`[^dp-datasets].

Debe leerse siempre con `all_varchar=true` para no perder los ceros iniciales ni romper cruces longitudinales con empresas cuya `matricula` vigente aún no está poblada.

[^dp-datasets]: Contrato `datasets/datapackage.yaml`.
[^concepto-matricula]: Concepto `concepts/matricula-comercial.md`.
