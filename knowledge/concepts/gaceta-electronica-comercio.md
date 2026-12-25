---
type: Concept
title: "Gaceta Electrónica de Comercio"
description: "Portal público oficial de Bolivia donde se difunden actos societarios, convocatorias, memorias y balances comerciales inscritos ante SEPREC."
resource: "https://gacetadecomercio.gob.bo/"
tags:
  - concept
  - gaceta
  - seprec
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: portal-gaceta
    resource: "https://gacetadecomercio.gob.bo/"
    title: "Portal oficial Gaceta Electrónica de Comercio"
  - id: api-gaceta
    resource: "/services/gaceta-comercio-api.md"
    title: "Descriptor de API de la Gaceta Electrónica de Comercio"
x-odkn:
  relations:
    - predicate: skos:related
      path: /concepts/registro-comercio-ley-1398.md
    - predicate: skos:related
      path: /datasets/gaceta-publicaciones.md
    - predicate: skos:related
      path: /concepts/publicacion-comercial.md
---

# Gaceta Electrónica de Comercio

La Gaceta Electrónica de Comercio (`gacetadecomercio.gob.bo`)[^portal-gaceta] constituye el medio digital oficial de publicidad registral mercantil en Bolivia, alimentado por los servicios REST documentados en [API de la Gaceta Electrónica de Comercio](../services/gaceta-comercio-api.md)[^api-gaceta].

Cada publicación se organiza en una de cuatro categorías (`INSTRUMENTOS`, `CONVOCATORIAS Y AVISOS`, `MEMORIAS`, `BALANCES`), se vincula a una unidad económica mediante `matricula` y `matricula_anterior`, y suele acompañarse de un documento PDF verificable.

[^portal-gaceta]: Portal público `https://gacetadecomercio.gob.bo/`.
[^api-gaceta]: Servicio `services/gaceta-comercio-api.md`.
