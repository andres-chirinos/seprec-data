# Datasets

Conjuntos de datos procesados y auditados ubicados en `data/processed/` (fuera de `knowledge/` para respetar el límite de 50 MiB), descritos con contratos `datapackage/2.0` y `tableschema/2.0`.

* [Publicaciones de la Gaceta Electrónica de Comercio](gaceta-publicaciones.md) - Serie semestral de publicaciones mercantiles con atribución de categoría, subtipo (`SIN_SUBTIPO`) y matrícula.
* [Catálogos paramétricos de la Gaceta](gaceta-catalogos.md) - Subtipos paramétricos verificados devueltos por `POST /api/publicaciones/catalogos/lista`.
* [Aranceles de publicación de la Gaceta](gaceta-aranceles.md) - Esquema tarifario oficial de publicaciones (actualmente vacío por bloqueo Cloudflare 403 en la sonda M1).
* [Manifiesto de detalle y PDF de la Gaceta](gaceta-detalle-manifest.md) - Metadatos de detalle por publicación con control de integridad PDF (`sha256_pdf`, `bytes_pdf`, `base64_length`).
* [Resumen del Directorio de Empresas SEPREC](seprec-empresas-resumen.md) - Tabla resumen normalizada de empresas vinculada a INE DPA, sin teléfonos ni correos crudos de `contactos`.
