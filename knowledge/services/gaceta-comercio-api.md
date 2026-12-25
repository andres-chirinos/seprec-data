---
type: API Endpoint
title: "API de la Gaceta Electrónica de Comercio"
description: "Servicio REST de solo lectura expuesto por SEPREC para consultar publicaciones comerciales, catálogos paramétricos, aranceles y documentos PDF en Base64."
resource: "https://servicios.seprec.gob.bo/api/publicaciones"
tags:
  - api
  - service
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
    title: "Portal oficial de la Gaceta Electrónica de Comercio"
  - id: reporte-reconciliacion
    resource: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/reconciliation_report.json"
    title: "Reporte de reconciliación y sonda M1 (HTTP 403 Cloudflare)"
x-odkn:
  contracts:
    - standard: openapi/3.1.0
      path: /services/gaceta-comercio-api.openapi.yaml
      sha256: "2afedad049b49f35ee635dccecf2ba65fc8f8d1529ddf6093176afdb5df0092a"
      format: yaml
  relations:
    - predicate: skos:related
      path: /concepts/gaceta-electronica-comercio.md
    - predicate: skos:related
      path: /datasets/gaceta-publicaciones.md
    - predicate: skos:related
      path: /services/seprec-empresas-api.md
---

# API de la Gaceta Electrónica de Comercio

El servicio respalda el portal oficial [Gaceta Electrónica de Comercio](https://gacetadecomercio.gob.bo/)[^portal-gaceta] y se especifica íntegramente en el contrato técnico [`gaceta-comercio-api.openapi.yaml`](gaceta-comercio-api.openapi.yaml) (OpenAPI 3.1.0).

## Operación y límites observados

- **Cabecera requerida:** `Origin: https://gacetadecomercio.gob.bo`.
- **Paginación y rangos:** `POST /publicaciones` acepta `limite` entre `10` y `100` y `fecha: "5"` con `fechaInicial`/`fechaFinal` en `YYYY-MM-DD`. El universo observado en `task-34` alcanzó `233,054` publicaciones desde `2017-06-14` (`15,400` entre `2026-06-24` y `2026-12-24`; `14,175` en `2026-H2`).
- **Catálogos sin subcatálogo:** `POST /publicaciones/catalogos/lista` puede devolver `HTTP 204` o cuerpo vacío para `"3"` (`MEMORIAS`) y `"4"` (`BALANCES`), lo cual se trata sin error.
- **Protección perimetral (`fail-closed`):** ante `HTTP 403` (`cf-mitigated: challenge` / Turnstile) o `HTTP 429`, el extractor detiene la ejecución guardando checkpoint y sale con código `42` (registrado en `reconciliation_report.json`[^reporte-reconciliacion]). No se intenta evadir retos ni CAPTCHAs.

[^portal-gaceta]: Portal web público de la Gaceta Electrónica de Comercio (`https://gacetadecomercio.gob.bo/`).
[^reporte-reconciliacion]: Auditoría de reconciliación y resultado de la sonda M1 en `data/processed/reconciliation_report.json`.
