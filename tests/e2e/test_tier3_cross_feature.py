"""Tier 3 — Cross-feature pairwise integration tests (11 tests).

Exercises real interactions across modules:
- DuckDB computations <-> data/processed/ <-> crosswalks/ <-> classifications/
- knowledge/datasets/*.md hashes <-> actual data/processed/* bytes
- odkn validate --check-crosswalk --strict --json & odkn schema-index --check
- .odkn/access/services/*.access.json <-> services/*.md frontmatter & OpenAPI sha256
- scripts/sync_dashboard_data.py read-only invariant
- cp -r knowledge <tmp>/knowledge dotfile preservation (deploy-pages.yml parity)
- sync-odkn idempotency
- CLI transient 5xx retry + Origin header verification
- Crosswalk rule_ref & TLP compatibility
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from _helpers import (
    RAW_GITHUB_PREFIX,
    MockSeprecState,
    assert_utf8_no_bom_lf,
    extract_fenced_blocks,
    make_base_url_args_and_env,
    read_csv_rows,
    read_frontmatter,
    require_duckdb,
    resolve_odkn_command,
    run_cli,
    sha256_file,
)


def _localize_sql_paths(sql: str, repo_root: Path, knowledge_dir: Path, data_dir: Path) -> str:
    """Rewrite repo/raw-GitHub CSV paths inside computation SQL to local disk paths."""
    localized = sql.replace(RAW_GITHUB_PREFIX, str(data_dir.resolve()) + "/")
    localized = localized.replace(
        "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/knowledge/",
        str(knowledge_dir.resolve()) + "/",
    )
    # Replace relative `data/processed/...` and `knowledge/...` paths
    localized = re.sub(
        r"(?<=['\"])data/processed/",
        str(data_dir.resolve()) + "/",
        localized,
    )
    localized = re.sub(
        r"(?<=['\"])knowledge/",
        str(knowledge_dir.resolve()) + "/",
        localized,
    )
    localized = re.sub(
        r"(?<=['\"])(?:\.\./)+data/processed/",
        str(data_dir.resolve()) + "/",
        localized,
    )
    localized = re.sub(
        r"(?<=['\"])(?:\.\./)+knowledge/",
        str(knowledge_dir.resolve()) + "/",
        localized,
    )
    for subdir in ("crosswalks", "classifications", "datasets"):
        localized = re.sub(
            rf"(?<=['\"])(?:\.\./)?{subdir}/",
            str((knowledge_dir / subdir).resolve()) + "/",
            localized,
        )
    return localized


def _bind_sql_params(sql: str, fm: dict[str, Any]) -> str:
    """Replace named parameter placeholders with safe defaults from frontmatter."""
    out = sql
    params = fm.get("parameters") or []
    for p in params:
        if not isinstance(p, dict) or not p.get("name"):
            continue
        name = str(p["name"])
        default = p.get("default")
        if default is None:
            ptype = str(p.get("type", "string")).lower()
            if "date" in ptype:
                default = "2017-01-01" if "start" in name.lower() or "from" in name.lower() else "2026-12-31"
            elif "int" in ptype or "num" in ptype:
                default = "0"
            elif "semester" in name.lower():
                default = "2017-H1" if "from" in name.lower() or "start" in name.lower() else "2026-H2"
            else:
                default = ""
        replacement = f"'{default}'" if not re.fullmatch(r"\d+(?:\.\d+)?", str(default)) else str(default)
        out = out.replace(f"{{{{{name}}}}}", str(default))
        out = re.sub(rf"\${re.escape(name)}\b", replacement, out)
        out = re.sub(rf"(?<!:):{re.escape(name)}\b", replacement, out)
    return out


def _snapshot_tree_hashes(root: Path) -> dict[str, str]:
    snap: dict[str, str] = {}
    if not root.is_dir():
        return snap
    for p in sorted(root.rglob("*")):
        if p.is_file():
            snap[str(p.relative_to(root))] = sha256_file(p)
    return snap


@pytest.mark.tier3
@pytest.mark.odkn
@pytest.mark.data
def test_t3_all_three_duckdb_computations_execute_cleanly_with_all_varchar(
    repo_root: Path, knowledge_dir: Path, processed_dir: Path
) -> None:
    duckdb = require_duckdb()
    comp_dir = knowledge_dir / "computations"
    comp_mds = [p for p in sorted(comp_dir.glob("*.md")) if p.name not in {"index.md", "README.md"}]
    assert len(comp_mds) == 3, f"Expected 3 computations, got {len(comp_mds)}"
    con = duckdb.connect(database=":memory:")
    try:
        for md in comp_mds:
            fm, body = read_frontmatter(md)
            assert fm is not None
            blocks = extract_fenced_blocks(body, "sql")
            assert len(blocks) == 1, f"{md.name} must have exactly 1 ```sql block"
            sql = _bind_sql_params(_localize_sql_paths(blocks[0][1], repo_root, knowledge_dir, processed_dir), fm)
            try:
                cur = con.execute(sql)
                cols = [d[0] for d in cur.description or []]
                _ = cur.fetchall()
            except duckdb.Error as exc:
                pytest.fail(f"DuckDB computation {md.name} failed to execute:\n{exc}\nSQL:\n{sql}")
            assert cols, f"DuckDB computation {md.name} returned no columns"
    finally:
        con.close()


@pytest.mark.tier3
@pytest.mark.odkn
@pytest.mark.data
def test_t3_duckdb_crosswalk_computation_preserves_unmapped_1_to_0_rows(
    repo_root: Path, knowledge_dir: Path, processed_dir: Path, tmp_path: Path
) -> None:
    """Inject an unmapped SEPREC dept code '999' and prove LEFT JOIN retains it (1:0)."""
    duckdb = require_duckdb()
    tmp_data = tmp_path / "data_processed"
    shutil.copytree(processed_dir, tmp_data)
    emp_csv = tmp_data / "seprec_empresas_resumen.csv"
    assert emp_csv.is_file(), f"Missing {emp_csv}"
    header, rows = read_csv_rows(emp_csv)
    assert rows, "Need at least one row in seprec_empresas_resumen.csv"

    # Build a synthetic unmapped row cloning the real schema (strictly in tmp_path)
    unmapped = {k: "" for k in header}
    for key in header:
        low = key.lower()
        if low == "id":
            unmapped[key] = "UNMAPPED_999"
        elif low == "matricula":
            unmapped[key] = "9999999999"
        elif low == "matricula_anterior":
            unmapped[key] = "00000999"
        elif low == "razon_social":
            unmapped[key] = "EMPRESA SIN MAPEO 1-0"
        elif "departamento" in low and ("id" in low or "cod" in low):
            unmapped[key] = "999"
        elif "departamento" in low:
            unmapped[key] = "NO REGISTRADO"
        elif low == "estado":
            unmapped[key] = "ACTIVO"
    import csv

    with emp_csv.open("a", encoding="utf-8", newline="\n") as fh:
        writer = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
        writer.writerow(unmapped)

    # Also add matching publication (tests Empresa->INE-DPA 1:0 unmapped dept '999')
    # and a Gaceta-only publication (tests Gaceta->Empresas 1:0 LEFT JOIN preservation).
    pub_csv = tmp_data / "gaceta_publicaciones.csv"
    assert pub_csv.is_file(), f"Missing {pub_csv}"
    pub_header, pub_rows = read_csv_rows(pub_csv)
    assert pub_rows, "Need at least one row in gaceta_publicaciones.csv"

    def _pub_row(pub_id: str, matricula: str, razon: str) -> dict[str, str]:
        row = {k: "" for k in pub_header}
        for key in pub_header:
            low = key.lower()
            if low == "id":
                row[key] = pub_id
            elif low == "semestre":
                row[key] = "2026-H2"
            elif low == "matricula":
                row[key] = matricula
            elif low == "razon_social":
                row[key] = razon
            elif low == "fecha_publicacion":
                row[key] = "2026-12-01T00:00:00.000Z"
            elif low == "fecha_publicacion_formato":
                row[key] = "2026/12/01"
        return row

    with pub_csv.open("a", encoding="utf-8", newline="\n") as fh:
        writer = csv.DictWriter(fh, fieldnames=pub_header, lineterminator="\n")
        writer.writerow(_pub_row("999001", "9999999999", "EMPRESA SIN MAPEO 1-0"))
        writer.writerow(_pub_row("999002", "8888888888", "PUBLICACION SOLO GACETA 1-0"))

    # Find the longitudinal Gaceta x Empresas computation joining crosswalk
    comp_mds = [
        p for p in sorted((knowledge_dir / "computations").glob("*.md"))
        if p.name not in {"index.md", "README.md"}
    ]
    join_comp = None
    for md in comp_mds:
        fm, body = read_frontmatter(md)
        if (
            ("departamentos_seprec_a_ine_dpa" in body or "LEFT JOIN" in body.upper())
            and "seprec_empresas_resumen" in body
            and "gaceta" in body.lower()
        ):
            join_comp = (md, fm or {}, body)
            break
    assert join_comp is not None, (
        "Could not locate longitudinal Gaceta x Empresas computation referencing crosswalk"
    )
    md, fm, body = join_comp
    sql_raw = extract_fenced_blocks(body, "sql")[0][1]
    sql = _bind_sql_params(_localize_sql_paths(sql_raw, repo_root, knowledge_dir, tmp_data), fm)

    con = duckdb.connect(database=":memory:")
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description or []]
        result_rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        by_pub = {str(r.get("publicacion_id")): r for r in result_rows}
        assert "999001" in by_pub, f"{md.name} dropped publication joined to unmapped dept '999'!"
        assert by_pub["999001"].get("empresa_id") == "UNMAPPED_999"
        assert by_pub["999001"].get("ine_dpa_codigo") == "SIN_DEPARTAMENTO"
        assert "999002" in by_pub, f"{md.name} dropped Gaceta-only 1:0 publication!"
        assert by_pub["999002"].get("estado_cruce") == "SOLO_GACETA_1_0"
    finally:
        con.close()


@pytest.mark.tier3
@pytest.mark.odkn
@pytest.mark.data
def test_t3_dataset_sha256_and_byte_size_match_actual_data_processed_bytes(
    knowledge_dir: Path, processed_dir: Path
) -> None:
    checked = 0
    for md in sorted((knowledge_dir / "datasets").glob("*.md")):
        if md.name in {"index.md", "README.md"}:
            continue
        fm, _ = read_frontmatter(md)
        if not fm:
            continue
        for dist in (fm.get("x-odkn") or {}).get("distributions") or []:
            ref = str(dist.get("ref", ""))
            if not ref.startswith(RAW_GITHUB_PREFIX):
                continue
            rel_name = ref[len(RAW_GITHUB_PREFIX) :]
            local_file = processed_dir / rel_name
            assert local_file.is_file(), (
                f"{md.name} references missing data/processed file: {local_file}"
            )
            assert dist.get("sha256") == sha256_file(local_file), (
                f"SHA-256 mismatch for {rel_name} declared in {md.name}"
            )
            assert dist.get("byte_size") == local_file.stat().st_size, (
                f"byte_size mismatch for {rel_name} declared in {md.name}"
            )
            checked += 1
    assert checked >= 2, f"Expected >= 2 verified external distributions, checked {checked}"


@pytest.mark.tier3
@pytest.mark.odkn
def test_t3_odkn_validate_strict_check_crosswalk_returns_empty_json_array(
    repo_root: Path, knowledge_dir: Path
) -> None:
    odkn = resolve_odkn_command(repo_root)
    res = subprocess.run(
        [*odkn, "validate", "--check-crosswalk", "--strict", "--json", str(knowledge_dir)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert res.returncode == 0, (
        f"odkn validate --check-crosswalk --strict --json failed (exit {res.returncode}):\n"
        f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    )
    parsed = json.loads(res.stdout)
    assert parsed == [], f"Expected empty JSON array [], got:\n{json.dumps(parsed, indent=2)}"


@pytest.mark.tier3
@pytest.mark.odkn
def test_t3_odkn_schema_index_check_exits_zero(repo_root: Path, knowledge_dir: Path) -> None:
    odkn = resolve_odkn_command(repo_root)
    res = subprocess.run(
        [*odkn, "schema-index", "--check", str(knowledge_dir)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert res.returncode == 0, (
        f"odkn schema-index --check failed (exit {res.returncode}):\n"
        f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    )


@pytest.mark.tier3
@pytest.mark.odkn
def test_t3_service_access_contract_refs_match_concept_frontmatter_contracts_and_sha256(
    knowledge_dir: Path,
) -> None:
    for svc_name in ("gaceta-comercio-api", "seprec-empresas-api"):
        access_path = knowledge_dir / ".odkn" / "access" / "services" / f"{svc_name}.access.json"
        md_path = knowledge_dir / "services" / f"{svc_name}.md"
        access_doc = json.loads(assert_utf8_no_bom_lf(access_path))
        fm, _ = read_frontmatter(md_path)
        assert fm is not None
        contracts = (fm.get("x-odkn") or {}).get("contracts") or []
        assert contracts, f"{md_path.name} must declare x-odkn.contracts[]"
        contract_map = {}
        for c in contracts:
            cpath = str(c.get("path", "")).lstrip("/")
            assert cpath, f"{md_path.name}: contract missing path"
            actual = knowledge_dir / cpath
            assert actual.is_file(), f"Missing contract file {actual}"
            assert c.get("sha256") == sha256_file(actual), (
                f"Contract sha256 mismatch for {cpath} in {md_path.name}"
            )
            contract_map[cpath] = actual
        for res in access_doc.get("resources", []):
            cref = res.get("contract_ref")
            if cref:
                assert cref in contract_map, (
                    f"{access_path.name}: contract_ref {cref!r} not in {md_path.name} x-odkn.contracts[]"
                )


@pytest.mark.tier3
@pytest.mark.data
def test_t3_sync_dashboard_data_is_strictly_read_only_on_knowledge_and_data_processed(
    repo_root: Path, knowledge_dir: Path, processed_dir: Path
) -> None:
    script = repo_root / "scripts" / "sync_dashboard_data.py"
    assert script.is_file(), f"Missing {script}"
    before_k = _snapshot_tree_hashes(knowledge_dir)
    before_d = _snapshot_tree_hashes(processed_dir)

    venv_py = repo_root / ".venv" / "bin" / "python"
    py_exe = str(venv_py) if venv_py.is_file() else "python3"
    res = subprocess.run(
        [py_exe, str(script)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert res.returncode == 0, f"sync_dashboard_data.py failed:\n{res.stderr}\n{res.stdout}"
    after_k = _snapshot_tree_hashes(knowledge_dir)
    after_d = _snapshot_tree_hashes(processed_dir)
    assert before_k == after_k, "sync_dashboard_data.py mutated knowledge/!"
    assert before_d == after_d, "sync_dashboard_data.py mutated data/processed/!"
    pub_data = repo_root / "dashboard" / "public" / "data"
    assert pub_data.is_dir() and any(pub_data.iterdir()), (
        "sync_dashboard_data.py produced no files in dashboard/public/data/"
    )


@pytest.mark.tier3
@pytest.mark.odkn
@pytest.mark.ci
def test_t3_cp_r_knowledge_preserves_odkn_hidden_dir_and_passes_odkn_validate(
    repo_root: Path, knowledge_dir: Path, tmp_path: Path
) -> None:
    dest = tmp_path / "dist_knowledge"
    subprocess.run(["cp", "-r", str(knowledge_dir), str(dest)], check=True)
    assert (dest / ".odkn" / "access" / "services" / "gaceta-comercio-api.access.json").is_file()
    assert (dest / ".odkn" / "policy").is_dir()
    odkn = resolve_odkn_command(repo_root)
    res = subprocess.run(
        [*odkn, "validate", "--check-crosswalk", "--strict", "--json", str(dest)],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert res.returncode == 0 and json.loads(res.stdout) == [], (
        f"Copied knowledge bundle failed validation:\n{res.stdout}\n{res.stderr}"
    )


@pytest.mark.tier3
@pytest.mark.cli
@pytest.mark.odkn
def test_t3_sync_odkn_idempotent_on_copied_bundle(
    repo_root: Path, knowledge_dir: Path, processed_dir: Path, tmp_path: Path
) -> None:
    tmp_k = tmp_path / "knowledge"
    tmp_d = tmp_path / "processed"
    shutil.copytree(knowledge_dir, tmp_k)
    shutil.copytree(processed_dir, tmp_d)

    r1 = run_cli(repo_root, ["sync-odkn", "--knowledge-dir", str(tmp_k), "--data-dir", str(tmp_d)])
    assert r1.returncode == 0, f"First sync-odkn failed: {r1.stderr}\n{r1.stdout}"
    snap1 = _snapshot_tree_hashes(tmp_k)

    r2 = run_cli(repo_root, ["sync-odkn", "--knowledge-dir", str(tmp_k), "--data-dir", str(tmp_d)])
    assert r2.returncode == 0, f"Second sync-odkn failed: {r2.stderr}\n{r2.stdout}"
    snap2 = _snapshot_tree_hashes(tmp_k)
    assert snap1 == snap2, "sync-odkn is not idempotent across consecutive runs!"


@pytest.mark.tier3
@pytest.mark.cli
def test_t3_cli_gaceta_transient_5xx_retries_and_succeeds_with_origin_header(
    repo_root: Path,
    tmp_path: Path,
    mock_seprec: tuple[MockSeprecState, str],
) -> None:
    state, base_url = mock_seprec
    state.reset("503_once_then_200")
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
            str(tmp_path / "out_503"),
            "--checkpoint",
            str(tmp_path / "cp_503.json"),
            *extra_args,
        ],
        env=extra_env,
    )
    assert res.returncode == 0, f"Expected retry recovery on transient 503: {res.stderr}\n{res.stdout}"
    reqs = state.snapshot_requests()
    assert len(reqs) >= 2, "Expected retry after initial HTTP 503"
    for req in reqs:
        assert req.headers.get("origin") == "https://gacetadecomercio.gob.bo", (
            f"Missing required Origin header on {req.method} {req.path}: {req.headers}"
        )


@pytest.mark.tier3
@pytest.mark.odkn
def test_t3_crosswalk_rule_ref_and_policy_tlp_compatibility(knowledge_dir: Path) -> None:
    cw_csv = knowledge_dir / "crosswalks" / "departamentos_seprec_a_ine_dpa.csv"
    header, rows = read_csv_rows(cw_csv)
    if "rule_ref" in header:
        for row in rows:
            rr = row.get("rule_ref", "").strip()
            if rr:
                assert rr.startswith("/") and rr.endswith(".md") and ".." not in rr
                target = knowledge_dir / rr.lstrip("/")
                assert target.is_file(), f"Crosswalk rule_ref target missing: {target}"
                rfm, _ = read_frontmatter(target)
                assert rfm is not None and "TLP:CLEAR" in (rfm.get("tags") or [])
    cw_fm, _ = read_frontmatter(
        knowledge_dir / "crosswalks" / "departamentos_seprec_a_ine_dpa.md"
    )
    assert cw_fm is not None and "TLP:CLEAR" in (cw_fm.get("tags") or [])
