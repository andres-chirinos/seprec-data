---
type: Concept
title: "Registro de Comercio (Ley N.º 1398)"
description: "Marco normativo boliviano de publicidad registral mercantil bajo el cual el SEPREC administra el registro y la Gaceta Electrónica de Comercio."
tags:
  - concept
  - normativa
  - ley-1398
  - seprec
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: portal-gaceta
    resource: "https://gacetadecomercio.gob.bo/"
    title: "Portal oficial del Registro de Comercio / Gaceta Electrónica"
  - id: repo-extract
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/extract.ipynb"
    title: "Extracción pública documentada en notebook/extract.ipynb"
x-odkn:
  relations:
    - predicate: skos:related
      path: /concepts/gaceta-electronica-comercio.md
    - predicate: skos:related
      path: /concepts/empresa-comercial.md
---

# Registro de Comercio (Ley N.º 1398)

La Ley N.º 1398 de Registro de Comercio de Bolivia regula la administración pública de la matrícula mercantil y la publicidad de los actos societarios a través del Servicio Plurinacional de Registro de Comercio (SEPREC)[^portal-gaceta].

Por tratarse de un registro público de consulta abierta, el paquete adopta el techo de sensibilidad `TLP:CLEAR`. No obstante, dado que la información de empresas unipersonales incluye nombres y referencias de contacto de personas naturales, la gobernanza Layer 3 distingue `has_personal_data: true` y mantiene la exclusión de teléfonos y correos crudos documentada en el repositorio[^repo-extract].

[^portal-gaceta]: Portal institucional `https://gacetadecomercio.gob.bo/`.
[^repo-extract]: Fuente histórica `notebook/extract.ipynb`.
