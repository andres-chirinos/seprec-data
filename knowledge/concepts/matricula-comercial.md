---
type: Concept
title: "Matrícula Comercial"
description: "Clave registral de texto (actual y anterior con ceros a la izquierda) que vincula el Directorio de Empresas SEPREC con la Gaceta Electrónica."
tags:
  - concept
  - matricula
  - seprec
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: nb-analisis
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/analisis_seprec.ipynb"
    title: "Registro embebido id=28690 con matricula=None y matricula_anterior=00029556"
  - id: api-gaceta
    resource: "/services/gaceta-comercio-api.md"
    title: "Presencia de empresa.matricula y empresa.matriculaAnterior en la Gaceta"
x-odkn:
  relations:
    - predicate: skos:related
      path: /classifications/estados_matricula.md
    - predicate: skos:related
      path: /variables/matricula.md
    - predicate: skos:related
      path: /variables/matricula_anterior.md
---

# Matrícula Comercial

Identificador único otorgado por el Registro de Comercio que permite enlazar longitudinalmente los registros del directorio empresarial con las publicaciones de la Gaceta[^api-gaceta].

Durante la transición registral pueden coexistir `matricula` (formato actualizado) y `matricula_anterior` (cadena de 8 dígitos con ceros a la izquierda, como `"00029556"` cuando `matricula` es nula[^nb-analisis]). Por ello ambos campos deben almacenarse y consultarse siempre como texto (`all_varchar=true` en DuckDB).

[^nb-analisis]: Registro embebido `id=28690` en `notebook/analisis_seprec.ipynb` (línea 225).
[^api-gaceta]: Descriptor del servicio `services/gaceta-comercio-api.md`.
