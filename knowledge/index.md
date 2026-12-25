---
okf_version: "0.3"
title: "Registro de Comercio de Bolivia — Gaceta Electrónica y Directorio SEPREC"
description: "Paquete ODKN v0.4 y OKF v0.3 que integra publicaciones semestrales de la Gaceta Electrónica de Comercio y el Directorio de Empresas SEPREC vinculados por matrícula y código departamental INE DPA."
license: "CC-BY-4.0"
x-odkn:
  base_uri: https://datos.bo/bundles/seprec-data/
  tlp_ceiling: TLP:CLEAR
  prefixes:
    dct: http://purl.org/dc/terms/
    dcat: http://www.w3.org/ns/dcat#
    skos: http://www.w3.org/2004/02/skos/core#
    prov: http://www.w3.org/ns/prov#
    ine-dpa: https://datos.bo/bundles/ine-dpa/
  type_map:
    Classification: data
    Crosswalk: data
---

# Registro de Comercio de Bolivia — Gaceta Electrónica y Directorio SEPREC

Paquete de conocimiento abierto autodescriptivo (`subpath: knowledge`, listo para federación en `andres-chirinos/datos-bo`) que articula la Gaceta Electrónica de Comercio (`gacetadecomercio.gob.bo`) y el Directorio de Empresas del Servicio Plurinacional de Registro de Comercio (SEPREC), con alcance público bajo la Ley N.º 1398 y clasificación `TLP:CLEAR`.

Los archivos tabulares procesados residen en `data/processed/` fuera de `knowledge/` para respetar el límite operativo de 50 MiB por paquete, y se enlazan mediante URLs verificables con `sha256` y `byte_size`. Las tablas de clasificación y correspondencia viven localmente en UTF-8 sin BOM con saltos de línea LF.

## Servicios
* [Servicios API del Registro de Comercio](services/index.md) - Dos servicios de datos REST de solo lectura (Gaceta Electrónica y Directorio de Empresas SEPREC) con contratos OpenAPI 3.1.0.

## Conjuntos de datos
* [Datasets procesados](datasets/index.md) - Cinco tablas procesadas en CSV y Parquet enlazadas desde `data/processed/` con contratos Table Schema 2.0.

## Clasificaciones y correspondencias
* [Clasificaciones controladas](classifications/index.md) - Departamentos INE DPA, categorías y subtipos verificados de la Gaceta, estados de matrícula y tipos de unidad económica.
* [Correspondencias longitudinales](crosswalks/index.md) - Crosswalk verificado de identificadores departamentales internos SEPREC hacia códigos INE DPA.
* [Reglas metodológicas](rules/index.md) - Criterios documentados de mapeo territorial y atribución explícita de registros sin subtipo.

## Ontología y variables
* [Conceptos de dominio](concepts/index.md) - Definiciones semánticas del marco legal, publicaciones comerciales, matrícula y empresa comercial en Bolivia.
* [Índice de variables Contract-First](variables/index.md) - Catálogo de variables vinculadas determinísticamente a los campos físicos de los contratos.

## Computaciones sancionadas
* [Computaciones DuckDB](computations/index.md) - Tres consultas reproducibles con `all_varchar=true` y preservación `1:0` mediante `LEFT JOIN`.

## Bitácora
* [Registro de cambios](log.md) - Historial cronológico inverso del paquete de conocimiento.
