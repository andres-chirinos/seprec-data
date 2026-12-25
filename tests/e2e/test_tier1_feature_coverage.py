"""Tier 1 — Isolated happy-path E2E feature coverage (39 tests, Groups A–F).

Covers all 23 features in PROJECT.md § Feature Inventory with >= 5 isolated
tests per major requirement group. Derived strictly from authoritative specs:
ORIGINAL_REQUEST.md (incl. Follow-up 2026-12-24T23:48:15Z), PROJECT.md,
Survey 1, Survey 2, and Survey 3.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from _helpers import (
    EXPECTED_CAT1_CODES,
    EXPECTED_CAT2_CODES,
    EXPECTED_SUBCOMMANDS,
    RAW_GITHUB_PREFIX,
    VERIFIED_SEPREC_DEPT_MAP,
    assert_utf8_no_bom_lf,
    extract_fenced_blocks,
    read_csv_rows,
    read_frontmatter,
    require_pyarrow_parquet,
    require_yaml,
    run_cli,
)

# ===========================================================================
# Group A — Repo Hygiene & CLI Interface (Features 1–6) [8 tests]
# ===========================================================================


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_repo_gitignore_covers_sensitive_and_generated_paths(repo_root: Path) -> None:
    gitignore = repo_root / ".gitignore"
    assert gitignore.is_file(), ".gitignore must exist at repository root"
    content = assert_utf8_no_bom_lf(gitignore)
    for required_pattern in (
        ".agents",
        "data/raw/pdfs",
        "dashboard/public/data",
        "dashboard/dist",
        "dashboard/node_modules",
        ".venv",
    ):
        assert required_pattern in content, (
            f".gitignore must exclude {required_pattern!r}"
        )


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_repo_gitattributes_enforces_lf(repo_root: Path) -> None:
    gitattrs = repo_root / ".gitattributes"
    assert gitattrs.is_file(), ".gitattributes must exist at repository root"
    content = assert_utf8_no_bom_lf(gitattrs)
    assert "eol=lf" in content, ".gitattributes must enforce LF line endings (eol=lf)"


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_pyproject_and_uv_lock_declare_required_dependencies(repo_root: Path) -> None:
    pyproject = repo_root / "pyproject.toml"
    uv_lock = repo_root / "uv.lock"
    assert pyproject.is_file(), "pyproject.toml must exist"
    assert uv_lock.is_file(), "uv.lock must exist"
    text = assert_utf8_no_bom_lf(pyproject).lower()
    for dep in ("odkn", "duckdb", "pandas", "pyarrow", "httpx", "pyyaml", "jsonschema", "pytest"):
        assert dep in text, f"pyproject.toml must declare dependency {dep!r}"
    assert "seprec-data" in text, "pyproject.toml must define CLI script entry point `seprec-data`"


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_cli_help_lists_all_four_subcommands(repo_root: Path) -> None:
    res = run_cli(repo_root, ["--help"])
    assert res.returncode == 0, f"`seprec-data --help` failed: {res.stderr}"
    for subcmd in EXPECTED_SUBCOMMANDS:
        assert subcmd in res.stdout, (
            f"`seprec-data --help` must advertise subcommand {subcmd!r}; got:\n{res.stdout}"
        )


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_cli_gaceta_subcommand_help_exposes_contract_flags(repo_root: Path) -> None:
    res = run_cli(repo_root, ["gaceta", "--help"])
    assert res.returncode == 0, res.stderr
    for flag in (
        "--from-semester",
        "--to-semester",
        "--overlap-days",
        "--out-dir",
        "--checkpoint",
        "--include-aranceles",
        "--limit",
    ):
        assert flag in res.stdout, f"`gaceta --help` missing contract flag {flag!r}"


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_cli_gaceta_detail_subcommand_help_exposes_contract_flags(repo_root: Path) -> None:
    res = run_cli(repo_root, ["gaceta-detail", "--help"])
    assert res.returncode == 0, res.stderr
    for flag in ("--ids", "--pdf-dir", "--out-dir"):
        assert flag in res.stdout, f"`gaceta-detail --help` missing contract flag {flag!r}"


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_cli_empresas_subcommand_help_exposes_contract_flags(repo_root: Path) -> None:
    res = run_cli(repo_root, ["empresas", "--help"])
    assert res.returncode == 0, res.stderr
    for flag in ("--mode", "--input-json", "--out-dir"):
        assert flag in res.stdout, f"`empresas --help` missing contract flag {flag!r}"


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_cli_sync_odkn_subcommand_help_exposes_contract_flags(repo_root: Path) -> None:
    res = run_cli(repo_root, ["sync-odkn", "--help"])
    assert res.returncode == 0, res.stderr
    for flag in ("--knowledge-dir", "--data-dir"):
        assert flag in res.stdout, f"`sync-odkn --help` missing contract flag {flag!r}"


# ===========================================================================
# Group B — Data Outputs & Verified Provenance (Features 5, 7) [6 tests]
# ===========================================================================


@pytest.mark.tier1
@pytest.mark.data
def test_t1_data_processed_csvs_are_utf8_no_bom_lf(processed_dir: Path) -> None:
    assert processed_dir.is_dir(), f"{processed_dir} must exist"
    csv_files = sorted(processed_dir.glob("*.csv"))
    assert csv_files, "data/processed/ must contain at least one CSV output"
    for csv_path in csv_files:
        fieldnames, _ = read_csv_rows(csv_path)
        assert len(fieldnames) >= 1, f"{csv_path.name} must define header columns"


@pytest.mark.tier1
@pytest.mark.data
def test_t1_data_processed_parquet_files_are_valid_and_match_csv_rows(
    processed_dir: Path,
) -> None:
    pq = require_pyarrow_parquet()
    parquet_files = sorted(processed_dir.glob("*.parquet"))
    assert parquet_files, "data/processed/ must contain at least one Parquet output"
    for pq_path in parquet_files:
        table = pq.read_table(pq_path)
        csv_counterpart = pq_path.with_suffix(".csv")
        if csv_counterpart.is_file():
            _, rows = read_csv_rows(csv_counterpart)
            assert table.num_rows == len(rows), (
                f"Row count mismatch between {pq_path.name} ({table.num_rows}) "
                f"and {csv_counterpart.name} ({len(rows)})"
            )


@pytest.mark.tier1
@pytest.mark.data
def test_t1_data_processed_empresas_resumen_contains_verified_example_record(
    processed_dir: Path,
) -> None:
    csv_path = processed_dir / "seprec_empresas_resumen.csv"
    assert csv_path.is_file(), f"Missing {csv_path}"
    fieldnames, rows = read_csv_rows(csv_path)
    assert rows, "seprec_empresas_resumen.csv must include verified real record(s)"
    assert "matricula" in fieldnames and "razon_social" in fieldnames
    by_id = {str(r.get("id", "")): r for r in rows}
    assert "426118" in by_id, (
        "Verified record id='426118' from example/result_426118_439571.json must be present"
    )
    rec = by_id["426118"]
    assert rec["razon_social"] == "ALFREDO VILLCA QUISPE", (
        f"razon_social must be trimmed; got {rec['razon_social']!r}"
    )
    assert rec["matricula"] == "3464251011"

    # Also check real Gaceta files when present: never demand uncaptured rows,
    # only verify exact verbatim IDs and leading zeros if populated.
    pub_csv = processed_dir / "gaceta_publicaciones.csv"
    if pub_csv.is_file():
        _, pub_rows = read_csv_rows(pub_csv)
        if pub_rows:
            pub_ids = {str(r.get("id", "")) for r in pub_rows}
            assert pub_ids & {"233224", "39241"}, (
                "If populated, gaceta_publicaciones.csv must contain real captured IDs (233224/39241)"
            )
    cat_csv = processed_dir / "gaceta_catalogos.csv"
    if cat_csv.is_file():
        _, cat_rows = read_csv_rows(cat_csv)
        if cat_rows:
            raw_cat_text = json.dumps(cat_rows, ensure_ascii=False)
            assert any(c in raw_cat_text for c in EXPECTED_CAT1_CODES | EXPECTED_CAT2_CODES), (
                "gaceta_catalogos.csv must reflect verbatim observed parametric codes"
            )
            cat1 = [r for r in cat_rows if str(r.get("codigo_categoria", r.get("codigoParametricaCategoria", r.get("categoria", "")))) == "1"]
            cat2 = [r for r in cat_rows if str(r.get("codigo_categoria", r.get("codigoParametricaCategoria", r.get("categoria", "")))) == "2"]
            assert len(cat1) <= 13, "Category 1 has at most 13 real subtypes (no fabricated items)"
            assert len(cat2) <= 9, "Category 2 has at most 9 real subtypes (no fabricated items)"


@pytest.mark.tier1
@pytest.mark.data
def test_t1_data_processed_reconciliation_report_valid_json(processed_dir: Path) -> None:
    report_path = processed_dir / "reconciliation_report.json"
    assert report_path.is_file(), f"Missing {report_path}"
    raw = assert_utf8_no_bom_lf(report_path)
    data = json.loads(raw)
    assert isinstance(data, dict) and data, "reconciliation_report.json must be a non-empty JSON object"


@pytest.mark.tier1
@pytest.mark.data
def test_t1_notebooks_and_example_preserved_intact(repo_root: Path) -> None:
    assert (repo_root / "example" / "result_426118_439571.json").is_file()
    assert (repo_root / "notebook" / "extract.ipynb").is_file()
    assert (repo_root / "notebook" / "analisis_seprec.ipynb").is_file()


@pytest.mark.tier1
@pytest.mark.cli
def test_t1_cli_empresas_sample_mode_generates_normalized_outputs_in_tmp(
    repo_root: Path, tmp_path: Path
) -> None:
    out_dir = tmp_path / "empresas_out"
    res = run_cli(
        repo_root,
        [
            "empresas",
            "--mode",
            "sample",
            "--input-json",
            str(repo_root / "example" / "result_426118_439571.json"),
            "--out-dir",
            str(out_dir),
        ],
    )
    assert res.returncode == 0, f"empresas --mode sample failed: {res.stderr}\n{res.stdout}"
    csv_path = out_dir / "seprec_empresas_resumen.csv"
    pq_path = out_dir / "seprec_empresas_resumen.parquet"
    assert csv_path.is_file(), "Must emit seprec_empresas_resumen.csv"
    assert pq_path.is_file(), "Must emit seprec_empresas_resumen.parquet"
    _, rows = read_csv_rows(csv_path)
    assert len(rows) >= 1
    assert any(r.get("id") == "426118" and r.get("razon_social") == "ALFREDO VILLCA QUISPE" for r in rows)


# ===========================================================================
# Group C — ODKN v0.4 / OKF v0.3 Root, Services, Access & Policy
# (Features 8–10, 13–14) [8 tests]
# ===========================================================================


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_knowledge_root_index_manifest_okf_v03_and_prefixes(knowledge_dir: Path) -> None:
    root_index = knowledge_dir / "index.md"
    assert root_index.is_file(), "knowledge/index.md must exist"
    fm, _ = read_frontmatter(root_index)
    assert fm is not None, "knowledge/index.md must have YAML frontmatter"
    assert fm.get("okf_version") == "0.3", "okf_version must be quoted string '0.3'"
    assert fm.get("title") and fm.get("description") and fm.get("license")
    x_odkn = fm.get("x-odkn")
    assert isinstance(x_odkn, dict), "knowledge/index.md must declare x-odkn"
    assert x_odkn.get("tlp_ceiling") == "TLP:CLEAR"
    type_map = x_odkn.get("type_map", {})
    assert type_map.get("Classification") == "data"
    assert type_map.get("Crosswalk") == "data"
    prefixes = x_odkn.get("prefixes", {})
    for pfx in ("dct", "dcat", "skos", "ine-dpa"):
        assert pfx in prefixes, f"Missing required prefix {pfx!r} in knowledge/index.md"
    assert prefixes["ine-dpa"].startswith("https://datos.bo/bundles/ine-dpa"), (
        f"Unexpected ine-dpa prefix URI: {prefixes['ine-dpa']!r}"
    )


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_knowledge_log_and_subdir_indexes_have_no_frontmatter(knowledge_dir: Path) -> None:
    log_md = knowledge_dir / "log.md"
    assert log_md.is_file(), "knowledge/log.md must exist"
    log_fm, log_body = read_frontmatter(log_md)
    assert log_fm is None, "knowledge/log.md MUST NOT have YAML frontmatter (OKF E004)"
    assert re.search(r"^##\s+\d{4}-\d{2}-\d{2}\b", log_body, re.MULTILINE), (
        "knowledge/log.md must contain dated ## YYYY-MM-DD entries"
    )
    for sub in sorted(knowledge_dir.iterdir()):
        if not sub.is_dir() or sub.name.startswith("."):
            continue
        idx = sub / "index.md"
        assert idx.is_file(), f"Subdirectory {sub.name}/ must have index.md"
        sub_fm, _ = read_frontmatter(idx)
        assert sub_fm is None, f"{sub.name}/index.md MUST NOT have YAML frontmatter (OKF E004)"


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_service_gaceta_comercio_api_markdown_and_openapi_31(knowledge_dir: Path) -> None:
    yaml = require_yaml()
    md = knowledge_dir / "services" / "gaceta-comercio-api.md"
    spec = knowledge_dir / "services" / "gaceta-comercio-api.openapi.yaml"
    assert md.is_file() and spec.is_file()
    fm, _ = read_frontmatter(md)
    assert fm is not None and fm.get("type") == "API Endpoint"
    openapi = yaml.safe_load(assert_utf8_no_bom_lf(spec))
    assert str(openapi.get("openapi", "")).startswith("3.1"), "OpenAPI spec must be 3.1.x"
    paths = openapi.get("paths", {})
    assert any("publicaciones" in p for p in paths), "OpenAPI must document /publicaciones"
    assert any("catalogos" in p for p in paths), "OpenAPI must document /publicaciones/catalogos/lista"
    assert any("aranceles" in p for p in paths), "OpenAPI must document /publicaciones/aranceles/lista"


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_service_seprec_empresas_api_markdown_and_openapi_31(knowledge_dir: Path) -> None:
    yaml = require_yaml()
    md = knowledge_dir / "services" / "seprec-empresas-api.md"
    spec = knowledge_dir / "services" / "seprec-empresas-api.openapi.yaml"
    assert md.is_file() and spec.is_file()
    fm, _ = read_frontmatter(md)
    assert fm is not None and fm.get("type") == "API Endpoint"
    openapi = yaml.safe_load(assert_utf8_no_bom_lf(spec))
    assert str(openapi.get("openapi", "")).startswith("3.1"), "OpenAPI spec must be 3.1.x"
    paths = openapi.get("paths", {})
    assert any("buscarEmpresas" in p for p in paths), "OpenAPI must document buscarEmpresas"


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_access_descriptor_gaceta_v04_data_service(knowledge_dir: Path) -> None:
    path = knowledge_dir / ".odkn" / "access" / "services" / "gaceta-comercio-api.access.json"
    assert path.is_file(), f"Missing {path}"
    doc = json.loads(assert_utf8_no_bom_lf(path))
    assert doc.get("schema_version") == "0.4"
    assert doc.get("concept_id") == "services/gaceta-comercio-api"
    resources = doc.get("resources", [])
    assert len(resources) >= 1
    res = resources[0]
    assert res.get("access_kind") == "data-service"
    assert res.get("conforms_to") == "openapi-rest:3.1"
    assert res.get("read_only") is True
    assert res.get("max_bytes_hint") or res.get("max_features_hint")
    assert not str(res.get("contract_ref", "")).startswith("/")


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_access_descriptor_empresas_v04_data_service(knowledge_dir: Path) -> None:
    path = knowledge_dir / ".odkn" / "access" / "services" / "seprec-empresas-api.access.json"
    assert path.is_file(), f"Missing {path}"
    doc = json.loads(assert_utf8_no_bom_lf(path))
    assert doc.get("schema_version") == "0.4"
    assert doc.get("concept_id") == "services/seprec-empresas-api"
    resources = doc.get("resources", [])
    assert len(resources) >= 1
    res = resources[0]
    assert res.get("access_kind") == "data-service"
    assert res.get("read_only") is True
    assert res.get("max_bytes_hint") or res.get("max_features_hint")
    assert not str(res.get("contract_ref", "")).startswith("/")


@pytest.mark.tier1
@pytest.mark.odkn
@pytest.mark.privacy
def test_t1_policy_sidecars_v03_tlp_clear_and_personal_data_hint(knowledge_dir: Path) -> None:
    policy_dir = knowledge_dir / ".odkn" / "policy"
    assert policy_dir.is_dir(), "knowledge/.odkn/policy/ must exist"
    policies = sorted(policy_dir.rglob("*.policy.json"))
    assert policies, "At least one *.policy.json governance sidecar must exist"
    saw_personal_data = False
    for pol_path in policies:
        doc = json.loads(assert_utf8_no_bom_lf(pol_path))
        assert doc.get("schema_version") == "0.3"
        assert doc.get("authoritative") is False
        assert doc.get("access_tier_hint") in {"L0", "L1", "L2", "L3"}
        guardrails = doc.get("client_guardrails", {})
        assert isinstance(guardrails.get("has_personal_data"), bool)
        assert isinstance(guardrails.get("allow_external_llm_context"), bool)
        if guardrails.get("has_personal_data") is True:
            saw_personal_data = True
    assert saw_personal_data, (
        "At least one .policy.json must declare has_personal_data: true "
        "for sole proprietorships (Empresas Unipersonales) / contact-adjacent data"
    )


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_agent_trust_boundary_draft_generated_no_verified(knowledge_dir: Path) -> None:
    checked = 0
    for md in sorted(knowledge_dir.rglob("*.md")):
        if ".odkn" in md.parts or md.name in {"index.md", "log.md", "README.md"}:
            continue
        fm, _ = read_frontmatter(md)
        if fm is None or "type" not in fm:
            continue
        checked += 1
        assert fm.get("status") == "draft", f"{md} must have status: draft"
        gen = fm.get("generated")
        assert isinstance(gen, dict) and gen.get("by") and gen.get("at"), (
            f"{md} must declare generated: {{by, at}}"
        )
        assert "verified" not in fm, (
            f"{md} violates agent trust boundary: MUST NOT contain verified[]"
        )
        tags = fm.get("tags", [])
        assert isinstance(tags, list) and "TLP:CLEAR" in tags, (
            f"{md} must carry 'TLP:CLEAR' in tags list"
        )
    assert checked >= 10, f"Expected >= 10 concept markdown files, found {checked}"


# ===========================================================================
# Group D — Datasets, Classifications, Crosswalk, Rules, Concepts, Variables
# & Computations (Features 11–13, 15) [7 tests]
# ===========================================================================


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_datasets_declare_external_raw_github_urls_and_hashes(knowledge_dir: Path) -> None:
    ds_dir = knowledge_dir / "datasets"
    assert ds_dir.is_dir()
    ds_mds = [p for p in sorted(ds_dir.glob("*.md")) if p.name not in {"index.md", "README.md"}]
    assert len(ds_mds) >= 2, "Expected >= 2 dataset descriptors (Gaceta + Empresas SEPREC)"
    found_external_ref = False
    for md in ds_mds:
        fm, _ = read_frontmatter(md)
        assert fm is not None and fm.get("type") == "Dataset"
        dists = (fm.get("x-odkn") or {}).get("distributions", [])
        for dist in dists:
            ref = dist.get("ref", "")
            if ref.startswith(RAW_GITHUB_PREFIX):
                found_external_ref = True
                assert re.fullmatch(r"[0-9a-f]{64}", str(dist.get("sha256", ""))), (
                    f"{md.name}: distribution sha256 must be 64 lowercase hex chars"
                )
                assert isinstance(dist.get("byte_size"), int) and dist["byte_size"] >= 0
    assert found_external_ref, (
        f"Datasets must reference external data/processed/ via {RAW_GITHUB_PREFIX}..."
    )


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_datasets_have_plane0_contracts(knowledge_dir: Path) -> None:
    ds_dir = knowledge_dir / "datasets"
    contracts = list(ds_dir.glob("*.yaml")) + list(ds_dir.glob("*.yml")) + list(ds_dir.glob("*.json"))
    assert contracts, "knowledge/datasets/ must contain Plane 0 contract files (datapackage.yaml / *.schema.json)"
    any_linked = False
    for md in sorted(ds_dir.glob("*.md")):
        if md.name in {"index.md", "README.md"}:
            continue
        fm, _ = read_frontmatter(md)
        if fm and ((fm.get("x-odkn") or {}).get("contracts")):
            any_linked = True
    assert any_linked, "At least one dataset concept must link a Plane 0 contract in x-odkn.contracts[]"


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_classifications_have_md_and_utf8_no_bom_lf_csvs(knowledge_dir: Path) -> None:
    cls_dir = knowledge_dir / "classifications"
    assert cls_dir.is_dir()
    csvs = sorted(cls_dir.glob("*.csv"))
    mds = [p for p in sorted(cls_dir.glob("*.md")) if p.name not in {"index.md", "README.md"}]
    assert csvs, "knowledge/classifications/ must contain small local CSV code lists"
    assert mds, "knowledge/classifications/ must contain Classification markdown concepts"
    for csv_path in csvs:
        header, rows = read_csv_rows(csv_path)
        assert header and rows, f"{csv_path.name} must have header and rows"
    for md in mds:
        fm, _ = read_frontmatter(md)
        assert fm is not None and fm.get("type") == "Classification"


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_crosswalk_departamentos_seprec_a_ine_dpa_and_rule(knowledge_dir: Path) -> None:
    cw_md = knowledge_dir / "crosswalks" / "departamentos_seprec_a_ine_dpa.md"
    cw_csv = knowledge_dir / "crosswalks" / "departamentos_seprec_a_ine_dpa.csv"
    assert cw_md.is_file(), f"Missing {cw_md}"
    assert cw_csv.is_file(), f"Missing {cw_csv}"
    fm, _ = read_frontmatter(cw_md)
    assert fm is not None and fm.get("type") == "Crosswalk"
    header, rows = read_csv_rows(cw_csv)
    for col in ("source_code", "target_code", "valid_from", "valid_to", "cardinality"):
        assert col in header, f"Crosswalk CSV missing required column {col!r}"
    assert rows, "Crosswalk CSV must contain mapping rows"
    mapping = {r["source_code"]: r["target_code"] for r in rows}
    for seprec_id, ine_code in VERIFIED_SEPREC_DEPT_MAP.items():
        assert mapping.get(seprec_id) == ine_code, (
            f"Verified mapping {seprec_id} -> {ine_code} missing from crosswalk CSV"
        )
    rules_dir = knowledge_dir / "rules"
    assert rules_dir.is_dir()
    rule_mds = [p for p in rules_dir.glob("*.md") if p.name not in {"index.md", "README.md"}]
    assert rule_mds, "knowledge/rules/ must document at least one Rule concept"
    for rmd in rule_mds:
        rfm, _ = read_frontmatter(rmd)
        assert rfm is not None and rfm.get("type") == "Rule"


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_concepts_and_variables_index_present(knowledge_dir: Path) -> None:
    concepts_dir = knowledge_dir / "concepts"
    assert concepts_dir.is_dir()
    concept_mds = [p for p in concepts_dir.glob("*.md") if p.name not in {"index.md", "README.md"}]
    assert len(concept_mds) >= 2, "Expected >= 2 domain concepts (e.g. Gaceta, Empresa, Matrícula)"
    vars_idx = knowledge_dir / "variables" / "index.md"
    assert vars_idx.is_file(), "knowledge/variables/index.md must exist (generated by odkn schema-index)"
    fm, body = read_frontmatter(vars_idx)
    assert fm is None, "knowledge/variables/index.md MUST NOT have YAML frontmatter"
    assert body.strip(), "knowledge/variables/index.md must be non-empty"


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_three_sanctioned_duckdb_computations_present(knowledge_dir: Path) -> None:
    comp_dir = knowledge_dir / "computations"
    assert comp_dir.is_dir()
    comp_mds = [p for p in sorted(comp_dir.glob("*.md")) if p.name not in {"index.md", "README.md"}]
    assert len(comp_mds) == 3, (
        f"Expected exactly 3 sanctioned DuckDB computations, found {len(comp_mds)}: "
        f"{[p.name for p in comp_mds]}"
    )
    for md in comp_mds:
        fm, body = read_frontmatter(md)
        assert fm is not None and fm.get("type") == "Attested Computation"
        assert fm.get("runtime") == "duckdb", f"{md.name} must specify runtime: 'duckdb'"
        assert "contracts" not in (fm.get("x-odkn") or {}), (
            f"{md.name} must NOT declare x-odkn.contracts (ODKN-W001)"
        )
        blocks = extract_fenced_blocks(body, "sql")
        assert len(blocks) == 1 or fm.get("computation"), (
            f"{md.name} must provide either exactly one ```sql block or computation path"
        )


@pytest.mark.tier1
@pytest.mark.odkn
def test_t1_knowledge_sources_use_named_footnotes_incl_notebook(knowledge_dir: Path) -> None:
    all_sources_text = []
    for md in sorted(knowledge_dir.rglob("*.md")):
        if ".odkn" in md.parts or md.name in {"index.md", "log.md", "README.md"}:
            continue
        fm, body = read_frontmatter(md)
        if fm is None or "type" not in fm:
            continue
        sources = fm.get("sources") or []
        for src in sources:
            all_sources_text.append(str(src.get("resource", "")))
            sid = src.get("id")
            if sid is not None:
                assert not re.fullmatch(r"\d+", str(sid)), (
                    f"{md.name}: sources[].id must be a stable named key, never numbered ({sid!r})"
                )
        # Ensure no numbered markdown footnote definitions [^1]:
        assert not re.search(r"^\[\^\d+\]:", body, re.MULTILINE), (
            f"{md.name}: must use named [^id] footnotes, not numbered [^1]"
        )
    assert any("notebook" in s for s in all_sources_text), (
        "At least one concept must cite notebook/ as a provenance source"
    )


# ===========================================================================
# Group E — Dashboard Sync, Config & Built Bundle (Features 17–18) [5 tests]
# ===========================================================================


@pytest.mark.tier1
def test_t1_sync_dashboard_script_exists_and_is_runnable(repo_root: Path) -> None:
    script = repo_root / "scripts" / "sync_dashboard_data.py"
    assert script.is_file(), f"Missing read-only sync script {script}"
    text = assert_utf8_no_bom_lf(script)
    assert "dashboard" in text and "public" in text


@pytest.mark.tier1
def test_t1_dashboard_package_json_uses_astro5_plot_and_local_fonts(dashboard_dir: Path) -> None:
    pkg_path = dashboard_dir / "package.json"
    lock_path = dashboard_dir / "package-lock.json"
    assert pkg_path.is_file(), f"Missing {pkg_path}"
    assert lock_path.is_file(), f"Missing {lock_path} (required for npm ci in deploy-pages.yml)"
    pkg = json.loads(assert_utf8_no_bom_lf(pkg_path))
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    assert "astro" in deps and "5" in str(deps["astro"]), f"Expected Astro 5.x, got {deps.get('astro')}"
    assert "@observablehq/plot" in deps
    assert any("source-serif-4" in k for k in deps), "Must bundle @fontsource/source-serif-4 locally"
    assert any("fontsource" in k and "inter" in k for k in deps), "Must bundle @fontsource/inter locally"


@pytest.mark.tier1
def test_t1_dashboard_astro_config_uses_static_trailing_slash_and_env_base(
    dashboard_dir: Path,
) -> None:
    cfg = dashboard_dir / "astro.config.mjs"
    assert cfg.is_file(), f"Missing {cfg}"
    text = assert_utf8_no_bom_lf(cfg)
    assert "static" in text, "astro.config.mjs must configure output: 'static'"
    assert "trailingSlash" in text and "always" in text, (
        "astro.config.mjs must configure trailingSlash: 'always'"
    )
    assert "SITE_URL" in text and "BASE_PATH" in text, (
        "astro.config.mjs must read SITE_URL and BASE_PATH dynamically from env"
    )


@pytest.mark.tier1
def test_t1_dashboard_bundles_local_bolivia_9_dept_geojson(dashboard_dir: Path) -> None:
    candidates = list(dashboard_dir.rglob("*bolivia*.geojson")) + list(
        dashboard_dir.rglob("*bolivia*.topojson")
    ) + list(dashboard_dir.rglob("*bolivia*.json"))
    geo_files = [p for p in candidates if "node_modules" not in p.parts and "public" not in p.parts]
    assert geo_files, "dashboard/ must bundle a local Bolivia departments GeoJSON/TopoJSON"
    data = json.loads(geo_files[0].read_text(encoding="utf-8"))
    if data.get("type") == "FeatureCollection":
        features = data.get("features", [])
        assert len(features) == 9, f"Bolivia GeoJSON must have 9 departments, got {len(features)}"
    else:
        # TopoJSON Topology
        objs = data.get("objects", {})
        assert objs, "TopoJSON must contain objects"
        first = next(iter(objs.values()))
        assert len(first.get("geometries", [])) == 9, "Bolivia TopoJSON must have 9 departments"


@pytest.mark.tier1
def test_t1_dashboard_dist_contains_all_five_spanish_routes(dashboard_dist_dir: Path) -> None:
    assert dashboard_dist_dir.is_dir(), f"Missing built {dashboard_dist_dir}"
    for rel in (
        "index.html",
        "publicaciones/index.html",
        "empresas/index.html",
        "territorio/index.html",
        "datos/index.html",
    ):
        page_file = dashboard_dist_dir / rel
        assert page_file.is_file(), f"Missing built route {page_file}"
        html = page_file.read_text(encoding="utf-8")
        assert "<h1" in html and "<main" in html, f"{rel} must contain <main> and <h1>"


# ===========================================================================
# Group F — CI/CD Workflows & Documentation (Features 19–21) [5 tests]
# ===========================================================================


@pytest.mark.tier1
@pytest.mark.ci
def test_t1_workflow_extract_gaceta_semestral_cron_and_runner(repo_root: Path) -> None:
    wf_path = repo_root / ".github" / "workflows" / "extract-gaceta-semestral.yml"
    assert wf_path.is_file(), f"Missing {wf_path}"
    raw = assert_utf8_no_bom_lf(wf_path)
    yaml = require_yaml()
    wf = yaml.safe_load(raw)
    assert isinstance(wf, dict)
    assert "0 6 1 1,7 *" in raw, "Semiannual cron must be `0 6 1 1,7 *` UTC"
    assert "workflow_dispatch" in raw, "Must support workflow_dispatch"
    assert "vars.SEPREC_RUNNER" in raw and "ubuntu-latest" in raw, (
        "Must use `runs-on: ${{ fromJSON(vars.SEPREC_RUNNER || '\"ubuntu-latest\"') }}`"
    )
    assert "30" in raw or "overlap" in raw.lower(), "Must mention 30-day overlap extraction"


@pytest.mark.tier1
@pytest.mark.ci
def test_t1_workflow_deploy_pages_builds_and_copies_knowledge_with_nojekyll(
    repo_root: Path,
) -> None:
    wf_path = repo_root / ".github" / "workflows" / "deploy-pages.yml"
    assert wf_path.is_file(), f"Missing {wf_path}"
    raw = assert_utf8_no_bom_lf(wf_path)
    assert "actions/configure-pages@v5" in raw
    assert "steps.pages.outputs.origin" in raw, "Must pass dynamic SITE_URL from configure-pages"
    assert "github.event.repository.name" in raw, "Must pass dynamic BASE_PATH"
    assert "cp -r knowledge dashboard/dist/knowledge" in raw
    assert ".nojekyll" in raw
    assert "actions/upload-pages-artifact@v3" in raw
    assert "actions/deploy-pages@v4" in raw


@pytest.mark.tier1
@pytest.mark.ci
def test_t1_workflow_validate_runs_strict_checks_and_pytest(repo_root: Path) -> None:
    wf_path = repo_root / ".github" / "workflows" / "validate.yml"
    assert wf_path.is_file(), f"Missing {wf_path}"
    raw = assert_utf8_no_bom_lf(wf_path)
    assert "odkn validate" in raw and "--strict" in raw
    assert "--check-crosswalk" in raw
    assert "schema-index" in raw
    assert "pytest" in raw


@pytest.mark.tier1
@pytest.mark.docs
def test_t1_readme_contains_valid_datos_bo_bundles_yaml_block(repo_root: Path) -> None:
    readme = repo_root / "README.md"
    assert readme.is_file(), "README.md must exist"
    text = assert_utf8_no_bom_lf(readme)
    yaml = require_yaml()
    yaml_blocks = extract_fenced_blocks(text, "yaml")
    assert yaml_blocks, "README.md must include a fenced YAML block for datos-bo/bundles.yaml"
    entry = None
    for _, block in yaml_blocks:
        parsed = yaml.safe_load(block)
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict) and parsed[0].get("id") == "seprec-data":
            entry = parsed[0]
            break
        if isinstance(parsed, dict) and parsed.get("id") == "seprec-data":
            entry = parsed
            break
    assert entry is not None, "README.md YAML block must contain an entry with id: seprec-data"
    for key in ("id", "title", "repo", "sha", "subpath", "status", "max_size_mb", "attributions", "notes"):
        assert key in entry, f"datos-bo/bundles.yaml entry missing required key {key!r}"
    assert entry["subpath"] == "knowledge"
    assert "andres-chirinos/seprec-data" in entry["repo"]


@pytest.mark.tier1
@pytest.mark.docs
def test_t1_readme_documents_backfill_command_and_legacy_gh_pages_notice(
    repo_root: Path,
) -> None:
    text = assert_utf8_no_bom_lf(repo_root / "README.md")
    assert "2017-H1" in text and "gaceta" in text, (
        "README.md must document the full backfill CLI command starting at 2017-H1"
    )
    assert "gh-pages" in text and "GitHub Actions" in text, (
        "README.md must document switching legacy gh-pages Settings -> Pages -> Source to GitHub Actions"
    )
    assert "SEPREC_RUNNER" in text, "README.md must document SEPREC_RUNNER self-hosted fallback"
