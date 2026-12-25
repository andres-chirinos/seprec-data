"""Unit tests for empresas extraction fixing all 6 notebook bugs and excluding raw PII."""

from __future__ import annotations

from pathlib import Path

import httpx
import pyarrow.parquet as pq
import pytest

from seprec_data.empresas import (
    EMPRESAS_RESUMEN_COLUMNS,
    extract_buscar_empresas_rows,
    extract_embedded_analisis_sample,
    fetch_buscar_empresas,
    load_empresa_detail_file,
    map_departamento_ine,
)
from seprec_data.http_client import PoliteSeprecClient


def _client(handler) -> PoliteSeprecClient:
    return PoliteSeprecClient(
        transport=httpx.MockTransport(handler),
        min_interval=0.0,
        max_retries=0,
    )


def test_map_departamento_ine_uses_only_verified_ids_and_normalizes_accents() -> None:
    assert map_departamento_ine(dept_id=420) == "02"
    assert map_departamento_ine(dept_id="421") == "03"
    assert map_departamento_ine(dept_id=999, dept_code=None, dept_name=None) is None  # never guess
    assert map_departamento_ine(dept_id=999, dept_name="Potosí") == "05"
    assert map_departamento_ine(dept_code="7") == "07"


def test_bug5_and_bug6_null_direccion_no_column_shift_and_flat_rows() -> None:
    payload = {
        "finalizado": True,
        "datos": {
            "total": 2,
            "filas": [
                {
                    "id": "1",
                    "idEstablecimiento": "1",
                    "estado": "ACTIVO",
                    "matricula": None,
                    "matriculaAnterior": "00001234",
                    "codEstadoActualizacion": None,
                    "codTipoUnidadEconomica": {"id": 18, "codigo": "01", "nombre": "EMPRESA UNIPERSONAL"},
                    "direccion": None,
                    "razonSocial": "\n  UNO  \n",
                },
                {
                    "id": "2",
                    "idEstablecimiento": "2",
                    "estado": "PENDIENTE",
                    "matricula": "00999",
                    "matriculaAnterior": None,
                    "codEstadoActualizacion": {"id": 16, "codigo": "2", "nombre": "MATRICULA RENOVADA"},
                    "codTipoUnidadEconomica": {"id": 19, "codigo": "02", "nombre": "S.R.L."},
                    "direccion": {
                        "id": "200",
                        "codDepartamento": {"id": 421, "codigo": "03", "nombre": "COCHABAMBA"},
                    },
                    "razonSocial": "DOS S.R.L.",
                },
            ],
        },
    }
    rows = extract_buscar_empresas_rows(payload)
    assert isinstance(rows, list)
    assert isinstance(rows[0], dict)
    assert rows[0]["id"] == "1"
    assert rows[0]["matricula_anterior"] == "00001234"
    assert rows[0]["ine_dpa_codigo"] is None  # did NOT steal row 2's COCHABAMBA!
    assert rows[0]["razon_social"] == "UNO"
    assert rows[0]["es_persona_natural_pii"] == "true"

    assert rows[1]["id"] == "2"
    assert rows[1]["matricula"] == "00999"
    assert rows[1]["id_direccion_departamento"] == "421"
    assert rows[1]["ine_dpa_codigo"] == "03"
    assert rows[1]["es_persona_natural_pii"] == "false"


def test_bug1_2_3_4_non_200_ceil_faltantes_and_unbound_total() -> None:
    # Case A: page 1 returns HTTP 500 -> must NOT fall through to .json() or raise UnboundLocalError
    with _client(lambda req: httpx.Response(500, text="<html>boom</html>")) as client:
        rows, stats = fetch_buscar_empresas(client, filtros=("a",), limite=10)
    assert rows == []
    assert stats["filters"]["a"]["pages_failed"] == 1
    assert stats["filters"]["a"]["total_api_records"] == 0
    assert stats["filters"]["a"]["missing_records"] == 0

    # Case B: exact multiple total=30, limite=10 -> exactly 3 pages (no off-by-one), page 2 fails
    pages_seen: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["pagina"])
        pages_seen.append(page)
        if page == 2:
            return httpx.Response(500, text="non-json error")
        start = (page - 1) * 10
        filas = [{"id": str(start + i), "razonSocial": f"E{i}"} for i in range(10)]
        return httpx.Response(200, json={"finalizado": True, "datos": {"total": 30, "filas": filas}})

    with _client(handler) as client:
        rows, stats = fetch_buscar_empresas(client, filtros=("e",), limite=10)

    assert pages_seen == [1, 2, 3]
    assert len(rows) == 20
    fstats = stats["filters"]["e"]
    assert fstats["total_api_records"] == 30
    assert fstats["unique_records"] == 20
    assert fstats["missing_records"] == 10  # record units, NOT pages
    assert fstats["pages_consulted"] == 2
    assert fstats["pages_failed"] == 1


def test_real_sample_file_and_notebook_exclude_raw_pii_and_preserve_leading_zeros() -> None:
    sample_path = Path("example/result_426118_439571.json")
    row = load_empresa_detail_file(sample_path)
    assert row["id"] == "426118"
    assert row["id_establecimiento"] == "439571"
    assert row["razon_social"] == "ALFREDO VILLCA QUISPE"  # newlines/spaces stripped
    assert row["ine_dpa_codigo"] == "03"  # 421 -> COCHABAMBA -> 03
    assert row["es_persona_natural_pii"] == "true"
    assert row["tiene_telefono"] == "true"
    assert row["tiene_correo"] == "true"

    serialized = repr(row)
    assert "69544001" not in serialized
    assert "lapacenitaoriginal@gmail.com" not in serialized
    assert "contactos" not in EMPRESAS_RESUMEN_COLUMNS

    nb_rows = extract_embedded_analisis_sample(Path("notebook/analisis_seprec.ipynb"))
    assert len(nb_rows) == 1
    assert nb_rows[0]["id"] == "28690"
    assert nb_rows[0]["matricula"] is None
    assert nb_rows[0]["matricula_anterior"] == "00029556"
    assert nb_rows[0]["ine_dpa_codigo"] == "02"  # 420 -> LA PAZ -> 02


def test_materialized_empresas_csv_and_parquet_have_zero_pii_and_string_codes() -> None:
    csv_path = Path("data/processed/seprec_empresas_resumen.csv")
    pq_path = Path("data/processed/seprec_empresas_resumen.parquet")
    if not csv_path.exists():
        pytest.skip("data/processed/seprec_empresas_resumen.csv not generated yet")
    txt = csv_path.read_text(encoding="utf-8")
    assert "69544001" not in txt
    assert "lapacenitaoriginal@gmail.com" not in txt
    assert "00029556" in txt

    table = pq.read_table(pq_path)
    assert table.num_rows == 19375
    assert "00029556" in table.column("matricula_anterior").to_pylist()
    assert str(table.schema.field("matricula").type) == "string"
    assert str(table.schema.field("matricula_anterior").type) == "string"


def test_fetch_buscar_empresas_handles_non_json_finalizado_false_and_bad_total() -> None:
    responses = [
        httpx.Response(200, headers={"content-type": "text/plain"}, text="not json"),
        httpx.Response(200, json={"finalizado": False, "mensaje": "err", "datos": {"total": 10, "filas": []}}),
        httpx.Response(200, json={"finalizado": True, "datos": {"total": "not_a_number", "filas": []}}),
        httpx.Response(200, json={"finalizado": True, "datos": {"total": True, "filas": []}}),
        httpx.Response(200, json={"finalizado": True, "datos": {"total": -5, "filas": []}}),
    ]
    for resp in responses:
        with _client(lambda r, res=resp: res) as client:
            rows, stats = fetch_buscar_empresas(client, filtros=("a",), limite=10)
        assert rows == []
        assert stats["filters"]["a"]["pages_failed"] == 1
        assert stats["filters"]["a"]["pages_consulted"] == 0


def test_load_empresa_detail_file_does_not_leak_absolute_path_and_strict_id(tmp_path: Path) -> None:
    import json

    from seprec_data.empresas import _validate_numeric_id

    sample = tmp_path / "result_100_200.json"
    sample.write_text(json.dumps({"datos": {"id": "100", "razonSocial": "DEMO"}}), encoding="utf-8")
    row = load_empresa_detail_file(sample)
    assert row["fuente_captura"] == "repo_file:result_100_200.json"
    assert str(tmp_path) not in row["fuente_captura"]

    with pytest.raises(ValueError):
        _validate_numeric_id("123\n", "empresa_id")


def test_fetch_buscar_empresas_rejects_max_pages_lt_1_with_zero_hits() -> None:
    hits = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal hits
        hits += 1
        return httpx.Response(200, json={"finalizado": True, "datos": {"total": 10, "filas": []}})

    with _client(handler) as client:
        for bad in (0, -1, False):
            with pytest.raises(ValueError, match=">= 1"):
                fetch_buscar_empresas(client, filtros=("a",), limite=10, max_pages_per_filter=bad)
    assert hits == 0


def test_load_empresa_sample_file_supports_filas_and_detail_without_pii(tmp_path: Path) -> None:
    import json

    from seprec_data.empresas import load_empresa_sample_file

    filas_file = tmp_path / "buscar_sample.json"
    filas_file.write_text(
        json.dumps(
            {
                "finalizado": True,
                "datos": {
                    "filas": [
                        {
                            "id": "77",
                            "idEstablecimiento": "88",
                            "estado": "ACTIVO",
                            "matricula": "00123456",
                            "matriculaAnterior": "00029556",
                            "razonSocial": "  EJEMPLO  S.R.L. ",
                            "codTipoUnidadEconomica": {"id": 1, "codigo": "1", "nombre": "EMPRESA UNIPERSONAL"},
                            "contactos": [
                                {"tipoContacto": "TELEFONO", "descripcion": [{"numero": "70123456"}]},
                                {"tipoContacto": "CORREO", "descripcion": [{"correo": "privado@example.bo"}]},
                            ],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    rows = load_empresa_sample_file(filas_file)
    assert len(rows) == 1
    assert rows[0]["matricula"] == "00123456"
    assert rows[0]["matricula_anterior"] == "00029556"
    assert rows[0]["razon_social"] == "EJEMPLO S.R.L."
    assert rows[0]["es_persona_natural_pii"] == "true"
    assert rows[0]["tiene_telefono"] == "true"
    assert rows[0]["tiene_correo"] == "true"
    assert "70123456" not in repr(rows[0])
    assert "privado@example.bo" not in repr(rows[0])
    assert rows[0]["fuente_captura"] == "repo_file:buscar_sample.json"

    detail_file = tmp_path / "result_100_200.json"
    detail_file.write_text(
        json.dumps(
            {
                "finalizado": True,
                "datos": {
                    "id": "100",
                    "matricula": "000456",
                    "razonSocial": "DETALLE S.A.",
                    "contactos": [
                        {"tipoContacto": "TELEFONO", "descripcion": [{"numero": "69123456"}]},
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    detail_rows = load_empresa_sample_file(detail_file)
    assert len(detail_rows) == 1
    assert detail_rows[0]["id_establecimiento"] == "200"
    assert detail_rows[0]["matricula"] == "000456"
    assert detail_rows[0]["tiene_telefono"] == "true"
    assert detail_rows[0]["tiene_correo"] == "false"
    assert "69123456" not in repr(detail_rows[0])
    assert str(tmp_path) not in detail_rows[0]["fuente_captura"]


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("malformed.json", "{not-json"),
        ("list_root.json", "[]"),
        ("missing_datos.json", '{"finalizado": true}'),
        ("non_dict_datos.json", '{"finalizado": true, "datos": []}'),
        ("finalizado_false.json", '{"finalizado": false, "datos": {"filas": []}}'),
        ("finalizado_str.json", '{"finalizado": "true", "datos": {"filas": []}}'),
        ("filas_str.json", '{"finalizado": true, "datos": {"filas": "not-a-list"}}'),
        ("filas_dict.json", '{"finalizado": true, "datos": {"filas": {"a": 1}}}'),
        ("filas_int.json", '{"finalizado": true, "datos": {"filas": 123}}'),
    ],
)
def test_load_empresa_sample_file_and_cli_reject_invalid_payloads(
    tmp_path: Path,
    filename: str,
    content: str,
) -> None:
    from click.testing import CliRunner

    from seprec_data.cli import main
    from seprec_data.empresas import load_empresa_sample_file

    bad_file = tmp_path / filename
    bad_file.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        load_empresa_sample_file(bad_file)

    out_dir = tmp_path / "out"
    runner = CliRunner()
    res = runner.invoke(
        main,
        [
            "empresas",
            "--mode",
            "sample",
            "--input-json",
            str(bad_file),
            "--notebook",
            str(tmp_path / "missing_nb.ipynb"),
            "--out-dir",
            str(out_dir),
        ],
    )
    assert res.exit_code == 1
    assert "Traceback" not in res.output
    assert "Error:" in res.output
    assert not (out_dir / "seprec_empresas_resumen.csv").exists()


def test_load_gh_pages_empresas_files_enriches_and_respects_reserved_matriculas(tmp_path: Path) -> None:
    import json

    from seprec_data.empresas import load_gh_pages_empresas_files

    geo_path = tmp_path / "empresas_geo.json"
    sample_path = tmp_path / "empresas_sample.json"
    geo_path.write_text(
        json.dumps(
            [
                {
                    "id": "101",
                    "nombre": "ALFA S.R.L.",
                    "estado": "ACTIVO",
                    "estado_matricula": "MATRICULA RENOVADA",
                    "tipo_ue": "SOCIEDAD DE RESPONSABILIDAD LIMITADA",
                    "departamento": "LA PAZ",
                    "municipio": "La Paz",
                    "lat": -16.5,
                    "lon": -68.15,
                },
                {
                    "id": "102",
                    "nombre": "AMBIGUA S.R.L.",
                    "estado": "ACTIVO",
                    "estado_matricula": "MATRICULA NO RENOVADA",
                    "tipo_ue": "SOCIEDAD DE RESPONSABILIDAD LIMITADA",
                    "departamento": "SANTA CRUZ",
                    "municipio": "Santa Cruz",
                    "lat": -17.78,
                    "lon": -63.18,
                },
            ]
        ),
        encoding="utf-8",
    )
    sample_path.write_text(
        json.dumps(
            [
                {
                    "matricula": "111001",
                    "nombre": "Alfa S.R.L.",
                    "estado": "ACTIVO",
                    "estado_matricula": "MATRICULA RENOVADA",
                    "tipo_ue": "SOCIEDAD DE RESPONSABILIDAD LIMITADA",
                    "departamento": "La Paz",
                },
                {
                    "matricula": "222001",
                    "nombre": "AMBIGUA S.R.L.",
                    "estado": "ACTIVO",
                    "estado_matricula": "MATRICULA NO RENOVADA",
                    "tipo_ue": "SOCIEDAD DE RESPONSABILIDAD LIMITADA",
                    "departamento": "SANTA CRUZ",
                },
                {
                    "matricula": "222002",
                    "nombre": "AMBIGUA S.R.L.",
                    "estado": "ACTIVO",
                    "estado_matricula": "MATRICULA NO RENOVADA",
                    "tipo_ue": "SOCIEDAD DE RESPONSABILIDAD LIMITADA",
                    "departamento": "SANTA CRUZ",
                },
                {
                    "matricula": "333001",
                    "nombre": "RESERVADA UNIPERSONAL",
                    "estado": "ACTIVO",
                    "estado_matricula": "MATRICULA RENOVADA",
                    "tipo_ue": "EMPRESA UNIPERSONAL",
                    "departamento": "COCHABAMBA",
                },
                {
                    "matricula": "444001",
                    "nombre": "NUEVA S.A.",
                    "estado": "CREADO",
                    "estado_matricula": "MATRICULA RENOVADA",
                    "tipo_ue": "SOCIEDAD ANONIMA",
                    "departamento": "TARIJA",
                },
            ]
        ),
        encoding="utf-8",
    )

    rows = load_gh_pages_empresas_files(
        geo_path=geo_path,
        sample_path=sample_path,
        reserved_matriculas={"333001"},
    )
    by_id = {r["id"]: r for r in rows}

    # Unambiguous 1:1 match enriched directly onto geo row (not duplicated as MAT-111001)
    assert by_id["101"]["matricula"] == "111001"
    assert by_id["101"]["ine_dpa_codigo"] == "02"
    assert "MAT-111001" not in by_id

    # Ambiguous (nombre, depto) match NOT guessed onto geo row; kept separately as MAT- rows
    assert by_id["102"]["matricula"] is None
    assert "MAT-222001" in by_id and "MAT-222002" in by_id

    # Reserved matricula excluded from duplicate MAT- emission
    assert "MAT-333001" not in by_id

    # Remaining unique sample row added as MAT-444001
    assert by_id["MAT-444001"]["ine_dpa_codigo"] == "06"
    assert by_id["MAT-444001"]["estado"] == "CREADO"

