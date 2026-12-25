---
type: Dataset
title: "Resumen del Directorio de Empresas SEPREC"
description: "Tabla resumen normalizada de empresas y establecimientos SEPREC enlazada a INE DPA, excluyendo teléfonos y correos crudos de contactos."
resource: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/seprec_empresas_resumen.csv"
tags:
  - dataset
  - empresas
  - seprec
  - "TLP:CLEAR"
status: draft
generated:
  by: "antigravity/odkn-v0.4"
  at: "2026-12-25T00:26:15Z"
sources:
  - id: api-empresas
    resource: "/services/seprec-empresas-api.md"
    title: "API del Directorio de Empresas SEPREC"
  - id: sample-426118
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/example/result_426118_439571.json"
    title: "Muestra real informacionBasicaEmpresa (426118/439571)"
  - id: nb-extract
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/extract.ipynb"
    title: "Cuaderno de extracción original SEPREC (extract.ipynb)"
  - id: nb-analisis
    resource: "https://github.com/andres-chirinos/seprec-data/blob/main/notebook/analisis_seprec.ipynb"
    title: "Muestra embebida id=28690 en analisis_seprec.ipynb"
  - id: gh-pages-snapshot
    resource: "https://github.com/andres-chirinos/seprec-data/tree/f281f5100f1782d8ecfd37763bf23bae65506099/data"
    title: "Instantánea verificada del directorio SEPREC en gh-pages (empresas_geo.json y empresas_sample.json)"
x-odkn:
  metadata:
    - standard: datapackage/2.0
      path: /datasets/datapackage.yaml
      sha256: "3b51c4a911f65cdd82247d9d9c4aa669373f8530e0f4acdc2b5ed9a9d640735f"
      format: yaml
  contracts:
    - standard: tableschema/2.0
      path: /datasets/seprec_empresas_resumen.schema.json
      sha256: "404dda564ba087ceb93bcd0c794790dd19754c87009c6ed5ef628a61d36f3704"
      format: json
  distributions:
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/seprec_empresas_resumen.csv"
      sha256: "9b4a0892127b51f115ec4b3e43ae88d47d626b13b1d85a8e5c992fa493fd56db"
      byte_size: 4552867
      media_type: text/csv
      format: csv
    - ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/seprec_empresas_resumen.parquet"
      sha256: "d16b84d841864c19b462727f6bee266c1d3eac00dc57001f34a71486424974d7"
      byte_size: 1069511
      media_type: application/vnd.apache.parquet
      format: parquet
  lineage:
    - relation: prov:wasDerivedFrom
      path: /services/seprec-empresas-api.md
    - relation: prov:used
      path: /crosswalks/departamentos_seprec_a_ine_dpa.md
  relations:
    - predicate: skos:related
      path: /datasets/gaceta-publicaciones.md
    - predicate: skos:related
      path: /classifications/departamentos_ine_dpa.md
---

# Resumen del Directorio de Empresas SEPREC

Consolida la extracción del servicio [API del Directorio de Empresas SEPREC](../services/seprec-empresas-api.md)[^api-empresas] migrada desde `notebook/extract.ipynb`[^nb-extract] y `notebook/analisis_seprec.ipynb`[^nb-analisis], corrigiendo los 6 errores catalogados en la lógica original (caída tras estado no 200, `maxpages`, unidades de `faltantes`, `total_data` no inicializado, desalineación de `jsonpath_ng` y DataFrame sin aplanar). La estructura contractual reside en [`seprec_empresas_resumen.schema.json`](seprec_empresas_resumen.schema.json) y [`datapackage.yaml`](datapackage.yaml).

## Muestras verificadas y privacidad

Materializa **19,375 empresas reales** normalizadas: los dos registros locales (`id=426118` / `id_establecimiento=439571`, Cochabamba `421` → `03`[^sample-426118], e `id=28690`, La Paz `420` → `02`, `matricula_anterior="00029556"`[^nb-analisis]) más la instantánea real de la rama `gh-pages` (`empresas_geo.json`, 15,000 registros georreferenciados en los 9 departamentos, y `empresas_sample.json`, 5,000 registros con matrícula comercial donde 244 coincidencias unívocas enriquecieron las filas georreferenciadas y el resto se anexó como `MAT-<matricula>`)[^gh-pages-snapshot]. En total se incluyen **15,001 empresas georreferenciadas** dentro de Bolivia.

Los teléfonos y correos crudos de `contactos` han sido **excluidos** de esta tabla resumen, exponiendo únicamente indicadores booleanos codificados como texto (`"true"`/`"false"`/`""`) para `tiene_telefono`, `tiene_correo` y `es_persona_natural_pii` (a diferencia del campo booleano nativo `tiene_pdf` en Parquet de `gaceta_detalle_manifest`). Dado que el conjunto incluye registros `EMPRESA UNIPERSONAL` (personas naturales), el hint de gobernanza declara `has_personal_data: true` y `allow_external_llm_context: false`.

[^api-empresas]: Descriptor del servicio `services/seprec-empresas-api.md`.
[^sample-426118]: Archivo real `example/result_426118_439571.json`.
[^nb-extract]: Cuaderno histórico `notebook/extract.ipynb` preservado intacto como fuente documental.
[^nb-analisis]: Registro embebido en `notebook/analisis_seprec.ipynb` (línea 225).
[^gh-pages-snapshot]: Instantánea curada de `data/empresas_geo.json` y `data/empresas_sample.json` en la rama `gh-pages` (commit `f281f5100f1782d8ecfd37763bf23bae65506099`).
