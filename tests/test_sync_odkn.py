"""Unit tests for sync_odkn BOM/LF validation and surgical frontmatter hash updates."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from seprec_data.cli import main
from seprec_data.sync_odkn import sync_odkn_bundle


def test_sync_odkn_updates_hashes_preserves_body_and_is_idempotent(tmp_path: Path) -> None:
    data_dir = tmp_path / "data" / "processed"
    knowledge_dir = tmp_path / "knowledge"
    ds_dir = knowledge_dir / "datasets"
    data_dir.mkdir(parents=True)
    ds_dir.mkdir(parents=True)

    csv_bytes = b"id,valor\n1,hola\n"
    (data_dir / "sample.csv").write_bytes(csv_bytes)
    csv_sha = hashlib.sha256(csv_bytes).hexdigest()

    schema_bytes = b'{"name": "sample", "fields": []}\n'
    (ds_dir / "sample.schema.json").write_bytes(schema_bytes)
    schema_sha = hashlib.sha256(schema_bytes).hexdigest()

    md_path = ds_dir / "sample.md"
    md_path.write_text(
        """---
type: Dataset
title: "Sample"
okf_version: "0.3"
x-odkn:
  distributions:
    - format: csv
      ref: "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/sample.csv"
      sha256: "0000"
      byte_size: 0
  contracts:
    - standard: tableschema/2.0
      path: /datasets/sample.schema.json
      sha256: "1111"
---

# Sample Dataset

Body prose with footnote[^src].

[^src]: Official source.
""",
        encoding="utf-8",
    )

    first = sync_odkn_bundle(knowledge_dir, data_dir)
    assert first["status"] == "ok"
    assert first["updated_entries"] == 2
    assert first["updated_files"] == [str(md_path)]

    updated_text = md_path.read_text(encoding="utf-8")
    assert 'okf_version: "0.3"' in updated_text
    assert "Body prose with footnote[^src]." in updated_text
    assert "[^src]: Official source." in updated_text
    assert not md_path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert b"\r" not in md_path.read_bytes()

    fm = yaml.safe_load(updated_text.split("---\n", 2)[1])
    assert fm["x-odkn"]["distributions"][0]["sha256"] == csv_sha
    assert fm["x-odkn"]["distributions"][0]["byte_size"] == len(csv_bytes)
    assert fm["x-odkn"]["contracts"][0]["sha256"] == schema_sha

    second = sync_odkn_bundle(knowledge_dir, data_dir)
    assert second["updated_entries"] == 0
    assert second["updated_files"] == []


def test_sync_odkn_rejects_bom_and_crlf_csvs(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    knowledge_dir = tmp_path / "knowledge"
    data_dir.mkdir()
    knowledge_dir.mkdir()
    (data_dir / "bom.csv").write_bytes(b"\xef\xbb\xbfa,b\n1,2\n")

    with pytest.raises(ValueError, match="BOM"):
        sync_odkn_bundle(knowledge_dir, data_dir)

    runner = CliRunner()
    res = runner.invoke(
        main,
        ["sync-odkn", "--knowledge-dir", str(knowledge_dir), "--data-dir", str(data_dir)],
    )
    assert res.exit_code == 1
    assert "BOM" in res.output

    (data_dir / "bom.csv").write_bytes(b"a,b\r\n1,2\r\n")
    with pytest.raises(ValueError, match="CR"):
        sync_odkn_bundle(knowledge_dir, data_dir)


def test_sync_odkn_graceful_when_knowledge_dir_absent(tmp_path: Path) -> None:
    data_dir = tmp_path / "processed"
    data_dir.mkdir()
    (data_dir / "ok.csv").write_bytes(b"a\n1\n")
    result = sync_odkn_bundle(tmp_path / "missing_knowledge", data_dir)
    assert result["status"] == "knowledge_dir_absent"
    assert result["updated_entries"] == 0


def test_sync_odkn_rejects_path_traversal_in_frontmatter(tmp_path: Path) -> None:
    data_dir = tmp_path / "processed"
    knowledge_dir = tmp_path / "knowledge"
    data_dir.mkdir()
    knowledge_dir.mkdir()
    (knowledge_dir / "evil.md").write_text(
        """---
type: Dataset
x-odkn:
  contracts:
    - standard: tableschema/2.0
      path: /../../etc/passwd
---
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="traversal"):
        sync_odkn_bundle(knowledge_dir, data_dir)


def test_sync_odkn_blocks_symlink_escapes_in_knowledge_data_csv_and_md(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    secret_file = outside / "secret.yaml"
    secret_file.write_text("secret: value\n", encoding="utf-8")
    secret_csv = outside / "secret.csv"
    secret_csv.write_bytes(b"a,b\n1,2\n")
    outside_md = outside / "target.md"
    outside_md_orig = (
        "---\nx-odkn:\n  distributions:\n"
        "    - ref: https://raw.githubusercontent.com/org/repo/main/data/processed/a.csv\n"
        '      sha256: "orig"\n      byte_size: 0\n---\n'
    )
    outside_md.write_text(outside_md_orig, encoding="utf-8")

    # 1. Symlink inside knowledge/ pointing outside
    k1 = tmp_path / "k1"
    d1 = tmp_path / "d1"
    (k1 / "datasets").mkdir(parents=True)
    d1.mkdir()
    (k1 / "datasets" / "sym.yaml").symlink_to(secret_file)
    (k1 / "sym_k.md").write_text(
        '---\nx-odkn:\n  contracts:\n    - path: /datasets/sym.yaml\n      sha256: "old"\n---\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="symlink|traversal"):
        sync_odkn_bundle(k1, d1)

    # 2. Symlinked directory inside knowledge/ pointing outside
    k2 = tmp_path / "k2"
    d2 = tmp_path / "d2"
    k2.mkdir()
    d2.mkdir()
    (k2 / "ext").symlink_to(outside)
    (k2 / "sym_dir.md").write_text(
        '---\nx-odkn:\n  contracts:\n    - path: /ext/secret.yaml\n      sha256: "old"\n---\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="symlink|traversal"):
        sync_odkn_bundle(k2, d2)

    # 3. Symlink CSV inside data_dir pointing outside
    k3 = tmp_path / "k3"
    d3 = tmp_path / "d3"
    k3.mkdir()
    d3.mkdir()
    (d3 / "sym_secret.csv").symlink_to(secret_csv)
    with pytest.raises(ValueError, match="symlink|traversal"):
        sync_odkn_bundle(k3, d3)

    # 4. Symlinked .md inside knowledge_dir pointing outside must NOT be read or overwritten
    k4 = tmp_path / "k4"
    d4 = tmp_path / "d4"
    k4.mkdir()
    d4.mkdir()
    (d4 / "a.csv").write_bytes(b"a\n1\n")
    link_md = k4 / "escape.md"
    link_md.symlink_to(outside_md)
    with pytest.raises(ValueError, match="symlink|traversal"):
        sync_odkn_bundle(k4, d4)
    assert link_md.is_symlink()
    assert outside_md.read_text(encoding="utf-8") == outside_md_orig

    # 5. Non-CSV symlink inside data_dir pointing outside (exercises _resolve_target_file directly)
    secret_pq = outside / "secret.parquet"
    secret_pq.write_bytes(b"PAR1fake")
    k5 = tmp_path / "k5"
    d5 = tmp_path / "d5"
    k5.mkdir()
    d5.mkdir()
    (d5 / "sym.parquet").symlink_to(secret_pq)
    (k5 / "sym_pq.md").write_text(
        "---\nx-odkn:\n  distributions:\n"
        "    - ref: https://raw.githubusercontent.com/org/repo/main/data/processed/sym.parquet\n"
        '      sha256: "old"\n      byte_size: 0\n---\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="symlink|traversal"):
        sync_odkn_bundle(k5, d5)


def test_sync_odkn_handles_valid_yaml_idioms_without_duplicate_keys(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    kdir = tmp_path / "knowledge"
    data_dir.mkdir()
    kdir.mkdir()
    csv_bytes = b"id,v\n1,ok\n"
    (data_dir / "a.csv").write_bytes(csv_bytes)
    digest = hashlib.sha256(csv_bytes).hexdigest()
    ref = "https://raw.githubusercontent.com/org/repo/main/data/processed/a.csv"

    cases = {
        "zero_indent.md": (
            f"---\nx-odkn:\n  distributions:\n  - format: csv\n    ref: {ref}\n"
            '    sha256: "stale"\n    byte_size: 1\n---\nBody\n'
        ),
        "comment_and_blank.md": (
            f"---\nx-odkn: # extension\n  distributions: # list\n    - format: csv\n"
            f"      # keep comment\n\n      ref: {ref}\n"
            '      sha256: "stale"\n      byte_size: 1\n---\nBody\n'
        ),
        "quoted_keys.md": (
            f'---\nx-odkn:\n  distributions:\n    - format: csv\n      ref: {ref}\n'
            '      "sha256": "stale"\n      "byte_size": 1\n---\nBody\n'
        ),
        "single_quoted_keys.md": (
            f"---\nx-odkn:\n  distributions:\n    - format: csv\n      ref: {ref}\n"
            "      'sha256': 'stale'\n      'byte_size': 1\n---\nBody\n"
        ),
        "eof_no_newline.md": (
            f"---\nx-odkn:\n  distributions:\n    - format: csv\n      ref: {ref}\n"
            '      sha256: "stale"\n      byte_size: 1\n---'
        ),
        "flow_item.md": (
            f"---\nx-odkn:\n  distributions:\n    - {{format: csv, ref: {ref}, sha256: 'stale', byte_size: 1}}\n---\nBody\n"
        ),
        "flow_list.md": (
            f"---\nx-odkn:\n  distributions: [{{format: csv, ref: {ref}, sha256: 'stale', byte_size: 1}}]\n---\nBody\n"
        ),
    }

    for name, text in cases.items():
        (kdir / name).write_text(text, encoding="utf-8")

    first = sync_odkn_bundle(kdir, data_dir)
    assert first["updated_entries"] == len(cases)

    for name in cases:
        content = (kdir / name).read_text(encoding="utf-8")
        assert content.count(digest) == 1, f"{name} missing or duplicated sha256: {content}"
        assert "stale" not in content, f"{name} still has stale value: {content}"
        if name == "eof_no_newline.md":
            assert content.endswith("---")
        if name == "comment_and_blank.md":
            assert "# keep comment" in content
            assert "# extension" in content

    second = sync_odkn_bundle(kdir, data_dir)
    assert second["updated_entries"] == 0
    assert second["updated_files"] == []


def test_sync_odkn_rejects_multiline_flow_list_without_modifying_file(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    kdir = tmp_path / "knowledge"
    data_dir.mkdir()
    kdir.mkdir()
    (data_dir / "a.csv").write_bytes(b"id\n1\n")
    ref = "https://raw.githubusercontent.com/org/repo/main/data/processed/a.csv"
    md_path = kdir / "multiline_flow.md"
    orig = f"---\nx-odkn:\n  distributions: [\n    {{format: csv, ref: {ref}, sha256: 'old', byte_size: 0}}\n  ]\n---\n"
    md_path.write_text(orig, encoding="utf-8")

    with pytest.raises(ValueError, match="multi-line flow-style"):
        sync_odkn_bundle(kdir, data_dir)
    assert md_path.read_text(encoding="utf-8") == orig


def test_sync_odkn_rejects_duplicate_input_keys_even_when_noop(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    csv_bytes = b"a\n1\n"
    (data_dir / "a.csv").write_bytes(csv_bytes)
    digest = hashlib.sha256(csv_bytes).hexdigest()
    size = len(csv_bytes)
    ref = "https://raw.githubusercontent.com/org/repo/main/data/processed/a.csv"

    dup_cases = {
        "dup_sha.md": (
            f"---\nx-odkn:\n  distributions:\n    - ref: {ref}\n"
            f'      sha256: "stale"\n      sha256: "{digest}"\n      byte_size: {size}\n---\n'
        ),
        "dup_top.md": (
            f"---\ntitle: First\ntitle: Second\nx-odkn:\n  distributions:\n    - ref: {ref}\n"
            f'      sha256: "{digest}"\n      byte_size: {size}\n---\n'
        ),
        "dup_xodkn.md": (
            f"---\nx-odkn:\n  distributions:\n    - ref: {ref}\n"
            '      sha256: "stale"\n      byte_size: 0\nx-odkn: {}\n---\n'
        ),
        "dup_distributions.md": (
            f"---\nx-odkn:\n  distributions:\n    - ref: {ref}\n"
            '      sha256: "stale"\n      byte_size: 0\n'
            f"  distributions:\n    - ref: {ref}\n"
            f'      sha256: "{digest}"\n      byte_size: {size}\n---\n'
        ),
        "dup_flow.md": (
            f"---\nx-odkn:\n  distributions: [{{ref: {ref}, sha256: 'stale', sha256: '{digest}', byte_size: {size}}}]\n---\n"
        ),
    }
    runner = CliRunner()
    for name, text in dup_cases.items():
        kdir = tmp_path / name.replace(".md", "")
        kdir.mkdir()
        md_path = kdir / name
        md_path.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="Duplicate YAML mapping key"):
            sync_odkn_bundle(kdir, data_dir)
        res = runner.invoke(
            main,
            ["sync-odkn", "--knowledge-dir", str(kdir), "--data-dir", str(data_dir)],
        )
        assert res.exit_code == 1
        assert "Duplicate YAML mapping key" in res.output
        assert "Traceback" not in res.output
        assert md_path.read_text(encoding="utf-8") == text


def test_sync_odkn_cli_catches_yaml_error_and_runtime_error(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "data"
    kdir = tmp_path / "k_bad_yaml"
    data_dir.mkdir()
    kdir.mkdir()
    (kdir / "broken.md").write_text("---\ntitle: [unterminated\n---\n", encoding="utf-8")

    runner = CliRunner()
    res_yaml = runner.invoke(
        main,
        ["sync-odkn", "--knowledge-dir", str(kdir), "--data-dir", str(data_dir)],
    )
    assert res_yaml.exit_code == 1
    assert res_yaml.output.strip() != ""
    assert "Traceback" not in res_yaml.output

    def _boom(_kdir: Path, _ddir: Path) -> dict:
        raise RuntimeError("Symlink loop detected")

    monkeypatch.setattr("seprec_data.cli.sync_odkn_bundle", _boom)
    res_rt = runner.invoke(
        main,
        ["sync-odkn", "--knowledge-dir", str(kdir), "--data-dir", str(data_dir)],
    )
    assert res_rt.exit_code == 1
    assert "Symlink loop detected" in res_rt.output
    assert "Traceback" not in res_rt.output


