"""Gaceta Electrónica de Comercio extractor, semiannual partitioner, and PDF manifest."""

from __future__ import annotations

import base64
import binascii
import hashlib
import math
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pyarrow as pa

from seprec_data.http_client import PoliteSeprecClient
from seprec_data.transform import (
    _merge_upserted_row,
    atomic_write_bytes,
    normalize_whitespace,
    parse_non_negative_total,
    preserve_code_str,
    upsert_records_by_id,
)

BASE_API = "https://servicios.seprec.gob.bo/api/"
SIN_SUBTIPO_CODE = "SIN_SUBTIPO"
SIN_SUBTIPO_NAME = "Sin subtipo asignado en catálogo"
PRESERVE_TAXONOMY_FIELDS: tuple[str, str, str, str] = (
    "tipo_publicacion_codigo",
    "tipo_publicacion_nombre",
    "categoria_codigo",
    "categoria_nombre",
)
MAX_PDF_BYTES = 50 * 1024 * 1024

CATEGORIAS: dict[str, str] = {
    "1": "INSTRUMENTOS",
    "2": "CONVOCATORIAS Y AVISOS",
    "3": "MEMORIAS",
    "4": "BALANCES",
}

_SEMESTER_RE = re.compile(r"^(\d{4})-H([12])\Z")
_PUB_ID_RE = re.compile(r"^[0-9]+\Z")
_DATE_PREFIX_RE = re.compile(r"^(\d{4})[-/](\d{2})[-/](\d{2})")

GACETA_PUBLICACIONES_COLUMNS: tuple[str, ...] = (
    "id",
    "codigo",
    "titulo",
    "resumen",
    "fecha_publicacion",
    "fecha_publicacion_formato",
    "semestre",
    "categoria_codigo",
    "categoria_nombre",
    "tipo_publicacion_codigo",
    "tipo_publicacion_nombre",
    "matricula",
    "matricula_anterior",
    "razon_social",
    "fuente_captura",
)

GACETA_CATALOGOS_COLUMNS: tuple[str, ...] = (
    "categoria_codigo",
    "categoria_nombre",
    "id_parametrica_categoria",
    "id_parametrica",
    "codigo_parametrica",
    "nombre_parametrica",
    "fuente_captura",
)

GACETA_ARANCELES_COLUMNS: tuple[str, ...] = (
    "categoria_nombre",
    "tipo_publicacion_nombre",
    "monto_bs",
    "moneda",
    "fuente_captura",
)

GACETA_DETALLE_MANIFEST_COLUMNS: tuple[str, ...] = (
    "id",
    "codigo",
    "codigo_anterior",
    "titulo",
    "resumen",
    "texto_completo",
    "fecha_publicacion",
    "fecha_publicacion_formato",
    "archivo_remoto",
    "matricula",
    "matricula_anterior",
    "razon_social",
    "tiene_pdf",
    "pdf_path",
    "sha256_pdf",
    "bytes_pdf",
    "base64_length",
    "fuente_captura",
)

GACETA_DETALLE_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("codigo", pa.string()),
        ("codigo_anterior", pa.string()),
        ("titulo", pa.string()),
        ("resumen", pa.string()),
        ("texto_completo", pa.string()),
        ("fecha_publicacion", pa.string()),
        ("fecha_publicacion_formato", pa.string()),
        ("archivo_remoto", pa.string()),
        ("matricula", pa.string()),
        ("matricula_anterior", pa.string()),
        ("razon_social", pa.string()),
        ("tiene_pdf", pa.bool_()),
        ("pdf_path", pa.string()),
        ("sha256_pdf", pa.string()),
        ("bytes_pdf", pa.int64()),
        ("base64_length", pa.int64()),
        ("fuente_captura", pa.string()),
    ]
)

# Verbatim observed API baseline from task-34 (2026-12-24). Never add unverified rows.
VERIFIED_TASK34_TOTALS: dict[str, Any] = {
    "source": "task-34",
    "total_all_publications": 233054,
    "range_2026_06_24_to_2026_12_24": 15400,
    "range_2026_07_01_to_2026_12_31": 14175,
    "categoria_1_total_pubs": 95721,
    "categoria_1_catalog_items_reported": 13,
    "categoria_1_catalog_items_captured": 3,
    "categoria_2_total_pubs": 127484,
    "categoria_2_catalog_items_reported": 9,
    "categoria_2_catalog_items_captured": 3,
    "categoria_3_status": "empty_or_blocked_in_task_34",
    "categoria_4_status": "empty_or_blocked_in_task_34",
    "aranceles_status": "empty_or_blocked_in_task_34",
    "api_limit_min": 10,
    "api_limit_max": 100,
}

VERIFIED_TASK34_PUBLICACIONES_RAW: tuple[dict[str, Any], ...] = (
    {
        "id": "233224",
        "codigo": "128330/2026",
        "titulo": "Transferencia de Cuotas de Capital",
        "resumen": "ESCRITURA PÚBLICA SOBRE TRANSFERENCIA DE CUOTAS DE CAPITAL Y CONSIGUIENTE MODIFICACION DE LA ESCRITURA CONSTITUTIVA.",
        "fechaPublicacion": "2026-12-24T21:18:06.000Z",
        "empresa": {
            "matricula": "159972023",
            "matriculaAnterior": "00144389",
            "razonSocial": "RPOTOSI IMPORT EXPORT & REPRESENTACIONES  S.R.L.",
        },
        "fechaPublicacionFormato": "2026/12/24",
    },
    {
        "id": "39241",
        "codigo": "PUBAZMB00103",
        "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: YURA INVERSIONES BOLIVIA S.A.",
        "resumen": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: YURA INVERSIONES BOLIVIA S.A. DE LA GESTIÓN:2016",
        "fechaPublicacion": "2017-06-14T04:00:00.000Z",
        "empresa": {
            "matricula": "291416028",
            "matriculaAnterior": "00321046",
            "razonSocial": "YURA INVERSIONES BOLIVIA S.A.",
        },
        "fechaPublicacionFormato": "2017/06/14",
    },
)

VERIFIED_TASK34_CATALOGOS_RAW: tuple[dict[str, Any], ...] = (
    {
        "idParametrica": 1009,
        "nombreParametrica": "Aumento de Capital Social",
        "codigoParametrica": "1001",
        "idParametricaCategoria": 1001,
        "nombreParametricaCategoria": "INSTRUMENTOS",
        "codigoParametricaCategoria": "1",
    },
    {
        "idParametrica": 1002,
        "nombreParametrica": "Constitución de Sociedad Comercial S.A., Sociedad en Comandita por Acciones Constituidas por Acto Único o por Suscripción Pública de Acciones",
        "codigoParametrica": "1002",
        "idParametricaCategoria": 1001,
        "nombreParametricaCategoria": "INSTRUMENTOS",
        "codigoParametricaCategoria": "1",
    },
    {
        "idParametrica": 1001,
        "nombreParametrica": "Constitución de Sociedad Comercial S.R.L., Sociedad Colectiva o Sociedad en Comandita Simple",
        "codigoParametrica": "1003",
        "idParametricaCategoria": 1001,
        "nombreParametricaCategoria": "INSTRUMENTOS",
        "codigoParametricaCategoria": "1",
    },
    {
        "idParametrica": 1019,
        "nombreParametrica": "Cancelación Anticipada de Títulos",
        "codigoParametrica": "2000",
        "idParametricaCategoria": 1002,
        "nombreParametricaCategoria": "CONVOCATORIAS Y AVISOS",
        "codigoParametricaCategoria": "2",
    },
    {
        "idParametrica": 1016,
        "nombreParametrica": "Convocatoria a Asamblea/Junta General",
        "codigoParametrica": "2001",
        "idParametricaCategoria": 1002,
        "nombreParametricaCategoria": "CONVOCATORIAS Y AVISOS",
        "codigoParametricaCategoria": "2",
    },
    {
        "idParametrica": 1014,
        "nombreParametrica": "Notificación de Cambio de Dirección",
        "codigoParametrica": "2002",
        "idParametricaCategoria": 1002,
        "nombreParametricaCategoria": "CONVOCATORIAS Y AVISOS",
        "codigoParametricaCategoria": "2",
    },
)

VERIFIED_TASK34_DETAIL_233224: dict[str, Any] = {
    "id": "233224",
    "codigo": "128330/2026",
    "codigo_anterior": None,
    "titulo": "Transferencia de Cuotas de Capital",
    "resumen": "ESCRITURA PÚBLICA SOBRE TRANSFERENCIA DE CUOTAS DE CAPITAL Y CONSIGUIENTE MODIFICACION DE LA ESCRITURA CONSTITUTIVA.",
    "texto_completo": None,
    "fecha_publicacion": "2026-12-24T21:18:06.000Z",
    "fecha_publicacion_formato": "2026/12/24",
    "archivo_remoto": "/opt/seprec/sistema/tmp-files/E-nYIGXM40E2vhilzguXBfi.pdf",
    "matricula": "159972023",
    "matricula_anterior": "00144389",
    "razon_social": "RPOTOSI IMPORT EXPORT & REPRESENTACIONES S.R.L.",
    "tiene_pdf": True,
    "pdf_path": None,
    "sha256_pdf": None,
    "bytes_pdf": None,
    "base64_length": 8039832,
    "fuente_captura": "task_34_verified_sample",
}

# Verbatim observed API captures from 2026-12-25 live probes (before Cloudflare HTTP 403).
VERIFIED_LIVE_2026_12_25_TOTALS: dict[str, Any] = {
    "source": "api_live_2026_12_25",
    "total_all_publications": 233061,
    "range_2026_06_24_to_2026_12_24": 15400,
    "range_2026_07_01_to_2026_12_31": 14175,
    "categoria_1_total_pubs": 95721,
    "categoria_1_2026_h2_plus_30d": 8573,
    "categoria_1_catalog_items_reported": 13,
    "categoria_1_catalog_items_captured": 3,
    "categoria_2_total_pubs": 127485,
    "categoria_2_2026_h2_plus_30d": 8051,
    "categoria_2_catalog_items_reported": 9,
    "categoria_2_catalog_items_captured": 3,
    "categoria_3_total_pubs": 9402,
    "categoria_3_2026_h2_plus_30d": 856,
    "categoria_3_catalog_items_reported": 1,
    "categoria_3_catalog_items_captured": 1,
    "categoria_4_total_pubs": 453,
    "categoria_4_2026_h2_plus_30d": 22,
    "categoria_4_catalog_items_reported": 1,
    "categoria_4_catalog_items_captured": 1,
    "aranceles_captured": 2,
    "api_limit_min": 10,
    "api_limit_max": 100,
}

VERIFIED_LIVE_2026_12_25_PUBLICACIONES_RAW: tuple[dict[str, Any], ...] = (
    {
        "id": "233230",
        "codigo": "128267/2026",
        "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO PIRAJU S.A.",
        "resumen": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO PIRAJU S.A.  PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: AGRO PIRAJU S.A.",
        "fechaPublicacion": "2026-12-25T14:12:02.000Z",
        "empresa": {
            "matricula": "370289028",
            "matriculaAnterior": "00402030",
            "razonSocial": "AGRO PIRAJU S.A.",
        },
        "fechaPublicacionFormato": "2026/12/25",
    },
    {
        "id": "233229",
        "codigo": "128263/2026",
        "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD INVERSIONES AGRO FIDES S.A.",
        "resumen": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD INVERSIONES AGRO FIDES S.A.  PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: INVERSIONES AGRO FIDES S.A.",
        "fechaPublicacion": "2026-12-25T14:10:47.000Z",
        "empresa": {
            "matricula": "481068025",
            "matriculaAnterior": None,
            "razonSocial": "INVERSIONES AGRO FIDES S.A.",
        },
        "fechaPublicacionFormato": "2026/12/25",
    },
    {
        "id": "233228",
        "codigo": "128259/2026",
        "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO LOWLAND S.A.",
        "resumen": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO LOWLAND S.A.  PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: AGRO LOWLAND S.A.",
        "fechaPublicacion": "2026-12-25T13:53:09.000Z",
        "empresa": {
            "matricula": "503277027",
            "matriculaAnterior": None,
            "razonSocial": "AGRO LOWLAND S.A.",
        },
        "fechaPublicacionFormato": "2026/12/25",
    },
    {
        "id": "233227",
        "codigo": "128257/2026",
        "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO ANAIAK  S.A.",
        "resumen": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO ANAIAK  S.A.  PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: AGRO ANAIAK  S.A.",
        "fechaPublicacion": "2026-12-25T13:51:49.000Z",
        "empresa": {
            "matricula": "475263029",
            "matriculaAnterior": None,
            "razonSocial": "AGRO ANAIAK  S.A.",
        },
        "fechaPublicacionFormato": "2026/12/25",
    },
    {
        "id": "233226",
        "codigo": "128255/2026",
        "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO DEMETER  S.A.",
        "resumen": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO DEMETER  S.A.  PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: AGRO DEMETER  S.A.",
        "fechaPublicacion": "2026-12-25T13:47:43.000Z",
        "empresa": {
            "matricula": "475369028",
            "matriculaAnterior": None,
            "razonSocial": "AGRO DEMETER  S.A.",
        },
        "fechaPublicacionFormato": "2026/12/25",
    },
    {
        "id": "233225",
        "codigo": "128253/2026",
        "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO JAKU S.A.",
        "resumen": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD AGRO JAKU S.A.  PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: AGRO JAKU S.A.",
        "fechaPublicacion": "2026-12-25T13:46:47.000Z",
        "empresa": {
            "matricula": "476465027",
            "matriculaAnterior": None,
            "razonSocial": "AGRO JAKU S.A.",
        },
        "fechaPublicacionFormato": "2026/12/25",
    },
    {
        "id": "233218",
        "codigo": "128321/2026",
        "titulo": "REPOSICIÓN DE TÍTULOS NOMINATIVOS",
        "resumen": "REPOSICIÓN DE TÍTULOS NOMINATIVO  EXTRAVÍO DE TÍTULO VALOR EMITIDO A NERY MONICA MAMANI FLORES, CON LAS SIGUIENTES CARACTERÍSTICAS: TITULO NO. 23443 POR 84 CERTIFICADOS DE CAPITAL EMITIDOS POR LA PRIMERA ENTIDAD FINANCIERA DE VIVIENDA",
        "fechaPublicacion": "2026-12-25T04:00:00.000Z",
        "empresa": {
            "matricula": "1007125028",
            "matriculaAnterior": "00340612",
            "razonSocial": '"LA PRIMERA" ENTIDAD FINANCIERA DE VIVIENDA',
        },
        "fechaPublicacionFormato": "2026/12/25",
    },
    {
        "id": "233224",
        "codigo": "128330/2026",
        "titulo": "Transferencia de Cuotas de Capital",
        "resumen": "ESCRITURA PÚBLICA SOBRE TRANSFERENCIA DE CUOTAS DE CAPITAL Y CONSIGUIENTE MODIFICACION DE LA ESCRITURA CONSTITUTIVA.",
        "fechaPublicacion": "2026-12-24T21:18:06.000Z",
        "empresa": {
            "matricula": "159972023",
            "matriculaAnterior": "00144389",
            "razonSocial": "RPOTOSI IMPORT EXPORT & REPRESENTACIONES  S.R.L.",
        },
        "fechaPublicacionFormato": "2026/12/24",
    },
    {
        "id": "233223",
        "codigo": "128329/2026",
        "titulo": "Constitución de Sociedad Comercial S.R.L., Sociedad Colectiva o Sociedad en Comandita Simple",
        "resumen": "TESTIMONIO DE ESCRITURA PUBLICA SOBRE UNA SOCIEDAD DE RESPONSABILIDAD LIMITADA.",
        "fechaPublicacion": "2026-12-24T21:17:11.000Z",
        "empresa": {
            "matricula": "713898029",
            "matriculaAnterior": None,
            "razonSocial": "NEXTOWL LTDA.",
        },
        "fechaPublicacionFormato": "2026/12/24",
    },
    {
        "id": "233222",
        "codigo": "128328/2026",
        "titulo": "Constitución de Sociedad Comercial S.R.L., Sociedad Colectiva o Sociedad en Comandita Simple",
        "resumen": "TESTIMONIO DE ESCRITURA PUBLICA SOBRE UNA SOCIEDAD DE RESPONSABILIDAD LIMITADA.",
        "fechaPublicacion": "2026-12-24T20:54:30.000Z",
        "empresa": {
            "matricula": "713897023",
            "matriculaAnterior": None,
            "razonSocial": "OMNIFLETE S.R.L.",
        },
        "fechaPublicacionFormato": "2026/12/24",
    },
)

VERIFIED_LIVE_2026_12_25_CATALOGOS_RAW: tuple[dict[str, Any], ...] = (
    {
        "idParametrica": 1028,
        "nombreParametrica": "Memoria Anual",
        "codigoParametrica": "3000",
        "idParametricaCategoria": 1003,
        "nombreParametricaCategoria": "MEMORIAS",
        "codigoParametricaCategoria": "3",
    },
    {
        "idParametrica": 1029,
        "nombreParametrica": "Publicación de Balance Anual para Emisión de Bonos",
        "codigoParametrica": "4000",
        "idParametricaCategoria": 1004,
        "nombreParametricaCategoria": "BALANCES",
        "codigoParametricaCategoria": "4",
    },
)

VERIFIED_LIVE_2026_12_25_ARANCELES_RAW: tuple[dict[str, Any], ...] = (
    {
        "categoria_nombre": "INSTRUMENTOS",
        "tipo_publicacion_nombre": "Aumento de Capital Social",
        "monto_bs": "192.00",
        "moneda": "BOB",
        "fuente_captura": "api_live_2026_12_25",
    },
    {
        "categoria_nombre": "INSTRUMENTOS",
        "tipo_publicacion_nombre": "Constitución de Sociedad Comercial S.A., Sociedad en Comandita por Acciones Constituidas por Acto Único o por Suscripción Pública de Acciones",
        "monto_bs": "192.00",
        "moneda": "BOB",
        "fuente_captura": "api_live_2026_12_25",
    },
)



def validate_limit(limit: int) -> int:
    """Validate API pagination limit (observed API enforces 10 <= limite <= 100)."""
    if not (10 <= limit <= 100):
        raise ValueError(f"limite must be between 10 and 100 (got {limit})")
    return limit


def validate_pub_id(pub_id: str | int) -> str:
    """Validate numeric publication ID strictly (no whitespace/newlines) to prevent path traversal."""
    text = str(pub_id)
    if isinstance(pub_id, bool) or not _PUB_ID_RE.fullmatch(text):
        raise ValueError(f"Invalid publication ID (expected digits only): {pub_id!r}")
    return text


def semester_bounds(semester: str) -> tuple[date, date]:
    """Return inclusive (start_date, end_date) for exact YYYY-H1 or YYYY-H2 string."""
    match = _SEMESTER_RE.fullmatch(semester) if isinstance(semester, str) else None
    if not match:
        raise ValueError(f"Invalid semester format {semester!r}; expected YYYY-H1 or YYYY-H2")
    year = int(match.group(1))
    half = int(match.group(2))
    if half == 1:
        return date(year, 1, 1), date(year, 6, 30)
    return date(year, 7, 1), date(year, 12, 31)


def date_to_semester(value: str | None) -> str | None:
    """Derive YYYY-H1/YYYY-H2 from a valid calendar YYYY-MM-DD, YYYY/MM/DD, or ISO timestamp."""
    if not value:
        return None
    match = _DATE_PREFIX_RE.match(value.strip())
    if not match:
        return None
    year = int(match.group(1))
    month = int(match.group(2))
    day = int(match.group(3))
    try:
        parsed = date.fromisoformat(f"{year:04d}-{month:02d}-{day:02d}")
    except ValueError:
        return None
    return f"{parsed.year}-H1" if parsed.month <= 6 else f"{parsed.year}-H2"


def iter_semesters(start: str, end: str) -> list[str]:
    """Return inclusive list of semesters from start to end."""
    start_date, _ = semester_bounds(start)
    end_date, _ = semester_bounds(end)
    if start_date > end_date:
        raise ValueError(f"from-semester ({start}) must be <= to-semester ({end})")
    result: list[str] = []
    year = start_date.year
    half = 1 if start_date.month <= 6 else 2
    end_year = end_date.year
    end_half = 1 if end_date.month <= 6 else 2
    while (year, half) <= (end_year, end_half):
        result.append(f"{year}-H{half}")
        if half == 1:
            half = 2
        else:
            year += 1
            half = 1
    return result


def apply_overlap(start_date: date, overlap_days: int = 30) -> date:
    """Shift a semester start date backward by overlap_days for idempotent upsert."""
    if overlap_days < 0:
        raise ValueError(f"overlap_days must be >= 0 (got {overlap_days})")
    return start_date - timedelta(days=overlap_days)


def normalize_catalogo_item(
    raw: Mapping[str, Any],
    *,
    fallback_categoria_codigo: str | None = None,
    fuente_captura: str = "api_live",
) -> dict[str, Any]:
    cat_code = preserve_code_str(raw.get("codigoParametricaCategoria")) or preserve_code_str(
        fallback_categoria_codigo
    )
    cat_name = normalize_whitespace(raw.get("nombreParametricaCategoria")) or (
        CATEGORIAS.get(cat_code or "") if cat_code else None
    )
    return {
        "categoria_codigo": cat_code,
        "categoria_nombre": cat_name,
        "id_parametrica_categoria": preserve_code_str(raw.get("idParametricaCategoria")),
        "id_parametrica": preserve_code_str(raw.get("idParametrica")),
        "codigo_parametrica": preserve_code_str(raw.get("codigoParametrica")),
        "nombre_parametrica": normalize_whitespace(raw.get("nombreParametrica")),
        "fuente_captura": fuente_captura,
    }


def normalize_publicacion_row(
    raw: Mapping[str, Any],
    *,
    categoria_codigo: str | None = None,
    categoria_nombre: str | None = None,
    tipo_publicacion_codigo: str | None = None,
    tipo_publicacion_nombre: str | None = None,
    semestre: str | None = None,
    fuente_captura: str = "api_live",
) -> dict[str, Any]:
    empresa = raw.get("empresa") if isinstance(raw.get("empresa"), Mapping) else {}
    fecha_pub = preserve_code_str(raw.get("fechaPublicacion"))
    fecha_fmt = preserve_code_str(raw.get("fechaPublicacionFormato"))
    derived_sem = date_to_semester(fecha_fmt) or date_to_semester(fecha_pub) or semestre
    cat_code = preserve_code_str(categoria_codigo)
    cat_name = normalize_whitespace(categoria_nombre) or (
        CATEGORIAS.get(cat_code) if cat_code else None
    )
    tipo_code = preserve_code_str(tipo_publicacion_codigo)
    tipo_name = normalize_whitespace(tipo_publicacion_nombre)
    return {
        "id": preserve_code_str(raw.get("id")),
        "codigo": normalize_whitespace(raw.get("codigo")),
        "titulo": normalize_whitespace(raw.get("titulo")),
        "resumen": normalize_whitespace(raw.get("resumen")),
        "fecha_publicacion": fecha_pub,
        "fecha_publicacion_formato": fecha_fmt,
        "semestre": derived_sem,
        "categoria_codigo": cat_code,
        "categoria_nombre": cat_name,
        "tipo_publicacion_codigo": tipo_code,
        "tipo_publicacion_nombre": tipo_name,
        "matricula": preserve_code_str(empresa.get("matricula")),
        "matricula_anterior": preserve_code_str(empresa.get("matriculaAnterior")),
        "razon_social": normalize_whitespace(empresa.get("razonSocial")),
        "fuente_captura": fuente_captura,
    }


def fetch_catalogos(
    client: PoliteSeprecClient,
    *,
    categories: Sequence[str] = ("1", "2", "3", "4"),
    base_api: str = BASE_API,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Fetch parametric subtype catalogs for categories 1..4; handle 204/empty gracefully."""
    url = f"{base_api.rstrip('/')}/publicaciones/catalogos/lista"
    rows: list[dict[str, Any]] = []
    summary: dict[str, dict[str, Any]] = {}

    for cat in categories:
        cat_code = str(cat)
        response = client.post(
            url,
            json_body={"codigo": cat_code},
            checkpoint_context={"stage": "catalogos", "categoria": cat_code},
        )
        if response.status_code == 204 or not response.content.strip():
            summary[cat_code] = {
                "categoria_nombre": CATEGORIAS.get(cat_code),
                "http_status": response.status_code,
                "status": "empty_body_or_204",
                "count": 0,
            }
            continue

        if response.status_code not in (200, 201):
            raise RuntimeError(
                f"Catalog request for category {cat_code} failed with HTTP {response.status_code}"
            )

        payload = response.json()
        if not isinstance(payload, Mapping):
            summary[cat_code] = {
                "categoria_nombre": CATEGORIAS.get(cat_code),
                "http_status": response.status_code,
                "status": "unexpected_payload",
                "count": 0,
            }
            continue
        if payload.get("finalizado") is False:
            msg = payload.get("mensaje")
            raise RuntimeError(f"Catalog request for category {cat_code} returned finalizado=false: {msg}")

        datos = payload.get("datos")
        if datos is None or datos == []:
            summary[cat_code] = {
                "categoria_nombre": CATEGORIAS.get(cat_code),
                "http_status": response.status_code,
                "status": "empty_datos",
                "count": 0,
            }
            continue

        if not isinstance(datos, list) or any(not isinstance(item, Mapping) for item in datos):
            summary[cat_code] = {
                "categoria_nombre": CATEGORIAS.get(cat_code),
                "http_status": response.status_code,
                "status": "unexpected_payload",
                "count": 0,
            }
            continue

        cat_items = [
            normalize_catalogo_item(
                item,
                fallback_categoria_codigo=cat_code,
                fuente_captura="api_live",
            )
            for item in datos
        ]
        rows.extend(cat_items)
        summary[cat_code] = {
            "categoria_nombre": CATEGORIAS.get(cat_code),
            "http_status": response.status_code,
            "status": "ok",
            "count": len(cat_items),
        }

    return rows, summary


_NEG_ZERO_RE = re.compile(r"-0(?:[.,]0+)?\Z")
_US_THOUSANDS_RE = re.compile(r"[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?\Z")
_EU_THOUSANDS_COMMA_DEC_RE = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+,\d{1,2}\Z")
_EU_THOUSANDS_MULTI_DOT_RE = re.compile(r"[1-9]\d{0,2}(?:\.\d{3}){2,}\Z")
_COMMA_DECIMAL_RE = re.compile(r"\d+,\d{1,2}\Z")
_STD_DECIMAL_RE = re.compile(r"\d+(?:\.\d+)?\Z")


def _format_monto_bs(monto_val: Any) -> str | None:
    if monto_val is None or isinstance(monto_val, bool):
        return None
    if isinstance(monto_val, (int, float, Decimal)):
        try:
            parsed = monto_val if isinstance(monto_val, Decimal) else Decimal(str(monto_val))
        except InvalidOperation:
            return None
    elif isinstance(monto_val, str):
        raw = monto_val.strip()
        if not raw or "_" in raw:
            return None
        if _NEG_ZERO_RE.fullmatch(raw):
            return "0.00"
        if _US_THOUSANDS_RE.fullmatch(raw):
            normalized = raw.replace(",", "")
        elif _EU_THOUSANDS_COMMA_DEC_RE.fullmatch(raw) or _EU_THOUSANDS_MULTI_DOT_RE.fullmatch(raw):
            normalized = raw.replace(".", "").replace(",", ".")
        elif _COMMA_DECIMAL_RE.fullmatch(raw):
            normalized = raw.replace(",", ".")
        elif _STD_DECIMAL_RE.fullmatch(raw):
            normalized = raw
        else:
            return None
        try:
            parsed = Decimal(normalized)
        except InvalidOperation:
            return None
    else:
        return None

    if not parsed.is_finite() or parsed < 0:
        return None
    if parsed == 0:
        return "0.00"
    return f"{parsed:.2f}"


def fetch_aranceles(
    client: PoliteSeprecClient,
    *,
    limite: int = 50,
    base_api: str = BASE_API,
) -> list[dict[str, Any]]:
    """Fetch official Gaceta fee schedule handling both nested [rows, count] and flat list shapes."""
    url = f"{base_api.rstrip('/')}/publicaciones/aranceles/lista"
    response = client.get(
        url,
        params={"limite": limite},
        checkpoint_context={"stage": "aranceles", "limite": limite},
    )
    if response.status_code == 204 or not response.content.strip():
        return []
    if response.status_code != 200:
        raise RuntimeError(f"Aranceles request failed with HTTP {response.status_code}")

    payload = response.json()
    if not isinstance(payload, Mapping):
        return []
    if payload.get("finalizado") is False:
        msg = payload.get("mensaje")
        raise RuntimeError(f"Aranceles request returned finalizado=false: {msg}")
    if not payload.get("datos"):
        return []

    datos = payload["datos"]
    if isinstance(datos, list) and datos and isinstance(datos[0], list):
        raw_items = datos[0]
    elif isinstance(datos, list):
        raw_items = datos
    else:
        return []

    rows: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        cat_obj = item.get("parametricaCategoria")
        cat_name = (
            normalize_whitespace(cat_obj.get("nombre")) if isinstance(cat_obj, Mapping) else None
        )
        aranceles = item.get("aranceles")
        monto_val: Any = None
        if isinstance(aranceles, list) and aranceles and isinstance(aranceles[0], Mapping):
            monto_val = aranceles[0].get("monto")
        rows.append(
            {
                "categoria_nombre": cat_name,
                "tipo_publicacion_nombre": normalize_whitespace(item.get("nombre")),
                "monto_bs": _format_monto_bs(monto_val),
                "moneda": "BOB",
                "fuente_captura": "api_live",
            }
        )
    return rows


def _paginate_publicaciones(
    client: PoliteSeprecClient,
    url: str,
    *,
    fecha_inicial: str,
    fecha_final: str,
    categoria: str,
    tipo_publicacion: str,
    limite: int,
    max_pages_override: int | None = None,
    checkpoint_context: Mapping[str, Any] | None = None,
    on_page: Callable[[list[dict[str, Any]]], None] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Paginate POST publicaciones cleanly using math.ceil(total / limite)."""
    if max_pages_override is not None and (
        isinstance(max_pages_override, bool) or max_pages_override < 1
    ):
        raise ValueError(f"max_pages_override must be >= 1 (got {max_pages_override!r})")
    collected: list[dict[str, Any]] = []
    total_reported = 0
    pagina = 1
    max_pages: int | None = None

    while max_pages is None or pagina <= max_pages:
        body = {
            "fechaInicial": fecha_inicial,
            "fecha": "5",
            "fechaFinal": fecha_final,
            "categoria": categoria,
            "texto": "",
            "razonSocial": "",
            "tipoPublicacion": tipo_publicacion,
            "matricula": "",
            "resumen": "",
            "limite": limite,
            "pagina": pagina,
        }
        ctx = dict(checkpoint_context or {})
        ctx.update({"pagina": pagina, "categoria": categoria, "tipoPublicacion": tipo_publicacion})
        response = client.post(url, json_body=body, checkpoint_context=ctx)
        if response.status_code not in (200, 201):
            raise RuntimeError(
                f"POST publicaciones failed (HTTP {response.status_code}) on page {pagina}"
            )
        payload = response.json()
        if not isinstance(payload, Mapping) or not payload.get("finalizado"):
            msg = payload.get("mensaje") if isinstance(payload, Mapping) else "invalid JSON"
            raise RuntimeError(f"POST publicaciones returned finalizado=false: {msg}")

        datos = payload.get("datos") or {}
        if not isinstance(datos, Mapping):
            break
        raw_filas = datos.get("filas")
        filas = raw_filas if isinstance(raw_filas, list) else []
        if pagina == 1:
            total_reported = parse_non_negative_total(
                datos.get("total"),
                context=f"POST publicaciones categoria={categoria} tipo={tipo_publicacion}",
            )
            max_pages = math.ceil(total_reported / limite) if total_reported > 0 else 0
            if max_pages_override is not None:
                max_pages = min(max_pages, max_pages_override)

        if not filas:
            break

        page_filas = [dict(fila) for fila in filas if isinstance(fila, Mapping)]
        if page_filas:
            collected.extend(page_filas)
            if on_page is not None:
                on_page(page_filas)

        pagina += 1

    return collected, total_reported


def detect_cross_category_collisions(
    existing: Sequence[Mapping[str, Any]],
    incoming: Sequence[Mapping[str, Any]],
    *,
    semestre: str | None = None,
    preserve_subtype_fields: Sequence[str] = PRESERVE_TAXONOMY_FIELDS,
    sin_subtipo_value: str = SIN_SUBTIPO_CODE,
) -> list[dict[str, Any]]:
    """Identify publication IDs appearing under two distinct categories during upsert."""
    state_by_id: dict[str, dict[str, Any]] = {}
    collisions: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()

    for source_rows in (existing, incoming):
        for row in source_rows:
            rid = preserve_code_str(row.get("id"))
            if rid is None:
                continue
            prev = state_by_id.get(rid)
            merged_row = _merge_upserted_row(
                prev,
                row,
                preserve_subtype_fields=preserve_subtype_fields,
                sin_subtipo_value=sin_subtipo_value,
            )
            if prev is not None:
                prev_cat = preserve_code_str(prev.get("categoria_codigo"))
                new_cat = preserve_code_str(row.get("categoria_codigo"))
                if prev_cat and new_cat and prev_cat != new_cat:
                    key = (rid, prev_cat, new_cat)
                    if key not in seen_pairs:
                        seen_pairs.add(key)
                        collisions.append(
                            {
                                "id": rid,
                                "semestre": semestre or row.get("semestre") or prev.get("semestre"),
                                "categoria_anterior": prev_cat,
                                "categoria_entrante": new_cat,
                                "tipo_anterior": preserve_code_str(prev.get("tipo_publicacion_codigo")),
                                "tipo_entrante": preserve_code_str(row.get("tipo_publicacion_codigo")),
                                "categoria_conservada": preserve_code_str(
                                    merged_row.get("categoria_codigo")
                                ),
                                "tipo_conservado": preserve_code_str(
                                    merged_row.get("tipo_publicacion_codigo")
                                ),
                            }
                        )
            state_by_id[rid] = merged_row
    return collisions


def fetch_publicaciones_semester(
    client: PoliteSeprecClient,
    semester: str,
    catalog_rows: Sequence[Mapping[str, Any]],
    *,
    limite: int = 100,
    overlap_days: int = 30,
    categories: Sequence[str] = ("1", "2", "3", "4"),
    max_pages_per_query: int | None = None,
    base_api: str = BASE_API,
    on_batch: Callable[[list[dict[str, Any]]], None] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract one semester across (categoria, tipoPublicacion) plus general pass (SIN_SUBTIPO)."""
    validate_limit(limite)
    if max_pages_per_query is not None and (
        isinstance(max_pages_per_query, bool) or max_pages_per_query < 1
    ):
        raise ValueError(f"max_pages_per_query must be >= 1 (got {max_pages_per_query!r})")
    start_date, end_date = semester_bounds(semester)
    effective_start = apply_overlap(start_date, overlap_days)
    fecha_inicial = effective_start.isoformat()
    fecha_final = end_date.isoformat()
    url = f"{base_api.rstrip('/')}/publicaciones"

    all_rows: list[dict[str, Any]] = []
    audit_entries: list[dict[str, Any]] = []

    for cat in categories:
        cat_code = str(cat)
        cat_name = CATEGORIAS.get(cat_code)
        subtypes = [
            row for row in catalog_rows if preserve_code_str(row.get("categoria_codigo")) == cat_code
        ]

        cat_records: list[dict[str, Any]] = []
        sum_subtipos_reported = 0
        subtype_ids: set[str] = set()
        subtype_counts: dict[str, int] = {}

        for sub in subtypes:
            sub_code = preserve_code_str(sub.get("codigo_parametrica")) or ""
            if not sub_code:
                continue
            sub_name = normalize_whitespace(sub.get("nombre_parametrica"))

            def _emit_sub_page(
                page_rows: list[dict[str, Any]],
                _cat_code: str = cat_code,
                _cat_name: str | None = cat_name,
                _sub_code: str = sub_code,
                _sub_name: str | None = sub_name,
            ) -> None:
                if on_batch is None:
                    return
                norm_page = [
                    normalize_publicacion_row(
                        raw,
                        categoria_codigo=_cat_code,
                        categoria_nombre=_cat_name,
                        tipo_publicacion_codigo=_sub_code,
                        tipo_publicacion_nombre=_sub_name,
                        semestre=semester,
                    )
                    for raw in page_rows
                ]
                if norm_page:
                    on_batch(norm_page)

            raw_rows, sub_total = _paginate_publicaciones(
                client,
                url,
                fecha_inicial=fecha_inicial,
                fecha_final=fecha_final,
                categoria=cat_code,
                tipo_publicacion=sub_code,
                limite=limite,
                max_pages_override=max_pages_per_query,
                checkpoint_context={"stage": "publicaciones_subtipo", "semestre": semester},
                on_page=_emit_sub_page if on_batch is not None else None,
            )
            sum_subtipos_reported += sub_total
            subtype_counts[sub_code] = len(raw_rows)
            normalized = [
                normalize_publicacion_row(
                    raw,
                    categoria_codigo=cat_code,
                    categoria_nombre=cat_name,
                    tipo_publicacion_codigo=sub_code,
                    tipo_publicacion_nombre=sub_name,
                    semestre=semester,
                )
                for raw in raw_rows
            ]
            for norm in normalized:
                if norm["id"] is not None:
                    subtype_ids.add(norm["id"])
            cat_records = upsert_records_by_id(
                cat_records,
                normalized,
                preserve_subtype_fields=PRESERVE_TAXONOMY_FIELDS,
                sin_subtipo_value=SIN_SUBTIPO_CODE,
            )

        def _emit_general_page(
            page_rows: list[dict[str, Any]],
            _cat_code: str = cat_code,
            _cat_name: str | None = cat_name,
        ) -> None:
            if on_batch is None:
                return
            norm_page = [
                normalize_publicacion_row(
                    raw,
                    categoria_codigo=_cat_code,
                    categoria_nombre=_cat_name,
                    tipo_publicacion_codigo=SIN_SUBTIPO_CODE,
                    tipo_publicacion_nombre=SIN_SUBTIPO_NAME,
                    semestre=semester,
                )
                for raw in page_rows
            ]
            if norm_page:
                on_batch(norm_page)

        # General pass per category captures records lacking a subtype assignment (1:0 preservation)
        general_raw, total_api = _paginate_publicaciones(
            client,
            url,
            fecha_inicial=fecha_inicial,
            fecha_final=fecha_final,
            categoria=cat_code,
            tipo_publicacion="",
            limite=limite,
            max_pages_override=max_pages_per_query,
            checkpoint_context={"stage": "publicaciones_general", "semestre": semester},
            on_page=_emit_general_page if on_batch is not None else None,
        )
        general_normalized = [
            normalize_publicacion_row(
                raw,
                categoria_codigo=cat_code,
                categoria_nombre=cat_name,
                tipo_publicacion_codigo=SIN_SUBTIPO_CODE,
                tipo_publicacion_nombre=SIN_SUBTIPO_NAME,
                semestre=semester,
            )
            for raw in general_raw
        ]
        solo_general_ids = {
            norm["id"]
            for norm in general_normalized
            if norm["id"] is not None and norm["id"] not in subtype_ids
        }
        cat_records = upsert_records_by_id(
            cat_records,
            general_normalized,
            preserve_subtype_fields=PRESERVE_TAXONOMY_FIELDS,
            sin_subtipo_value=SIN_SUBTIPO_CODE,
        )

        cross_collisions = detect_cross_category_collisions(
            all_rows,
            cat_records,
            semestre=semester,
            preserve_subtype_fields=PRESERVE_TAXONOMY_FIELDS,
            sin_subtipo_value=SIN_SUBTIPO_CODE,
        )
        unicos_final = len(cat_records)
        audit_entries.append(
            {
                "semestre": semester,
                "fecha_inicial_efectiva": fecha_inicial,
                "fecha_final": fecha_final,
                "categoria_codigo": cat_code,
                "categoria_nombre": cat_name,
                "total_api": total_api,
                "sum_subtipos": sum_subtipos_reported,
                "subtipo_rows_fetched": subtype_counts,
                "solo_general_sin_subtipo": len(solo_general_ids),
                "unicos_final": unicos_final,
                "discrepancia": total_api - unicos_final,
                "cross_category_collisions": cross_collisions,
            }
        )
        all_rows = upsert_records_by_id(
            all_rows,
            cat_records,
            preserve_subtype_fields=PRESERVE_TAXONOMY_FIELDS,
            sin_subtipo_value=SIN_SUBTIPO_CODE,
        )

    return all_rows, audit_entries


def fetch_detalle(
    client: PoliteSeprecClient,
    pub_id: str | int,
    pdf_dir: Path,
    *,
    base_api: str = BASE_API,
) -> dict[str, Any]:
    """Fetch GET publicaciones/{id}, safely decode optional Base64 PDF, and return manifest row."""
    safe_id = validate_pub_id(pub_id)
    url = f"{base_api.rstrip('/')}/publicaciones/{safe_id}"
    response = client.get(url, checkpoint_context={"stage": "detalle", "id": safe_id})
    if response.status_code != 200:
        raise RuntimeError(f"GET publicaciones/{safe_id} failed with HTTP {response.status_code}")

    payload = response.json()
    if not isinstance(payload, Mapping) or not payload.get("finalizado"):
        msg = payload.get("mensaje") if isinstance(payload, Mapping) else "invalid JSON"
        raise RuntimeError(f"GET publicaciones/{safe_id} returned finalizado=false: {msg}")

    datos = payload.get("datos")
    if not isinstance(datos, Mapping):
        raise TypeError(f"GET publicaciones/{safe_id} missing datos object")

    empresa = datos.get("empresa") if isinstance(datos.get("empresa"), Mapping) else {}
    documento = datos.get("documento")

    tiene_pdf = False
    pdf_path_str: str | None = None
    sha256_pdf: str | None = None
    bytes_pdf: int | None = None
    base64_length: int | None = None

    if isinstance(documento, str) and documento.strip():
        raw_doc = documento.strip()
        if raw_doc.lower().startswith("data:"):
            if "," not in raw_doc:
                raise ValueError(f"Malformed data URI for publication {safe_id}")
            header, encoded_part = raw_doc.split(",", 1)
            meta_parts = header[5:].split(";")
            mime_type = meta_parts[0].strip().lower()
            params = [part.strip().lower() for part in meta_parts[1:]]
            if mime_type != "application/pdf":
                raise ValueError(
                    f"Refusing non-PDF data URI MIME type {mime_type!r} for publication {safe_id}"
                )
            if "base64" not in params:
                raise ValueError(f"Data URI for publication {safe_id} must specify ;base64")
            encoded = "".join(encoded_part.split())
        else:
            encoded = "".join(raw_doc.split())

        if not encoded:
            raise ValueError(f"Empty Base64 PDF payload for publication {safe_id}")
        base64_length = len(encoded)
        if (base64_length * 3) // 4 > MAX_PDF_BYTES + 4:
            raise ValueError(
                f"Decoded PDF exceeds maximum allowed size ({MAX_PDF_BYTES} bytes) for publication {safe_id}"
            )
        try:
            pdf_bytes = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"Invalid Base64 PDF payload for publication {safe_id}") from exc
        if len(pdf_bytes) > MAX_PDF_BYTES:
            raise ValueError(
                f"Decoded PDF exceeds maximum allowed size ({MAX_PDF_BYTES} bytes) for publication {safe_id}"
            )
        if not pdf_bytes.startswith(b"%PDF-"):
            raise ValueError(
                f"Decoded payload for publication {safe_id} does not start with %PDF- magic header"
            )

        resolved_dir = Path(pdf_dir).resolve()
        resolved_dir.mkdir(parents=True, exist_ok=True)
        target_pdf = (resolved_dir / f"{safe_id}.pdf").resolve()
        if target_pdf.parent != resolved_dir:
            raise ValueError(f"Refusing path traversal target for publication {safe_id}")

        atomic_write_bytes(target_pdf, pdf_bytes)
        tiene_pdf = True
        pdf_path_str = str(Path(pdf_dir) / f"{safe_id}.pdf")
        sha256_pdf = hashlib.sha256(pdf_bytes).hexdigest()
        bytes_pdf = len(pdf_bytes)

    return {
        "id": safe_id,
        "codigo": normalize_whitespace(datos.get("codigo")),
        "codigo_anterior": normalize_whitespace(datos.get("codigoAnterior")),
        "titulo": normalize_whitespace(datos.get("titulo")),
        "resumen": normalize_whitespace(datos.get("resumen")),
        "texto_completo": normalize_whitespace(datos.get("textoCompleto")),
        "fecha_publicacion": preserve_code_str(datos.get("fechaPublicacion")),
        "fecha_publicacion_formato": preserve_code_str(datos.get("fechaPublicacionFormato")),
        "archivo_remoto": preserve_code_str(datos.get("archivo")),
        "matricula": preserve_code_str(empresa.get("matricula")),
        "matricula_anterior": preserve_code_str(empresa.get("matriculaAnterior")),
        "razon_social": normalize_whitespace(empresa.get("razonSocial")),
        "tiene_pdf": tiene_pdf,
        "pdf_path": pdf_path_str,
        "sha256_pdf": sha256_pdf,
        "bytes_pdf": bytes_pdf,
        "base64_length": base64_length,
        "fuente_captura": "api_live",
    }
