"""Unit tests for PoliteSeprecClient fail-closed WAF handling, retries, and CLI exit code 42."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from click.testing import CliRunner

from seprec_data.cli import main
from seprec_data.http_client import (
    CHALLENGE_EXIT_CODE,
    DEFAULT_ORIGIN,
    ChallengeBlockedError,
    PoliteSeprecClient,
)


def _mock_client(
    handler,
    *,
    checkpoint_path: Path | None = None,
    max_retries: int = 2,
    min_interval: float = 0.0,
    sleep_fn=None,
    monotonic_fn=None,
) -> PoliteSeprecClient:
    kwargs = {}
    if sleep_fn is not None:
        kwargs["sleep_fn"] = sleep_fn
    if monotonic_fn is not None:
        kwargs["monotonic_fn"] = monotonic_fn
    return PoliteSeprecClient(
        transport=httpx.MockTransport(handler),
        checkpoint_path=checkpoint_path,
        max_retries=max_retries,
        min_interval=min_interval,
        backoff_base=0.01,
        **kwargs,
    )


def test_origin_header_sent_and_throttle_enforced() -> None:
    seen_origins: list[str | None] = []
    sleeps: list[float] = []
    clock = {"now": 100.0}

    def fake_monotonic() -> float:
        return clock["now"]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock["now"] += seconds

    def handler(request: httpx.Request) -> httpx.Response:
        seen_origins.append(request.headers.get("origin"))
        clock["now"] += 0.2
        return httpx.Response(200, json={"finalizado": True, "datos": []})

    with _mock_client(
        handler,
        min_interval=1.0,
        sleep_fn=fake_sleep,
        monotonic_fn=fake_monotonic,
    ) as client:
        client.get("https://servicios.seprec.gob.bo/api/a")
        client.get("https://servicios.seprec.gob.bo/api/b")

    assert seen_origins == [DEFAULT_ORIGIN, DEFAULT_ORIGIN]
    assert len(sleeps) == 1
    assert sleeps[0] == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("status_code", "headers", "body", "expected_reason_prefix"),
    [
        (403, {"content-type": "text/html", "cf-mitigated": "challenge"}, "<html>blocked</html>", "http_403"),
        (200, {"content-type": "application/json", "cf-mitigated": "challenge"}, "{}", "cf_mitigated:challenge"),
        (200, {"content-type": "text/plain", "cf-mitigated": "interactive"}, "ok", "cf_mitigated:interactive"),
        (429, {"content-type": "application/json"}, '{"msg":"slow down"}', "http_429"),
        (503, {"retry-after": "120", "content-type": "text/plain"}, "wait", "retry_after_header"),
        (
            200,
            {"content-type": "text/html; charset=utf-8"},
            "<!doctype html><html><title>Just a moment...</title></html>",
            "challenge_marker:just a moment...",
        ),
        (
            200,
            {"content-type": "text/html"},
            "<html><div class='cf-turnstile'></div></html>",
            "challenge_marker:cf-turnstile",
        ),
        (
            200,
            {"content-type": "text/plain"},
            "<html><script src='/cdn-cgi/challenge-platform/h/b/scripts'></script></html>",
            "challenge_marker:challenge-platform",
        ),
    ],
)
def test_fail_closed_saves_checkpoint_and_never_retries(
    tmp_path: Path,
    status_code: int,
    headers: dict[str, str],
    body: str,
    expected_reason_prefix: str,
) -> None:
    calls = 0
    ckpt = tmp_path / "ckpt.json"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status_code, headers=headers, text=body)

    with (
        _mock_client(handler, checkpoint_path=ckpt, max_retries=3) as client,
        pytest.raises(ChallengeBlockedError) as exc_info,
    ):
        client.post(
            "https://servicios.seprec.gob.bo/api/publicaciones",
            json_body={"pagina": 1},
            checkpoint_context={"semestre": "2026-H2"},
        )

    assert calls == 1  # Zero retries on challenge / 403 / 429
    assert exc_info.value.reason.startswith(expected_reason_prefix)
    assert exc_info.value.checkpoint_path == ckpt
    assert ckpt.exists()
    raw = ckpt.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw
    saved = json.loads(raw.decode("utf-8"))
    assert saved["status"] == "blocked_by_challenge"
    assert saved["status_code"] == status_code
    assert saved["requests_made"] == 1
    assert saved["context"] == {"semestre": "2026-H2"}


def test_json_body_mentioning_challenge_platform_does_not_false_positive() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"finalizado": True, "resumen": "Discusses challenge-platform architecture"},
        )

    with _mock_client(handler) as client:
        resp = client.get("https://servicios.seprec.gob.bo/api/publicaciones/1")
    assert resp.status_code == 200
    assert resp.json()["finalizado"] is True


def test_transient_502_503_retries_and_recovers() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(502, text="Bad Gateway")
        if attempts == 2:
            return httpx.Response(503, text="Service Unavailable")
        return httpx.Response(200, json={"finalizado": True, "datos": {"ok": True}})

    with _mock_client(handler, max_retries=2, sleep_fn=sleeps.append) as client:
        resp = client.get("https://servicios.seprec.gob.bo/api/test")

    assert attempts == 3
    assert resp.status_code == 200
    assert resp.json()["datos"]["ok"] is True
    assert sleeps == [0.01, 0.02]


def test_transient_network_error_retries_and_recovers() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ConnectError("temporary reset", request=request)
        return httpx.Response(200, json={"finalizado": True})

    with _mock_client(handler, max_retries=2, sleep_fn=lambda _: None) as client:
        resp = client.get("https://servicios.seprec.gob.bo/api/test")

    assert attempts == 2
    assert resp.status_code == 200


def test_cli_exits_42_and_writes_checkpoint_on_challenge(tmp_path: Path, monkeypatch) -> None:
    ckpt = tmp_path / "gaceta_ckpt.json"
    out_dir = tmp_path / "processed"
    orig_init = PoliteSeprecClient.__init__

    def patched_init(self, **kwargs):
        kwargs["transport"] = httpx.MockTransport(
            lambda req: httpx.Response(
                403,
                headers={"content-type": "text/html", "cf-mitigated": "challenge"},
                text="<html>Just a moment...</html>",
            )
        )
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)

    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "gaceta",
            "--from-semester",
            "2026-H2",
            "--to-semester",
            "2026-H2",
            "--out-dir",
            str(out_dir),
            "--checkpoint",
            str(ckpt),
            "--min-interval",
            "0",
        ],
    )
    assert result.exit_code == CHALLENGE_EXIT_CODE
    assert ckpt.exists()
    data = json.loads(ckpt.read_text(encoding="utf-8"))
    assert data["status_code"] == 403
    assert data["headers_subset"]["cf-mitigated"] == "challenge"


def test_challenge_exit_code_distinct_from_click_usage_code() -> None:
    assert CHALLENGE_EXIT_CODE == 42
    assert CHALLENGE_EXIT_CODE != 2


def test_302_challenge_redirect_fails_closed(tmp_path: Path) -> None:
    ckpt = tmp_path / "redir_ckpt.json"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302,
            headers={"Location": "https://gacetadecomercio.gob.bo/cdn-cgi/challenge-platform/h/g"},
        )

    with (
        _mock_client(handler, checkpoint_path=ckpt, max_retries=3) as client,
        pytest.raises(ChallengeBlockedError) as exc_info,
    ):
        client.get("https://servicios.seprec.gob.bo/api/publicaciones/1")

    assert exc_info.value.reason == "redirect_challenge_location"
    assert exc_info.value.status_code == 302
    assert ckpt.exists()


@pytest.mark.parametrize(
    ("headers", "body", "expected_reason"),
    [
        ({"content-type": "application/xhtml+xml"}, b'<div class="cf-turnstile"></div>', "challenge_marker:cf-turnstile"),
        ({"content-type": "application/octet-stream"}, b'<div class="cf-turnstile"></div>', "challenge_marker:cf-turnstile"),
        ({}, b'<div class="cf-turnstile"></div>', "challenge_marker:cf-turnstile"),
        ({"content-type": "text/plain"}, b'<!-- cf --><html><div class="cf-turnstile"></div></html>', "challenge_marker:cf-turnstile"),
        ({"content-type": "text/html"}, b"<html><title>Checking your browser...</title></html>", "challenge_marker:checking your browser"),
        (
            {"content-type": "text/html; charset=utf-16"},
            '<html><div class="cf-turnstile"></div></html>'.encode("utf-16-le"),
            "challenge_marker:cf-turnstile",
        ),
        (
            {"content-type": "text/html"},
            b"<html><!--" + (b"x" * 70000) + b'--><div class="cf-turnstile"></div></html>',
            "challenge_marker:cf-turnstile",
        ),
    ],
)
def test_broadened_http_200_html_challenge_detection(
    headers: dict[str, str],
    body: bytes,
    expected_reason: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers=headers, content=body)

    with (
        _mock_client(handler, max_retries=2) as client,
        pytest.raises(ChallengeBlockedError) as exc_info,
    ):
        client.get("https://servicios.seprec.gob.bo/api/test")

    assert exc_info.value.reason == expected_reason


def test_non_html_binary_and_headerless_json_do_not_false_positive() -> None:
    responses = [
        httpx.Response(200, headers={"content-type": "application/octet-stream"}, content=b"\x80\x81\xff\xfe\x00binary"),
        httpx.Response(200, content=b'{"finalizado": true, "nota": "challenge-platform"}'),
    ]
    idx = {"i": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        resp = responses[idx["i"]]
        idx["i"] += 1
        return resp

    with _mock_client(handler) as client:
        assert client.get("https://servicios.seprec.gob.bo/api/bin").status_code == 200
        assert client.get("https://servicios.seprec.gob.bo/api/json").status_code == 200


def test_cli_upfront_validation_sends_zero_http_requests_and_no_traceback(
    tmp_path: Path,
    monkeypatch,
) -> None:
    http_hits = 0
    orig_init = PoliteSeprecClient.__init__

    def patched_init(self, **kwargs):
        nonlocal http_hits
        http_hits += 1
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)
    runner = CliRunner()

    bad_invocations = [
        ["gaceta", "--from-semester", "2026-H1", "--to-semester", "2026-H1", "--overlap-days", "-5", "--out-dir", str(tmp_path)],
        ["gaceta", "--from-semester", "2026-H1", "--to-semester", "2026-H1", "--limit", "5", "--out-dir", str(tmp_path)],
        ["gaceta", "--from-semester", "2025-H3", "--to-semester", "2026-H1", "--out-dir", str(tmp_path)],
        ["gaceta", "--from-semester", "2026-H2", "--to-semester", "2026-H1", "--out-dir", str(tmp_path)],
        ["gaceta", "--from-semester", "2026-H1", "--to-semester", "2026-H1", "--jitter", "-0.5", "--out-dir", str(tmp_path)],
        ["gaceta-detail", "--ids", "233224\n", "--out-dir", str(tmp_path)],
        ["gaceta-detail", "--ids", "../escape", "--out-dir", str(tmp_path)],
        ["empresas", "--mode", "live", "--limit", "200", "--out-dir", str(tmp_path)],
        ["empresas", "--mode", "live", "--jitter", "-1", "--out-dir", str(tmp_path)],
    ]
    for args in bad_invocations:
        res = runner.invoke(main, args)
        assert res.exit_code == 2, f"Expected Click BadParameter exit 2 for {args}, got {res.exit_code}: {res.output}"
        assert "Traceback" not in res.output
    assert http_hits == 0


def test_cli_gaceta_flushes_completed_semester_on_mid_run_403(tmp_path: Path, monkeypatch) -> None:
    ckpt = tmp_path / "gaceta_ckpt.json"
    out_dir = tmp_path / "processed"
    orig_init = PoliteSeprecClient.__init__

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/catalogos/lista"):
            return httpx.Response(204)
        if path.endswith("/aranceles/lista"):
            return httpx.Response(
                200,
                json={
                    "finalizado": True,
                    "datos": [{"parametricaCategoria": {"nombre": "INSTRUMENTOS"}, "nombre": "Aumento", "aranceles": [{"monto": 192}]}],
                },
            )
        body = json.loads(request.content.decode("utf-8"))
        if body["fechaFinal"] == "2026-06-30":
            if body["categoria"] == "1":
                return httpx.Response(
                    200,
                    json={
                        "finalizado": True,
                        "datos": {
                            "total": 1,
                            "filas": [
                                {
                                    "id": "555",
                                    "codigo": "C-555",
                                    "titulo": "Acto",
                                    "resumen": "Res",
                                    "fechaPublicacion": "2026-03-01T12:00:00Z",
                                    "fechaPublicacionFormato": "2026/03/01",
                                    "empresa": {"matricula": "001", "razonSocial": "DEMO"},
                                }
                            ],
                        },
                    },
                )
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 0, "filas": []}})
        return httpx.Response(403, headers={"cf-mitigated": "challenge", "content-type": "text/html"}, text="blocked")

    def patched_init(self, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)
    runner = CliRunner()
    res = runner.invoke(
        main,
        [
            "gaceta",
            "--from-semester", "2026-H1",
            "--to-semester", "2026-H2",
            "--include-aranceles",
            "--out-dir", str(out_dir),
            "--checkpoint", str(ckpt),
            "--min-interval", "0",
            "--jitter", "0",
        ],
    )
    assert res.exit_code == CHALLENGE_EXIT_CODE
    assert (out_dir / "gaceta_publicaciones.csv").exists()
    assert "555" in (out_dir / "gaceta_publicaciones.csv").read_text(encoding="utf-8")
    assert (out_dir / "gaceta_catalogos.csv").exists()
    assert (out_dir / "gaceta_aranceles.csv").exists()
    report = json.loads((out_dir / "reconciliation_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "partial_blocked_by_challenge"
    assert report["completed_semesters"] == ["2026-H1"]
    saved_ckpt = json.loads(ckpt.read_text(encoding="utf-8"))
    assert saved_ckpt["completed_semesters"] == ["2026-H1"]


def test_cli_gaceta_detail_flushes_manifest_on_mid_run_403(tmp_path: Path, monkeypatch) -> None:
    import base64

    pdf_bytes = b"%PDF-1.4\n%ok\n%%EOF\n"
    b64 = base64.b64encode(pdf_bytes).decode("ascii")
    ckpt = tmp_path / "detail_ckpt.json"
    out_dir = tmp_path / "processed"
    pdf_dir = tmp_path / "pdfs"
    orig_init = PoliteSeprecClient.__init__

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/1"):
            return httpx.Response(200, json={"finalizado": True, "datos": {"id": "1", "documento": b64, "empresa": {}}})
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="blocked")

    def patched_init(self, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)
    runner = CliRunner()
    res = runner.invoke(
        main,
        [
            "gaceta-detail",
            "--ids", "1,2",
            "--pdf-dir", str(pdf_dir),
            "--out-dir", str(out_dir),
            "--checkpoint", str(ckpt),
            "--min-interval", "0",
            "--jitter", "0",
        ],
    )
    assert res.exit_code == CHALLENGE_EXIT_CODE
    assert (pdf_dir / "1.pdf").exists()
    manifest = out_dir / "gaceta_detalle_manifest.csv"
    assert manifest.exists()
    assert "1," in manifest.read_text(encoding="utf-8")
    assert (out_dir / "gaceta_detalle_manifest.parquet").exists()
    saved_ckpt = json.loads(ckpt.read_text(encoding="utf-8"))
    assert saved_ckpt["fetched_ids"] == ["1"]


def test_cli_empresas_live_flushes_partial_rows_on_mid_run_403(tmp_path: Path, monkeypatch) -> None:
    ckpt = tmp_path / "emp_ckpt.json"
    out_dir = tmp_path / "processed"
    orig_init = PoliteSeprecClient.__init__

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("filtro") == "a":
            return httpx.Response(
                200,
                json={"finalizado": True, "datos": {"total": 1, "filas": [{"id": "77", "razonSocial": "ALFA S.R.L."}]}},
            )
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="blocked")

    def patched_init(self, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)
    runner = CliRunner()
    res = runner.invoke(
        main,
        [
            "empresas",
            "--mode", "live",
            "--filtros", "a,e",
            "--out-dir", str(out_dir),
            "--checkpoint", str(ckpt),
            "--min-interval", "0",
            "--jitter", "0",
        ],
    )
    assert res.exit_code == CHALLENGE_EXIT_CODE
    out_csv = out_dir / "seprec_empresas_resumen.csv"
    assert out_csv.exists()
    assert "ALFA S.R.L." in out_csv.read_text(encoding="utf-8")
    assert (out_dir / "seprec_empresas_resumen.parquet").exists()
    saved_ckpt = json.loads(ckpt.read_text(encoding="utf-8"))
    assert saved_ckpt["partial_records_flushed"] == 1


@pytest.mark.parametrize(
    "location",
    [
        "https://challenges.cloudflare.com/turnstile/v0/api.js",
        "https://gacetadecomercio.gob.bo/?__cf_chl_rt_tk=abc123",
    ],
)
def test_302_cloudflare_host_and_chl_token_fail_closed(tmp_path: Path, location: str) -> None:
    ckpt = tmp_path / "redir_cf.json"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": location})

    with (
        _mock_client(handler, checkpoint_path=ckpt, max_retries=2) as client,
        pytest.raises(ChallengeBlockedError) as exc_info,
    ):
        client.get("https://servicios.seprec.gob.bo/api/publicaciones/1")

    assert exc_info.value.reason == "redirect_challenge_location"
    assert exc_info.value.status_code == 302
    assert ckpt.exists()


def test_cli_empresas_max_pages_zero_and_negative_exit_2_zero_hits(tmp_path: Path, monkeypatch) -> None:
    hits = 0
    orig_init = PoliteSeprecClient.__init__

    def patched_init(self, **kwargs):
        nonlocal hits
        hits += 1
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)
    runner = CliRunner()
    for bad in ("0", "-1"):
        res = runner.invoke(
            main,
            ["empresas", "--mode", "live", "--max-pages", bad, "--out-dir", str(tmp_path)],
        )
        assert res.exit_code == 2
        assert "Traceback" not in res.output
    assert hits == 0


def test_cli_empresas_live_preserves_sentinel_on_403_and_completion(tmp_path: Path, monkeypatch) -> None:
    from seprec_data.empresas import EMPRESAS_RESUMEN_COLUMNS
    from seprec_data.transform import read_csv_rows, write_csv_and_parquet

    out_dir = tmp_path / "processed"
    out_csv = out_dir / "seprec_empresas_resumen.csv"
    out_pq = out_dir / "seprec_empresas_resumen.parquet"
    ckpt_403 = tmp_path / "emp_403.json"
    ckpt_ok = tmp_path / "emp_ok.json"
    sentinel = {"id": "999999", "razon_social": "PREVIOUS CORP S.A."}
    write_csv_and_parquet([sentinel], EMPRESAS_RESUMEN_COLUMNS, out_csv, out_pq)

    orig_init = PoliteSeprecClient.__init__
    block_page_2 = {"flag": True}

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("pagina", "1"))
        if page == 1:
            filas = [{"id": str(i), "razonSocial": f"NEW {i}"} for i in range(1, 11)]
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 20, "filas": filas}})
        if block_page_2["flag"]:
            return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="blocked")
        return httpx.Response(
            200,
            json={"finalizado": True, "datos": {"total": 20, "filas": [{"id": "11", "razonSocial": "NEW 11"}]}},
        )

    def patched_init(self, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)
    runner = CliRunner()
    res_403 = runner.invoke(
        main,
        [
            "empresas", "--mode", "live", "--filtros", "a", "--limit", "10",
            "--out-dir", str(out_dir), "--checkpoint", str(ckpt_403),
            "--min-interval", "0", "--jitter", "0",
        ],
    )
    assert res_403.exit_code == CHALLENGE_EXIT_CODE
    ids_403 = {r["id"] for r in read_csv_rows(out_csv)}
    assert "999999" in ids_403
    assert "1" in ids_403
    assert len(ids_403) == 11
    assert json.loads(ckpt_403.read_text(encoding="utf-8"))["partial_records_flushed"] == 11

    block_page_2["flag"] = False
    res_ok = runner.invoke(
        main,
        [
            "empresas", "--mode", "live", "--filtros", "a", "--limit", "10",
            "--out-dir", str(out_dir), "--checkpoint", str(ckpt_ok),
            "--min-interval", "0", "--jitter", "0",
        ],
    )
    assert res_ok.exit_code == 0
    ids_ok = {r["id"] for r in read_csv_rows(out_csv)}
    assert "999999" in ids_ok
    assert "11" in ids_ok
    assert len(ids_ok) == 12


def test_cli_gaceta_detail_flushes_manifest_on_non_challenge_error(tmp_path: Path, monkeypatch) -> None:
    import base64

    from seprec_data.transform import read_csv_rows

    pdf_bytes = b"%PDF-1.4\n%ok\n%%EOF\n"
    b64 = base64.b64encode(pdf_bytes).decode("ascii")
    out_dir = tmp_path / "processed"
    pdf_dir = tmp_path / "pdfs"
    orig_init = PoliteSeprecClient.__init__

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/1"):
            return httpx.Response(200, json={"finalizado": True, "datos": {"id": "1", "documento": b64, "empresa": {}}})
        return httpx.Response(
            200,
            json={"finalizado": True, "datos": {"id": "2", "documento": "data:text/html;base64,PGh0bWw+", "empresa": {}}},
        )

    def patched_init(self, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)
    runner = CliRunner()
    res = runner.invoke(
        main,
        [
            "gaceta-detail", "--ids", "1,2",
            "--pdf-dir", str(pdf_dir), "--out-dir", str(out_dir),
            "--min-interval", "0", "--jitter", "0",
        ],
    )
    assert res.exit_code != 0
    assert (pdf_dir / "1.pdf").exists()
    manifest = out_dir / "gaceta_detalle_manifest.csv"
    assert manifest.exists()
    assert [r["id"] for r in read_csv_rows(manifest)] == ["1"]
    assert (out_dir / "gaceta_detalle_manifest.parquet").exists()


def test_cli_gaceta_preserves_existing_catalogos_on_partial_blocked_empty(tmp_path: Path, monkeypatch) -> None:
    from seprec_data.gaceta import GACETA_CATALOGOS_COLUMNS
    from seprec_data.transform import read_csv_rows, write_csv_and_parquet

    out_dir = tmp_path / "processed"
    cat_csv = out_dir / "gaceta_catalogos.csv"
    cat_pq = out_dir / "gaceta_catalogos.parquet"
    ckpt = tmp_path / "gaceta_ckpt.json"
    existing_cat = [
        {
            "categoria_codigo": "1",
            "categoria_nombre": "INSTRUMENTOS",
            "id_parametrica_categoria": "1001",
            "id_parametrica": "1009",
            "codigo_parametrica": "1001",
            "nombre_parametrica": "Aumento de Capital Social",
            "fuente_captura": "seed",
        }
    ]
    write_csv_and_parquet(existing_cat, GACETA_CATALOGOS_COLUMNS, cat_csv, cat_pq)
    orig_init = PoliteSeprecClient.__init__

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/catalogos/lista"):
            return httpx.Response(204)
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="blocked")

    def patched_init(self, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        orig_init(self, **kwargs)

    monkeypatch.setattr(PoliteSeprecClient, "__init__", patched_init)
    runner = CliRunner()
    res = runner.invoke(
        main,
        [
            "gaceta", "--from-semester", "2026-H1", "--to-semester", "2026-H1",
            "--out-dir", str(out_dir), "--checkpoint", str(ckpt),
            "--min-interval", "0", "--jitter", "0",
        ],
    )
    assert res.exit_code == CHALLENGE_EXIT_CODE
    kept = read_csv_rows(cat_csv)
    assert len(kept) == 1
    assert kept[0]["codigo_parametrica"] == "1001"


def test_cli_checkpoint_not_updated_when_flush_raises_oserror(tmp_path: Path, monkeypatch) -> None:
    import base64

    orig_init = PoliteSeprecClient.__init__
    pdf_b64 = base64.b64encode(b"%PDF-1.4\n%ok\n%%EOF\n").decode("ascii")

    def fail_write(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("seprec_data.cli.write_csv_and_parquet", fail_write)
    runner = CliRunner()

    # 1. gaceta
    def gaceta_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/catalogos/lista"):
            return httpx.Response(204)
        body = json.loads(request.content.decode("utf-8"))
        if body["fechaFinal"] == "2026-06-30":
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 0, "filas": []}})
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="blocked")

    g_ckpt = tmp_path / "g.json"
    monkeypatch.setattr(
        PoliteSeprecClient,
        "__init__",
        lambda self, **kw: orig_init(self, **{**kw, "transport": httpx.MockTransport(gaceta_handler)}),
    )
    res_g = runner.invoke(
        main,
        [
            "gaceta", "--from-semester", "2026-H1", "--to-semester", "2026-H2",
            "--out-dir", str(tmp_path / "g_out"), "--checkpoint", str(g_ckpt),
            "--min-interval", "0", "--jitter", "0",
        ],
    )
    assert res_g.exit_code != 0
    assert "completed_semesters" not in json.loads(g_ckpt.read_text(encoding="utf-8"))

    # 2. gaceta-detail
    def detail_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/1"):
            return httpx.Response(200, json={"finalizado": True, "datos": {"id": "1", "documento": pdf_b64, "empresa": {}}})
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="blocked")

    d_ckpt = tmp_path / "d.json"
    monkeypatch.setattr(
        PoliteSeprecClient,
        "__init__",
        lambda self, **kw: orig_init(self, **{**kw, "transport": httpx.MockTransport(detail_handler)}),
    )
    res_d = runner.invoke(
        main,
        [
            "gaceta-detail", "--ids", "1,2", "--pdf-dir", str(tmp_path / "pdfs"),
            "--out-dir", str(tmp_path / "d_out"), "--checkpoint", str(d_ckpt),
            "--min-interval", "0", "--jitter", "0",
        ],
    )
    assert res_d.exit_code != 0
    assert "fetched_ids" not in json.loads(d_ckpt.read_text(encoding="utf-8"))

    # 3. empresas
    def emp_handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("filtro") == "a":
            return httpx.Response(200, json={"finalizado": True, "datos": {"total": 1, "filas": [{"id": "7", "razonSocial": "X"}]}})
        return httpx.Response(403, headers={"cf-mitigated": "challenge"}, text="blocked")

    e_ckpt = tmp_path / "e.json"
    monkeypatch.setattr(
        PoliteSeprecClient,
        "__init__",
        lambda self, **kw: orig_init(self, **{**kw, "transport": httpx.MockTransport(emp_handler)}),
    )
    res_e = runner.invoke(
        main,
        [
            "empresas", "--mode", "live", "--filtros", "a,e",
            "--out-dir", str(tmp_path / "e_out"), "--checkpoint", str(e_ckpt),
            "--min-interval", "0", "--jitter", "0",
        ],
    )
    assert res_e.exit_code != 0
    assert "partial_records_flushed" not in json.loads(e_ckpt.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("raw_url", "expected"),
    [
        ("https://servicios.seprec.gob.bo/api", "https://servicios.seprec.gob.bo/api/"),
        ("http://127.0.0.1:8080/api///", "http://127.0.0.1:8080/api/"),
        ("http://localhost:8080/api", "http://localhost:8080/api/"),
        ("http://[::1]:8080/api", "http://[::1]:8080/api/"),
        ("HTTP://127.0.0.1:8080/api", "HTTP://127.0.0.1:8080/api/"),
    ],
)
def test_normalize_base_url_accepts_valid_urls(raw_url: str, expected: str) -> None:
    from seprec_data.cli import _normalize_base_url

    assert _normalize_base_url(raw_url) == expected


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "file:///etc/passwd",
        "ftp://example.com/api",
        "https://user:pass@example.com/api",
        "https://example.com/api?x=1",
        "https://example.com/api?",
        "https://example.com/api#frag",
        "https://example.com/api#",
        "https://example.com/api;matrix=1",
        "http://:8080/api",
        "http://127.0.0.1:99999/api",
        "http://127.0.0.1:abc/api",
        "http://127.0.0.1:0/api",
        "https://example.com/api/../other",
        "http://example.com/api",
        "https://example.com/api\r\nX-Inject: 1",
        "https://example.com/api\n",
        "https://example.com/api\t",
        "http://127.0.0.1:8080/api\x00/x",
        "https://example.com/api\x85",
        "https://[invalid/api",
        "https://[::1/api",
        "https://example.com:80]/api",
        "https://[invalid]:8080/api",
        "https://example.com/api/%2e%2e/other",
        "https://example.com/api/%2E%2E/other",
        "https://example.com/api\\..\\other",
        "https://example.com/api%0d%0aX:1",
        "https://example.com/api\u2028",
        "https://example.com/api\u2029",
        "https://example.com/api\xa0",
        "https://example.com:/api",
    ],
)
def test_normalize_base_url_rejects_invalid_and_unsafe_urls(bad_url: str) -> None:
    import click

    from seprec_data.cli import _normalize_base_url

    with pytest.raises(click.BadParameter):
        _normalize_base_url(bad_url)


@pytest.mark.parametrize(
    "args_prefix",
    [
        ["empresas", "--mode", "sample", "--base-url", "file:///etc/passwd"],
        ["gaceta", "--from-semester", "2026-H1", "--to-semester", "2026-H1", "--base-url", "https://example.com/api?"],
        ["gaceta", "--from-semester", "2026-H1", "--to-semester", "2026-H1", "--base-url", "http://:8080/api"],
        ["empresas", "--mode", "sample", "--base-url", "https://[invalid/api"],
        ["gaceta", "--from-semester", "2026-H1", "--to-semester", "2026-H1", "--base-url", "https://[::1/api"],
    ],
)
def test_cli_rejects_invalid_base_url_exit_2_without_traceback(
    tmp_path: Path,
    args_prefix: list[str],
) -> None:
    runner = CliRunner()
    res = runner.invoke(main, [*args_prefix, "--out-dir", str(tmp_path)])
    assert res.exit_code == 2
    assert "Traceback" not in res.output
