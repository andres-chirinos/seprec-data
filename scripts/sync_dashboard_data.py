#!/usr/bin/env python3
"""Read-only synchronization script from data/processed/ & knowledge/ into dashboard/public/data/.

Strictly read-only on upstream directories (`data/processed/`, `knowledge/`).
Produces sanitized, UTF-8 no-BOM LF JSON and CSV assets for the offline-first
editorial data explorer (`dashboard/`), excluding raw contact PII and technical
knowledge-package internals (classifications, crosswalks, rules, policies).
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = REPO_ROOT / "data" / "processed"
DEFAULT_KNOWLEDGE_DIR = REPO_ROOT / "knowledge"
DEFAULT_OUT_DIR = REPO_ROOT / "dashboard" / "public" / "data"

BOLIVIA_LAT_MIN = -23.5
BOLIVIA_LAT_MAX = -9.2
BOLIVIA_LON_MIN = -70.2
BOLIVIA_LON_MAX = -57.0
COORD_GRID_STEP_DEG = 0.15
MAX_PUBLIC_COORD_POINTS = 2500

PII_COLUMN_RE = re.compile(
    r"(contact|telefono|celular|correo|email|mail|whatsapp|fax|tiene_telefono|tiene_correo|persona_natural)",
    re.IGNORECASE,
)
EMAIL_VALUE_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Generic Bolivian mobile numbers (8 digits starting with 6 or 7, optional +591/591
# or parenthesized (+591)/(591) prefix, 3+5 or 4+4 country-code groupings, plus
# explicit mobile/phone-labeled grouped forms like 'Celular: 7012-3456', 'Teléfono: 7012 3456',
# 'Telf.: 7012–3456', 'Cel. 7012 3456'). Atomic groups prevent quadratic backtracking on
# adversarial whitespace runs. Decimal lookbehind (?<!\d\.) is scoped to bare 591 and
# unprefixed 8-digit numbers so -17.78331234, =1.70123456, and 1.591... pass while
# 1.(+591) 7012 3456, Ref.+591 7012 3456, Ref.1.Cel. 7012 3456, and Cel.70123456 fail closed.
BOLIVIAN_MOBILE_RE = re.compile(
    r"(?:"
    r"(?:\(\+?591\)|(?<!\d)\+591|(?<!\d)(?<!\d\.)591)(?>[\s\-\u2013\u2014]*)"
    r"(?:[67]\d{3}[\s\-\u2013\u2014]?\d{4}|[67]\d{2}[\s\-\u2013\u2014]\d{5})"
    r"|(?<!\d)(?<!\d\.)[67]\d{7}"
    r"|(?<![A-Za-zÀ-ÿ])(?:celular|tel[eé]fono|telf|cel|tel|m[oó]vil|whatsapp|wsp)"
    r"(?:\.(?>\s*)(?:[:#\u2013\u2014-](?>\s*))?|(?>\s*)[:#-](?>\s*)|(?>\s+))"
    r"[67](?:\d{3}[\s\-\u2013\u2014]\d{4}|\d{2}[\s\-\u2013\u2014]\d{5})"
    r")(?!\d)",
    re.IGNORECASE,
)
PII_VALUE_RES = [EMAIL_VALUE_RE, BOLIVIAN_MOBILE_RE]

FREE_TEXT_JSON_KEYS = frozenset(
    {
        "razonSocial",
        "titulo",
        "resumen",
        "textoCompleto",
        "objetoSocial",
        "categoria",
        "subtipo",
        "nombre",
        "nota",
        "notaCobertura",
        "descripcion",
        "estado",
        "actualizacion",
        "tipo",
        "departamento",
        "provincia",
        "municipio",
        "ubicacion",
        "capital",
        "sigla",
    }
)
FREE_TEXT_CSV_HEADERS = frozenset(
    {
        "Razón social",
        "Título",
        "Resumen",
        "Categoría",
        "Subtipo",
        "Estado",
        "Actualización",
        "Tipo de unidad",
        "Actividad",
        "Departamento",
        "Provincia",
        "Municipio",
    }
)

# User-facing forbidden jargon guard for public JSON metadata strings and CSVs.
BANNED_PUBLIC_RE = re.compile(
    r"\b(ODKN|OKF|ODCS|XKOS|DuckDB|SQL|Crosswalk|Drift|cuarentena|RFC[- ]?4180|"
    r"SHA[- ]?256|SHA256|ine-dpa|Plane\s*0|Tier\s*[12](?:\/[12])?|st\/v1|"
    r"all_varchar|has_personal_data|TLP:CLEAR|cf-mitigated|SIN_SUBTIPO|"
    r"OpenAPI|Cloudflare|Turnstile|Base64|JSON-LD)\b|(?<![\w/])1:0(?![\w/])",
    re.IGNORECASE,
)
SNAKE_CASE_RE = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b")
_PURE_NUMBER_RE = re.compile(r"^-?\d+(?:[.,]\d+)?$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_LOWER_CONNECTORS = {"de", "del", "la", "las", "los", "y", "e", "en", "a"}
_DOTTED_ACRONYM_RE = re.compile(r"^(?:[A-Za-z]\.){2,}$")
_SAFE_MACHINE_KEYS = {"archivo", "url", "href"}

CATEGORY_LABELS = {
    "1": "Instrumentos",
    "2": "Convocatorias y avisos",
    "3": "Memorias",
    "4": "Balances",
}

ESTADO_LABELS = {
    "ACTIVO": "Activa",
    "PENDIENTE": "Pendiente",
    "CANCELADO": "Cancelada",
    "CANCELADA": "Cancelada",
    "CREADO": "Creada",
    "ELIMINADO": "Eliminada",
    "DUPLICADO": "Duplicada",
    "INACTIVO": "Inactiva",
    "SUSPENDIDO": "Suspendida",
}

ACTUALIZACION_LABELS = {
    "MATRICULA RENOVADA": "Renovada",
    "MATRICULA NO RENOVADA": "No renovada",
}

TIPO_UE_LABELS = {
    "EMPRESA UNIPERSONAL": "Empresa unipersonal",
    "SOCIEDAD DE RESPONSABILIDAD LIMITADA": "Sociedad de responsabilidad limitada",
    "SOCIEDAD ANONIMA": "Sociedad anónima",
    "SOCIEDAD ANÓNIMA": "Sociedad anónima",
    "SOCIEDAD CONSTITUIDA EN EL EXTRANJERO": "Sociedad extranjera",
    "SOCIEDAD COLECTIVA": "Sociedad colectiva",
    "SOCIEDAD EN COMANDITA SIMPLE": "Sociedad en comandita simple",
    "SOCIEDAD ANONIMA MIXTA": "Sociedad anónima mixta",
    "ENTIDAD FINANCIERA DE VIVIENDA": "Entidad financiera de vivienda",
}


def ensure_safe_input(path: Path, base_dir: Path) -> Path:
    if path.is_symlink():
        raise ValueError(f"Refusing to read symlinked upstream file: {path}")
    # Also reject any intermediate symlink below base_dir.
    base_resolved = base_dir.resolve()
    try:
        rel_parts = path.relative_to(base_dir).parts
    except ValueError as exc:
        raise ValueError(f"Upstream path escapes base directory: {path}") from exc
    cur = base_dir
    for part in rel_parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Refusing to read through symlinked upstream path: {cur}")
    if not path.resolve().is_relative_to(base_resolved):
        raise ValueError(f"Upstream path escapes base directory: {path}")
    if not path.exists():
        raise FileNotFoundError(f"Missing required upstream file: {path}")
    return path


def read_csv_rows(path: Path, base_dir: Path) -> tuple[list[str], list[dict[str, str]]]:
    safe_path = ensure_safe_input(path, base_dir)
    text = safe_path.read_text(encoding="utf-8")
    if text.startswith("\ufeff"):
        raise ValueError(f"Unexpected UTF-8 BOM in upstream file: {path}")
    reader = csv.DictReader(io.StringIO(text))
    fieldnames = list(reader.fieldnames or [])
    rows = [dict(row) for row in reader]
    return fieldnames, rows


def read_json(path: Path, base_dir: Path) -> dict[str, Any]:
    safe_path = ensure_safe_input(path, base_dir)
    parsed = json.loads(safe_path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        return {}
    return parsed


def serialize_json_lf(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def neutralize_csv_cell(value: str) -> str:
    if not value:
        return value
    first = value[0]
    if first in ("=", "+", "@", "\t", "\r", "\n"):
        return "'" + value
    if first == "-" and not _PURE_NUMBER_RE.match(value):
        return "'" + value
    return value


def serialize_csv_lf(headers: list[str], rows: list[list[str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow([neutralize_csv_cell(str(h)) for h in headers])
    for row in rows:
        writer.writerow([neutralize_csv_cell(str(cell)) for cell in row])
    return buf.getvalue()


def clean_str(val: str | None) -> str:
    return ("" if val is None else str(val)).strip()


def collapse_ws(val: str | None) -> str:
    return " ".join(clean_str(val).split())


def sanitize_public_free_text(value: str) -> str:
    """Redact incidental contact PII and technical tokens strictly in public explorer outputs."""
    if not value:
        return value
    cleaned = EMAIL_VALUE_RE.sub("[correo reservado]", value)
    cleaned = BOLIVIAN_MOBILE_RE.sub("[teléfono reservado]", cleaned)
    cleaned = SNAKE_CASE_RE.sub(lambda m: m.group(0).replace("_", "-"), cleaned)
    cleaned = BANNED_PUBLIC_RE.sub("[término técnico]", cleaned)
    return cleaned


def _soft_title_es(text: str) -> str:
    def cap_token(tok: str, idx: int) -> str:
        m = re.match(r"^([^\wÁÉÍÓÚÜÑáéíóúüñ]*)(.*)$", tok)
        prefix, body = (m.group(1), m.group(2)) if m else ("", tok)
        if not body:
            return prefix
        if _DOTTED_ACRONYM_RE.match(body):
            return prefix + body.upper()
        low = body.lower()
        if idx > 0 and not prefix.endswith("(") and low in _LOWER_CONNECTORS:
            return prefix + low
        return prefix + low[:1].upper() + low[1:]

    parts = re.split(r"(\s+|(?<=-)|(?<=/))", text)
    word_idx = 0
    out: list[str] = []
    for part in parts:
        if not part or part.isspace() or part in ("-", "/"):
            out.append(part)
        else:
            out.append(cap_token(part, word_idx))
            word_idx += 1
    return "".join(out)


def friendly_title(raw: str, overrides: dict[str, str], fallback: str = "Sin dato") -> str:
    cleaned = clean_str(raw)
    if not cleaned:
        return fallback
    upper = cleaned.upper()
    if upper in overrides:
        return overrides[upper]
    # Preserve mixed case names; soften ALL-CAPS institutional labels while keeping parenthetical capitalization.
    if cleaned.isupper():
        return _soft_title_es(cleaned)
    return cleaned


def safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or isinstance(val, bool):
            return default
        if isinstance(val, str) and val.strip() == "":
            return default
        num = float(val)
        if not math.isfinite(num):
            return default
        return int(num)
    except (TypeError, ValueError, OverflowError):
        return default


def safe_float(val: Any) -> float | None:
    try:
        if val is None or isinstance(val, bool) or str(val).strip() == "":
            return None
        num = float(val)
        if not math.isfinite(num):
            return None
        return num
    except (TypeError, ValueError, OverflowError):
        return None


def parse_bolivia_coords(lat_raw: Any, lon_raw: Any) -> tuple[float, float] | None:
    """Validate WGS84 coordinates strictly inside Bolivia bounds, rounded to 5 decimals."""
    lat = safe_float(lat_raw)
    lon = safe_float(lon_raw)
    if lat is None or lon is None:
        return None
    if not (BOLIVIA_LAT_MIN <= lat <= BOLIVIA_LAT_MAX):
        return None
    if not (BOLIVIA_LON_MIN <= lon <= BOLIVIA_LON_MAX):
        return None
    return (round(lat, 5), round(lon, 5))


def safe_pct(part: int, whole: int) -> float:
    if whole <= 0:
        return 0.0
    return round((part / whole) * 100.0, 1)


def friendly_category(code: str, name: str) -> str:
    c = clean_str(code)
    if c in CATEGORY_LABELS:
        return CATEGORY_LABELS[c]
    n = clean_str(name)
    if not n:
        return f"Categoría {c}" if c else "Por clasificar"
    return _soft_title_es(n) if n.isupper() else n


def friendly_subtype(code: str, name: str) -> str:
    c = clean_str(code).upper()
    n = clean_str(name)
    if not c or c == "SIN_SUBTIPO" or "sin subtipo" in n.lower():
        return "Sin subtipo"
    return n


def _extract_iso_date(raw: str) -> str:
    s = clean_str(raw).replace("/", "-")
    m = _ISO_DATE_RE.match(s)
    if not m:
        return ""
    month = int(m.group(2))
    day = int(m.group(3))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return ""
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def format_date_iso_short(iso_val: str, fallback: str = "") -> str:
    primary = _extract_iso_date(iso_val)
    if primary:
        return primary
    return _extract_iso_date(fallback)


def format_approx_pdf_size(bytes_pdf_str: str, base64_len_str: str) -> str:
    b_val = safe_int(bytes_pdf_str, 0)
    if b_val <= 0:
        b64_len = safe_int(base64_len_str, 0)
        if b64_len > 0:
            b_val = int(b64_len * 3 / 4)
    if b_val <= 0:
        return ""
    mb = b_val / (1024 * 1024)
    if mb >= 1.0:
        return f"{mb:.1f} MB".replace(".", ",")
    kb = max(1, round(b_val / 1024))
    return f"{kb} KB"


def dedupe_by_key(rows: list[dict[str, str]], key_fields: tuple[str, ...]) -> list[dict[str, str]]:
    """Deduplicate rows by composite key, merging non-empty field values cleanly."""
    seen: dict[tuple[str, ...], dict[str, str]] = {}
    ordered: list[dict[str, str]] = []
    for row in rows:
        key = tuple(clean_str(row.get(f)) for f in key_fields)
        if not any(key):
            # Keep non-empty unkeyed rows only if they carry actual data.
            if any(clean_str(v) for v in row.values()):
                ordered.append(dict(row))
            continue
        if key not in seen:
            merged = dict(row)
            seen[key] = merged
            ordered.append(merged)
        else:
            existing = seen[key]
            for k, v in row.items():
                if not clean_str(existing.get(k)) and clean_str(v):
                    existing[k] = v
    return ordered


def assert_no_pii(text: str, label: str) -> None:
    for pattern in PII_VALUE_RES:
        match = pattern.search(text)
        if match:
            raise ValueError(f"PII leak detected in {label}: {match.group(0)!r}")


def assert_no_email_pii(text: str, label: str) -> None:
    match = EMAIL_VALUE_RE.search(text)
    if match:
        raise ValueError(f"PII leak detected in {label}: {match.group(0)!r}")


def assert_no_mobile_pii_in_obj(obj: Any, label: str, *, in_free_text: bool = False) -> None:
    if isinstance(obj, str):
        if in_free_text:
            match = BOLIVIAN_MOBILE_RE.search(obj)
            if match:
                raise ValueError(f"PII leak detected in {label}: {match.group(0)!r}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            assert_no_mobile_pii_in_obj(item, f"{label}[{idx}]", in_free_text=in_free_text)
    elif isinstance(obj, dict):
        for key, value in obj.items():
            assert_no_mobile_pii_in_obj(
                value,
                f"{label}.{key}",
                in_free_text=key in FREE_TEXT_JSON_KEYS,
            )


def assert_no_mobile_pii_in_csv(headers: list[str], rows: list[list[str]], label: str) -> None:
    free_text_idxs: list[int] = []
    for col_idx, header in enumerate(headers):
        match = BOLIVIAN_MOBILE_RE.search(header)
        if match:
            raise ValueError(f"PII leak detected in {label}.header[{col_idx}]: {match.group(0)!r}")
        if header in FREE_TEXT_CSV_HEADERS:
            free_text_idxs.append(col_idx)
    for row_idx, row_vals in enumerate(rows):
        for col_idx in free_text_idxs:
            if col_idx < len(row_vals):
                match = BOLIVIAN_MOBILE_RE.search(row_vals[col_idx])
                if match:
                    raise ValueError(
                        f"PII leak detected in {label}[{row_idx}][{col_idx}]: {match.group(0)!r}"
                    )


def _assert_clean_public_string(value: str, label: str, *, check_snake: bool = True) -> None:
    match = BANNED_PUBLIC_RE.search(value)
    if match:
        raise ValueError(f"Banned jargon detected in {label}: {match.group(0)!r} in {value!r}")
    if check_snake:
        snake_match = SNAKE_CASE_RE.search(value)
        if snake_match:
            raise ValueError(
                f"Banned snake_case token detected in {label}: {snake_match.group(0)!r} in {value!r}"
            )


def assert_no_banned_jargon(obj: Any, label: str) -> None:
    if isinstance(obj, str):
        _assert_clean_public_string(obj, label)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            assert_no_banned_jargon(item, f"{label}[{idx}]")
    elif isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, str) and key in _SAFE_MACHINE_KEYS:
                _assert_clean_public_string(value, f"{label}.{key}", check_snake=False)
            else:
                assert_no_banned_jargon(value, f"{label}.{key}")


def read_temporal_date(datasets_dir: Path, knowledge_dir: Path, filename: str, fallback: str) -> str:
    md_path = datasets_dir / filename
    if not md_path.exists() and not md_path.is_symlink():
        return fallback
    safe_md = ensure_safe_input(md_path, knowledge_dir)
    text = safe_md.read_text(encoding="utf-8")
    m = re.search(r'at:\s*"?(\d{4}-\d{2}-\d{2})', text)
    return _extract_iso_date(m.group(1)) if m else fallback


def sync(data_dir: Path, knowledge_dir: Path, out_dir: Path) -> dict[str, int]:
    # Read-only upstream reads (symlink-safe; out_dir is untouched until all guards pass)
    _, pub_rows_raw = read_csv_rows(data_dir / "gaceta_publicaciones.csv", data_dir)
    _, cat_rows_raw = read_csv_rows(data_dir / "gaceta_catalogos.csv", data_dir)
    _, ara_rows = read_csv_rows(data_dir / "gaceta_aranceles.csv", data_dir)
    _, det_rows_raw = read_csv_rows(data_dir / "gaceta_detalle_manifest.csv", data_dir)
    emp_cols, emp_rows_raw = read_csv_rows(data_dir / "seprec_empresas_resumen.csv", data_dir)
    reconciliation = read_json(data_dir / "reconciliation_report.json", data_dir)

    pub_rows = dedupe_by_key(pub_rows_raw, ("id",))
    cat_rows = dedupe_by_key(cat_rows_raw, ("categoria_codigo", "codigo_parametrica"))
    det_rows = dedupe_by_key(det_rows_raw, ("id",))
    emp_rows = dedupe_by_key(emp_rows_raw, ("id",))

    # Sanity check: ensure at least one non-PII column exists before allowlisted projection
    if not any(not PII_COLUMN_RE.search(c) for c in emp_cols):
        raise ValueError("No safe columns remain in seprec_empresas_resumen.csv")

    # Classifications used strictly for human Spanish labels (never published as catalogs)
    _, depto_rows = read_csv_rows(
        knowledge_dir / "classifications" / "departamentos_ine_dpa.csv",
        knowledge_dir,
    )
    _, cat_meta_rows = read_csv_rows(
        knowledge_dir / "classifications" / "gaceta_categorias.csv",
        knowledge_dir,
    )

    depto_lookup: dict[str, dict[str, Any]] = {}
    for row in depto_rows:
        code = clean_str(row.get("codigo_ine")).zfill(2)
        depto_lookup[code] = {
            "codigo": code,
            "departamento": clean_str(row.get("departamento")),
            "sigla": clean_str(row.get("sigla")),
            "capital": clean_str(row.get("capital")),
            "superficieKm2": safe_int(row.get("superficie_km2"), 0),
            "poblacion": safe_int(row.get("poblacion_2024"), 0),
        }

    cat_meta_lookup: dict[str, dict[str, Any]] = {}
    for row in cat_meta_rows:
        c = clean_str(row.get("categoria_codigo"))
        raw_nombre = clean_str(row.get("categoria_nombre"))
        nombre = (
            friendly_category(c, raw_nombre)
            if raw_nombre
            else CATEGORY_LABELS.get(c, "")
        )
        reportados = safe_int(row.get("subtipos_reportados"), 0)
        capturados = safe_int(row.get("subtipos_capturados"), 0)
        observado_total = safe_int(row.get("publicaciones_observadas_task34"), 0)
        prev = cat_meta_lookup.get(c)
        if prev is not None:
            if prev["nombre"]:
                nombre = prev["nombre"]
            if prev["reportados"] > 0 or not clean_str(row.get("subtipos_reportados")):
                reportados = prev["reportados"]
            if prev["capturados"] > 0 or not clean_str(row.get("subtipos_capturados")):
                capturados = prev["capturados"]
            if prev["observadoTotal"] > 0 or not clean_str(
                row.get("publicaciones_observadas_task34")
            ):
                observado_total = prev["observadoTotal"]
        cat_meta_lookup[c] = {
            "nombre": nombre,
            "reportados": reportados,
            "capturados": capturados,
            "observadoTotal": observado_total,
        }

    # Index detalle manifest by id for joining onto publicaciones
    detalle_by_id: dict[str, dict[str, str]] = {}
    for row in det_rows:
        rid = clean_str(row.get("id"))
        if rid:
            detalle_by_id[rid] = row

    # 1. Publicaciones (UI JSON + clean downloadable CSV)
    publicaciones: list[dict[str, Any]] = []
    pub_csv_rows: list[list[str]] = []
    pub_csv_cat_codes: list[str] = []
    for row in pub_rows:
        pid = clean_str(row.get("id"))
        det = detalle_by_id.get(pid)
        cat_code = clean_str(row.get("categoria_codigo"))
        cat_label = friendly_category(cat_code, row.get("categoria_nombre", ""))
        sub_label = friendly_subtype(
            row.get("tipo_publicacion_codigo", ""),
            row.get("tipo_publicacion_nombre", ""),
        )
        fecha = format_date_iso_short(
            row.get("fecha_publicacion", ""),
            row.get("fecha_publicacion_formato", ""),
        )
        semestre = clean_str(row.get("semestre")) or "Sin periodo"
        razon = sanitize_public_free_text(collapse_ws(row.get("razon_social")))
        titulo = sanitize_public_free_text(collapse_ws(row.get("titulo")))
        resumen = sanitize_public_free_text(collapse_ws(row.get("resumen")))
        matricula = clean_str(row.get("matricula"))
        matricula_ant = clean_str(row.get("matricula_anterior"))
        codigo = clean_str(row.get("codigo"))

        tiene_pdf = bool(det and clean_str(det.get("tiene_pdf")).lower() == "true")
        tam_pdf = (
            format_approx_pdf_size(det.get("bytes_pdf", ""), det.get("base64_length", ""))
            if det
            else ""
        )
        texto_comp = sanitize_public_free_text(collapse_ws(det.get("texto_completo"))) if det else ""
        cod_ant = clean_str(det.get("codigo_anterior")) if det else ""

        publicaciones.append(
            {
                "id": pid,
                "codigo": codigo,
                "titulo": titulo,
                "resumen": resumen,
                "fecha": fecha,
                "semestre": semestre,
                "categoriaCodigo": cat_code,
                "categoria": cat_label,
                "subtipo": sub_label,
                "matricula": matricula,
                "matriculaAnterior": matricula_ant,
                "razonSocial": razon,
                "tieneDetalle": det is not None,
                "codigoAnterior": cod_ant,
                "textoCompleto": texto_comp,
                "tieneDocumento": tiene_pdf,
                "tamanoDocumento": tam_pdf,
            }
        )
        pub_csv_rows.append(
            [
                pid,
                codigo,
                titulo,
                resumen,
                fecha,
                semestre,
                cat_label,
                sub_label,
                matricula,
                matricula_ant,
                razon,
            ]
        )
        pub_csv_cat_codes.append(cat_code)

    publicaciones.sort(key=lambda r: (r["fecha"], r["id"]), reverse=True)

    # 2. Catálogos (UI JSON + CSV)
    catalogos: list[dict[str, str]] = []
    cat_csv_rows: list[list[str]] = []
    for row in cat_rows:
        c_code = clean_str(row.get("categoria_codigo"))
        c_name = friendly_category(c_code, row.get("categoria_nombre", ""))
        s_code = clean_str(row.get("codigo_parametrica"))
        s_name = clean_str(row.get("nombre_parametrica"))
        catalogos.append(
            {
                "categoriaCodigo": c_code,
                "categoria": c_name,
                "codigo": s_code,
                "nombre": s_name,
            }
        )
        cat_csv_rows.append([c_code, c_name, s_code, s_name])
    catalogos.sort(key=lambda r: (r["categoriaCodigo"], r["codigo"]))

    # 3. Aranceles (UI JSON + CSV) — empty array handled gracefully
    arancel_cat_overrides = {
        "INSTRUMENTOS": "Instrumentos",
        "CONVOCATORIAS Y AVISOS": "Convocatorias y avisos",
        "MEMORIAS": "Memorias",
        "BALANCES": "Balances",
    }
    aranceles: list[dict[str, Any]] = []
    ara_csv_rows: list[list[str]] = []
    for row in ara_rows:
        cat_n = friendly_title(row.get("categoria_nombre", ""), arancel_cat_overrides, "General")
        sub_n = clean_str(row.get("tipo_publicacion_nombre")) or "Sin subtipo"
        monto = safe_float(row.get("monto_bs"))
        moneda = clean_str(row.get("moneda")) or "BOB"
        aranceles.append(
            {
                "categoria": cat_n,
                "subtipo": sub_n,
                "monto": monto,
                "moneda": moneda,
            }
        )
        ara_csv_rows.append([cat_n, sub_n, "" if monto is None else f"{monto:.2f}", moneda])

    # 4. Detalle CSV (downloadable thematic table without server paths or hashes)
    det_csv_rows: list[list[str]] = []
    for row in det_rows:
        tiene_pdf_es = "Sí" if clean_str(row.get("tiene_pdf")).lower() == "true" else "No"
        tam = format_approx_pdf_size(row.get("bytes_pdf", ""), row.get("base64_length", ""))
        det_csv_rows.append(
            [
                clean_str(row.get("id")),
                clean_str(row.get("codigo")),
                clean_str(row.get("codigo_anterior")),
                sanitize_public_free_text(collapse_ws(row.get("titulo"))),
                sanitize_public_free_text(collapse_ws(row.get("resumen"))),
                format_date_iso_short(
                    row.get("fecha_publicacion", ""),
                    row.get("fecha_publicacion_formato", ""),
                ),
                clean_str(row.get("matricula")),
                clean_str(row.get("matricula_anterior")),
                sanitize_public_free_text(collapse_ws(row.get("razon_social"))),
                tiene_pdf_es,
                tam,
            ]
        )

    # 5. Empresas (UI JSON + CSV — zero raw contactos PII!)
    empresas: list[dict[str, Any]] = []
    emp_csv_rows: list[list[str]] = []
    for row in emp_rows:
        eid = clean_str(row.get("id"))
        estado_raw = clean_str(row.get("estado"))
        estado = friendly_title(estado_raw, ESTADO_LABELS, "Sin estado")
        act_raw = clean_str(row.get("nombre_estado_actualizacion"))
        actualizacion = friendly_title(act_raw, ACTUALIZACION_LABELS, "Sin dato")
        tipo_raw = clean_str(row.get("nombre_tipo_unidad_economica"))
        tipo = friendly_title(tipo_raw, TIPO_UE_LABELS, "Sin clasificar")
        codigo_ine = clean_str(row.get("ine_dpa_codigo")).zfill(2) if clean_str(row.get("ine_dpa_codigo")) else ""
        depto_name = (
            depto_lookup[codigo_ine]["departamento"]
            if codigo_ine in depto_lookup
            else friendly_title(row.get("nombre_direccion_departamento", ""), {}, "Sin departamento")
        )
        razon = sanitize_public_free_text(collapse_ws(row.get("razon_social")))
        matricula = clean_str(row.get("matricula"))
        matricula_ant = clean_str(row.get("matricula_anterior"))
        nit = clean_str(row.get("nit"))
        mes_cierre = clean_str(row.get("mes_cierre_gestion"))
        ultimo_anio = clean_str(row.get("ultimo_anio_actualizacion"))
        objeto = sanitize_public_free_text(collapse_ws(row.get("objeto_social")))
        provincia = friendly_title(row.get("provincia_nombre", ""), {}, "")
        municipio = friendly_title(row.get("municipio_nombre", ""), {}, "")
        coords = parse_bolivia_coords(row.get("latitud"), row.get("longitud"))
        lat, lon = coords if coords is not None else (None, None)

        empresas.append(
            {
                "id": eid,
                "estado": estado,
                "nit": nit,
                "matricula": matricula,
                "matriculaAnterior": matricula_ant,
                "razonSocial": razon,
                "actualizacion": actualizacion,
                "tipo": tipo,
                "mesCierre": mes_cierre,
                "ultimoAnio": ultimo_anio,
                "objetoSocial": objeto,
                "codigoIne": codigo_ine,
                "departamento": depto_name,
                "provincia": provincia,
                "municipio": municipio,
                "latitud": lat,
                "longitud": lon,
            }
        )
        emp_csv_rows.append(
            [
                eid,
                estado,
                nit,
                matricula,
                matricula_ant,
                razon,
                actualizacion,
                tipo,
                mes_cierre,
                ultimo_anio,
                objeto,
                depto_name,
                provincia,
                municipio,
                "" if lat is None else f"{lat:.5f}",
                "" if lon is None else f"{lon:.5f}",
            ]
        )

    empresas.sort(key=lambda r: (r["estado"] != "Activa", r["razonSocial"]))

    # 6. Territorio (all 9 departments joined with observed empresa counts)
    total_emp = len(empresas)
    depto_counts: dict[str, dict[str, int]] = {
        code: {"empresas": 0, "activas": 0, "pendientes": 0, "georreferenciadas": 0}
        for code in sorted(depto_lookup)
    }
    for emp in empresas:
        c = emp["codigoIne"]
        if c in depto_counts:
            depto_counts[c]["empresas"] += 1
            if emp["estado"] == "Activa":
                depto_counts[c]["activas"] += 1
            elif emp["estado"] == "Pendiente":
                depto_counts[c]["pendientes"] += 1
            if emp["latitud"] is not None and emp["longitud"] is not None:
                depto_counts[c]["georreferenciadas"] += 1

    territorio: list[dict[str, Any]] = []
    for code in sorted(depto_lookup):
        meta = depto_lookup[code]
        cnt = depto_counts[code]
        territorio.append(
            {
                "codigo": code,
                "departamento": meta["departamento"],
                "sigla": meta["sigla"],
                "capital": meta["capital"],
                "poblacion": meta["poblacion"],
                "superficieKm2": meta["superficieKm2"],
                "empresas": cnt["empresas"],
                "activas": cnt["activas"],
                "pendientes": cnt["pendientes"],
                "georreferenciadas": cnt["georreferenciadas"],
                "porcentaje": safe_pct(cnt["empresas"], total_emp),
            }
        )

    # 6b. Spatial concentration cells and sanitized coordinate points (coordenadas.json)
    georref_empresas = [
        e for e in empresas if e["latitud"] is not None and e["longitud"] is not None
    ]
    total_georref = len(georref_empresas)

    cell_buckets: dict[tuple[int, int], dict[str, Any]] = {}
    for emp in georref_empresas:
        lat_val = float(emp["latitud"])
        lon_val = float(emp["longitud"])
        key = (round(lat_val / COORD_GRID_STEP_DEG), round(lon_val / COORD_GRID_STEP_DEG))
        bucket = cell_buckets.get(key)
        if bucket is None:
            bucket = {
                "sum_lat": 0.0,
                "sum_lon": 0.0,
                "count": 0,
                "activas": 0,
                "pendientes": 0,
                "codigos": {},
                "deptos": {},
                "munis": {},
            }
            cell_buckets[key] = bucket
        bucket["sum_lat"] += lat_val
        bucket["sum_lon"] += lon_val
        bucket["count"] += 1
        if emp["estado"] == "Activa":
            bucket["activas"] += 1
        elif emp["estado"] == "Pendiente":
            bucket["pendientes"] += 1
        if emp["codigoIne"]:
            bucket["codigos"][emp["codigoIne"]] = bucket["codigos"].get(emp["codigoIne"], 0) + 1
        if emp["departamento"]:
            bucket["deptos"][emp["departamento"]] = bucket["deptos"].get(emp["departamento"], 0) + 1
        if emp["municipio"]:
            bucket["munis"][emp["municipio"]] = bucket["munis"].get(emp["municipio"], 0) + 1

    def _top_key(counts: dict[str, int], fallback: str = "") -> str:
        if not counts:
            return fallback
        return min(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]

    celdas: list[dict[str, Any]] = []
    for bucket in cell_buckets.values():
        cnt_val = bucket["count"]
        code_top = _top_key(bucket["codigos"], "")
        depto_top = _top_key(bucket["deptos"], "Sin departamento")
        muni_top = _top_key(bucket["munis"], "")
        if muni_top and muni_top.lower() != depto_top.lower():
            ubicacion = f"{muni_top}, {depto_top}"
        else:
            ubicacion = muni_top or depto_top
        celdas.append(
            {
                "id": "",
                "latitud": round(bucket["sum_lat"] / cnt_val, 5),
                "longitud": round(bucket["sum_lon"] / cnt_val, 5),
                "codigoIne": code_top,
                "departamento": depto_top,
                "municipio": muni_top,
                "ubicacion": ubicacion,
                "empresas": cnt_val,
                "activas": bucket["activas"],
                "pendientes": bucket["pendientes"],
                "porcentaje": safe_pct(cnt_val, total_georref),
            }
        )
    celdas.sort(key=lambda c: (-c["empresas"], c["departamento"], c["ubicacion"]))
    for idx, cell in enumerate(celdas, start=1):
        cell["id"] = f"z{idx}"

    if len(georref_empresas) > MAX_PUBLIC_COORD_POINTS:
        by_dept: dict[str, list[dict[str, Any]]] = {}
        for emp in georref_empresas:
            dept_key = emp["codigoIne"] or ""
            by_dept.setdefault(dept_key, []).append(emp)
        dept_keys = sorted(by_dept)
        selected_georref: list[dict[str, Any]] = []
        round_idx = 0
        while len(selected_georref) < MAX_PUBLIC_COORD_POINTS:
            added = False
            for dk in dept_keys:
                bucket_rows = by_dept[dk]
                if round_idx < len(bucket_rows):
                    selected_georref.append(bucket_rows[round_idx])
                    added = True
                    if len(selected_georref) >= MAX_PUBLIC_COORD_POINTS:
                        break
            if not added:
                break
            round_idx += 1
    else:
        selected_georref = georref_empresas

    puntos: list[dict[str, Any]] = []
    for emp in selected_georref:
        depto_p = emp["departamento"] or "Sin departamento"
        muni_p = emp["municipio"]
        if muni_p and muni_p.lower() != depto_p.lower():
            ubicacion_p = f"{muni_p}, {depto_p}"
        else:
            ubicacion_p = muni_p or depto_p
        puntos.append(
            {
                "id": emp["id"],
                "razonSocial": emp["razonSocial"],
                "matricula": emp["matricula"] or emp["matriculaAnterior"],
                "tipo": emp["tipo"],
                "estado": emp["estado"],
                "actualizacion": emp["actualizacion"],
                "codigoIne": emp["codigoIne"],
                "departamento": depto_p,
                "municipio": muni_p,
                "ubicacion": ubicacion_p,
                "latitud": emp["latitud"],
                "longitud": emp["longitud"],
            }
        )

    coordenadas_payload: dict[str, Any] = {
        "totalEmpresas": total_emp,
        "totalGeorreferenciadas": total_georref,
        "sinCoordenadas": total_emp - total_georref,
        "coberturaPorcentaje": safe_pct(total_georref, total_emp),
        "zonasConcentracion": len(celdas),
        "celdas": celdas,
        "puntos": puntos,
    }

    # 7. Resumen aggregates (strictly honest, zero NaN/Infinity/null math)
    sem_counts: dict[str, int] = {}
    for p in publicaciones:
        sem_counts[p["semestre"]] = sem_counts.get(p["semestre"], 0) + 1
    por_semestre = [{"semestre": k, "cantidad": sem_counts[k]} for k in sorted(sem_counts)]

    cat_code_counts: dict[str, int] = {}
    cat_code_labels: dict[str, str] = {}
    for p in publicaciones:
        cc = p["categoriaCodigo"]
        cat_code_counts[cc] = cat_code_counts.get(cc, 0) + 1
        if cc:
            placeholder = f"Categoría {cc}"
            if cc not in cat_code_labels or (
                cat_code_labels[cc] == placeholder and p["categoria"] != placeholder
            ):
                cat_code_labels[cc] = p["categoria"]

    for cat in catalogos:
        cc = cat["categoriaCodigo"]
        if cc:
            placeholder = f"Categoría {cc}"
            if cc not in cat_code_labels or (
                cat_code_labels[cc] == placeholder and cat["categoria"] != placeholder
            ):
                cat_code_labels[cc] = cat["categoria"]

    # Prefer classification metadata names when present so resumen.json.porCategoria,
    # publicaciones.{json,csv}, and catalogos.{json,csv} agree on every category code.
    for cc, meta in cat_meta_lookup.items():
        if cc and meta.get("nombre"):
            cat_code_labels[cc] = meta["nombre"]

    # Propagate finalized category labels back to individual publication and catalog records so
    # resumen.json.porCategoria, publicaciones.{json,csv}, and catalogos.{json,csv} agree.
    for p in publicaciones:
        cc = p["categoriaCodigo"]
        if cc and cc in cat_code_labels:
            p["categoria"] = cat_code_labels[cc]
    for csv_row, p_code in zip(pub_csv_rows, pub_csv_cat_codes):
        if p_code and p_code in cat_code_labels:
            csv_row[6] = cat_code_labels[p_code]
    for cat in catalogos:
        cc = cat["categoriaCodigo"]
        if cc and cc in cat_code_labels:
            cat["categoria"] = cat_code_labels[cc]
    for csv_row in cat_csv_rows:
        c_code = csv_row[0]
        if c_code and c_code in cat_code_labels:
            csv_row[1] = cat_code_labels[c_code]

    baseline_raw = reconciliation.get("verified_task34_baseline")
    baseline: dict[str, Any] = baseline_raw if isinstance(baseline_raw, dict) else {}
    por_categoria: list[dict[str, Any]] = []
    known_codes = ["1", "2", "3", "4"]
    for code in known_codes:
        meta = cat_meta_lookup.get(code, {})
        nombre = meta.get("nombre") or CATEGORY_LABELS[code]
        capturados = sum(1 for c in catalogos if c["categoriaCodigo"] == code)
        por_categoria.append(
            {
                "codigo": code,
                "categoria": nombre,
                "cantidadMuestra": cat_code_counts.get(code, 0),
                "subtiposCapturados": capturados,
                "subtiposReportados": meta.get("reportados", capturados),
                "universoObservado": meta.get("observadoTotal", 0),
            }
        )

    # Preserve any unmapped non-empty category codes (e.g. "5") so counts always reconcile.
    for code in sorted(cat_code_counts):
        if not code or code in known_codes:
            continue
        meta = cat_meta_lookup.get(code, {})
        nombre = meta.get("nombre") or cat_code_labels.get(code) or friendly_category(code, "")
        capturados = sum(1 for c in catalogos if c["categoriaCodigo"] == code)
        por_categoria.append(
            {
                "codigo": code,
                "categoria": nombre,
                "cantidadMuestra": cat_code_counts[code],
                "subtiposCapturados": capturados,
                "subtiposReportados": meta.get("reportados", capturados),
                "universoObservado": meta.get("observadoTotal", 0),
            }
        )

    # Also include observed publications not yet tagged with a category code.
    unclassified_count = cat_code_counts.get("", 0)
    if unclassified_count > 0:
        por_categoria.append(
            {
                "codigo": "0",
                "categoria": "Por clasificar",
                "cantidadMuestra": unclassified_count,
                "subtiposCapturados": 0,
                "subtiposReportados": 0,
                "universoObservado": 0,
            }
        )

    estado_counts: dict[str, int] = {}
    act_counts: dict[str, int] = {}
    tipo_counts: dict[str, int] = {}
    for e in empresas:
        estado_counts[e["estado"]] = estado_counts.get(e["estado"], 0) + 1
        act_counts[e["actualizacion"]] = act_counts.get(e["actualizacion"], 0) + 1
        tipo_counts[e["tipo"]] = tipo_counts.get(e["tipo"], 0) + 1

    depts_con_empresas = sum(1 for d in territorio if d["empresas"] > 0)
    datasets_dir = knowledge_dir / "datasets"
    fecha_gen = format_date_iso_short(
        str(reconciliation.get("generated_at", "")),
        read_temporal_date(datasets_dir, knowledge_dir, "gaceta-publicaciones.md", ""),
    )

    recon_status = clean_str(reconciliation.get("status")).lower()
    total_reported = safe_int(baseline.get("total_all_publications"), 0)
    cat1_rep = safe_int(baseline.get("categoria_1_catalog_items_reported"), 0)
    cat2_rep = safe_int(baseline.get("categoria_2_catalog_items_reported"), 0)
    cat1_cap = sum(1 for c in catalogos if c["categoriaCodigo"] == "1")
    cat2_cap = sum(1 for c in catalogos if c["categoriaCodigo"] == "2")
    if recon_status in ("complete", "ok", "completed", "success"):
        es_muestra_parcial = (
            (total_reported > 0 and len(publicaciones) < total_reported)
            or (cat1_rep > 0 and cat1_cap < cat1_rep)
            or (cat2_rep > 0 and cat2_cap < cat2_rep)
        )
    else:
        es_muestra_parcial = True

    nota_cobertura = (
        "Vista basada en una muestra verificada de publicaciones y empresas; "
        "las actualizaciones semestrales completarán la serie histórica."
        if es_muestra_parcial
        else "Serie sincronizada con la extracción oficial completa y actualizada por semestre."
    )

    resumen = {
        "actualizado": fecha_gen,
        "esMuestraParcial": es_muestra_parcial,
        "notaCobertura": nota_cobertura,
        "kpis": {
            "publicacionesMuestra": len(publicaciones),
            "empresasMuestra": len(empresas),
            "subtiposCatalogados": len(catalogos),
            "arancelesPublicados": len(aranceles),
            "detallesDisponibles": len(det_rows),
            "departamentosConDatos": depts_con_empresas,
            "departamentosTotal": len(territorio),
            "empresasActivas": estado_counts.get("Activa", 0),
            "empresasPendientes": estado_counts.get("Pendiente", 0),
            "empresasRenovadas": act_counts.get("Renovada", 0),
            "empresasNoRenovadas": act_counts.get("No renovada", 0),
            "empresasGeorreferenciadas": total_georref,
            "zonasConcentracion": len(celdas),
        },
        "referenciaPortal": {
            "publicacionesTotales": safe_int(baseline.get("total_all_publications"), 0),
            "ultimoSemestre": safe_int(baseline.get("range_2026_07_01_to_2026_12_31"), 0),
            "ultimosSeisMeses": safe_int(baseline.get("range_2026_06_24_to_2026_12_24"), 0),
            "instrumentos": safe_int(baseline.get("categoria_1_total_pubs"), 0),
            "convocatorias": safe_int(baseline.get("categoria_2_total_pubs"), 0),
            "memorias": safe_int(baseline.get("categoria_3_total_pubs"), 0),
            "balances": safe_int(baseline.get("categoria_4_total_pubs"), 0),
            "subtiposInstrumentos": safe_int(baseline.get("categoria_1_catalog_items_reported"), 0),
            "subtiposConvocatorias": safe_int(baseline.get("categoria_2_catalog_items_reported"), 0),
            "subtiposMemorias": safe_int(baseline.get("categoria_3_catalog_items_reported"), 0),
            "subtiposBalances": safe_int(baseline.get("categoria_4_catalog_items_reported"), 0),
        },
        "porSemestre": por_semestre,
        "porCategoria": por_categoria,
        "porEstadoEmpresa": [{"estado": k, "cantidad": v} for k, v in sorted(estado_counts.items())],
        "porActualizacionEmpresa": [
            {"estado": k, "cantidad": v} for k, v in sorted(act_counts.items())
        ],
        "porTipoEmpresa": [{"tipo": k, "cantidad": v} for k, v in sorted(tipo_counts.items())],
    }

    # 8. Thematic public download manifest (datasets.json) — NO classifications/crosswalks/rules!
    pub_headers = [
        "Identificador",
        "Código",
        "Título",
        "Resumen",
        "Fecha",
        "Semestre",
        "Categoría",
        "Subtipo",
        "Matrícula",
        "Matrícula anterior",
        "Razón social",
    ]
    emp_headers = [
        "Identificador",
        "Estado",
        "NIT",
        "Matrícula",
        "Matrícula anterior",
        "Razón social",
        "Actualización",
        "Tipo de unidad",
        "Mes de cierre",
        "Último año",
        "Actividad",
        "Departamento",
        "Provincia",
        "Municipio",
        "Latitud",
        "Longitud",
    ]
    cat_headers = ["Código de categoría", "Categoría", "Código", "Subtipo"]
    ara_headers = ["Categoría", "Subtipo", "Monto", "Moneda"]
    det_headers = [
        "Identificador",
        "Código",
        "Código anterior",
        "Título",
        "Resumen",
        "Fecha",
        "Matrícula",
        "Matrícula anterior",
        "Razón social",
        "Documento disponible",
        "Tamaño estimado",
    ]

    # Align dataset "Corte" date with the extraction cut from reconciliation_report.json when available.
    def dataset_cut_date(md_name: str) -> str:
        return fecha_gen or read_temporal_date(datasets_dir, knowledge_dir, md_name, "")

    datasets_manifest = [
        {
            "id": "publicaciones",
            "titulo": "Publicaciones",
            "descripcion": "Registro semestral de avisos, escrituras, convocatorias y memorias comerciales publicadas en la gaceta oficial.",
            "archivo": "publicaciones.csv",
            "formato": "CSV",
            "filas": len(pub_csv_rows),
            "columnas": len(pub_headers),
            "actualizado": dataset_cut_date("gaceta-publicaciones.md"),
            "nota": "Muestra verificada inicial" if es_muestra_parcial else "Serie completa",
        },
        {
            "id": "empresas",
            "titulo": "Empresas",
            "descripcion": "Directorio resumido de unidades económicas registradas con estado de vigencia, actividad y ubicación departamental, sin datos de contacto privado.",
            "archivo": "empresas.csv",
            "formato": "CSV",
            "filas": len(emp_csv_rows),
            "columnas": len(emp_headers),
            "actualizado": dataset_cut_date("seprec-empresas-resumen.md"),
            "nota": "Muestra verificada inicial" if es_muestra_parcial else "Directorio actualizado",
        },
        {
            "id": "catalogos",
            "titulo": "Catálogos",
            "descripcion": "Tipos y subtipos de trámites mercantiles publicados oficialmente por la gaceta de comercio.",
            "archivo": "catalogos.csv",
            "formato": "CSV",
            "filas": len(cat_csv_rows),
            "columnas": len(cat_headers),
            "actualizado": dataset_cut_date("gaceta-catalogos.md"),
            "nota": "Subtipos observados",
        },
        {
            "id": "aranceles",
            "titulo": "Aranceles",
            "descripcion": "Tarifario oficial aplicable a cada modalidad de publicación mercantil en moneda nacional.",
            "archivo": "aranceles.csv",
            "formato": "CSV",
            "filas": len(ara_csv_rows),
            "columnas": len(ara_headers),
            "actualizado": dataset_cut_date("gaceta-aranceles.md"),
            "nota": "Pendiente de actualización" if len(ara_csv_rows) == 0 else "Tarifario vigente",
        },
        {
            "id": "detalle",
            "titulo": "Detalle",
            "descripcion": "Información ampliada por publicación con indicación de disponibilidad documental y tamaño estimado.",
            "archivo": "detalle.csv",
            "formato": "CSV",
            "filas": len(det_csv_rows),
            "columnas": len(det_headers),
            "actualizado": dataset_cut_date("gaceta-detalle-manifest.md"),
            "nota": "Muestra verificada inicial" if es_muestra_parcial else "Detalle disponible",
        },
    ]

    # Fail-closed: serialize and validate ALL payloads in memory BEFORE creating/touching out_dir!
    staged_contents: dict[str, str] = {}

    for label, payload in [
        ("resumen.json", resumen),
        ("publicaciones.json", publicaciones),
        ("catalogos.json", catalogos),
        ("aranceles.json", aranceles),
        ("empresas.json", empresas),
        ("territorio.json", territorio),
        ("coordenadas.json", coordenadas_payload),
        ("datasets.json", datasets_manifest),
    ]:
        assert_no_banned_jargon(payload, label)
        assert_no_mobile_pii_in_obj(payload, label)
        serialized = serialize_json_lf(payload)
        assert_no_email_pii(serialized, label)
        staged_contents[label] = serialized

    for label, headers, rows in [
        ("publicaciones.csv", pub_headers, pub_csv_rows),
        ("empresas.csv", emp_headers, emp_csv_rows),
        ("catalogos.csv", cat_headers, cat_csv_rows),
        ("aranceles.csv", ara_headers, ara_csv_rows),
        ("detalle.csv", det_headers, det_csv_rows),
    ]:
        for col_idx, header in enumerate(headers):
            _assert_clean_public_string(header, f"{label}.header[{col_idx}]")
        for row_idx, row_vals in enumerate(rows):
            for col_idx, cell in enumerate(row_vals):
                _assert_clean_public_string(cell, f"{label}[{row_idx}][{col_idx}]")
        assert_no_mobile_pii_in_csv(headers, rows, label)
        serialized = serialize_csv_lf(headers, rows)
        assert_no_email_pii(serialized, label)
        staged_contents[label] = serialized

    # Stage inside a sibling temp directory on the same filesystem, then atomically replace into out_dir.
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out_dir.parent, prefix=f".{out_dir.name}.staging-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        for label, content in staged_contents.items():
            (tmp_path / label).write_text(content, encoding="utf-8", newline="\n")
        out_dir.mkdir(parents=True, exist_ok=True)
        for label in staged_contents:
            os.replace(tmp_path / label, out_dir / label)

    return {
        "publicaciones": len(publicaciones),
        "empresas": len(empresas),
        "catalogos": len(catalogos),
        "aranceles": len(aranceles),
        "detalle": len(det_rows),
        "territorio": len(territorio),
        "coordenadas": total_georref,
        "datasets": len(datasets_manifest),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--knowledge-dir", type=Path, default=DEFAULT_KNOWLEDGE_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    counts = sync(args.data_dir, args.knowledge_dir, args.out_dir)
    print(f"Synced sanitized dashboard data to {args.out_dir}: {json.dumps(counts, ensure_ascii=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
