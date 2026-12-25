"""Unit tests for encoding guards, Parquet/CSV parity, formula checks, and idempotent upsert."""

from __future__ import annotations

from pathlib import Path

import pyarrow.parquet as pq
import pytest

from seprec_data.transform import (
    assert_no_bom_and_lf,
    find_formula_cells,
    has_formula_prefix,
    read_csv_rows,
    upsert_records_by_id,
    write_csv_and_parquet,
)


def test_assert_no_bom_and_lf_detects_bom_crlf_and_bad_utf8(tmp_path: Path) -> None:
    good = tmp_path / "good.csv"
    good.write_bytes(b"a,b\n1,2\n")
    assert_no_bom_and_lf(good)

    bom = tmp_path / "bom.csv"
    bom.write_bytes(b"\xef\xbb\xbfa,b\n1,2\n")
    with pytest.raises(ValueError, match="BOM"):
        assert_no_bom_and_lf(bom)

    crlf = tmp_path / "crlf.csv"
    crlf.write_bytes(b"a,b\r\n1,2\r\n")
    with pytest.raises(ValueError, match="CR"):
        assert_no_bom_and_lf(crlf)

    bad_utf8 = tmp_path / "bad.csv"
    bad_utf8.write_bytes(b"\xff\xfe")
    with pytest.raises(UnicodeDecodeError):
        assert_no_bom_and_lf(bad_utf8)


def test_write_csv_and_parquet_empty_and_leading_zeros(tmp_path: Path) -> None:
    cols = ("id", "matricula", "nota")
    empty_csv = tmp_path / "empty.csv"
    empty_pq = tmp_path / "empty.parquet"
    meta_empty = write_csv_and_parquet([], cols, empty_csv, empty_pq)
    assert meta_empty["row_count"] == 0
    assert empty_csv.read_bytes() == b"id,matricula,nota\n"
    assert pq.read_table(empty_pq).num_rows == 0

    rows = [{"id": "01", "matricula": "00029556", "nota": "linea1\r\nlinea2"}]
    csv_path = tmp_path / "sample.csv"
    pq_path = tmp_path / "sample.parquet"
    meta = write_csv_and_parquet(rows, cols, csv_path, pq_path)
    assert meta["row_count"] == 1
    assert_no_bom_and_lf(csv_path)
    loaded = read_csv_rows(csv_path)
    assert loaded[0]["matricula"] == "00029556"
    assert "\r" not in (loaded[0]["nota"] or "")
    table = pq.read_table(pq_path)
    assert table.column("matricula").to_pylist() == ["00029556"]


def test_upsert_records_preserves_real_subtype_over_sin_subtipo() -> None:
    existing = [
        {"id": "10", "tipo_publicacion_codigo": "1001", "tipo_publicacion_nombre": "Aumento", "titulo": "Old"},
        {"id": "20", "tipo_publicacion_codigo": "SIN_SUBTIPO", "tipo_publicacion_nombre": "Sin", "titulo": "T2"},
    ]
    incoming = [
        {"id": "10", "tipo_publicacion_codigo": "SIN_SUBTIPO", "tipo_publicacion_nombre": "Sin", "titulo": "New"},
        {"id": "20", "tipo_publicacion_codigo": "2001", "tipo_publicacion_nombre": "Asamblea", "titulo": "T2"},
    ]
    merged = upsert_records_by_id(
        existing,
        incoming,
        preserve_subtype_fields=("tipo_publicacion_codigo", "tipo_publicacion_nombre"),
    )
    by_id = {r["id"]: r for r in merged}
    assert by_id["10"]["tipo_publicacion_codigo"] == "1001"
    assert by_id["10"]["titulo"] == "New"
    assert by_id["20"]["tipo_publicacion_codigo"] == "2001"


def test_formula_cell_detection_allows_negative_coordinates() -> None:
    assert has_formula_prefix("=SUM(A1)") is True
    assert has_formula_prefix("+123") is True
    assert has_formula_prefix("@cmd") is True
    assert has_formula_prefix("-cmd") is True
    assert has_formula_prefix("-17.442721997064243") is False
    assert has_formula_prefix("Normal text") is False
    hits = find_formula_cells([{"a": "-17.44", "b": "=EVIL"}])
    assert hits == [{"row_index": 0, "column": "b", "value": "=EVIL"}]


def test_all_processed_csvs_are_utf8_no_bom_lf() -> None:
    processed = Path("data/processed")
    csvs = sorted(processed.glob("*.csv"))
    assert csvs, "Expected CSV files in data/processed/"
    for path in csvs:
        assert_no_bom_and_lf(path)


def test_upsert_intra_existing_duplicates_and_atomic_cross_category() -> None:
    existing = [
        {
            "id": "77",
            "categoria_codigo": "1",
            "categoria_nombre": "INSTRUMENTOS",
            "tipo_publicacion_codigo": "1001",
            "tipo_publicacion_nombre": "Aumento",
        },
        {
            "id": "77",
            "categoria_codigo": "2",
            "categoria_nombre": "CONVOCATORIAS Y AVISOS",
            "tipo_publicacion_codigo": "SIN_SUBTIPO",
            "tipo_publicacion_nombre": "Sin subtipo",
        },
    ]
    incoming = [
        {
            "id": "77",
            "categoria_codigo": "2",
            "categoria_nombre": "CONVOCATORIAS Y AVISOS",
            "tipo_publicacion_codigo": "SIN_SUBTIPO",
            "tipo_publicacion_nombre": "Sin subtipo",
        }
    ]
    merged = upsert_records_by_id(
        existing,
        incoming,
        preserve_subtype_fields=("tipo_publicacion_codigo", "tipo_publicacion_nombre"),
        sin_subtipo_value="SIN_SUBTIPO",
    )
    assert len(merged) == 1
    assert merged[0]["categoria_codigo"] == "1"
    assert merged[0]["categoria_nombre"] == "INSTRUMENTOS"
    assert merged[0]["tipo_publicacion_codigo"] == "1001"
    assert merged[0]["tipo_publicacion_nombre"] == "Aumento"


def test_parse_non_negative_total_validation() -> None:
    from seprec_data.transform import parse_non_negative_total

    assert parse_non_negative_total(None) == 0
    assert parse_non_negative_total("") == 0
    assert parse_non_negative_total("10") == 10
    assert parse_non_negative_total(10.0) == 10
    for bad in (True, False, -1, "abc", 10.9, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            parse_non_negative_total(bad)

