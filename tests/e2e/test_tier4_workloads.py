"""Tier 4 — Real-world end-to-end application workload scenarios (7 tests).

1. Semiannual incremental extraction with 30-day overlap, idempotent upsert by id,
   SIN_SUBTIPO general-pass capture, reconciliation_report.json, UTF-8 no-BOM LF CSV + Parquet.
2. On-demand `gaceta-detail` Base64 PDF decode to pdf_dir + sha256_pdf/bytes_pdf manifest.
3. Full dual-validation + `odkn pack` + `odkn verify --all --min-trust discovery` pipeline.
4. Offline dashboard verification: 9-department Bolivia map + thematic `/datos/` downloads only.
5. `datos-bo/bundles.yaml` readiness check + repo-wide CSV UTF-8 no-BOM audit.
6. Repository cleanliness & privacy leak audit (`git ls-files` + raw `contactos` PII scan).
7. End-to-end `empresas --mode live` verifying all 6 notebook bug fixes.
"""

from __future__ import annotations

import json
import re
import subprocess
import tarfile
from pathlib import Path

import pytest
from _helpers import (
    EXPECTED_GACETA_DETAIL_COLUMNS,
    KNOWN_PII_STRINGS,
    MockSeprecState,
    assert_utf8_no_bom_lf,
    extract_fenced_blocks,
    make_base_url_args_and_env,
    read_csv_rows,
    require_pyarrow_parquet,
    require_yaml,
    resolve_odkn_command,
    resolve_okf_validate_py,
    run_cli,
    sha256_bytes,
)


@pytest.mark.tier4
@pytest.mark.cli
def test_t4_mocked_semiannual_incremental_extraction_overlap_upsert_and_sin_subtipo_reconciliation(
    repo_root: Path,
    tmp_path: Path,
    mock_seprec: tuple[MockSeprecState, str],
) -> None:
    state, base_url = mock_seprec
    state.reset("overlap_incremental")
    out_dir = tmp_path / "gaceta_inc"
    cp_path = tmp_path / "gaceta_cp.json"
    extra_args, extra_env = make_base_url_args_and_env(repo_root, "gaceta", base_url)

    # First run: closed semester 2025-H1
    r1 = run_cli(
        repo_root,
        [
            "gaceta",
            "--from-semester",
            "2025-H1",
            "--to-semester",
            "2025-H1",
            "--overlap-days",
            "0",
            "--out-dir",
            str(out_dir),
            "--checkpoint",
            str(cp_path),
            *extra_args,
        ],
        env=extra_env,
    )
    assert r1.returncode == 0, f"Run 1 (2025-H1) failed:\n{r1.stderr}\n{r1.stdout}"

    # Second run: 2025-H2 with 30-day overlap (re-fetches 100101 from June 2025 + new 100102, 100103, 300101)
    r2 = run_cli(
        repo_root,
        [
            "gaceta",
            "--from-semester",
            "2025-H2",
            "--to-semester",
            "2025-H2",
            "--overlap-days",
            "30",
            "--out-dir",
            str(out_dir),
            "--checkpoint",
            str(cp_path),
            *extra_args,
        ],
        env=extra_env,
    )
    assert r2.returncode == 0, f"Run 2 (2025-H2 + 30d overlap) failed:\n{r2.stderr}\n{r2.stdout}"

    pub_csv = out_dir / "gaceta_publicaciones.csv"
    assert pub_csv.is_file(), f"Missing {pub_csv}"
    _, rows = read_csv_rows(pub_csv)
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), f"Duplicate publication IDs after overlap upsert: {ids}"
    for expected_id in ("100101", "100102", "100103", "300101"):
        assert expected_id in ids, f"Expected publication {expected_id} missing from {ids}"

    # Verify SIN_SUBTIPO assigned to orphan row 100103 captured only in general pass
    by_id = {r["id"]: r for r in rows}
    row_100103_text = json.dumps(by_id["100103"], ensure_ascii=False)
    assert "SIN_SUBTIPO" in row_100103_text, (
        f"Orphan record 100103 must be tagged SIN_SUBTIPO; got {by_id['100103']}"
    )

    # Verify Parquet counterpart + reconciliation_report.json
    pq = require_pyarrow_parquet()
    pub_pq = out_dir / "gaceta_publicaciones.parquet"
    assert pub_pq.is_file()
    assert pq.read_table(pub_pq).num_rows == len(rows)

    rec_path = out_dir / "reconciliation_report.json"
    assert rec_path.is_file()
    rec_text = assert_utf8_no_bom_lf(rec_path)
    rec = json.loads(rec_text)
    assert isinstance(rec, dict) and "sin_subtipo" in rec_text.lower()
    cat1_audit = [
        entry
        for entry in rec.get("reconciliation_by_semester_categoria", [])
        if str(entry.get("categoria_codigo")) == "1"
    ]
    assert cat1_audit and cat1_audit[0].get("solo_general_sin_subtipo") == 1, (
        f"Expected category 1 reconciliation entry with solo_general_sin_subtipo=1; got {cat1_audit}"
    )


@pytest.mark.tier4
@pytest.mark.cli
def test_t4_mocked_gaceta_detail_base64_pdf_extraction_and_manifest_hashes(
    repo_root: Path,
    tmp_path: Path,
    mock_seprec: tuple[MockSeprecState, str],
) -> None:
    state, base_url = mock_seprec
    state.reset("normal")
    pdf_dir = tmp_path / "pdfs"
    out_dir = tmp_path / "detail_out"
    extra_args, extra_env = make_base_url_args_and_env(repo_root, "gaceta-detail", base_url)

    res = run_cli(
        repo_root,
        [
            "gaceta-detail",
            "--ids",
            "233224",
            "--pdf-dir",
            str(pdf_dir),
            "--out-dir",
            str(out_dir),
            *extra_args,
        ],
        env=extra_env,
    )
    assert res.returncode == 0, f"gaceta-detail failed:\n{res.stderr}\n{res.stdout}"

    pdfs = sorted(pdf_dir.glob("*.pdf"))
    assert len(pdfs) == 1, f"Expected 1 extracted PDF in {pdf_dir}, found {pdfs}"
    actual_bytes = pdfs[0].read_bytes()
    assert actual_bytes.startswith(b"%PDF-"), "Decoded file is not a valid PDF"
    assert actual_bytes == state.pdf_bytes

    manifest_csv = out_dir / "gaceta_detalle_manifest.csv"
    manifest_pq = out_dir / "gaceta_detalle_manifest.parquet"
    assert manifest_csv.is_file() and manifest_pq.is_file()
    header, rows = read_csv_rows(manifest_csv)
    for col in EXPECTED_GACETA_DETAIL_COLUMNS:
        assert col in header, f"Manifest CSV missing required column {col!r}"
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == "233224"
    assert str(row["tiene_pdf"]).lower() in {"true", "1", "yes"}
    assert row["sha256_pdf"] == sha256_bytes(actual_bytes)
    assert int(row["bytes_pdf"]) == len(actual_bytes)


@pytest.mark.tier4
@pytest.mark.odkn
def test_t4_full_dual_validation_pack_and_verify_discovery(
    repo_root: Path, knowledge_dir: Path, tmp_path: Path
) -> None:
    validate_py = resolve_okf_validate_py(repo_root)
    odkn = resolve_odkn_command(repo_root)
    venv_py = repo_root / ".venv" / "bin" / "python"
    py_exe = str(venv_py) if venv_py.is_file() else "python3"

    # 1. OKF v0.3 strict validation
    r_okf = subprocess.run(
        [py_exe, str(validate_py), "--strict", str(knowledge_dir)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r_okf.returncode == 0, (
        f"OKF validate.py --strict failed (exit {r_okf.returncode}):\n"
        f"{r_okf.stdout}\n{r_okf.stderr}"
    )

    # 2. ODKN v0.4 strict validation with crosswalk checks
    r_odkn = subprocess.run(
        [*odkn, "validate", "--check-crosswalk", "--strict", "--json", str(knowledge_dir)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert r_odkn.returncode == 0 and json.loads(r_odkn.stdout) == [], (
        f"odkn validate --check-crosswalk --strict --json failed:\n{r_odkn.stdout}\n{r_odkn.stderr}"
    )

    # 3. Contract-first schema-index check
    r_idx = subprocess.run(
        [*odkn, "schema-index", "--check", str(knowledge_dir)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r_idx.returncode == 0, f"odkn schema-index --check failed:\n{r_idx.stdout}\n{r_idx.stderr}"

    # 4. Pack bundle into tar.gz (must include .odkn/ and exclude .git/)
    archive = tmp_path / "seprec-knowledge.tar.gz"
    r_pack = subprocess.run(
        [*odkn, "pack", str(knowledge_dir), "-o", str(archive)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r_pack.returncode == 0 and archive.is_file(), (
        f"odkn pack failed:\n{r_pack.stdout}\n{r_pack.stderr}"
    )
    with tarfile.open(archive, "r:gz") as tf:
        names = tf.getnames()
        assert any(".odkn/" in n for n in names), "Packed archive dropped .odkn/ hidden directory!"
        assert not any(n.startswith(".git/") or "/.git/" in n for n in names), (
            "Packed archive must not contain .git/"
        )

    # 5. Verify archive at discovery trust level (NOTE: --all is mandatory)
    r_ver = subprocess.run(
        [*odkn, "verify", "--all", "--min-trust", "discovery", str(archive)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert r_ver.returncode == 0, (
        f"odkn verify --all --min-trust discovery failed (exit {r_ver.returncode}):\n"
        f"{r_ver.stdout}\n{r_ver.stderr}"
    )


@pytest.mark.tier4
def test_t4_dashboard_offline_bolivia_9_dept_map_and_thematic_datos_only(
    dashboard_dir: Path, dashboard_dist_dir: Path
) -> None:
    geo_candidates = [
        p for p in (
            list(dashboard_dir.rglob("*bolivia*.geojson"))
            + list(dashboard_dir.rglob("*bolivia*.topojson"))
        )
        if "node_modules" not in p.parts
    ]
    assert geo_candidates, "Local Bolivia 9-department GeoJSON/TopoJSON missing"
    geo = json.loads(geo_candidates[0].read_text(encoding="utf-8"))
    if geo.get("type") == "FeatureCollection":
        assert len(geo["features"]) == 9
    else:
        first_obj = next(iter(geo["objects"].values()))
        assert len(first_obj["geometries"]) == 9

    datos_html = (dashboard_dist_dir / "datos" / "index.html").read_text(encoding="utf-8")
    visible = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", datos_html, flags=re.DOTALL | re.IGNORECASE)
    visible = re.sub(r"<[^>]+>", " ", visible).lower()
    for hidden_technical in ("crosswalk", "classifications/", "departamentos_seprec_a_ine_dpa"):
        assert hidden_technical not in visible, (
            f"/datos/ must expose thematic datasets only; found {hidden_technical!r}"
        )


@pytest.mark.tier4
@pytest.mark.docs
@pytest.mark.odkn
def test_t4_datos_bo_bundles_yaml_readiness_and_bom_audit(
    repo_root: Path, knowledge_dir: Path, processed_dir: Path
) -> None:
    yaml = require_yaml()
    readme_text = assert_utf8_no_bom_lf(repo_root / "README.md")
    entry = None
    for _, block in extract_fenced_blocks(readme_text, "yaml"):
        parsed = yaml.safe_load(block)
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict) and parsed[0].get("id") == "seprec-data":
            entry = parsed[0]
            break
        if isinstance(parsed, dict) and parsed.get("id") == "seprec-data":
            entry = parsed
            break
    assert entry is not None, "Missing seprec-data YAML entry in README.md"
    assert re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", entry["id"])
    assert entry["subpath"] == "knowledge"
    assert entry["status"] in {"pending", "active"}
    sha_val = str(entry["sha"])
    if entry["status"] == "active":
        assert re.fullmatch(r"[0-9a-f]{40}", sha_val), "status: active requires 40-hex commit SHA"
    else:
        assert sha_val == "" or re.fullmatch(r"[0-9a-f]{40}", sha_val)
    assert isinstance(entry["max_size_mb"], int) and 1 <= entry["max_size_mb"] <= 50
    assert isinstance(entry["attributions"], list) and entry["attributions"]
    assert str(entry["notes"]).strip()

    # Audit every CSV under BOTH knowledge/ and data/processed/ for UTF-8 no-BOM + LF
    all_csvs = sorted(knowledge_dir.rglob("*.csv")) + sorted(processed_dir.rglob("*.csv"))
    assert all_csvs
    for csv_path in all_csvs:
        assert_utf8_no_bom_lf(csv_path)


@pytest.mark.tier4
@pytest.mark.privacy
def test_t4_repository_cleanliness_and_privacy_leak_audit(
    repo_root: Path, knowledge_dir: Path, processed_dir: Path, dashboard_dist_dir: Path
) -> None:
    res = subprocess.run(
        ["git", "ls-files"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    tracked = res.stdout.splitlines()
    forbidden = [
        p
        for p in tracked
        if p.startswith(
            (
                ".agents/",
                "dashboard/public/data/",
                "dashboard/dist/",
                "dashboard/node_modules/",
            )
        )
        or (p.startswith("data/raw/pdfs/") and p.endswith(".pdf"))
    ]
    assert not forbidden, f"Forbidden files tracked in git: {forbidden}"

    scan_roots = [processed_dir, knowledge_dir, dashboard_dist_dir]
    pub_data = repo_root / "dashboard" / "public" / "data"
    if pub_data.is_dir():
        scan_roots.append(pub_data)

    leaks = []
    for root in scan_roots:
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            if p.suffix.lower() not in {".csv", ".json", ".md", ".yaml", ".yml", ".html", ".js", ".txt"}:
                continue
            content = p.read_text(encoding="utf-8", errors="replace").lower()
            for secret in KNOWN_PII_STRINGS:
                if secret.lower() in content:
                    leaks.append(f"{p.relative_to(repo_root)}: {secret!r}")
    assert not leaks, f"Raw contactos PII leaked into outputs: {leaks}"


@pytest.mark.tier4
@pytest.mark.cli
def test_t4_empresas_notebook_bug_fixes_end_to_end_live_mock(
    repo_root: Path,
    tmp_path: Path,
    mock_seprec: tuple[MockSeprecState, str],
) -> None:
    """Verify all 6 bugs from extract.ipynb & analisis_seprec.ipynb are fixed live."""
    state, base_url = mock_seprec
    state.reset("normal")
    out_dir = tmp_path / "emp_live"
    extra_args, extra_env = make_base_url_args_and_env(repo_root, "empresas", base_url)

    res = run_cli(
        repo_root,
        [
            "empresas",
            "--mode",
            "live",
            "--out-dir",
            str(out_dir),
            *extra_args,
        ],
        env=extra_env,
    )
    assert res.returncode == 0, f"empresas --mode live failed:\n{res.stderr}\n{res.stdout}"

    # 1. Verify no maxpages off-by-one (total=20, limite=10 -> must NOT request page 3!)
    emp_reqs = [r for r in state.snapshot_requests() if "buscarEmpresas" in r.path]
    assert emp_reqs, "Expected buscarEmpresas requests"
    pages_requested = [int(r.query.get("pagina", ["0"])[0]) for r in emp_reqs]
    assert all(p <= 2 for p in pages_requested), (
        f"maxpages off-by-one bug: requested page > 2 for total=20, limite=10: {pages_requested}"
    )

    # 2. Verify flat CSV output, whitespace trimmed, leading zeros preserved, no misalignment
    _, rows = read_csv_rows(out_dir / "seprec_empresas_resumen.csv")
    assert len(rows) >= 20
    by_id = {r["id"]: r for r in rows}
    assert by_id["50001"]["matricula_anterior"] == "00029556"
    assert by_id["50001"]["razon_social"] == "EMPRESA MOCK 1"
    # Row 2 had direccion=None; row 3 MUST still have LA PAZ (420), proving no jsonpath shift!
    row3_dump = json.dumps(by_id["50003"], ensure_ascii=False)
    assert "420" in row3_dump or "LA PAZ" in row3_dump
    row2_dump = json.dumps(by_id["50002"], ensure_ascii=False)
    assert "COCHABAMBA" not in row2_dump and "LA PAZ" not in row2_dump
