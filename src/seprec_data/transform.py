"""Data normalization, UTF-8 no-BOM LF CSV/Parquet writers, and upsert helpers."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

UTF8_BOM = b"\xef\xbb\xbf"
_WHITESPACE_RE = re.compile(r"\s+")
_NUMERIC_STR_RE = re.compile(r"^-?\d+(?:\.\d+)?$")


def normalize_whitespace(value: Any) -> str | None:
    """Collapse internal newlines/tabs/multiple spaces and strip edges."""
    if value is None:
        return None
    text = _WHITESPACE_RE.sub(" ", str(value)).strip()
    return text


def preserve_code_str(value: Any) -> str | None:
    """Convert identifiers/codes to strings without losing leading zeros or adding '.0'."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)
    text = str(value).strip()
    return text if text != "" else None


def normalize_csv_cell(value: Any) -> str:
    """Render a cell safely as LF-only UTF-8 text (empty string for None)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text


def has_formula_prefix(value: Any) -> bool:
    """Detect spreadsheet formula-injection prefixes aligned with ODKN-W015."""
    if value is None:
        return False
    text = str(value)
    if not text:
        return False
    first = text[0]
    if first in ("=", "+", "@", "\t", "\r"):
        return True
    return first == "-" and not _NUMERIC_STR_RE.match(text)


def find_formula_cells(
    rows: Iterable[Mapping[str, Any]],
    columns: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Return audit records for any cells that trigger formula-injection heuristics."""
    flagged: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        keys = columns if columns is not None else tuple(row.keys())
        for col in keys:
            val = row.get(col)
            if has_formula_prefix(val):
                flagged.append({"row_index": idx, "column": col, "value": str(val)})
    return flagged


def sha256_file(path: Path) -> tuple[str, int]:
    """Return (lowercase_sha256_hex, byte_size) for a file on disk."""
    digest = hashlib.sha256()
    total = 0
    with Path(path).open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def assert_no_bom_and_lf(path: Path) -> None:
    """Raise ValueError if a text/CSV file starts with UTF-8 BOM or contains CR bytes."""
    raw = Path(path).read_bytes()
    if raw.startswith(UTF8_BOM):
        raise ValueError(f"UTF-8 BOM detected in {path}")
    if b"\r" in raw:
        raise ValueError(f"CR/CRLF line ending detected in {path}")
    # Verify valid UTF-8 as well
    raw.decode("utf-8")


def atomic_write_bytes(path: Path, data: bytes) -> Path:
    """Atomically write bytes to path using a temp file in the same directory."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return target


def write_csv_utf8_lf(
    rows: Sequence[Mapping[str, Any]],
    columns: Sequence[str],
    csv_path: Path,
) -> tuple[str, int]:
    """Write rows to UTF-8 (no BOM) + LF CSV atomically and verify byte invariants."""
    target = Path(csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=list(columns),
                lineterminator="\n",
                extrasaction="ignore",
            )
            writer.writeheader()
            for row in rows:
                writer.writerow({col: normalize_csv_cell(row.get(col)) for col in columns})
            handle.flush()
            os.fsync(handle.fileno())
        assert_no_bom_and_lf(Path(tmp_name))
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return sha256_file(target)


def _coerce_arrow_value(value: Any, field_type: pa.DataType) -> Any:
    if value is None or value == "":
        return None
    if pa.types.is_string(field_type) or pa.types.is_large_string(field_type):
        return normalize_csv_cell(value)
    if pa.types.is_boolean(field_type):
        if isinstance(value, bool):
            return value
        lowered = str(value).strip().lower()
        if lowered in ("true", "1", "yes"):
            return True
        if lowered in ("false", "0", "no"):
            return False
        raise ValueError(f"Cannot coerce {value!r} to boolean")
    if pa.types.is_integer(field_type):
        return int(value)
    if pa.types.is_floating(field_type):
        return float(value)
    return value


def write_parquet_typed(
    rows: Sequence[Mapping[str, Any]],
    columns: Sequence[str],
    parquet_path: Path,
    *,
    schema: pa.Schema | None = None,
) -> tuple[str, int]:
    """Write rows to Parquet atomically using all-string schema unless overridden."""
    target = Path(parquet_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    effective_schema = schema or pa.schema([(col, pa.string()) for col in columns])
    arrays: list[pa.Array] = []
    for field in effective_schema:
        col_values = [_coerce_arrow_value(row.get(field.name), field.type) for row in rows]
        arrays.append(pa.array(col_values, type=field.type))
    table = pa.Table.from_arrays(arrays, schema=effective_schema)

    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    try:
        pq.write_table(table, tmp_name)
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return sha256_file(target)


def write_csv_and_parquet(
    rows: Sequence[Mapping[str, Any]],
    columns: Sequence[str],
    csv_path: Path,
    parquet_path: Path,
    *,
    schema: pa.Schema | None = None,
) -> dict[str, Any]:
    """Emit matching UTF-8 no-BOM LF CSV and Parquet artifacts."""
    csv_sha, csv_bytes = write_csv_utf8_lf(rows, columns, csv_path)
    pq_sha, pq_bytes = write_parquet_typed(rows, columns, parquet_path, schema=schema)
    return {
        "row_count": len(rows),
        "columns": list(columns),
        "csv_path": str(csv_path),
        "csv_sha256": csv_sha,
        "csv_byte_size": csv_bytes,
        "parquet_path": str(parquet_path),
        "parquet_sha256": pq_sha,
        "parquet_byte_size": pq_bytes,
    }


def read_csv_rows(path: Path) -> list[dict[str, str | None]]:
    """Read a UTF-8 no-BOM LF CSV into row dicts converting empty cells to None."""
    target = Path(path)
    if not target.exists():
        return []
    assert_no_bom_and_lf(target)
    with target.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in reader]


def parse_non_negative_total(raw_total: Any, *, context: str = "API response") -> int:
    """Validate and parse a non-negative integer total (rejecting bool, NaN/inf, negative, non-numeric)."""
    import math

    if raw_total is None:
        return 0
    if isinstance(raw_total, int) and not isinstance(raw_total, bool):
        if raw_total < 0:
            raise ValueError(f"Negative total in {context}: {raw_total}")
        return raw_total
    if isinstance(raw_total, float):
        if not math.isfinite(raw_total):
            raise ValueError(f"Non-finite total in {context}: {raw_total!r}")
        if raw_total < 0 or not raw_total.is_integer():
            raise ValueError(f"Invalid non-integer/negative total in {context}: {raw_total!r}")
        return int(raw_total)
    if isinstance(raw_total, str):
        text = raw_total.strip()
        if text == "":
            return 0
        if not text.isascii() or not text.isdigit():
            raise ValueError(f"Invalid non-numeric total in {context}: {raw_total!r}")
        return int(text)
    raise ValueError(f"Invalid total type in {context}: {raw_total!r}")


def _merge_upserted_row(
    prev: Mapping[str, Any] | None,
    row: Mapping[str, Any],
    *,
    preserve_subtype_fields: Sequence[str] | None,
    sin_subtipo_value: str,
) -> dict[str, Any]:
    candidate = dict(row)
    if prev is not None and preserve_subtype_fields:
        code_field = preserve_subtype_fields[0]
        prev_code = preserve_code_str(prev.get(code_field))
        new_code = preserve_code_str(candidate.get(code_field))
        if (
            prev_code
            and prev_code != sin_subtipo_value
            and (not new_code or new_code == sin_subtipo_value)
        ):
            for field in preserve_subtype_fields:
                if field in prev:
                    candidate[field] = prev.get(field)
            # Never split a preserved Gaceta subtype from its owning category.
            if code_field == "tipo_publicacion_codigo":
                for cat_field in ("categoria_codigo", "categoria_nombre"):
                    if cat_field in prev:
                        candidate[cat_field] = prev.get(cat_field)
    return candidate


def upsert_records_by_id(
    existing: Sequence[Mapping[str, Any]],
    incoming: Sequence[Mapping[str, Any]],
    *,
    id_field: str = "id",
    preserve_subtype_fields: Sequence[str] | None = None,
    sin_subtipo_value: str = "SIN_SUBTIPO",
    sort_desc_numeric_id: bool = True,
) -> list[dict[str, Any]]:
    """Idempotently upsert records by string ID, atomically preserving subtype/category tags."""
    merged: dict[str, dict[str, Any]] = {}
    for row in existing:
        key = preserve_code_str(row.get(id_field))
        if key is None:
            continue
        merged[key] = _merge_upserted_row(
            merged.get(key),
            row,
            preserve_subtype_fields=preserve_subtype_fields,
            sin_subtipo_value=sin_subtipo_value,
        )

    for row in incoming:
        key = preserve_code_str(row.get(id_field))
        if key is None:
            continue
        merged[key] = _merge_upserted_row(
            merged.get(key),
            row,
            preserve_subtype_fields=preserve_subtype_fields,
            sin_subtipo_value=sin_subtipo_value,
        )

    items = list(merged.values())
    if sort_desc_numeric_id:
        def _sort_key(item: Mapping[str, Any]) -> tuple[int, int, str]:
            raw = preserve_code_str(item.get(id_field)) or ""
            if raw.isdigit():
                return (0, -int(raw), raw)
            return (1, 0, raw)
        items.sort(key=_sort_key)
    else:
        items.sort(key=lambda item: preserve_code_str(item.get(id_field)) or "")
    return items


def write_reconciliation_report(path: Path, report: Mapping[str, Any]) -> Path:
    """Atomically write reconciliation_report.json in UTF-8 without BOM and LF endings."""
    data = (json.dumps(dict(report), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    target = atomic_write_bytes(path, data)
    assert_no_bom_and_lf(target)
    return target
