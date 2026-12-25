---
type: Classification
title: "Estados de matrícula comercial"
description: "Códigos verificados de `codEstadoActualizacion` en SEPREC (`16` renovada y `17`/`1` no renovada)."
resource: "/classifications/estados_matricula.csv"
tags:
  - classification
  - seprec
  - matricula
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: sample-426118
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/example/result_426118_439571.json"
    title: "Muestra real 426118/439571 (id=16 MATRICULA RENOVADA)"
  - id: nb-analisis
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/analisis_seprec.ipynb"
    title: "Muestra embebida id=28690 en analisis_seprec.ipynb (id=17, codigo=1)"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /classifications/datapackage.yaml
      sha256: "0f98bdb73a1c31b7fa633285fb3a554a93ad2ebd2c34f8a6332c5471e19168fa"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /classifications/estados_matricula.schema.json
      sha256: "0fc29d52d6aa8a844af45a929295af80bcc4167fd80820904f8491d51eaca009"
      format: json
  distributions:
    - path: /classifications/estados_matricula.csv
      sha256: "51e51748943e77c77460fa128854be96a88b614c5dfc4fb3638075fe94fc9f76"
      byte_size: 238
      media_type: text/csv
      format: csv
  relations:
    - predicate: skos:related
      path: /concepts/matricula-comercial.md
---

# Estados de matrícula comercial

Tabla controlada en [`estados_matricula.csv`](estados_matricula.csv) (contrato [`estados_matricula.schema.json`](estados_matricula.schema.json)) con los dos estados de renovación verificados en las muestras reales del repositorio: `16` (`MATRICULA RENOVADA`, sin campo `codigo` en `informacionBasicaEmpresa`)[^sample-426118] y `17` / código `1` (`MATRICULA NO RENOVADA`)[^nb-analisis].

[^sample-426118]: Archivo real `example/result_426118_439571.json`.
[^nb-analisis]: Registro embebido `id=28690` en `notebook/analisis_seprec.ipynb` (línea 225).
