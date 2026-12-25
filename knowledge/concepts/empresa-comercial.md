---
type: Concept
title: "Empresa Comercial"
description: "Unidad económica inscrita en el Registro de Comercio de Bolivia, incluyendo personas jurídicas societarias y empresas unipersonales."
tags:
  - concept
  - empresa
  - seprec
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: nb-extract
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/extract.ipynb"
    title: "Cuaderno extract.ipynb (buscador y ficha de empresas)"
  - id: nb-analisis
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/analisis_seprec.ipynb"
    title: "Cuaderno analisis_seprec.ipynb (estructura de unidad económica)"
x-odkn:
  relations:
    - predicate: skos:related
      path: /concepts/registro-comercio-ley-1398.md
    - predicate: skos:related
      path: /classifications/tipos_unidad_economica.md
    - predicate: skos:related
      path: /datasets/seprec-empresas-resumen.md
---

# Empresa Comercial

Representa a toda persona natural o jurídica que ejerce actividad comercial formal registrada en SEPREC, según la estructura extraída en `notebook/extract.ipynb`[^nb-extract] y normalizada en `notebook/analisis_seprec.ipynb`[^nb-analisis].

Las formas jurídicas observadas se catalogan en [Tipos de unidad económica](../classifications/tipos_unidad_economica.md). Cuando la unidad es `EMPRESA UNIPERSONAL`, la razón social y los datos de contacto pueden identificar a una persona natural, motivo por el cual el dataset resumen excluye teléfonos y correos crudos y activa `has_personal_data: true` en Layer 3.

[^nb-extract]: Cuaderno histórico `notebook/extract.ipynb`.
[^nb-analisis]: Cuaderno histórico `notebook/analisis_seprec.ipynb`.
