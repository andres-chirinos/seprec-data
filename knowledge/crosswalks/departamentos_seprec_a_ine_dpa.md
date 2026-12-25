---
type: Crosswalk
title: "Crosswalk de departamentos SEPREC a INE DPA"
description: "Correspondencia independiente `1:1` de identificadores departamentales internos de SEPREC verificados (`420` → `02`, `421` → `03`) hacia códigos INE DPA."
resource: "/crosswalks/departamentos_seprec_a_ine_dpa.csv"
tags:
  - crosswalk
  - xkos
  - ine-dpa
  - seprec
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: regla-mapeo-depto
    resource: "/rules/mapeo_departamentos_seprec_ine.md"
    title: "Regla de mapeo de departamentos SEPREC hacia INE DPA"
  - id: sample-426118
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/example/result_426118_439571.json"
    title: "Evidencia local id_direccion_departamento=421 (COCHABAMBA)"
  - id: nb-analisis
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/analisis_seprec.ipynb"
    title: "Evidencia local id_direccion_departamento=420 (LA PAZ, codigo=02)"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /crosswalks/datapackage.yaml
      sha256: "44d9257028a15a54742b81ccde3b3eb1d4ff129f19f235653b4ce236f10d2ff2"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /crosswalks/departamentos_seprec_a_ine_dpa.schema.json
      sha256: "321a75eb928dcacb3b6058986c5a8bbbff98f029c49dea90086dfd6508757221"
      format: json
  distributions:
    - path: /crosswalks/departamentos_seprec_a_ine_dpa.csv
      sha256: "5a5ff5b89e18c0bebb7ee7e3fb8b97e320c289bcecdce8c8c44d30205ac7e52a"
      byte_size: 193
      media_type: text/csv
      format: csv
  lineage:
    - relation: prov:used
      path: /classifications/departamentos_ine_dpa.md
      title: "Clasificación territorial destino INE DPA (01..09)"
    - relation: prov:used
      path: /services/seprec-empresas-api.md
      title: "Fuente origen de códigos internos codDepartamento.id"
---

# Crosswalk de departamentos SEPREC a INE DPA

Tabla independiente conforme a convenciones XKOS (`source_code` → `target_code` con intervalo semiabierto `[valid_from, valid_to)`) que enlaza los códigos internos `direccion.codDepartamento.id` de SEPREC con [Departamentos de Bolivia (INE DPA)](../classifications/departamentos_ine_dpa.md). El esquema físico reside en [`departamentos_seprec_a_ine_dpa.schema.json`](departamentos_seprec_a_ine_dpa.schema.json).

## Cobertura verificada y pendientes

Solo se incluyen las **dos equivalencias directamente verificadas** en archivos locales del repositorio, siguiendo la [regla de mapeo departamental](../rules/mapeo_departamentos_seprec_ine.md)[^regla-mapeo-depto].

- `420` → `02` (`LA PAZ`), verificado en `notebook/analisis_seprec.ipynb` (línea 225)[^nb-analisis].
- `421` → `03` (`COCHABAMBA`), verificado en `example/result_426118_439571.json`[^sample-426118].

Los **7 identificadores internos restantes** de SEPREC (Chuquisaca, Oruro, Potosí, Tarija, Santa Cruz, Beni y Pando) **no se extrapolan** y quedan pendientes de captura directa desde `SEPREC_RUNNER` o una IP autorizada. Los cruces en DuckDB deben usar `LEFT JOIN` para preservar sin descartes los registros sin mapeo (`1:0`).

[^regla-mapeo-depto]: Criterio metodológico en `rules/mapeo_departamentos_seprec_ine.md`.
[^nb-analisis]: Registro embebido `id=28690` en `notebook/analisis_seprec.ipynb`.
[^sample-426118]: Archivo real `example/result_426118_439571.json`.
