---
type: Classification
title: "Tipos de unidad económica"
description: "Formas jurídicas de SEPREC con código verificado para `EMPRESA UNIPERSONAL` (`18`/`01`) y denominaciones adicionales citadas desde `gh-pages` sin códigos inventados."
resource: "/classifications/tipos_unidad_economica.csv"
tags:
  - classification
  - seprec
  - empresas
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: sample-426118
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/example/result_426118_439571.json"
    title: "Muestra real 426118/439571 (id=18 EMPRESA UNIPERSONAL)"
  - id: nb-analisis
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/analisis_seprec.ipynb"
    title: "Muestra embebida id=28690 (id=18, codigo=01)"
  - id: gh-pages-tipo-ue
    resource: "https://github.com/andres-chirinos/seprec-data/blob/f281f5100f1782d8ecfd37763bf23bae65506099/data/por_tipo_ue.json"
    title: "Agregado por_tipo_ue.json en rama gh-pages (commit f281f51)"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /classifications/datapackage.yaml
      sha256: "0f98bdb73a1c31b7fa633285fb3a554a93ad2ebd2c34f8a6332c5471e19168fa"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /classifications/tipos_unidad_economica.schema.json
      sha256: "8aa933c52b56ba23b232453218d246f268c83d521a001c1fe2e1dbde9d95efe7"
      format: json
  distributions:
    - path: /classifications/tipos_unidad_economica.csv
      sha256: "4ed8a07130b8cc311f8c51805363077049f0d30d9f72d5cdcc238bdffd4d9bf9"
      byte_size: 929
      media_type: text/csv
      format: csv
  relations:
    - predicate: skos:related
      path: /concepts/empresa-comercial.md
---

# Tipos de unidad económica

Lista en [`tipos_unidad_economica.csv`](tipos_unidad_economica.csv) (contrato [`tipos_unidad_economica.schema.json`](tipos_unidad_economica.schema.json)). Únicamente `EMPRESA UNIPERSONAL` dispone de identificador numérico y código verificados en respuestas JSON reales (`id=18`[^sample-426118], `codigo=01`[^nb-analisis]).

Las otras siete denominaciones provienen textualmente de `data/por_tipo_ue.json` en la rama `gh-pages` (commit `f281f5100f1782d8ecfd37763bf23bae65506099`)[^gh-pages-tipo-ue] y mantienen `id_tipo_unidad_economica` y `codigo_tipo_unidad_economica` vacíos hasta que puedan observarse en respuestas crudas de la API.

[^sample-426118]: Archivo real `example/result_426118_439571.json`.
[^nb-analisis]: Registro embebido `id=28690` en `notebook/analisis_seprec.ipynb` (línea 225).
[^gh-pages-tipo-ue]: `data/por_tipo_ue.json` en rama `gh-pages`, commit `f281f5100f1782d8ecfd37763bf23bae65506099`.
