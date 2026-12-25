"""Validate UTF-8 no-BOM LF CSVs and synchronize sha256/byte_size into ODKN frontmatter."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from seprec_data.transform import assert_no_bom_and_lf, atomic_write_bytes, sha256_file

_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---(?:\n|\Z)", re.DOTALL)
_PROCESSED_REF_RE = re.compile(r"/data/processed/([^/?#\s]+)$")
_LIST_ITEM_RE = re.compile(r"^(\s*)-\s+(.*)$")
_FIELD_RE = re.compile(
    r"""^(\s*)(?:"([A-Za-z0-9_-]+)"|'([A-Za-z0-9_-]+)'|([A-Za-z0-9_-]+)):\s*(.*)$"""
)
_FIRST_KEY_RE = re.compile(
    r"""^(?:"([A-Za-z0-9_-]+)"|'([A-Za-z0-9_-]+)'|([A-Za-z0-9_-]+)):\s*(.*)$"""
)
_X_ODKN_HEADER_RE = re.compile(r"^x-odkn:(?:\s+#.*)?\s*$")
_SECTION_HEADER_RE = re.compile(r"^(distributions|contracts|metadata):(?:\s+#.*)?\s*$")
_FLOW_SECTION_RE = re.compile(r"^(\s*)(distributions|contracts|metadata):\s*(\[.*\])\s*(#.*)?$")
_FLOW_SECTION_PREFIX_RE = re.compile(r"^(distributions|contracts|metadata):\s*\[")


class _StrictSafeLoader(yaml.SafeLoader):
    """PyYAML SafeLoader that rejects duplicate mapping keys."""


def _construct_mapping_no_dup(
    loader: yaml.SafeLoader,
    node: yaml.MappingNode,
    deep: bool = False,
) -> dict[Any, Any]:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise ValueError(f"Duplicate YAML mapping key detected: {key!r}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_StrictSafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping_no_dup,
)


class _DoubleQuotedStr(str):
    """String marker serialized with double quotes in YAML flow output."""


class _FlowSafeDumper(yaml.SafeDumper):
    """PyYAML SafeDumper that keeps sha256 strings double-quoted."""


def _represent_double_quoted(dumper: yaml.SafeDumper, data: _DoubleQuotedStr) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:str", str(data), style='"')


_FlowSafeDumper.add_representer(_DoubleQuotedStr, _represent_double_quoted)


def _ensure_within_root(path: Path, root: Path, *, label: str) -> Path:
    resolved_root = root.resolve()
    candidate = path.resolve()
    if not candidate.is_relative_to(resolved_root):
        raise ValueError(f"Refusing path traversal / symlink outside {label}: {path}")
    return candidate


def _extract_matched_key(match: re.Match[str], start_group: int) -> tuple[str, str]:
    """Return (plain_key_name, original_key_token_with_quotes)."""
    dq, sq, plain = match.group(start_group), match.group(start_group + 1), match.group(start_group + 2)
    if dq is not None:
        return dq, f'"{dq}"'
    if sq is not None:
        return sq, f"'{sq}'"
    return plain, plain


def _format_scalar_value(key: str, raw_val: str) -> Any:
    if key == "sha256":
        stripped = raw_val.strip()
        if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in ('"', "'"):
            stripped = stripped[1:-1]
        return _DoubleQuotedStr(stripped)
    return yaml.safe_load(raw_val)


def _dump_flow_value(value: Any) -> str:
    return yaml.dump(
        value,
        Dumper=_FlowSafeDumper,
        sort_keys=False,
        default_flow_style=True,
        width=10000,
        allow_unicode=True,
    ).strip()


def validate_csv_encoding(directories: Sequence[Path]) -> list[Path]:
    """Assert every *.csv file across existing directories is UTF-8 without BOM and LF-only."""
    checked: list[Path] = []
    errors: list[str] = []
    for directory in directories:
        base = Path(directory)
        if not base.exists():
            continue
        base_root = base.resolve()
        for csv_path in sorted(base.rglob("*.csv")):
            if csv_path.is_symlink():
                _ensure_within_root(csv_path, base_root, label=str(base))
            if not csv_path.is_file():
                continue
            resolved_csv = _ensure_within_root(csv_path, base_root, label=str(base))
            checked.append(csv_path)
            try:
                assert_no_bom_and_lf(resolved_csv)
            except ValueError as exc:
                errors.append(str(exc))
    if errors:
        raise ValueError("CSV encoding validation failed:\n" + "\n".join(errors))
    return checked


def _resolve_target_file(
    entry: dict[str, Any],
    *,
    section: str,
    knowledge_dir: Path,
    data_dir: Path,
) -> tuple[Path | None, bool]:
    """Return (local_file_path, update_byte_size) for an x-odkn distribution/contract/metadata entry."""
    kroot = knowledge_dir.resolve()
    droot = data_dir.resolve()

    local_path = entry.get("path")
    if isinstance(local_path, str) and local_path.startswith("/"):
        rel = local_path.lstrip("/")
        if ".." in Path(rel).parts or "\\" in rel:
            raise ValueError(f"Refusing path traversal in frontmatter path: {local_path!r}")
        candidate = (knowledge_dir / rel).resolve()
        if not candidate.is_relative_to(kroot):
            raise ValueError(f"Refusing path traversal / symlink outside knowledge_dir: {local_path!r}")
        if candidate.is_file():
            return candidate, section == "distributions"
        return None, False

    ref = entry.get("ref")
    if section == "distributions" and isinstance(ref, str):
        match = _PROCESSED_REF_RE.search(ref)
        if match:
            filename = match.group(1)
            if ".." in filename or "/" in filename or "\\" in filename:
                raise ValueError(f"Invalid processed filename in ref: {ref!r}")
            candidate = (data_dir / filename).resolve()
            if not candidate.is_relative_to(droot):
                raise ValueError(f"Refusing path traversal / symlink outside data_dir: {ref!r}")
            if candidate.is_file():
                return candidate, True
    return None, False


def _apply_updates_to_dict(item_dict: dict[str, Any], updates: dict[str, str]) -> dict[str, Any]:
    updated = dict(item_dict)
    for k, raw_val in updates.items():
        updated[k] = _format_scalar_value(k, raw_val)
    return updated


def _update_entry_lines(
    block_lines: list[str],
    updates: dict[str, str],
) -> list[str]:
    """Update or insert scalar keys inside a single YAML sequence-item block."""
    if not block_lines:
        return block_lines

    first_match = _LIST_ITEM_RE.match(block_lines[0])
    if not first_match:
        return block_lines
    item_indent = first_match.group(1)
    after_dash = first_match.group(2)

    if after_dash.lstrip().startswith("{"):
        parsed = yaml.load("\n".join(block_lines), Loader=_StrictSafeLoader)
        if not (isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict)):
            raise ValueError(f"Unsupported flow-style YAML sequence item: {block_lines[0]!r}")
        updated_dict = _apply_updates_to_dict(parsed[0], updates)
        return [f"{item_indent}- {_dump_flow_value(updated_dict)}"]

    prefix_len = len(block_lines[0]) - len(after_dash)
    field_indent = " " * prefix_len

    new_lines = list(block_lines)
    seen: set[str] = set()

    for idx, line in enumerate(new_lines):
        if idx == 0:
            key_match = _FIRST_KEY_RE.match(after_dash)
            if key_match:
                k, key_token = _extract_matched_key(key_match, 1)
                if k in updates:
                    new_lines[idx] = f"{item_indent}- {key_token}: {updates[k]}"
                    seen.add(k)
            continue
        f_match = _FIELD_RE.match(line)
        if f_match and f_match.group(1) == field_indent:
            k, key_token = _extract_matched_key(f_match, 2)
            if k in updates:
                new_lines[idx] = f"{field_indent}{key_token}: {updates[k]}"
                seen.add(k)

    for k, v in updates.items():
        if k not in seen:
            new_lines.append(f"{field_indent}{k}: {v}")
    return new_lines


def _patch_flow_section_line(
    line: str,
    section: str,
    target_updates: dict[tuple[str, str], dict[str, str]],
    md_path: Path,
) -> str:
    match = _FLOW_SECTION_RE.match(line)
    if not match:
        raise ValueError(
            f"Unsupported multi-line flow-style YAML sequence in x-odkn.{section} of {md_path}; use block style"
        )
    indent_str, section_name, list_text, comment = (
        match.group(1),
        match.group(2),
        match.group(3),
        match.group(4),
    )
    items = yaml.load(list_text, Loader=_StrictSafeLoader)
    if not isinstance(items, list):
        raise TypeError(f"Expected YAML list for x-odkn.{section_name} in {md_path}")
    patched_items: list[Any] = []
    for item in items:
        if isinstance(item, dict):
            matched_updates: dict[str, str] | None = None
            if isinstance(item.get("path"), str):
                matched_updates = target_updates.get((section_name, item["path"]))
            if matched_updates is None and isinstance(item.get("ref"), str):
                matched_updates = target_updates.get((section_name, item["ref"]))
            if matched_updates is not None:
                item = _apply_updates_to_dict(item, matched_updates)
        patched_items.append(item)
    suffix = f" {comment}" if comment else ""
    return f"{indent_str}{section_name}: {_dump_flow_value(patched_items)}{suffix}"


def _patch_frontmatter_sections(
    fm_text: str,
    target_updates: dict[tuple[str, str], dict[str, str]],
    *,
    md_path: Path,
) -> str:
    """Surgically patch x-odkn.{distributions,contracts,metadata} items preserving formatting."""
    lines = fm_text.split("\n")
    in_x_odkn = False
    x_odkn_indent = -1
    current_section: str | None = None
    section_indent = -1

    result: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))

        if stripped == "" or stripped.startswith("#"):
            result.append(line)
            i += 1
            continue

        if indent == 0:
            in_x_odkn = _X_ODKN_HEADER_RE.match(stripped) is not None
            x_odkn_indent = 0 if in_x_odkn else -1
            current_section = None
            section_indent = -1
            result.append(line)
            i += 1
            continue

        if in_x_odkn and indent > x_odkn_indent:
            list_match = _LIST_ITEM_RE.match(line)
            is_same_indent_item = (
                current_section is not None
                and indent == section_indent
                and list_match is not None
            )
            if not is_same_indent_item and (current_section is None or indent <= section_indent):
                sec_match = _SECTION_HEADER_RE.match(stripped)
                if sec_match:
                    current_section = sec_match.group(1)
                    section_indent = indent
                    result.append(line)
                    i += 1
                    continue
                flow_prefix = _FLOW_SECTION_PREFIX_RE.match(stripped)
                if flow_prefix:
                    flow_sec = flow_prefix.group(1)
                    if any(sec == flow_sec for sec, _ in target_updates):
                        result.append(_patch_flow_section_line(line, flow_sec, target_updates, md_path))
                    else:
                        result.append(line)
                    current_section = None
                    section_indent = -1
                    i += 1
                    continue
                current_section = None
                section_indent = -1

            if current_section is not None and list_match is not None:
                item_indent = len(list_match.group(1))
                block = [line]
                j = i + 1
                while j < len(lines):
                    nxt = lines[j]
                    nxt_stripped = nxt.strip()
                    nxt_indent = len(nxt) - len(nxt.lstrip(" "))
                    if nxt_stripped == "" or nxt_stripped.startswith("#"):
                        # Keep blank/comment lines only when a subsequent non-blank line remains inside this item.
                        k = j + 1
                        while k < len(lines):
                            ahead = lines[k].strip()
                            if ahead != "" and not ahead.startswith("#"):
                                break
                            k += 1
                        if k < len(lines):
                            ahead_indent = len(lines[k]) - len(lines[k].lstrip(" "))
                            if ahead_indent > item_indent:
                                block.extend(lines[j:k])
                                j = k
                                continue
                        break
                    if nxt_indent < item_indent:
                        break
                    if nxt_indent == item_indent and _LIST_ITEM_RE.match(nxt):
                        break
                    if nxt_indent <= section_indent:
                        break
                    block.append(nxt)
                    j += 1

                # Parse this single item to match its path/ref reliably
                parsed_item = yaml.load("\n".join(block), Loader=_StrictSafeLoader)
                if isinstance(parsed_item, list) and len(parsed_item) == 1 and isinstance(parsed_item[0], dict):
                    item_dict = parsed_item[0]
                    matched_updates: dict[str, str] | None = None
                    if isinstance(item_dict.get("path"), str):
                        matched_updates = target_updates.get((current_section, item_dict["path"]))
                    if matched_updates is None and isinstance(item_dict.get("ref"), str):
                        matched_updates = target_updates.get((current_section, item_dict["ref"]))
                    if matched_updates is not None:
                        block = _update_entry_lines(block, matched_updates)

                result.extend(block)
                i = j
                continue

        result.append(line)
        i += 1

    return "\n".join(result)


def sync_odkn_bundle(knowledge_dir: Path, data_dir: Path) -> dict[str, Any]:
    """Check CSV encodings and update sha256/byte_size metadata in knowledge/**/*.md."""
    kdir = Path(knowledge_dir)
    ddir = Path(data_dir)

    checked_csvs = validate_csv_encoding([ddir, kdir])
    if not kdir.exists():
        return {
            "status": "knowledge_dir_absent",
            "checked_csvs": [str(p) for p in checked_csvs],
            "updated_files": [],
            "updated_entries": 0,
        }

    kroot = kdir.resolve()
    updated_files: list[str] = []
    updated_entries = 0

    for md_path in sorted(kdir.rglob("*.md")):
        if md_path.is_symlink():
            _ensure_within_root(md_path, kroot, label="knowledge_dir")
        resolved_md = _ensure_within_root(md_path, kroot, label="knowledge_dir")
        if not resolved_md.is_file():
            continue
        raw_bytes = resolved_md.read_bytes()
        if raw_bytes.startswith(b"\xef\xbb\xbf") or b"\r" in raw_bytes:
            raise ValueError(f"Markdown file must be UTF-8 without BOM and LF-only: {md_path}")
        content = raw_bytes.decode("utf-8")
        fm_match = _FRONTMATTER_RE.match(content)
        if not fm_match:
            continue

        fm_text = fm_match.group(1)
        data = yaml.load(fm_text, Loader=_StrictSafeLoader)
        if not isinstance(data, dict):
            continue
        x_odkn = data.get("x-odkn")
        if not isinstance(x_odkn, dict):
            continue

        target_updates: dict[tuple[str, str], dict[str, str]] = {}
        expected_checks: list[tuple[str, str, str, int | None]] = []

        for section in ("distributions", "contracts", "metadata"):
            items = x_odkn.get(section)
            if not isinstance(items, list):
                continue
            for entry in items:
                if not isinstance(entry, dict):
                    continue
                target_file, include_size = _resolve_target_file(
                    entry, section=section, knowledge_dir=kdir, data_dir=ddir
                )
                if target_file is None:
                    continue
                digest, size = sha256_file(target_file)
                key_locator = (
                    entry["path"]
                    if isinstance(entry.get("path"), str) and entry["path"].startswith("/")
                    else entry["ref"]
                )
                needs_change = entry.get("sha256") != digest or (
                    include_size and entry.get("byte_size") != size
                )
                if needs_change:
                    updates = {"sha256": f'"{digest}"'}
                    if include_size:
                        updates["byte_size"] = str(size)
                    target_updates[(section, key_locator)] = updates
                    expected_checks.append(
                        (section, key_locator, digest, size if include_size else None)
                    )

        if not target_updates:
            continue

        patched_fm = _patch_frontmatter_sections(fm_text, target_updates, md_path=md_path)
        has_trailing_nl = content[fm_match.start() : fm_match.end()].endswith("\n")
        closing_sep = "\n" if has_trailing_nl else ""
        new_content = f"---\n{patched_fm}\n---{closing_sep}{content[fm_match.end():]}"

        # Verify patched YAML parses cleanly with ZERO duplicate keys and matches expected values.
        verified_data = yaml.load(patched_fm, Loader=_StrictSafeLoader)
        for section, key_locator, digest, expected_size in expected_checks:
            items = (verified_data or {}).get("x-odkn", {}).get(section, [])
            matched = next(
                (
                    it
                    for it in items
                    if isinstance(it, dict)
                    and (it.get("path") == key_locator or it.get("ref") == key_locator)
                ),
                None,
            )
            if matched is None or matched.get("sha256") != digest:
                raise RuntimeError(
                    f"Failed to verify patched sha256 for {key_locator} in {md_path}"
                )
            if expected_size is not None and matched.get("byte_size") != expected_size:
                raise RuntimeError(
                    f"Failed to verify patched byte_size for {key_locator} in {md_path}"
                )

        atomic_write_bytes(resolved_md, new_content.encode("utf-8"))
        assert_no_bom_and_lf(resolved_md)
        updated_files.append(str(md_path))
        updated_entries += len(expected_checks)

    return {
        "status": "ok",
        "checked_csvs": [str(p) for p in checked_csvs],
        "updated_files": updated_files,
        "updated_entries": updated_entries,
    }
