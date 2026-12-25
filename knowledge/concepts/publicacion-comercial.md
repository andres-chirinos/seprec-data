---
type: Concept
title: "Publicación Comercial"
description: "Registro público individual de constitución, modificación, aumento o transferencia de capital, convocatoria, memoria o balance difundido en la Gaceta."
tags:
  - concept
  - gaceta
  - publicacion
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: api-gaceta
    resource: "/services/gaceta-comercio-api.md"
    title: "Estructura de PublicacionRow y PublicacionDetalleResponse"
  - id: regla-sin-subtipo
    resource: "/rules/clasificacion_sin_subtipo.md"
    title: "Atribución explícita SIN_SUBTIPO cuando falta subtipo de catálogo"
x-odkn:
  relations:
    - predicate: skos:related
      path: /concepts/gaceta-electronica-comercio.md
    - predicate: skos:related
      path: /datasets/gaceta-publicaciones.md
    - predicate: skos:related
      path: /classifications/gaceta_categorias.md
---

# Publicación Comercial

Cada asiento difundido en la Gaceta Electrónica de Comercio documenta un acto con relevancia jurídica frente a terceros (por ejemplo, transferencia de cuotas de capital o memoria anual de una sociedad anónima)[^api-gaceta].

Su fecha de publicación permite el particionado semestral (`YYYY-H1` / `YYYY-H2`) y su código paramétrico clasifica el acto cuando ha sido recuperado por subtipo; en caso contrario se preserva explícitamente como `SIN_SUBTIPO`[^regla-sin-subtipo].

[^api-gaceta]: Contrato del servicio `services/gaceta-comercio-api.md`.
[^regla-sin-subtipo]: Regla `rules/clasificacion_sin_subtipo.md`.
