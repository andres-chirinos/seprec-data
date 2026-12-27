"""Unit tests for coordinate validation and spatial concentration in sync_dashboard_data.py."""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SYNC_SCRIPT = REPO_ROOT / "scripts" / "sync_dashboard_data.py"


def _load_sync_module():
    spec = importlib.util.spec_from_file_location("sync_dashboard_data", SYNC_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_parse_bolivia_coords_accepts_valid_and_rounds_to_5_decimals() -> None:
    mod = _load_sync_module()
    assert mod.parse_bolivia_coords("-17.442721997064243", "-66.1633781890011") == (
        -17.44272,
        -66.16338,
    )
    assert mod.parse_bolivia_coords(-16.5, -68.15) == (-16.5, -68.15)


def test_parse_bolivia_coords_rejects_invalid_and_outliers() -> None:
    mod = _load_sync_module()
    assert mod.parse_bolivia_coords("", "-66.16") is None
    assert mod.parse_bolivia_coords("-17.44", None) is None
    assert mod.parse_bolivia_coords("0", "0") is None
    assert mod.parse_bolivia_coords("NaN", "-66.16") is None
    assert mod.parse_bolivia_coords("-17.44", "Infinity") is None
    # Swapped lat/lon or outside Bolivia bounds
    assert mod.parse_bolivia_coords("-66.16", "-17.44") is None
    assert mod.parse_bolivia_coords("-35.0", "-58.4") is None
    assert mod.parse_bolivia_coords("-17.44", "-40.0") is None
    assert mod.parse_bolivia_coords(True, -66.16) is None


def test_sync_clusters_coordinates_and_preserves_upstream_readonly(tmp_path: Path) -> None:
    mod = _load_sync_module()
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    out_dir = tmp_path / "out"

    def write_csv(name: str, headers: list[str], rows: list[list[str]]) -> None:
        with (data_dir / name).open("w", encoding="utf-8", newline="\n") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(rows)

    write_csv(
        "gaceta_publicaciones.csv",
        [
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
        ],
        [],
    )
    write_csv(
        "gaceta_catalogos.csv",
        ["categoria_codigo", "categoria_nombre", "codigo_parametrica", "nombre_parametrica"],
        [],
    )
    write_csv("gaceta_aranceles.csv", ["categoria_nombre", "tipo_publicacion_nombre", "monto_bs", "moneda"], [])
    write_csv(
        "gaceta_detalle_manifest.csv",
        [
            "id",
            "codigo",
            "codigo_anterior",
            "titulo",
            "resumen",
            "fecha_publicacion",
            "fecha_publicacion_formato",
            "matricula",
            "matricula_anterior",
            "razon_social",
            "tiene_pdf",
            "bytes_pdf",
            "base64_length",
            "texto_completo",
        ],
        [],
    )
    write_csv(
        "seprec_empresas_resumen.csv",
        [
            "id",
            "estado",
            "nit",
            "matricula",
            "matricula_anterior",
            "razon_social",
            "nombre_estado_actualizacion",
            "nombre_tipo_unidad_economica",
            "mes_cierre_gestion",
            "ultimo_anio_actualizacion",
            "objeto_social",
            "ine_dpa_codigo",
            "nombre_direccion_departamento",
            "provincia_nombre",
            "municipio_nombre",
            "latitud",
            "longitud",
        ],
        [
            [
                "1",
                "ACTIVO",
                "100",
                "100",
                "",
                "ALFA S.R.L.",
                "MATRICULA RENOVADA",
                "SOCIEDAD DE RESPONSABILIDAD LIMITADA",
                "12",
                "2025",
                "Comercio",
                "03",
                "COCHABAMBA",
                "Cercado",
                "Cochabamba",
                "-17.39000",
                "-66.15000",
            ],
            [
                "2",
                "PENDIENTE",
                "200",
                "200",
                "",
                "BETA S.R.L.",
                "MATRICULA NO RENOVADA",
                "SOCIEDAD DE RESPONSABILIDAD LIMITADA",
                "12",
                "2024",
                "Servicios",
                "03",
                "COCHABAMBA",
                "Cercado",
                "Cochabamba",
                "-17.40000",
                "-66.16000",
            ],
            [
                "3",
                "ACTIVO",
                "300",
                "300",
                "",
                "GAMMA S.A.",
                "MATRICULA RENOVADA",
                "SOCIEDAD ANONIMA",
                "12",
                "2025",
                "Industria",
                "02",
                "LA PAZ",
                "Murillo",
                "La Paz",
                "-16.50000",
                "-68.15000",
            ],
            [
                "4",
                "ACTIVO",
                "400",
                "400",
                "",
                "FUERA S.R.L.",
                "MATRICULA RENOVADA",
                "SOCIEDAD DE RESPONSABILIDAD LIMITADA",
                "12",
                "2025",
                "Logística",
                "07",
                "SANTA CRUZ",
                "Andrés Ibáñez",
                "Santa Cruz",
                "0.0",
                "0.0",
            ],
        ],
    )
    (data_dir / "reconciliation_report.json").write_text(
        json.dumps({"generated_at": "2026-12-25T00:00:00Z", "status": "partial"}),
        encoding="utf-8",
    )

    counts = mod.sync(data_dir, REPO_ROOT / "knowledge", out_dir)
    assert counts["coordenadas"] == 3

    coords_json = json.loads((out_dir / "coordenadas.json").read_text(encoding="utf-8"))
    assert coords_json["totalEmpresas"] == 4
    assert coords_json["totalGeorreferenciadas"] == 3
    assert coords_json["sinCoordenadas"] == 1
    assert coords_json["coberturaPorcentaje"] == 75.0
    assert coords_json["zonasConcentracion"] == 2

    top_cell = coords_json["celdas"][0]
    assert top_cell["departamento"] == "Cochabamba"
    assert top_cell["empresas"] == 2
    assert top_cell["activas"] == 1
    assert top_cell["pendientes"] == 1
    assert top_cell["porcentaje"] == 66.7
    assert top_cell["id"] == "z1"

    territorio = json.loads((out_dir / "territorio.json").read_text(encoding="utf-8"))
    by_code = {d["codigo"]: d for d in territorio}
    assert by_code["03"]["georreferenciadas"] == 2
    assert by_code["02"]["georreferenciadas"] == 1
    assert by_code["07"]["georreferenciadas"] == 0

    resumen = json.loads((out_dir / "resumen.json").read_text(encoding="utf-8"))
    assert resumen["kpis"]["empresasGeorreferenciadas"] == 3
    assert resumen["kpis"]["zonasConcentracion"] == 2

    emp_csv_lines = (out_dir / "empresas.csv").read_text(encoding="utf-8").splitlines()
    assert emp_csv_lines[0].endswith(",Latitud,Longitud")


def test_sync_stratified_sampling_preserves_all_9_departments_and_estado_labels(tmp_path: Path) -> None:
    mod = _load_sync_module()
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    out_dir = tmp_path / "out"

    def write_csv(name: str, headers: list[str], rows: list[list[str]]) -> None:
        with (data_dir / name).open("w", encoding="utf-8", newline="\n") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(rows)

    write_csv(
        "gaceta_publicaciones.csv",
        ["id", "codigo", "titulo", "resumen", "fecha_publicacion", "fecha_publicacion_formato", "semestre", "categoria_codigo", "categoria_nombre", "tipo_publicacion_codigo", "tipo_publicacion_nombre", "matricula", "matricula_anterior", "razon_social"],
        [],
    )
    write_csv("gaceta_catalogos.csv", ["categoria_codigo", "categoria_nombre", "codigo_parametrica", "nombre_parametrica"], [])
    write_csv("gaceta_aranceles.csv", ["categoria_nombre", "tipo_publicacion_nombre", "monto_bs", "moneda"], [["INSTRUMENTOS", "Aumento de Capital Social", "192.00", "BOB"]])
    write_csv("gaceta_detalle_manifest.csv", ["id", "codigo", "codigo_anterior", "titulo", "resumen", "fecha_publicacion", "fecha_publicacion_formato", "matricula", "matricula_anterior", "razon_social", "tiene_pdf", "bytes_pdf", "base64_length", "texto_completo"], [])

    emp_rows: list[list[str]] = []
    # Dominate first 2,600 rows with La Paz ("02") then add 1 row in each of the other 8 departments
    dept_names = {
        "01": "CHUQUISACA", "02": "LA PAZ", "03": "COCHABAMBA",
        "04": "ORURO", "05": "POTOSI", "06": "TARIJA",
        "07": "SANTA CRUZ", "08": "BENI", "09": "PANDO",
    }
    for i in range(2600):
        estado = "CANCELADO" if i == 0 else ("CREADO" if i == 1 else "ACTIVO")
        emp_rows.append([str(i + 1), estado, "", "", "", f"EMP LP {i}", "MATRICULA RENOVADA", "SOCIEDAD ANONIMA", "12", "2025", "Comercio", "02", "LA PAZ", "", "La Paz", "-16.50000", "-68.15000"])
    for idx, code in enumerate(["01", "03", "04", "05", "06", "07", "08", "09"], start=1):
        emp_rows.append([str(3000 + idx), "ACTIVO", "", "", "", f"EMP {code}", "MATRICULA RENOVADA", "SOCIEDAD ANONIMA", "12", "2025", "Comercio", code, dept_names[code], "", dept_names[code], "-17.00000", "-65.00000"])

    write_csv(
        "seprec_empresas_resumen.csv",
        ["id", "estado", "nit", "matricula", "matricula_anterior", "razon_social", "nombre_estado_actualizacion", "nombre_tipo_unidad_economica", "mes_cierre_gestion", "ultimo_anio_actualizacion", "objeto_social", "ine_dpa_codigo", "nombre_direccion_departamento", "provincia_nombre", "municipio_nombre", "latitud", "longitud"],
        emp_rows,
    )
    (data_dir / "reconciliation_report.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-12-25T22:35:49Z",
                "status": "blocked_by_cloudflare",
                "verified_task34_baseline": {
                    "categoria_3_total_pubs": 9402,
                    "categoria_4_total_pubs": 453,
                    "categoria_3_catalog_items_reported": 1,
                    "categoria_4_catalog_items_reported": 1,
                },
            }
        ),
        encoding="utf-8",
    )

    counts = mod.sync(data_dir, REPO_ROOT / "knowledge", out_dir)
    assert counts["coordenadas"] == 2608

    coords = json.loads((out_dir / "coordenadas.json").read_text(encoding="utf-8"))
    assert len(coords["puntos"]) == mod.MAX_PUBLIC_COORD_POINTS
    sampled_depts = {p["codigoIne"] for p in coords["puntos"]}
    assert sampled_depts == set(dept_names)

    empresas = json.loads((out_dir / "empresas.json").read_text(encoding="utf-8"))
    by_id = {e["id"]: e for e in empresas}
    assert by_id["1"]["estado"] == "Cancelada"
    assert by_id["2"]["estado"] == "Creada"

    aranceles = json.loads((out_dir / "aranceles.json").read_text(encoding="utf-8"))
    assert aranceles[0]["categoria"] == "Instrumentos"

    resumen = json.loads((out_dir / "resumen.json").read_text(encoding="utf-8"))
    assert resumen["referenciaPortal"]["memorias"] == 9402
    assert resumen["referenciaPortal"]["balances"] == 453


def test_sync_sanitizes_incidental_pii_and_technical_tokens_in_free_text(tmp_path: Path) -> None:
    mod = _load_sync_module()
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    out_dir = tmp_path / "out"

    def write_csv(name: str, headers: list[str], rows: list[list[str]]) -> None:
        with (data_dir / name).open("w", encoding="utf-8", newline="\n") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(headers)
            writer.writerows(rows)

    raw_resumen = (
        "Contacto prueba@dominio.bo celular 7012-3456 ref campo_interno via OpenAPI."
    )
    write_csv(
        "gaceta_publicaciones.csv",
        ["id", "codigo", "titulo", "resumen", "fecha_publicacion", "fecha_publicacion_formato", "semestre", "categoria_codigo", "categoria_nombre", "tipo_publicacion_codigo", "tipo_publicacion_nombre", "matricula", "matricula_anterior", "razon_social"],
        [["9001", "1/2026", "Aviso con ref_prueba", raw_resumen, "2026-12-20T00:00:00.000Z", "2026/12/20", "2026-H2", "1", "INSTRUMENTOS", "1001", "Aumento de Capital Social", "12345", "", "EMPRESA TEST S.R.L."]],
    )
    write_csv("gaceta_catalogos.csv", ["categoria_codigo", "categoria_nombre", "codigo_parametrica", "nombre_parametrica"], [])
    write_csv("gaceta_aranceles.csv", ["categoria_nombre", "tipo_publicacion_nombre", "monto_bs", "moneda"], [])
    write_csv("gaceta_detalle_manifest.csv", ["id", "codigo", "codigo_anterior", "titulo", "resumen", "fecha_publicacion", "fecha_publicacion_formato", "matricula", "matricula_anterior", "razon_social", "tiene_pdf", "bytes_pdf", "base64_length", "texto_completo"], [])
    write_csv(
        "seprec_empresas_resumen.csv",
        ["id", "estado", "nit", "matricula", "matricula_anterior", "razon_social", "nombre_estado_actualizacion", "nombre_tipo_unidad_economica", "mes_cierre_gestion", "ultimo_anio_actualizacion", "objeto_social", "ine_dpa_codigo", "nombre_direccion_departamento", "provincia_nombre", "municipio_nombre", "latitud", "longitud"],
        [],
    )
    (data_dir / "reconciliation_report.json").write_text(
        json.dumps({"generated_at": "2026-12-26T00:00:00Z", "status": "ok"}),
        encoding="utf-8",
    )

    before_pub = (data_dir / "gaceta_publicaciones.csv").read_text(encoding="utf-8")
    counts = mod.sync(data_dir, REPO_ROOT / "knowledge", out_dir)
    assert counts["publicaciones"] == 1
    assert (data_dir / "gaceta_publicaciones.csv").read_text(encoding="utf-8") == before_pub

    pubs = json.loads((out_dir / "publicaciones.json").read_text(encoding="utf-8"))
    assert "prueba@dominio.bo" not in pubs[0]["resumen"]
    assert "[correo reservado]" in pubs[0]["resumen"]
    assert "7012-3456" not in pubs[0]["resumen"]
    assert "[teléfono reservado]" in pubs[0]["resumen"]
    assert "campo_interno" not in pubs[0]["resumen"]
    assert "campo-interno" in pubs[0]["resumen"]
    assert "OpenAPI" not in pubs[0]["resumen"]
    assert "[término técnico]" in pubs[0]["resumen"]
    assert "ref-prueba" in pubs[0]["titulo"]


