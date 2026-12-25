"""Tier 2 — Boundary, corner-case, encoding, fail-closed & adversarial tests (35 tests).

Covers >= 5 tests per major requirement group (Groups A–F):
- Invalid semesters, limite bounds (9/10/100/101), HTTP 403/cf-mitigated/Turnstile/429
  fail-closed with zero retries + checkpointing, HTTP 204 empty catalogs `"3"`/`"4"`.
- BOM (`ODKN-E014`), CRLF, leading zeros (`"00029556"`), PII exclusion (`69544001`,
  `lapacenitaoriginal@gmail.com`), zero fabricated placeholders.
- Bundle limits (< 50 MiB, < 2000 files, no symlinks, control-plane < 4 MiB),
  leading-slash trap on `locatorRef`, `..` traversal bans, policy consistency,
  crosswalk formula injection (`ODKN-W015`) & verified-only INE DPA codes.
- Dashboard offline isolation (0 external CDN URLs), CSS design tokens, no NaN/Infinity,
  banned jargon & single-word headings, `type="text"` for `matricula`.
- Workflow dotfile safety (`cp -r`), no secrets, gitignore enforcement.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from _helpers import (
    ALLOWED_CARDINALITIES,
    BUNDLE_MAX_BYTES,
    BUNDLE_MAX_FILES,
    BUNDLE_ONLY_KEYS,
    CONCEPT_ONLY_X_ODKN_KEYS,
    CONTROL_PLANE_MAX_BYTES,
    CROSSWALK_MAX_BYTES,
    CROSSWALK_MAX_ROWS,
    INE_DPA_CODES,
    KNOWN_PII_STRINGS,
    PLACEHOLDER_STRINGS,
    VERIFIED_SEPREC_DEPT_MAP,
    MockSeprecState,
    assert_utf8_no_bom_lf,
    check_formula_cell,
    extract_fenced_blocks,
    find_banned_jargon,
    is_single_word,
    make_base_url_args_and_env,
    read_csv_rows,
    read_frontmatter,
    run_cli,
)

# ===========================================================================
# Group A — CLI Bounds & Fail-Closed HTTP Handling (Features 2–3) [8 tests]
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.cli
def test_t2_gaceta_rejects_invalid_semester_code_h3(repo_root: Path, tmp_path: Path) -> None:
    res = run_cli(
        repo_root,
        [
            "gaceta",
            "--from-semester",
            "2025-H3",
            "--to-semester",
            "2025-H3",
            "--out-dir",
            str(tmp_path / "out"),
        ],
    )
    assert res.returncode != 0, "Invalid semester '2025-H3' must fail with non-zero exit code"


@pytest.mark.tier2
@pytest.mark.cli
def test_t2_gaceta_rejects_reversed_semester_range(repo_root: Path, tmp_path: Path) -> None:
    res = run_cli(
        repo_root,
        [
            "gaceta",
            "--from-semester",
            "2026-H1",
            "--to-semester",
            "2025-H2",
            "--out-dir",
            str(tmp_path / "out"),
        ],
    )
    assert res.returncode != 0, "Reversed semester range must fail with non-zero exit code"


@pytest.mark.tier2
@pytest.mark.cli
@pytest.mark.parametrize("bad_limit", ["9", "101"])
def test_t2_gaceta_limite_bounds_9_and_101_rejected(
    repo_root: Path,
    tmp_path: Path,
    mock_seprec: tuple[MockSeprecState, str],
    bad_limit: str,
) -> None:
    state, base_url = mock_seprec
    state.reset("normal")
    extra_args, extra_env = make_base_url_args_and_env(repo_root, "gaceta", base_url)
    res = run_cli(
        repo_root,
        [
            "gaceta",
            "--from-semester",
            "2025-H1",
            "--to-semester",
            "2025-H1",
            "--limit",
            bad_limit,
            "--out-dir",
            str(tmp_path / f"out_{bad_limit}"),
            "--checkpoint",
            str(tmp_path / f"cp_{bad_limit}.json"),
            *extra_args,
        ],
        env=extra_env,
    )
    assert res.returncode != 0, f"--limit {bad_limit} must be rejected (API bounds are 10..100)"


@pytest.mark.tier2
@pytest.mark.cli
@pytest.mark.parametrize("good_limit", ["10", "100"])
def test_t2_gaceta_limite_bounds_10_and_100_accepted(
    repo_root: Path,
    tmp_path: Path,
    mock_seprec: tuple[MockSeprecState, str],
    good_limit: str,
) -> None:
    state, base_url = mock_seprec
    state.reset("normal")
    extra_args, extra_env = make_base_url_args_and_env(repo_root, "gaceta", base_url)
    res = run_cli(
        repo_root,
        [
            "gaceta",
            "--from-semester",
            "2026-H2",
            "--to-semester",
            "2026-H2",
            "--limit",
            good_limit,
            "--out-dir",
            str(tmp_path / f"out_{good_limit}"),
            "--checkpoint",
            str(tmp_path / f"cp_{good_limit}.json"),
            *extra_args,
        ],
        env=extra_env,
    )
    assert res.returncode == 0, f"--limit {good_limit} must succeed: {res.stderr}\n{res.stdout}"
    pub_reqs = [r for r in state.snapshot_requests() if r.path.endswith("/publicaciones")]
    assert pub_reqs, "Expected mock server to receive POST /publicaciones requests"
    assert all(json.loads(r.body_text).get("limite") == int(good_limit) for r in pub_reqs)


@pytest.mark.tier2
@pytest.mark.cli
@pytest.mark.parametrize(
    "fault_mode",
    ["403_cf_challenge", "403_turnstile_html", "429_rate_limit"],
)
def test_t2_http_fail_closed_no_retry_saves_checkpoint(
    repo_root: Path,
    tmp_path: Path,
    mock_seprec: tuple[MockSeprecState, str],
    fault_mode: str,
) -> None:
    """Prove CLI aborts fail-closed with ZERO retries and saves checkpoint JSON."""
    state, base_url = mock_seprec
    state.reset(fault_mode)
    cp_path = tmp_path / f"checkpoint_{fault_mode}.json"
    out_dir = tmp_path / f"out_{fault_mode}"
    extra_args, extra_env = make_base_url_args_and_env(repo_root, "gaceta", base_url)
    res = run_cli(
        repo_root,
        [
            "gaceta",
            "--from-semester",
            "2026-H2",
            "--to-semester",
            "2026-H2",
            "--out-dir",
            str(out_dir),
            "--checkpoint",
            str(cp_path),
            *extra_args,
        ],
        env=extra_env,
    )
    assert res.returncode != 0, f"{fault_mode} must fail closed (non-zero exit)"
    reqs = state.snapshot_requests()
    assert len(reqs) == 1, (
        f"Fail-closed violation for {fault_mode}: expected exactly 1 request (NO retries), "
        f"got {len(reqs)}: {[(r.method, r.path) for r in reqs]}"
    )
    assert cp_path.is_file(), f"{fault_mode} must persist checkpoint JSON at {cp_path}"
    cp_data = json.loads(assert_utf8_no_bom_lf(cp_path))
    assert isinstance(cp_data, dict) and cp_data, "Checkpoint JSON must be non-empty"


@pytest.mark.tier2
@pytest.mark.cli
def test_t2_gaceta_handles_http_204_empty_catalogs_3_and_4(
    repo_root: Path,
    tmp_path: Path,
    mock_seprec: tuple[MockSeprecState, str],
) -> None:
    state, base_url = mock_seprec
    state.reset("normal")  # returns 204 for catalogos "3" and "4"
    out_dir = tmp_path / "out_204"
    extra_args, extra_env = make_base_url_args_and_env(repo_root, "gaceta", base_url)
    res = run_cli(
        repo_root,
        [
            "gaceta",
            "--from-semester",
            "2026-H2",
            "--to-semester",
            "2026-H2",
            "--out-dir",
            str(out_dir),
            "--checkpoint",
            str(tmp_path / "cp_204.json"),
            *extra_args,
        ],
        env=extra_env,
    )
    assert res.returncode == 0, f"HTTP 204 catalogs must not fail: {res.stderr}\n{res.stdout}"
    cat_reqs = [
        r for r in state.snapshot_requests() if r.path.endswith("/catalogos/lista")
    ]
    assert cat_reqs, "Expected catalogos/lista requests"


# ===========================================================================
# Group B — Encoding, Leading Zeros, PII & Provenance (Features 5–7) [6 tests]
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.cli
@pytest.mark.data
def test_t2_sync_odkn_rejects_utf8_bom_csv(repo_root: Path, tmp_path: Path) -> None:
    bad_data = tmp_path / "data_bom"
    bad_data.mkdir()
    (bad_data / "bom.csv").write_bytes(b"\xef\xbb\xbfid,name\n1,test\n")
    k_dir = tmp_path / "k"
    k_dir.mkdir()
    res = run_cli(
        repo_root,
        ["sync-odkn", "--knowledge-dir", str(k_dir), "--data-dir", str(bad_data)],
    )
    assert res.returncode != 0, "sync-odkn must reject UTF-8 BOM CSV (ODKN-E014)"


@pytest.mark.tier2
@pytest.mark.cli
@pytest.mark.data
def test_t2_sync_odkn_rejects_crlf_csv(repo_root: Path, tmp_path: Path) -> None:
    bad_data = tmp_path / "data_crlf"
    bad_data.mkdir()
    (bad_data / "crlf.csv").write_bytes(b"id,name\r\n1,test\r\n")
    k_dir = tmp_path / "k"
    k_dir.mkdir()
    res = run_cli(
        repo_root,
        ["sync-odkn", "--knowledge-dir", str(k_dir), "--data-dir", str(bad_data)],
    )
    assert res.returncode != 0, "sync-odkn must reject CRLF line endings in CSV"


@pytest.mark.tier2
@pytest.mark.cli
def test_t2_empresas_preserves_leading_zeros_in_matricula_anterior_00029556(
    repo_root: Path, tmp_path: Path
) -> None:
    sample_json = tmp_path / "empresa_28690.json"
    sample_json.write_text(
        json.dumps(
            {
                "finalizado": True,
                "mensaje": "OK",
                "datos": {
                    "id": "28690",
                    "idEstablecimiento": "28690",
                    "estado": "PENDIENTE",
                    "matricula": None,
                    "matriculaAnterior": "00029556",
                    "razonSocial": "  BARRACA VILLA ADELA  ",
                    "codEstadoActualizacion": {"id": 17, "codigo": "1", "nombre": "MATRICULA NO RENOVADA"},
                    "codTipoUnidadEconomica": {"id": 18, "codigo": "01", "nombre": "EMPRESA UNIPERSONAL"},
                    "direccion": {
                        "id": "28690",
                        "codDepartamento": {"id": 420, "codigo": "02", "nombre": "LA PAZ"},
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_28690"
    res = run_cli(
        repo_root,
        ["empresas", "--mode", "sample", "--input-json", str(sample_json), "--out-dir", str(out_dir)],
    )
    assert res.returncode == 0, res.stderr
    _, rows = read_csv_rows(out_dir / "seprec_empresas_resumen.csv")
    assert len(rows) == 1
    assert rows[0]["matricula_anterior"] == "00029556", (
        f"Leading zeros stripped: got {rows[0].get('matricula_anterior')!r}"
    )
    assert rows[0]["razon_social"] == "BARRACA VILLA ADELA"


@pytest.mark.tier2
@pytest.mark.cli
def test_t2_empresas_strips_whitespace_and_handles_missing_nested_fields(
    repo_root: Path, tmp_path: Path
) -> None:
    payload = {
        "finalizado": True,
        "datos": {
            "filas": [
                {
                    "id": "1",
                    "idEstablecimiento": "1",
                    "estado": "ACTIVO",
                    "matricula": "000111",
                    "matriculaAnterior": None,
                    "razonSocial": "\n   PRIMERA S.R.L.   \n",
                    "direccion": None,
                    "codEstadoActualizacion": {"id": 16, "nombre": "MATRICULA RENOVADA"},
                    "codTipoUnidadEconomica": {"id": 18, "nombre": "EMPRESA UNIPERSONAL"},
                },
                {
                    "id": "2",
                    "idEstablecimiento": "2",
                    "estado": "ACTIVO",
                    "matricula": "000222",
                    "matriculaAnterior": "00000099",
                    "razonSocial": "  SEGUNDA S.A.  ",
                    "direccion": {
                        "id": "20",
                        "codDepartamento": {"id": 421, "codigo": "03", "nombre": "COCHABAMBA"},
                    },
                    "codEstadoActualizacion": {"id": 16, "nombre": "MATRICULA RENOVADA"},
                    "codTipoUnidadEconomica": {"id": 18, "nombre": "EMPRESA UNIPERSONAL"},
                },
            ],
            "total": 2,
        },
    }
    in_path = tmp_path / "nested_null.json"
    in_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    out_dir = tmp_path / "out_nested"
    res = run_cli(
        repo_root,
        [
            "empresas",
            "--mode",
            "sample",
            "--input-json",
            str(in_path),
            "--notebook",
            str(tmp_path / "no_notebook.ipynb"),
            "--out-dir",
            str(out_dir),
        ],
    )
    assert res.returncode == 0, res.stderr
    _, rows = read_csv_rows(out_dir / "seprec_empresas_resumen.csv")
    assert len(rows) == 2
    by_id = {r["id"]: r for r in rows}
    assert by_id["1"]["razon_social"] == "PRIMERA S.R.L."
    assert by_id["2"]["razon_social"] == "SEGUNDA S.A."
    # Verify NO column misalignment from row 1 having null direccion!
    assert "421" in json.dumps(by_id["2"]) or "COCHABAMBA" in json.dumps(by_id["2"])
    assert "COCHABAMBA" not in json.dumps(by_id["1"])


@pytest.mark.tier2
@pytest.mark.privacy
def test_t2_pii_contactos_excluded_from_summary_table_and_public_dashboard_data(
    processed_dir: Path, dashboard_dir: Path
) -> None:
    resumen = processed_dir / "seprec_empresas_resumen.csv"
    assert resumen.is_file()
    raw = assert_utf8_no_bom_lf(resumen)
    for secret in KNOWN_PII_STRINGS:
        assert secret.lower() not in raw.lower(), (
            f"Raw contactos PII {secret!r} leaked into {resumen}"
        )
    header, _ = read_csv_rows(resumen)
    assert "contactos" not in header, "Raw `contactos` column must be excluded from summary table"

    pub_data = dashboard_dir / "public" / "data"
    if pub_data.is_dir():
        for p in sorted(pub_data.rglob("*")):
            if p.is_file() and p.suffix.lower() in {".csv", ".json", ".txt"}:
                content = p.read_text(encoding="utf-8", errors="replace")
                for secret in KNOWN_PII_STRINGS:
                    assert secret.lower() not in content.lower(), (
                        f"Raw contactos PII {secret!r} leaked into {p}"
                    )


@pytest.mark.tier2
@pytest.mark.data
def test_t2_data_processed_contains_no_fabricated_placeholder_strings(
    processed_dir: Path,
) -> None:
    for p in sorted(processed_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in {".csv", ".json"}:
            continue
        low = assert_utf8_no_bom_lf(p).lower()
        for bad in PLACEHOLDER_STRINGS:
            assert bad not in low, f"Placeholder string {bad!r} found in {p.name}"


# ===========================================================================
# Group C — ODKN Limits, Path Traps & Policy Consistency (Features 8–11, 14) [6 tests]
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_knowledge_respects_size_file_count_and_no_symlink_limits(
    knowledge_dir: Path,
) -> None:
    assert knowledge_dir.is_dir()
    total_bytes = 0
    file_count = 0
    for p in knowledge_dir.rglob("*"):
        assert not p.is_symlink(), f"Symlink forbidden inside knowledge/: {p}"
        if p.is_file():
            file_count += 1
            sz = p.stat().st_size
            total_bytes += sz
            if p.suffix.lower() in {".md", ".yaml", ".yml"}:
                assert sz <= CONTROL_PLANE_MAX_BYTES, (
                    f"Control-plane file {p} exceeds 4 MiB ({sz} bytes, ODKN-E007)"
                )
    assert total_bytes < BUNDLE_MAX_BYTES, f"knowledge/ exceeds 50 MiB: {total_bytes} bytes"
    assert file_count < BUNDLE_MAX_FILES, f"knowledge/ exceeds 2000 files: {file_count}"


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_access_locator_refs_forbid_leading_slash_and_resolve_inside_bundle(
    knowledge_dir: Path,
) -> None:
    access_dir = knowledge_dir / ".odkn" / "access"
    assert access_dir.is_dir()
    files = sorted(access_dir.rglob("*.access.json"))
    assert files
    for ap in files:
        doc = json.loads(assert_utf8_no_bom_lf(ap))
        assert doc.get("schema_version") == "0.4"
        for res in doc.get("resources", []):
            for ref_key in ("contract_ref", "distribution_ref"):
                val = res.get(ref_key)
                if not val or str(val).startswith("https://"):
                    continue
                val_str = str(val)
                assert not val_str.startswith("/"), (
                    f"{ap}: {ref_key}={val_str!r} MUST NOT start with '/' (ODKN-E010)"
                )
                assert ".." not in Path(val_str).parts, f"{ap}: {ref_key} contains '..'"
                resolved = (knowledge_dir / val_str).resolve()
                assert knowledge_dir.resolve() in resolved.parents and resolved.is_file(), (
                    f"{ap}: {ref_key}={val_str!r} does not resolve to a file inside knowledge/"
                )


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_dataset_distributions_forbid_parent_traversal_and_absolute_paths(
    knowledge_dir: Path,
) -> None:
    for md in sorted((knowledge_dir / "datasets").glob("*.md")):
        if md.name in {"index.md", "README.md"}:
            continue
        fm, _ = read_frontmatter(md)
        if not fm:
            continue
        x_odkn = fm.get("x-odkn") or {}
        for section in ("distributions", "contracts", "metadata"):
            for item in x_odkn.get(section) or []:
                ref = str(item.get("ref", ""))
                path_val = str(item.get("path", ""))
                assert ".." not in ref and ".." not in path_val, (
                    f"{md.name}: forbidden '..' in {section}: ref={ref!r}, path={path_val!r}"
                )
                if path_val:
                    assert path_val.startswith("/"), (
                        f"{md.name}: local {section}.path must start with '/' (got {path_val!r})"
                    )


@pytest.mark.tier2
@pytest.mark.odkn
@pytest.mark.privacy
def test_t2_policy_sidecars_enforce_non_authoritative_and_tier_consistency(
    knowledge_dir: Path,
) -> None:
    for pol_path in sorted((knowledge_dir / ".odkn" / "policy").rglob("*.policy.json")):
        doc = json.loads(assert_utf8_no_bom_lf(pol_path))
        assert doc.get("authoritative") is False, f"{pol_path}: authoritative must be false"
        tier = doc.get("access_tier_hint")
        assert tier in {"L0", "L1", "L2", "L3"}
        if tier in {"L1", "L2", "L3"}:
            assert isinstance(doc.get("enforcement"), dict), (
                f"{pol_path}: tier {tier} requires enforcement block (ODKN-E009)"
            )
        guardrails = doc.get("client_guardrails", {})
        if tier in {"L2", "L3"}:
            assert guardrails.get("allow_external_llm_context") is False, (
                f"{pol_path}: {tier} forbids allow_external_llm_context: true (ODKN-E012)"
            )
        assert "TLP:RED" not in json.dumps(doc), f"{pol_path}: TLP:RED forbidden in git (ODKN-E011)"


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_no_concept_or_root_mixes_bundle_only_or_concept_only_keys(
    knowledge_dir: Path,
) -> None:
    root_fm, _ = read_frontmatter(knowledge_dir / "index.md")
    assert root_fm is not None
    root_x = root_fm.get("x-odkn") or {}
    bad_root = CONCEPT_ONLY_X_ODKN_KEYS & set(root_x.keys())
    assert not bad_root, f"knowledge/index.md has concept-only x-odkn keys: {bad_root}"

    for md in sorted(knowledge_dir.rglob("*.md")):
        if ".odkn" in md.parts or md == knowledge_dir / "index.md" or md.name in {"index.md", "log.md", "README.md"}:
            continue
        fm, _ = read_frontmatter(md)
        if not fm:
            continue
        cx = fm.get("x-odkn") or {}
        bad_concept = BUNDLE_ONLY_KEYS & set(cx.keys())
        assert not bad_concept, f"{md} has bundle-only x-odkn keys: {bad_concept}"


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_no_md_file_inside_knowledge_lacks_type_except_reserved_nav(
    knowledge_dir: Path,
) -> None:
    missing_type = []
    for md in sorted(knowledge_dir.rglob("*.md")):
        if ".odkn" in md.parts or md.name in {"index.md", "log.md", "README.md"}:
            continue
        fm, _ = read_frontmatter(md)
        if not fm or not str(fm.get("type", "")).strip():
            missing_type.append(str(md.relative_to(knowledge_dir)))
    assert not missing_type, f"Non-nav markdown files missing `type:` (OKF W120): {missing_type}"


# ===========================================================================
# Group D — Crosswalk, CSV Encoding & Computation Safety (Features 12, 15) [5 tests]
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_knowledge_csvs_are_utf8_no_bom_lf(knowledge_dir: Path) -> None:
    csvs = sorted(knowledge_dir.rglob("*.csv"))
    assert csvs, "Expected classification/crosswalk CSVs under knowledge/"
    for cp in csvs:
        read_csv_rows(cp)


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_crosswalk_cardinality_empty_codes_and_no_formula_injection_cells(
    knowledge_dir: Path,
) -> None:
    cw_csv = knowledge_dir / "crosswalks" / "departamentos_seprec_a_ine_dpa.csv"
    header, rows = read_csv_rows(cw_csv)
    for row_idx, row in enumerate(rows, start=2):
        card = row["cardinality"]
        assert card in ALLOWED_CARDINALITIES, f"Row {row_idx}: invalid cardinality {card!r}"
        if not row["source_code"]:
            assert card == "0:1", f"Row {row_idx}: empty source_code allowed only for 0:1"
        if not row["target_code"]:
            assert card == "1:0", f"Row {row_idx}: empty target_code allowed only for 1:0"
        for col in header:
            val = row[col]
            assert not check_formula_cell(val), (
                f"Row {row_idx} col {col!r} triggers spreadsheet formula check (ODKN-W015): {val!r}"
            )


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_crosswalk_only_contains_verified_ine_dpa_targets_and_no_unverified_guess_ids(
    knowledge_dir: Path,
) -> None:
    cw_csv = knowledge_dir / "crosswalks" / "departamentos_seprec_a_ine_dpa.csv"
    _, rows = read_csv_rows(cw_csv)
    seen_verified: dict[str, str] = {}
    for row in rows:
        tgt = row["target_code"]
        if tgt:
            assert tgt in INE_DPA_CODES, (
                f"Target INE DPA code {tgt!r} must be zero-padded 01..09"
            )
        src = row["source_code"]
        if src in VERIFIED_SEPREC_DEPT_MAP:
            seen_verified[src] = tgt
            assert tgt == VERIFIED_SEPREC_DEPT_MAP[src]
    assert seen_verified == VERIFIED_SEPREC_DEPT_MAP


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_crosswalk_within_row_and_byte_caps(knowledge_dir: Path) -> None:
    for cw_csv in sorted((knowledge_dir / "crosswalks").glob("*.csv")):
        assert cw_csv.stat().st_size <= CROSSWALK_MAX_BYTES
        _, rows = read_csv_rows(cw_csv)
        assert len(rows) <= CROSSWALK_MAX_ROWS


@pytest.mark.tier2
@pytest.mark.odkn
def test_t2_duckdb_computations_avoid_inner_join_and_use_all_varchar(
    knowledge_dir: Path,
) -> None:
    for md in sorted((knowledge_dir / "computations").glob("*.md")):
        if md.name in {"index.md", "README.md"}:
            continue
        _, body = read_frontmatter(md)
        blocks = extract_fenced_blocks(body, "sql")
        assert blocks, f"{md.name} must contain a SQL block"
        sql = blocks[0][1]
        assert "all_varchar" in sql.lower() and "true" in sql.lower(), (
            f"{md.name}: DuckDB computation must read CSVs with all_varchar=true"
        )
        assert not re.search(r"\bINNER\s+JOIN\b", sql, re.IGNORECASE), (
            f"{md.name}: must NOT use INNER JOIN (loses 1:0 rows); use LEFT JOIN"
        )


# ===========================================================================
# Group E — Dashboard Offline, Tokens, Sparse Data & Copy (Features 17–18) [5 tests]
# ===========================================================================


@pytest.mark.tier2
def test_t2_dashboard_dist_contains_zero_external_cdn_urls(dashboard_dist_dir: Path) -> None:
    cdn_re = re.compile(
        r"""(?:src|href|url\()\s*=?\s*["']?https?://(?:fonts\.googleapis|fonts\.gstatic|unpkg\.com|cdn\.jsdelivr|cdnjs\.cloudflare|cartocdn|tile\.openstreetmap|basemaps\.cartocdn)""",
        re.IGNORECASE,
    )
    hits = []
    for p in sorted(dashboard_dist_dir.rglob("*")):
        if "knowledge" in p.relative_to(dashboard_dist_dir).parts:
            continue
        if p.is_file() and p.suffix.lower() in {".html", ".css", ".js", ".mjs"}:
            txt = p.read_text(encoding="utf-8", errors="replace")
            for m in cdn_re.finditer(txt):
                hits.append(f"{p.relative_to(dashboard_dist_dir)}: {m.group(0)}")
    assert not hits, f"External CDN URLs found in dashboard/dist/: {hits}"


@pytest.mark.tier2
def test_t2_dashboard_dist_css_tokens_and_wcag_contrast_guards(dashboard_dir: Path) -> None:
    css_files = [
        p for p in dashboard_dir.rglob("*.css")
        if "node_modules" not in p.parts and "dist" not in p.parts
    ]
    assert css_files, "dashboard/ must contain editorial CSS stylesheet(s)"
    combined = "\n".join(p.read_text(encoding="utf-8") for p in css_files).upper()
    for hex_token in ("#FAFAF8", "#FFFFFF", "#E4E2DC", "#1D4E6E", "#B84A39", "#C27D2C", "#5A626A"):
        assert hex_token in combined, f"Missing portales.mp.gob.bo / WCAG token {hex_token}"
    assert "TABULAR-NUMS" in combined, "Must enable font-variant-numeric: tabular-nums"


@pytest.mark.tier2
def test_t2_dashboard_dist_html_contains_no_nan_infinity_or_raw_sin_subtipo(
    dashboard_dist_dir: Path,
) -> None:
    for html_path in sorted(dashboard_dist_dir.rglob("*.html")):
        if "knowledge" in html_path.relative_to(dashboard_dist_dir).parts:
            continue
        html = html_path.read_text(encoding="utf-8")
        # Strip script/style blocks to inspect rendered static markup
        visible = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.DOTALL | re.IGNORECASE)
        visible = re.sub(r"<[^>]+>", " ", visible)
        assert not re.search(r"\b(?:NaN|Infinity|-Infinity)\b", visible), (
            f"Sparse-data numeric glitch (NaN/Infinity) in {html_path}"
        )
        assert "SIN_SUBTIPO" not in visible, (
            f"Raw internal token SIN_SUBTIPO leaked into UI markup {html_path}"
        )


@pytest.mark.tier2
def test_t2_dashboard_public_data_contains_no_classifications_or_crosswalks_in_manifest(
    dashboard_dir: Path,
) -> None:
    manifest = dashboard_dir / "public" / "data" / "datasets.json"
    if not manifest.is_file():
        pytest.fail(
            f"Missing {manifest}; run `scripts/sync_dashboard_data.py` before testing dashboard."
        )
    text = manifest.read_text(encoding="utf-8").lower()
    for forbidden in ("crosswalk", "departamentos_seprec_a_ine_dpa", "classifications/"):
        assert forbidden not in text, (
            f"/datos/ manifest must expose thematic datasets only; found {forbidden!r}"
        )


@pytest.mark.tier2
def test_t2_dashboard_dist_public_html_text_has_zero_banned_jargon_and_single_word_headings(
    dashboard_dist_dir: Path,
) -> None:
    for rel in (
        "index.html",
        "publicaciones/index.html",
        "empresas/index.html",
        "territorio/index.html",
        "datos/index.html",
    ):
        html = (dashboard_dist_dir / rel).read_text(encoding="utf-8")
        # Check static headings h1/h2/h3
        for m in re.finditer(r"<(h[1-3])\b[^>]*>(.*?)</\1>", html, re.DOTALL | re.IGNORECASE):
            inner = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            if inner:
                assert is_single_word(inner), (
                    f"{rel} <{m.group(1)}> must be a single Spanish word; got {inner!r}"
                )
        body_match = re.search(r"<body\b[^>]*>(.*)</body>", html, re.DOTALL | re.IGNORECASE)
        body_html = body_match.group(1) if body_match else html
        body_text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body_html, flags=re.DOTALL | re.IGNORECASE)
        body_text = re.sub(r"<[^>]+>", " ", body_text)
        hits = find_banned_jargon(body_text)
        assert not hits, f"{rel} static visible HTML contains banned jargon: {hits}"


# ===========================================================================
# Group F — Workflows, Security & Form Input Traps (Features 1, 18–20, 23) [5 tests]
# ===========================================================================


@pytest.mark.tier2
@pytest.mark.ci
def test_t2_deploy_pages_uses_cp_r_not_glob_star_for_dotfiles(repo_root: Path) -> None:
    raw = assert_utf8_no_bom_lf(repo_root / ".github" / "workflows" / "deploy-pages.yml")
    assert not re.search(r"knowledge/\*(?!\*)", raw), (
        "BUG: `knowledge/*` glob skips hidden `.odkn/` directory! Use `cp -r knowledge dashboard/dist/knowledge`"
    )
    assert "cp -r knowledge dashboard/dist/knowledge" in raw


@pytest.mark.tier2
@pytest.mark.ci
def test_t2_extract_workflow_uses_permissions_and_seprec_runner_fallback(
    repo_root: Path,
) -> None:
    raw = assert_utf8_no_bom_lf(
        repo_root / ".github" / "workflows" / "extract-gaceta-semestral.yml"
    )
    assert "permissions:" in raw, "extract-gaceta-semestral.yml must declare explicit permissions"
    assert "fromJSON(vars.SEPREC_RUNNER" in raw
    assert "ubuntu-latest" in raw


@pytest.mark.tier2
@pytest.mark.privacy
def test_t2_no_raw_pdf_or_agents_or_dashboard_public_data_tracked_in_git(
    repo_root: Path,
) -> None:
    import subprocess

    res = subprocess.run(
        ["git", "ls-files"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=True,
    )
    tracked = res.stdout.splitlines()
    bad = [
        f
        for f in tracked
        if f.startswith(
            (
                ".agents/",
                "dashboard/public/data/",
                "dashboard/dist/",
                "dashboard/node_modules/",
            )
        )
        or (f.startswith("data/raw/pdfs/") and f.endswith(".pdf"))
    ]
    assert not bad, f"Forbidden paths tracked in git: {bad}"


@pytest.mark.tier2
@pytest.mark.ci
@pytest.mark.privacy
def test_t2_no_hardcoded_secrets_or_tokens_in_workflows_or_source(repo_root: Path) -> None:
    secret_re = re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16})\b")
    hits = []
    for base in (repo_root / ".github", repo_root / "src", repo_root / "scripts"):
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix.lower() in {".py", ".yml", ".yaml", ".sh"}:
                txt = p.read_text(encoding="utf-8", errors="replace")
                if secret_re.search(txt):
                    hits.append(str(p.relative_to(repo_root)))
    assert not hits, f"Potential hardcoded secret detected in: {hits}"


@pytest.mark.tier2
def test_t2_dashboard_uses_text_input_not_number_for_matricula_fields(
    dashboard_dir: Path,
) -> None:
    src_dir = dashboard_dir / "src"
    assert src_dir.is_dir()
    bad = []
    for p in sorted(src_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".astro", ".ts", ".js", ".html"}:
            txt = p.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"<input\b[^>]*>", txt, re.IGNORECASE | re.DOTALL):
                tag = m.group(0)
                if "matricula" in tag.lower() and re.search(r'type\s*=\s*["\']number["\']', tag, re.IGNORECASE):
                    bad.append(f"{p.relative_to(dashboard_dir)}: {tag}")
    assert not bad, (
        f"matricula inputs must NOT use type='number' (strips leading zeros like '00029556'): {bad}"
    )
