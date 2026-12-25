---
type: API Endpoint
title: "API del Directorio de Empresas SEPREC"
description: "Servicio REST de solo lectura para búsqueda de unidades económicas y consulta de información básica de establecimiento en SEPREC."
resource: "https://servicios.seprec.gob.bo/api/empresas/buscarEmpresas"
tags:
  - api
  - service
  - empresas
  - seprec
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: nb-extract
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/extract.ipynb"
    title: "Cuaderno de extracción original SEPREC (extract.ipynb)"
  - id: nb-analisis
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/analisis_seprec.ipynb"
    title: "Cuaderno de análisis y esquema JSONPath (analisis_seprec.ipynb)"
  - id: sample-426118
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/example/result_426118_439571.json"
    title: "Muestra real de informacionBasicaEmpresa (426118/439571)"
x-odkn:
  contracts:
    - standard: openapi/3.1.0
      path: /services/seprec-empresas-api.openapi.yaml
      sha256: "72de593919f7716246a1fb724713c31a49334b0872a077b488f2ebec43d01cff"
      format: yaml
  relations:
    - predicate: skos:related
      path: /concepts/empresa-comercial.md
    - predicate: skos:related
      path: /datasets/seprec-empresas-resumen.md
    - predicate: skos:related
      path: /services/gaceta-comercio-api.md
---

# API del Directorio de Empresas SEPREC

El contrato técnico [`seprec-empresas-api.openapi.yaml`](seprec-empresas-api.openapi.yaml) (OpenAPI 3.1.0) describe los endpoints de búsqueda (`GET /empresas/buscarEmpresas`) y ficha básica (`GET /empresas/informacionBasicaEmpresa/{empresa_id}/establecimiento/{idEstablecimiento}`) documentados en `notebook/extract.ipynb`[^nb-extract], `notebook/analisis_seprec.ipynb`[^nb-analisis] y la respuesta real `example/result_426118_439571.json`[^sample-426118].

## Consideraciones de privacidad y calidad

- El identificador de empresa (`empresa_id`) y el de establecimiento (`idEstablecimiento`) pueden ser distintos (`426118` frente a `439571`).
- La ficha básica devuelve un arreglo `contactos` con teléfonos y correos personales; la tubería `seprec-data empresas` excluye esos valores crudos de [Resumen del Directorio de Empresas SEPREC](../datasets/seprec-empresas-resumen.md).
- Al igual que el servicio de la Gaceta, el cliente HTTP opera con `fail-closed` ante `HTTP 403` (`cf-mitigated: challenge`) o `HTTP 429`.

[^nb-extract]: Cuaderno histórico `notebook/extract.ipynb` preservado intacto como fuente documental.
[^nb-analisis]: Cuaderno histórico `notebook/analisis_seprec.ipynb` preservado intacto como fuente documental.
[^sample-426118]: Respuesta JSON real capturada en `example/result_426118_439571.json`.
