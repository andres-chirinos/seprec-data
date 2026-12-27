"""Unit tests for Gaceta semester partitioning, catalogos, aranceles, reconciliation, and PDF manifest."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from seprec_data.gaceta import (
    SIN_SUBTIPO_CODE,
    apply_overlap,
    date_to_semester,
    fetch_aranceles,
    fetch_catalogos,
    fetch_detalle,
    fetch_publicaciones_semester,
    iter_semesters,
    semester_bounds,
    validate_limit,
    validate_pub_id,
)
from seprec_data.http_client import PoliteSeprecClient


def _client(handler) -> PoliteSeprecClient:
    return PoliteSeprecClient(
        transport=httpx.MockTransport(handler),
        min_interval=0.0,
        max_retries=0,
    )


def test_semester_bounds_iter_and_overlap() -> None:
    assert semester_bounds("2026-H1") == (date(2026, 1, 1), date(2026, 6, 30))
    assert semester_bounds("2026-H2") == (date(2026, 7, 1), date(2026, 12, 31))
    assert iter_semesters("2025-H2", "2026-H2") == ["2025-H2", "2026-H1", "2026-H2"]
    assert apply_overlap(date(2026, 7, 1), 30) == date(2026, 6, 1)
    assert date_to_semester("2026/12/24") == "2026-H2"
    assert date_to_semester("2017-06-14T04:00:00.000Z") == "2017-H1"

    with pytest.raises(ValueError):
        semester_bounds("2026-H3")
    with pytest.raises(ValueError):
        iter_semesters("2026-H2", "2026-H1")
    with pytest.raises(ValueError):
        apply_overlap(date(2026, 1, 1), -1)


def test_validate_limit_and_pub_id() -> None:
    assert validate_limit(10) == 10
    assert validate_limit(100) == 100
    with pytest.raises(ValueError):
        validate_limit(9)
    with pytest.raises(ValueError):
        validate_limit(101)

    assert validate_pub_id("233224") == "233224"
    for bad in ("../etc/passwd", "12/34", "233224;rm", "abc", ""):
        with pytest.raises(ValueError):
            validate_pub_id(bad)


def test_fetch_catalogos_handles_204_empty_and_null_for_cat_3_and_4() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        cod = body["codigo"]
        if cod == "1":
            return httpx.Response(
                200,
                json={
                    "finalizado": True,
                    "datos": [
                        {
                            "idParametrica": 1009,
                            "nombreParametrica": "Aumento de Capital Social",
                            "codigoParametrica": "1001",
                            "idParametricaCategoria": 1001,
                            "nombreParametricaCategoria": "INSTRUMENTOS",
                            "codigoParametricaCategoria": "1",
                        }
                    ],
                },
            )
        if cod == "2":
            return httpx.Response(200, json={"finalizado": True, "datos": None})
        if cod == "3":
            return httpx.Response(204)
        return httpx.Response(200, text="")

    with _client(handler) as client:
        rows, summary = fetch_catalogos(client)

    assert len(rows) == 1
    assert rows[0]["codigo_parametrica"] == "1001"
    assert summary["1"]["count"] == 1
    assert summary["2"]["status"] == "empty_datos"
    assert summary["3"]["status"] == "empty_body_or_204"
    assert summary["4"]["status"] == "empty_body_or_204"


def test_fetch_aranceles_handles_nested_tuple_and_flat_list() -> None:
    nested_payload = {
        "finalizado": True,
        "datos": [
            [
                {
                    "parametricaCategoria": {"nombre": "INSTRUMENTOS"},
                    "nombre": "Aumento de Capital Social",
                    "aranceles": [{"monto": 192}],
                }
            ],
            1,
        ],
    }
    flat_payload = {
        "finalizado": True,
        "datos": [
            {
                "parametricaCategoria": {"nombre": "MEMORIAS"},
                "nombre": "Memoria Anual",
                "aranceles": [{"monto": "255.5"}],
            }
        ],
    }

    with _client(lambda req: httpx.Response(200, json=nested_payload)) as client:
        rows_nested = fetch_aranceles(client)
    assert rows_nested == [
        {
            "categoria_nombre": "INSTRUMENTOS",
            "tipo_publicacion_nombre": "Aumento de Capital Social",
            "monto_bs": "192.00",
            "moneda": "BOB",
            "fuente_captura": "api_live",
        }
    ]

    with _client(lambda req: httpx.Response(200, json=flat_payload)) as client:
        rows_flat = fetch_aranceles(client)
    assert rows_flat[0]["monto_bs"] == "255.50"

    with _client(lambda req: httpx.Response(204)) as client:
        assert fetch_aranceles(client) == []


def test_fetch_publicaciones_semester_sin_subtipo_dedup_and_reconciliation() -> None:
    requests_log: list[dict] = []

    def make_row(pid: str, fecha: str = "2026/08/10") -> dict:
        return {
            "id": pid,
            "codigo": f"C-{pid}",
            "titulo": f"Acto {pid}",
            "resumen": f"Resumen {pid}",
            "fechaPublicacion": f"{fecha.replace('/', '-')}T12:00:00.000Z",
            "fechaPublicacionFormato": fecha,
            "empresa": {"matricula": "00123", "matriculaAnterior": "00001", "razonSocial": "EJEMPLO  S.R.L."},
        }

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        requests_log.append(body)
        assert body["fecha"] == "5"
        assert body["fechaInicial"] == "2026-06-01"  # 2026-07-01 minus 30 days
        assert body["fechaFinal"] == "2026-12-31"
        if body["categoria"] == "1" and body["tipoPublicacion"] == "1001":
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 1, "filas": [make_row("10")]}})
        if body["categoria"] == "1" and body["tipoPublicacion"] == "1002":
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 1, "filas": [make_row("11")]}})
        if body["categoria"] == "1" and body["tipoPublicacion"] == "":
            # General pass returns 10, 11 (already tagged) plus 12 (no subtype -> SIN_SUBTIPO)
            return httpx.Response(
                200,
                json={"finalizado": True, "datos": {"total": 3, "filas": [make_row("10"), make_row("11"), make_row("12")]}},
            )
        return httpx.Response(200, json={"finalizado": True, "datos": {"total": 0, "filas": []}})

    catalog = [
        {"categoria_codigo": "1", "codigo_parametrica": "1001", "nombre_parametrica": "Subtipo A"},
        {"categoria_codigo": "1", "codigo_parametrica": "1002", "nombre_parametrica": "Subtipo B"},
    ]
    with _client(handler) as client:
        rows, audit = fetch_publicaciones_semester(
            client,
            "2026-H2",
            catalog,
            limite=10,
            overlap_days=30,
            categories=("1",),
        )

    by_id = {r["id"]: r for r in rows}
    assert set(by_id) == {"10", "11", "12"}
    assert by_id["10"]["tipo_publicacion_codigo"] == "1001"  # subtype preserved over general pass
    assert by_id["10"]["matricula"] == "00123"
    assert by_id["10"]["razon_social"] == "EJEMPLO S.R.L."
    assert by_id["11"]["tipo_publicacion_codigo"] == "1002"
    assert by_id["12"]["tipo_publicacion_codigo"] == SIN_SUBTIPO_CODE

    assert len(audit) == 1
    entry = audit[0]
    assert entry["total_api"] == 3
    assert entry["sum_subtipos"] == 2
    assert entry["solo_general_sin_subtipo"] == 1
    assert entry["unicos_final"] == 3
    assert entry["discrepancia"] == 0


def test_pagination_exact_multiple_ceil_no_off_by_one() -> None:
    pages_requested: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        page = body["pagina"]
        pages_requested.append(page)
        start = (page - 1) * 10
        filas = [
            {
                "id": str(start + i),
                "codigo": f"C{i}",
                "titulo": "T",
                "resumen": "R",
                "fechaPublicacion": "2026-08-01T00:00:00Z",
                "fechaPublicacionFormato": "2026/08/01",
                "empresa": {},
            }
            for i in range(10)
        ]
        return httpx.Response(200, json={"finalizado": True, "datos": {"total": 30, "filas": filas}})

    with _client(handler) as client:
        rows, audit = fetch_publicaciones_semester(
            client,
            "2026-H2",
            [],
            limite=10,
            overlap_days=0,
            categories=("3",),
        )

    assert pages_requested == [1, 2, 3]  # NOT [1, 2, 3, 4]
    assert len(rows) == 30
    assert audit[0]["discrepancia"] == 0


def test_fetch_detalle_decodes_base64_pdf_and_blocks_traversal(tmp_path: Path) -> None:
    pdf_bytes = b"%PDF-1.3\n%mock\n%%EOF\n"
    expected_sha = hashlib.sha256(pdf_bytes).hexdigest()
    b64 = "data:application/pdf;base64," + base64.b64encode(pdf_bytes).decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/233224"):
            return httpx.Response(
                200,
                json={
                    "finalizado": True,
                    "datos": {
                        "id": "233224",
                        "codigo": "128330/2026",
                        "codigoAnterior": "OLD-1",
                        "titulo": "Transferencia",
                        "resumen": "Res",
                        "textoCompleto": "Texto   completo\n aquí",
                        "fechaPublicacion": "2026-12-24T21:18:06.000Z",
                        "fechaPublicacionFormato": "2026/12/24",
                        "archivo": "/opt/seprec/tmp.pdf",
                        "empresa": {"matricula": "159972023", "matriculaAnterior": "00144389", "razonSocial": "DEMO  S.R.L."},
                        "documento": b64,
                    },
                },
            )
        return httpx.Response(
            200,
            json={
                "finalizado": True,
                "datos": {"id": "39241", "codigo": "PUB1", "documento": None, "empresa": {}},
            },
        )

    pdf_dir = tmp_path / "pdfs"
    with _client(handler) as client:
        row_pdf = fetch_detalle(client, "233224", pdf_dir)
        row_no_pdf = fetch_detalle(client, "39241", pdf_dir)
        with pytest.raises(ValueError):
            fetch_detalle(client, "../escape", pdf_dir)

    written_pdf = pdf_dir / "233224.pdf"
    assert written_pdf.read_bytes() == pdf_bytes
    assert row_pdf["tiene_pdf"] is True
    assert row_pdf["bytes_pdf"] == len(pdf_bytes)
    assert row_pdf["sha256_pdf"] == expected_sha
    assert row_pdf["codigo_anterior"] == "OLD-1"
    assert row_pdf["texto_completo"] == "Texto completo aquí"
    assert row_pdf["matricula_anterior"] == "00144389"
    assert row_no_pdf["tiene_pdf"] is False
    assert row_no_pdf["sha256_pdf"] is None
    assert row_no_pdf["bytes_pdf"] is None


def test_materialized_reconciliation_report_honesty() -> None:
    from seprec_data.transform import read_csv_rows

    report_path = Path("data/processed/reconciliation_report.json")
    if not report_path.exists():
        pytest.skip("data/processed/reconciliation_report.json not generated yet")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    counts = report["materialized_counts"]
    assert report["verified_task34_baseline"]["total_all_publications"] >= 233054
    assert report["pii_exclusion_check"]["raw_contactos_excluded"] is True
    assert counts["gaceta_publicaciones_rows"] >= 11
    assert 8 <= counts["gaceta_catalogos_rows"] <= 24
    assert counts["gaceta_aranceles_rows"] >= 2
    assert counts["seprec_empresas_resumen_rows"] >= 19375

    data_dir = report_path.parent
    for key, filename in (
        ("gaceta_publicaciones_rows", "gaceta_publicaciones.csv"),
        ("gaceta_catalogos_rows", "gaceta_catalogos.csv"),
        ("gaceta_aranceles_rows", "gaceta_aranceles.csv"),
        ("seprec_empresas_resumen_rows", "seprec_empresas_resumen.csv"),
    ):
        csv_file = data_dir / filename
        if csv_file.is_file():
            assert counts[key] == len(read_csv_rows(csv_file))


def test_strict_id_semester_and_calendar_date_validation() -> None:
    from seprec_data.gaceta import normalize_publicacion_row

    for bad_id in ("233224\n", "233224\r\n", "  233224  ", True):
        with pytest.raises(ValueError):
            validate_pub_id(bad_id)

    for bad_sem in ("2025-H1\n", " 2025-H1", "2025-H1 "):
        with pytest.raises(ValueError):
            semester_bounds(bad_sem)

    assert date_to_semester("2026-02-30") is None
    assert date_to_semester("2026-13-01") is None
    assert date_to_semester("2024-02-29") == "2024-H1"

    norm = normalize_publicacion_row(
        {
            "id": "1",
            "fechaPublicacionFormato": "N/A",
            "fechaPublicacion": "2026-12-24T21:18:06.000Z",
            "empresa": {},
        },
        semestre="2025-H1",
    )
    assert norm["semestre"] == "2026-H2"


def test_fetch_detalle_pdf_hardening_mime_whitespace_empty_and_magic(tmp_path: Path) -> None:
    pdf_bytes = b"%PDF-1.3\n%valid\n%%EOF\n"
    raw_b64 = base64.b64encode(pdf_bytes).decode("ascii")
    wrapped_b64 = "\n".join(raw_b64[i : i + 8] for i in range(0, len(raw_b64), 8))
    html_b64 = base64.b64encode(b"<html><script>alert(1)</script></html>").decode("ascii")

    docs = {
        "10": f"data:application/pdf;base64,\n{wrapped_b64}\n",
        "11": html_b64,
        "12": f"data:text/html;base64,{html_b64}",
        "13": "data:application/pdf;base64,",
        "14": "data:application/pdf;base64,   ",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        pid = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"finalizado": True, "datos": {"id": pid, "documento": docs[pid], "empresa": {}}})

    pdf_dir = tmp_path / "pdfs"
    with _client(handler) as client:
        ok = fetch_detalle(client, "10", pdf_dir)
        assert ok["tiene_pdf"] is True
        assert (pdf_dir / "10.pdf").read_bytes() == pdf_bytes
        for bad_id in ("11", "12", "13", "14"):
            with pytest.raises(ValueError):
                fetch_detalle(client, bad_id, pdf_dir)
            assert not (pdf_dir / f"{bad_id}.pdf").exists()


def test_fetch_catalogos_rejects_finalizado_false_and_unexpected_datos() -> None:
    with _client(
        lambda r: httpx.Response(200, json={"finalizado": False, "mensaje": "DB error", "datos": None})
    ) as client, pytest.raises(RuntimeError, match="finalizado=false"):
        fetch_catalogos(client, categories=("1",))

    bad_payloads = [
        {"finalizado": True, "datos": {"items": []}},
        {"finalizado": True, "datos": [[{}], 1]},
        {"finalizado": True, "datos": "oops"},
        {"finalizado": True, "datos": {}},
    ]
    for payload in bad_payloads:
        with _client(lambda r, p=payload: httpx.Response(200, json=p)) as client:
            rows, summary = fetch_catalogos(client, categories=("1",))
        assert rows == []
        assert summary["1"]["status"] == "unexpected_payload"


def test_fetch_aranceles_rejects_finalizado_false_and_sanitizes_monto() -> None:
    with _client(
        lambda r: httpx.Response(200, json={"finalizado": False, "mensaje": "DB err", "datos": []})
    ) as client, pytest.raises(RuntimeError, match="finalizado=false"):
        fetch_aranceles(client)

    payload = {
        "finalizado": True,
        "datos": [
            {"nombre": "Comma", "aranceles": [{"monto": "192,50"}]},
            {"nombre": "Bool", "aranceles": [{"monto": True}]},
            {"nombre": "NaN", "aranceles": [{"monto": "NaN"}]},
            {"nombre": "Inf", "aranceles": [{"monto": "inf"}]},
            {"nombre": "Neg", "aranceles": [{"monto": -10}]},
            {"nombre": "Text", "aranceles": [{"monto": "N/A"}]},
            {"nombre": "Zero", "aranceles": [{"monto": 0}]},
        ],
    }
    with _client(lambda r: httpx.Response(200, json=payload)) as client:
        rows = fetch_aranceles(client)
    by_name = {r["tipo_publicacion_nombre"]: r["monto_bs"] for r in rows}
    assert by_name == {
        "Comma": "192.50",
        "Bool": None,
        "NaN": None,
        "Inf": None,
        "Neg": None,
        "Text": None,
        "Zero": "0.00",
    }


def test_fetch_publicaciones_skips_empty_subtype_validates_total_and_preserves_cross_category() -> None:
    calls: list[tuple[str, str]] = []

    def make_row(pid: str) -> dict:
        return {
            "id": pid,
            "codigo": f"C-{pid}",
            "titulo": "T",
            "resumen": "R",
            "fechaPublicacion": "2026-08-01T12:00:00Z",
            "fechaPublicacionFormato": "2026/08/01",
            "empresa": {},
        }

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append((body["categoria"], body["tipoPublicacion"]))
        if body["categoria"] == "1" and body["tipoPublicacion"] == "1001":
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 1, "filas": [make_row("77")]}})
        if body["categoria"] == "1" and body["tipoPublicacion"] == "":
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 2, "filas": [make_row("77"), make_row("88")]}})
        if body["categoria"] == "2" and body["tipoPublicacion"] == "":
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 1, "filas": [make_row("77")]}})
        return httpx.Response(200, json={"finalizado": True, "datos": {"total": 0, "filas": []}})

    catalog = [
        {"categoria_codigo": "1", "codigo_parametrica": "", "nombre_parametrica": "Vacio"},
        {"categoria_codigo": "1", "codigo_parametrica": "1001", "nombre_parametrica": "Aumento"},
    ]
    with _client(handler) as client:
        rows, audit = fetch_publicaciones_semester(
            client,
            "2026-H2",
            catalog,
            limite=10,
            overlap_days=0,
            categories=("1", "2"),
        )

    assert calls == [("1", "1001"), ("1", ""), ("2", "")]  # empty subtype skipped (no duplicate general pass)
    by_id = {r["id"]: r for r in rows}
    assert by_id["77"]["categoria_codigo"] == "1"
    assert by_id["77"]["categoria_nombre"] == "INSTRUMENTOS"
    assert by_id["77"]["tipo_publicacion_codigo"] == "1001"
    assert by_id["77"]["tipo_publicacion_nombre"] == "Aumento"
    assert audit[0]["solo_general_sin_subtipo"] == 1
    assert len(audit[1]["cross_category_collisions"]) == 1
    assert audit[1]["cross_category_collisions"][0]["categoria_conservada"] == "1"

    for bad_total in (True, -5, "abc", 10.9):
        with _client(
            lambda r, t=bad_total: httpx.Response(200, json={"finalizado": True, "datos": {"total": t, "filas": []}})
        ) as client, pytest.raises(ValueError):
            fetch_publicaciones_semester(client, "2026-H2", [], limite=10, categories=("3",))


def test_format_monto_bs_strict_locale_underscore_and_neg_zero() -> None:
    from seprec_data.gaceta import _format_monto_bs

    assert _format_monto_bs("1,000") == "1000.00"
    assert _format_monto_bs("1,234.50") == "1234.50"
    assert _format_monto_bs("1.000,50") == "1000.50"
    assert _format_monto_bs("1.234.567") == "1234567.00"
    assert _format_monto_bs("192,50") == "192.50"
    assert _format_monto_bs("192.5") == "192.50"
    assert _format_monto_bs("0.125") == "0.12"
    assert _format_monto_bs("0") == "0.00"
    assert _format_monto_bs("-0.0") == "0.00"
    assert _format_monto_bs("-0") == "0.00"
    assert _format_monto_bs("-0,00") == "0.00"
    assert _format_monto_bs(-0.0) == "0.00"
    assert _format_monto_bs(192) == "192.00"

    for bad in ("1_000", "1,2345", "0,123", "-10", "-0.01", "NaN", "inf", "-inf", "1e309", "abc", "", None, True, False):
        assert _format_monto_bs(bad) is None, f"Expected None for {bad!r}"


def test_detect_cross_category_collisions_folds_intra_existing_and_incoming() -> None:
    from seprec_data.gaceta import detect_cross_category_collisions
    from seprec_data.transform import upsert_records_by_id

    existing = [
        {"id": "55", "semestre": "2026-H2", "categoria_codigo": "1", "categoria_nombre": "INSTRUMENTOS", "tipo_publicacion_codigo": "1001", "tipo_publicacion_nombre": "A"},
        {"id": "55", "semestre": "2026-H2", "categoria_codigo": "2", "categoria_nombre": "CONVOCATORIAS Y AVISOS", "tipo_publicacion_codigo": "SIN_SUBTIPO", "tipo_publicacion_nombre": "S"},
    ]
    incoming = [
        {"id": "55", "semestre": "2026-H2", "categoria_codigo": "3", "categoria_nombre": "MEMORIAS", "tipo_publicacion_codigo": "SIN_SUBTIPO", "tipo_publicacion_nombre": "S"},
        {"id": "77", "semestre": "2026-H2", "categoria_codigo": "1", "categoria_nombre": "INSTRUMENTOS", "tipo_publicacion_codigo": "1001", "tipo_publicacion_nombre": "A"},
        {"id": "77", "semestre": "2026-H2", "categoria_codigo": "2", "categoria_nombre": "CONVOCATORIAS Y AVISOS", "tipo_publicacion_codigo": "2001", "tipo_publicacion_nombre": "B"},
    ]
    cols = detect_cross_category_collisions(existing, incoming, semestre="2026-H2")
    merged = {
        r["id"]: r
        for r in upsert_records_by_id(
            existing,
            incoming,
            preserve_subtype_fields=("tipo_publicacion_codigo", "tipo_publicacion_nombre", "categoria_codigo", "categoria_nombre"),
            sin_subtipo_value=SIN_SUBTIPO_CODE,
        )
    }

    cols_55 = [c for c in cols if c["id"] == "55"]
    assert [(c["categoria_anterior"], c["categoria_entrante"], c["categoria_conservada"], c["tipo_conservado"]) for c in cols_55] == [
        ("1", "2", merged["55"]["categoria_codigo"], merged["55"]["tipo_publicacion_codigo"]),
        ("1", "3", merged["55"]["categoria_codigo"], merged["55"]["tipo_publicacion_codigo"]),
    ]
    cols_77 = [c for c in cols if c["id"] == "77"]
    assert [(c["categoria_anterior"], c["categoria_entrante"], c["categoria_conservada"], c["tipo_conservado"]) for c in cols_77] == [
        ("1", "2", merged["77"]["categoria_codigo"], merged["77"]["tipo_publicacion_codigo"]),
    ]


def test_gaceta_max_pages_validation_and_non_list_filas_guard() -> None:
    from seprec_data.gaceta import _paginate_publicaciones

    hits = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal hits
        hits += 1
        return httpx.Response(200, json={"finalizado": True, "datos": {"total": 50, "filas": "oops"}})

    with _client(handler) as client:
        for bad_max in (0, -1, False):
            with pytest.raises(ValueError, match=">= 1"):
                fetch_publicaciones_semester(client, "2026-H2", [], limite=10, max_pages_per_query=bad_max)
            with pytest.raises(ValueError, match=">= 1"):
                _paginate_publicaciones(
                    client,
                    "https://servicios.seprec.gob.bo/api/publicaciones",
                    fecha_inicial="2026-07-01",
                    fecha_final="2026-12-31",
                    categoria="1",
                    tipo_publicacion="",
                    limite=10,
                    max_pages_override=bad_max,
                )
        assert hits == 0
        rows, total = _paginate_publicaciones(
            client,
            "https://servicios.seprec.gob.bo/api/publicaciones",
            fecha_inicial="2026-07-01",
            fecha_final="2026-12-31",
            categoria="1",
            tipo_publicacion="",
            limite=10,
        )
    assert rows == []
    assert total == 50
    assert hits == 1


def test_fetch_detalle_prechecks_base64_size_and_uses_safe_id(tmp_path: Path, monkeypatch) -> None:
    import seprec_data.gaceta as gaceta_mod

    monkeypatch.setattr(gaceta_mod, "MAX_PDF_BYTES", 1024)
    decode_calls = 0
    orig_decode = gaceta_mod.base64.b64decode

    def spy_decode(*args, **kwargs):
        nonlocal decode_calls
        decode_calls += 1
        return orig_decode(*args, **kwargs)

    monkeypatch.setattr(gaceta_mod.base64, "b64decode", spy_decode)

    huge_b64 = "A" * 2000  # (~1500 decoded bytes > 1024 + 4)
    exact_pdf = b"%PDF-1.4\n" + (b"x" * (1024 - len(b"%PDF-1.4\n")))
    exact_b64 = base64.b64encode(exact_pdf).decode("ascii")

    def handler(request: httpx.Request) -> httpx.Response:
        pid = request.url.path.rsplit("/", 1)[-1]
        if pid == "900":
            return httpx.Response(200, json={"finalizado": True, "datos": {"id": "900", "documento": huge_b64, "empresa": {}}})
        return httpx.Response(200, json={"finalizado": True, "datos": {"id": "../evil", "documento": exact_b64, "empresa": {}}})

    pdf_dir = tmp_path / "pdfs"
    with _client(handler) as client:
        with pytest.raises(ValueError, match="maximum allowed size"):
            fetch_detalle(client, "900", pdf_dir)
        assert decode_calls == 0

        row = fetch_detalle(client, "901", pdf_dir)
        assert decode_calls == 1
        assert row["id"] == "901"
        assert row["bytes_pdf"] == 1024
        assert (pdf_dir / "901.pdf").exists()


def test_gaceta_post_endpoints_accept_http_201_and_flush_on_batch_before_challenge() -> None:
    from seprec_data.gaceta import _paginate_publicaciones, fetch_catalogos
    from seprec_data.http_client import ChallengeBlockedError

    def cat_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            201,
            json={
                "finalizado": True,
                "datos": [
                    {
                        "idParametrica": 1028,
                        "nombreParametrica": "Memoria Anual",
                        "codigoParametrica": "3000",
                        "idParametricaCategoria": 1003,
                        "nombreParametricaCategoria": "MEMORIAS",
                        "codigoParametricaCategoria": "3",
                    }
                ],
            },
        )

    with _client(cat_handler) as client:
        rows, summary = fetch_catalogos(client, categories=("3",))
    assert len(rows) == 1
    assert rows[0]["codigo_parametrica"] == "3000"
    assert summary["3"]["http_status"] == 201
    assert summary["3"]["status"] == "ok"

    call_idx = 0

    def pub_handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            return httpx.Response(
                201,
                json={
                    "finalizado": True,
                    "datos": {
                        "total": 1,
                        "filas": [
                            {
                                "id": "233230",
                                "codigo": "128267/2026",
                                "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL",
                                "resumen": "Memoria anual",
                                "fechaPublicacion": "2026-12-25T14:12:02.000Z",
                                "fechaPublicacionFormato": "2026/12/25",
                                "empresa": {"matricula": "370289028", "razonSocial": "AGRO PIRAJU S.A."},
                            }
                        ],
                    },
                },
            )
        return httpx.Response(
            403,
            text="challenge",
            headers={"cf-mitigated": "challenge", "server": "cloudflare"},
        )

    flushed: list[dict] = []
    with _client(pub_handler) as client, pytest.raises(ChallengeBlockedError):
        fetch_publicaciones_semester(
            client,
            "2026-H2",
            catalog_rows=[{"categoria_codigo": "3", "codigo_parametrica": "3000", "nombre_parametrica": "Memoria Anual"}],
            categories=("3",),
            limite=10,
            on_batch=flushed.extend,
        )
    assert len(flushed) == 1
    assert flushed[0]["id"] == "233230"

    with _client(
        lambda _req: httpx.Response(
            201,
            json={"finalizado": True, "datos": {"total": 1, "filas": [{"id": "1"}]}},
        )
    ) as client:
        page_rows, total = _paginate_publicaciones(
            client,
            "https://servicios.seprec.gob.bo/api/publicaciones",
            fecha_inicial="2026-07-01",
            fecha_final="2026-12-31",
            categoria="3",
            tipo_publicacion="3000",
            limite=10,
        )
    assert total == 1
    assert [r["id"] for r in page_rows] == ["1"]


def test_paginate_publicaciones_flushes_each_page_before_mid_subtype_403() -> None:
    from seprec_data.http_client import ChallengeBlockedError

    call_idx = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            return httpx.Response(
                201,
                json={
                    "finalizado": True,
                    "datos": {
                        "total": 25,
                        "filas": [
                            {
                                "id": str(1000 + i),
                                "codigo": f"{i}/2026",
                                "titulo": "Memoria Anual",
                                "resumen": "Resumen",
                                "fechaPublicacion": "2026-12-20T00:00:00.000Z",
                                "fechaPublicacionFormato": "2026/12/20",
                                "empresa": {"matricula": "123", "razonSocial": "TEST S.A."},
                            }
                            for i in range(10)
                        ],
                    },
                },
            )
        return httpx.Response(
            403,
            text="challenge",
            headers={"cf-mitigated": "challenge", "server": "cloudflare"},
        )

    flushed_batches: list[list[dict]] = []
    with _client(handler) as client, pytest.raises(ChallengeBlockedError):
        fetch_publicaciones_semester(
            client,
            "2026-H2",
            catalog_rows=[{"categoria_codigo": "3", "codigo_parametrica": "3000", "nombre_parametrica": "Memoria Anual"}],
            categories=("3",),
            limite=10,
            on_batch=lambda rows: flushed_batches.append(list(rows)),
        )

    assert len(flushed_batches) == 1
    assert len(flushed_batches[0]) == 10
    assert flushed_batches[0][0]["id"] == "1000"
    assert flushed_batches[0][0]["tipo_publicacion_codigo"] == "3000"

