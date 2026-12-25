---
type: Rule
title: "Mapeo de departamentos SEPREC hacia INE DPA"
description: "Regla metodológica que restringe el crosswalk numérico a IDs internos verificados y documenta la normalización de nombres departamentales sin acentos."
tags:
  - rule
  - ine-dpa
  - crosswalk
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: sample-426118
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/example/result_426118_439571.json"
    title: "Respuesta real SEPREC (codDepartamento.id=421, COCHABAMBA)"
  - id: nb-analisis
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/analisis_seprec.ipynb"
    title: "Registro embebido id=28690 (codDepartamento.id=420, codigo=02, LA PAZ)"
  - id: ine-dpa-upstream
    resource: "https://github.com/andres-chirinos/datos-bo/blob/main/knowledge/bundles/ine-dpa/departamentos.csv"
    title: "Catálogo oficial departamentos.csv en andres-chirinos/datos-bo"
---

# Mapeo de departamentos SEPREC hacia INE DPA

Esta regla rige la tabla [Crosswalk de departamentos SEPREC a INE DPA](../crosswalks/departamentos_seprec_a_ine_dpa.md) y la transformación `ine_dpa_codigo` en `src/seprec_data/empresas.py`.

## Criterio de inclusión estricta (`source_code` numérico)

1. Solo se incorporan pares `id_direccion_departamento` → `codigo_ine` observados literalmente en respuestas JSON reales de la API de SEPREC:
   - `420` → `02` (`LA PAZ`, `codigo_direccion_departamento: "02"`)[^nb-analisis].
   - `421` → `03` (`COCHABAMBA`)[^sample-426118].
2. Los 7 IDs internos faltantes no se infieren por aritmética secuencial; deben añadirse únicamente tras ser observados en respuestas reales de `buscarEmpresas` o `informacionBasicaEmpresa`.
3. La fecha `valid_from: 2025-08-30` corresponde a la fecha de commit más temprana donde los archivos fuente del repositorio registran dichas equivalencias, con `valid_to` abierto (vacío).

## Respaldo por código de 2 dígitos o nombre normalizado

Cuando un registro carece de `id_direccion_departamento` verificado en el crosswalk pero incluye `codDepartamento.codigo` (`"01"`..`"09"`) o `nombre_direccion_departamento`, se normalizan acentos y espacios (por ejemplo `"POTOSI"` → `"05"` `Potosí`) contra [Departamentos de Bolivia (INE DPA)](../classifications/departamentos_ine_dpa.md)[^ine-dpa-upstream]. Si ninguno coincide, `ine_dpa_codigo` queda vacío sin descartar la fila.

[^sample-426118]: Archivo real `example/result_426118_439571.json`.
[^nb-analisis]: Registro embebido en `notebook/analisis_seprec.ipynb` (línea 225).
[^ine-dpa-upstream]: `knowledge/bundles/ine-dpa/departamentos.csv` en `andres-chirinos/datos-bo`.
