"""Click CLI for seprec-data: gaceta, gaceta-detail, empresas, sync-odkn."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import click
import yaml

from seprec_data.empresas import (
    EMPRESAS_RESUMEN_COLUMNS,
    extract_embedded_analisis_sample,
    fetch_buscar_empresas,
    load_empresa_sample_file,
    load_gh_pages_empresas_files,
)
from seprec_data.gaceta import (
    BASE_API,
    GACETA_ARANCELES_COLUMNS,
    GACETA_CATALOGOS_COLUMNS,
    GACETA_DETALLE_MANIFEST_COLUMNS,
    GACETA_DETALLE_SCHEMA,
    GACETA_PUBLICACIONES_COLUMNS,
    PRESERVE_TAXONOMY_FIELDS,
    SIN_SUBTIPO_CODE,
    VERIFIED_LIVE_2026_12_25_TOTALS,
    detect_cross_category_collisions,
    fetch_aranceles,
    fetch_catalogos,
    fetch_detalle,
    fetch_publicaciones_semester,
    iter_semesters,
    validate_limit,
    validate_pub_id,
)
from seprec_data.http_client import (
    CHALLENGE_EXIT_CODE,
    ChallengeBlockedError,
    PoliteSeprecClient,
    load_checkpoint,
    save_checkpoint,
    utc_now_iso,
)
from seprec_data.sync_odkn import sync_odkn_bundle
from seprec_data.transform import (
    preserve_code_str,
    read_csv_rows,
    upsert_records_by_id,
    write_csv_and_parquet,
    write_reconciliation_report,
)


def _validate_http_options(
    min_interval: float,
    jitter: float,
    timeout: float,
    max_retries: int,
) -> None:
    if not math.isfinite(min_interval) or min_interval < 0:
        raise click.BadParameter("must be finite and >= 0.", param_hint="--min-interval")
    if not math.isfinite(jitter) or jitter < 0:
        raise click.BadParameter("must be finite and >= 0.", param_hint="--jitter")
    if not math.isfinite(timeout) or timeout <= 0:
        raise click.BadParameter("must be finite and > 0.", param_hint="--timeout")
    if max_retries < 0:
        raise click.BadParameter("must be >= 0.", param_hint="--max-retries")


def _normalize_base_url(raw_url: str) -> str:
    if any(
        ord(ch) < 32 or 0x7F <= ord(ch) <= 0x9F or ch in ("\u2028", "\u2029", "\xa0")
        for ch in raw_url
    ):
        raise click.BadParameter(
            "must be a valid http(s) URL without control characters.",
            param_hint="--base-url",
        )
    lower_raw = raw_url.lower()
    if "\\" in raw_url or any(seq in lower_raw for seq in ("%2e", "%0d", "%0a")):
        raise click.BadParameter(
            "must not contain backslashes or percent-encoded traversal/control sequences.",
            param_hint="--base-url",
        )
    cleaned = raw_url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise click.BadParameter("must be a valid http(s) URL without whitespace.", param_hint="--base-url")
    if any(ch in cleaned for ch in ("?", "#", ";")):
        raise click.BadParameter(
            "must be an http:// or https:// base URL without credentials, query, params, or fragment.",
            param_hint="--base-url",
        )
    try:
        parsed = urlparse(cleaned)
        hostname = parsed.hostname
    except ValueError as exc:
        raise click.BadParameter(
            "must be a valid http:// or https:// base URL.",
            param_hint="--base-url",
        ) from exc
    if (
        parsed.scheme not in ("http", "https")
        or not hostname
        or parsed.query
        or parsed.params
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise click.BadParameter(
            "must be an http:// or https:// base URL without credentials, query, params, or fragment.",
            param_hint="--base-url",
        )
    if parsed.netloc.endswith(":"):
        raise click.BadParameter("must contain a valid port number.", param_hint="--base-url")
    try:
        port = parsed.port
    except ValueError as exc:
        raise click.BadParameter("must contain a valid port number.", param_hint="--base-url") from exc
    if port is not None and not (1 <= port <= 65535):
        raise click.BadParameter("must contain a valid port number.", param_hint="--base-url")
    if ".." in parsed.path.split("/"):
        raise click.BadParameter("must not contain '..' path segments.", param_hint="--base-url")
    if parsed.scheme == "http" and hostname.lower() not in {"localhost", "127.0.0.1", "::1"}:
        raise click.BadParameter(
            "plaintext http:// is only allowed for loopback hosts (localhost, 127.0.0.1, ::1); use https://.",
            param_hint="--base-url",
        )
    return cleaned.rstrip("/") + "/"


def _update_checkpoint_extra(checkpoint_path: Path | None, extra: dict[str, Any]) -> None:
    if checkpoint_path is None:
        return
    try:
        existing = load_checkpoint(checkpoint_path)
    except (OSError, ValueError, TypeError):
        return
    if not isinstance(existing, dict):
        return
    existing.update(extra)
    save_checkpoint(checkpoint_path, existing)


def _emit_challenge_error(exc: ChallengeBlockedError) -> None:
    click.echo(json.dumps(exc.to_dict(), ensure_ascii=False), err=True)
    sys.exit(CHALLENGE_EXIT_CODE)


@click.group()
@click.version_option(package_name="seprec-data")
def main() -> None:
    """Extraction, transformation, and ODKN sync CLI for SEPREC Bolivia."""


@main.command("gaceta")
@click.option("--from-semester", required=True, help="Start semester (YYYY-H1 or YYYY-H2).")
@click.option("--to-semester", required=True, help="End semester (YYYY-H1 or YYYY-H2).")
@click.option("--overlap-days", default=30, show_default=True, type=int)
@click.option("--out-dir", default="data/processed", show_default=True, type=click.Path(path_type=Path))
@click.option(
    "--checkpoint",
    default="data/checkpoints/gaceta.json",
    show_default=True,
    type=click.Path(path_type=Path),
)
@click.option("--include-aranceles", is_flag=True, help="Fetch official fee schedule.")
@click.option("--limit", default=100, show_default=True, type=int, help="Page size (10..100).")
@click.option("--min-interval", default=1.0, show_default=True, type=float)
@click.option("--jitter", default=0.0, show_default=True, type=float, help="Random extra delay (seconds).")
@click.option("--timeout", default=20.0, show_default=True, type=float)
@click.option("--max-retries", default=2, show_default=True, type=int)
@click.option(
    "--base-url",
    default=BASE_API,
    show_default=True,
    envvar=["SEPREC_API_BASE_URL", "SEPREC_BASE_URL"],
    help="Override upstream API base URL (http:// or https://).",
)
def gaceta_cmd(
    from_semester: str,
    to_semester: str,
    overlap_days: int,
    out_dir: Path,
    checkpoint: Path,
    include_aranceles: bool,
    limit: int,
    min_interval: float,
    jitter: float,
    timeout: float,
    max_retries: int,
    base_url: str,
) -> None:
    """Extract Gaceta Electrónica de Comercio publications, catalogs, and optional fees."""
    if overlap_days < 0:
        raise click.BadParameter(f"must be >= 0 (got {overlap_days}).", param_hint="--overlap-days")
    try:
        validate_limit(limit)
    except ValueError as exc:
        raise click.BadParameter(str(exc), param_hint="--limit") from exc
    try:
        semesters = iter_semesters(from_semester, to_semester)
    except ValueError as exc:
        raise click.BadParameter(str(exc), param_hint="--from-semester/--to-semester") from exc
    _validate_http_options(min_interval, jitter, timeout, max_retries)
    normalized_base_url = _normalize_base_url(base_url)

    out_dir.mkdir(parents=True, exist_ok=True)

    pub_csv = out_dir / "gaceta_publicaciones.csv"
    pub_pq = out_dir / "gaceta_publicaciones.parquet"
    cat_csv = out_dir / "gaceta_catalogos.csv"
    cat_pq = out_dir / "gaceta_catalogos.parquet"
    aran_csv = out_dir / "gaceta_aranceles.csv"
    aran_pq = out_dir / "gaceta_aranceles.parquet"
    report_path = out_dir / "reconciliation_report.json"

    existing_pubs = read_csv_rows(pub_csv)
    existing_cat_rows = read_csv_rows(cat_csv)
    existing_aran_rows = read_csv_rows(aran_csv)
    existing_report: dict[str, Any] = {}
    if report_path.is_file():
        try:
            loaded_report = json.loads(report_path.read_text(encoding="utf-8"))
            if isinstance(loaded_report, dict):
                existing_report = loaded_report
        except (OSError, ValueError):
            existing_report = {}
    existing_baseline_raw = existing_report.get("verified_task34_baseline")
    existing_baseline: dict[str, Any] = (
        dict(existing_baseline_raw)
        if isinstance(existing_baseline_raw, dict) and existing_baseline_raw
        else dict(VERIFIED_LIVE_2026_12_25_TOTALS)
    )

    merged_pubs = list(existing_pubs)
    catalog_rows: list[dict[str, Any]] = []
    catalog_summary: dict[str, Any] = {}
    aranceles_rows: list[dict[str, Any]] = []
    all_audit: list[dict[str, Any]] = []
    all_collisions: list[dict[str, Any]] = []
    completed_semesters: list[str] = []
    partial_pubs_seen = False
    catalogs_fetched = False
    aranceles_fetched = False

    def _merge_catalog_rows(
        prev_rows: list[dict[str, Any]],
        new_rows: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        merged: dict[tuple[str, str], dict[str, Any]] = {}
        for row in [*prev_rows, *new_rows]:
            key = (
                preserve_code_str(row.get("categoria_codigo")) or "",
                preserve_code_str(row.get("codigo_parametrica")) or "",
            )
            if not any(key):
                continue
            cur = merged.get(key)
            if cur is None:
                merged[key] = dict(row)
            else:
                for col, val in row.items():
                    if val is not None and str(val).strip() != "":
                        cur[col] = val
        return sorted(
            merged.values(),
            key=lambda r: (
                int(str(r.get("categoria_codigo")))
                if str(r.get("categoria_codigo") or "").isdigit()
                else 999,
                int(str(r.get("codigo_parametrica")))
                if str(r.get("codigo_parametrica") or "").isdigit()
                else 999999,
                str(r.get("codigo_parametrica") or ""),
            ),
        )

    def _record_pub_batch(batch: list[dict[str, Any]]) -> None:
        nonlocal merged_pubs, partial_pubs_seen
        if not batch:
            return
        merged_pubs = upsert_records_by_id(
            merged_pubs,
            batch,
            preserve_subtype_fields=PRESERVE_TAXONOMY_FIELDS,
            sin_subtipo_value=SIN_SUBTIPO_CODE,
        )
        partial_pubs_seen = True

    def _csv_row_count(path: Path) -> int:
        if not path.is_file():
            return 0
        return len(read_csv_rows(path))

    def _flush_outputs(
        status: str,
        *,
        blocked_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        artifacts: dict[str, Any] = {}
        pub_count = len(merged_pubs)
        cat_count = len(existing_cat_rows)
        aran_count = len(existing_aran_rows)

        if completed_semesters or partial_pubs_seen or status == "ok":
            artifacts["gaceta_publicaciones"] = write_csv_and_parquet(
                merged_pubs, GACETA_PUBLICACIONES_COLUMNS, pub_csv, pub_pq
            )
            pub_count = artifacts["gaceta_publicaciones"]["row_count"]
        if catalogs_fetched or status == "ok":
            preserve_existing_catalogs = (
                status == "partial_blocked_by_challenge"
                and not catalog_rows
                and bool(existing_cat_rows)
            )
            if not preserve_existing_catalogs:
                final_catalogs = (
                    _merge_catalog_rows(existing_cat_rows, catalog_rows)
                    if existing_cat_rows and len(catalog_rows) < len(existing_cat_rows)
                    else catalog_rows
                )
                artifacts["gaceta_catalogos"] = write_csv_and_parquet(
                    final_catalogs, GACETA_CATALOGOS_COLUMNS, cat_csv, cat_pq
                )
                cat_count = artifacts["gaceta_catalogos"]["row_count"]
        if include_aranceles and (aranceles_fetched or status == "ok"):
            preserve_existing_aranceles = (
                status == "partial_blocked_by_challenge"
                and not aranceles_rows
                and bool(existing_aran_rows)
            )
            if not preserve_existing_aranceles:
                artifacts["gaceta_aranceles"] = write_csv_and_parquet(
                    aranceles_rows, GACETA_ARANCELES_COLUMNS, aran_csv, aran_pq
                )
                aran_count = artifacts["gaceta_aranceles"]["row_count"]

        materialized_counts = {
            "gaceta_publicaciones_rows": pub_count,
            "gaceta_catalogos_rows": cat_count,
            "gaceta_aranceles_rows": aran_count,
            "gaceta_detalle_manifest_rows": _csv_row_count(out_dir / "gaceta_detalle_manifest.csv"),
            "seprec_empresas_resumen_rows": _csv_row_count(out_dir / "seprec_empresas_resumen.csv"),
        }
        summary: dict[str, Any] = {
            "schema_version": "1.0",
            "status": status,
            "generated_at": utc_now_iso(),
            "semesters": semesters,
            "completed_semesters": completed_semesters,
            "overlap_days": overlap_days,
            "verified_task34_baseline": existing_baseline,
            "materialized_counts": materialized_counts,
            "pii_exclusion_check": {"raw_contactos_excluded": True, "hits": []},
            "catalogos_summary": catalog_summary,
            "reconciliation_by_semester_categoria": all_audit,
            "cross_category_collisions": all_collisions,
            "artifacts": artifacts,
        }
        if blocked_info is not None:
            summary["blocked_challenge"] = blocked_info
        write_reconciliation_report(report_path, summary)
        return summary

    try:
        with PoliteSeprecClient(
            timeout=timeout,
            min_interval=min_interval,
            jitter=jitter,
            max_retries=max_retries,
            checkpoint_path=checkpoint,
        ) as client:
            catalog_rows, catalog_summary = fetch_catalogos(client, base_api=normalized_base_url)
            catalogs_fetched = True
            if include_aranceles:
                aranceles_rows = fetch_aranceles(client, base_api=normalized_base_url)
                aranceles_fetched = True

            for sem in semesters:
                sem_rows, sem_audit = fetch_publicaciones_semester(
                    client,
                    sem,
                    catalog_rows,
                    limite=limit,
                    overlap_days=overlap_days,
                    base_api=normalized_base_url,
                    on_batch=_record_pub_batch,
                )
                collisions = detect_cross_category_collisions(
                    merged_pubs,
                    sem_rows,
                    semestre=sem,
                    preserve_subtype_fields=PRESERVE_TAXONOMY_FIELDS,
                    sin_subtipo_value=SIN_SUBTIPO_CODE,
                )
                all_collisions.extend(collisions)
                for entry in sem_audit:
                    entry_collisions = entry.get("cross_category_collisions")
                    if isinstance(entry_collisions, list):
                        all_collisions.extend(entry_collisions)
                merged_pubs = upsert_records_by_id(
                    merged_pubs,
                    sem_rows,
                    preserve_subtype_fields=PRESERVE_TAXONOMY_FIELDS,
                    sin_subtipo_value=SIN_SUBTIPO_CODE,
                )
                all_audit.extend(sem_audit)
                completed_semesters.append(sem)
    except ChallengeBlockedError as exc:
        if completed_semesters or partial_pubs_seen or catalogs_fetched or aranceles_fetched:
            _flush_outputs("partial_blocked_by_challenge", blocked_info=exc.to_dict())
        _update_checkpoint_extra(
            exc.checkpoint_path,
            {"completed_semesters": completed_semesters},
        )
        _emit_challenge_error(exc)

    result_summary = _flush_outputs("ok")
    click.echo(json.dumps(result_summary, ensure_ascii=False, indent=2))


@main.command("gaceta-detail")
@click.option("--ids", required=True, help="Comma-separated numeric publication IDs.")
@click.option("--pdf-dir", default="data/raw/pdfs", show_default=True, type=click.Path(path_type=Path))
@click.option("--out-dir", default="data/processed", show_default=True, type=click.Path(path_type=Path))
@click.option(
    "--checkpoint",
    default="data/checkpoints/gaceta_detail.json",
    show_default=True,
    type=click.Path(path_type=Path),
)
@click.option("--min-interval", default=1.0, show_default=True, type=float)
@click.option("--jitter", default=0.0, show_default=True, type=float, help="Random extra delay (seconds).")
@click.option("--timeout", default=30.0, show_default=True, type=float)
@click.option("--max-retries", default=2, show_default=True, type=int)
@click.option(
    "--base-url",
    default=BASE_API,
    show_default=True,
    envvar=["SEPREC_API_BASE_URL", "SEPREC_BASE_URL"],
    help="Override upstream API base URL (http:// or https://).",
)
def gaceta_detail_cmd(
    ids: str,
    pdf_dir: Path,
    out_dir: Path,
    checkpoint: Path,
    min_interval: float,
    jitter: float,
    timeout: float,
    max_retries: int,
    base_url: str,
) -> None:
    """Fetch publication details on demand and emit Base64 PDF SHA-256 manifest."""
    raw_list = [item.strip(" ") for item in ids.split(",") if item.strip(" ") != ""]
    if not raw_list:
        raise click.BadParameter("Provide at least one publication ID in --ids.", param_hint="--ids")
    try:
        id_list = [validate_pub_id(item) for item in raw_list]
    except ValueError as exc:
        raise click.BadParameter(str(exc), param_hint="--ids") from exc
    _validate_http_options(min_interval, jitter, timeout, max_retries)
    normalized_base_url = _normalize_base_url(base_url)

    manifest_csv = out_dir / "gaceta_detalle_manifest.csv"
    manifest_pq = out_dir / "gaceta_detalle_manifest.parquet"
    existing_rows = read_csv_rows(manifest_csv)
    fetched: list[dict[str, Any]] = []

    def _flush_manifest() -> dict[str, Any]:
        merged = upsert_records_by_id(existing_rows, fetched, sort_desc_numeric_id=True)
        return write_csv_and_parquet(
            merged,
            GACETA_DETALLE_MANIFEST_COLUMNS,
            manifest_csv,
            manifest_pq,
            schema=GACETA_DETALLE_SCHEMA,
        )

    try:
        with PoliteSeprecClient(
            timeout=timeout,
            min_interval=min_interval,
            jitter=jitter,
            max_retries=max_retries,
            checkpoint_path=checkpoint,
        ) as client:
            for pub_id in id_list:
                fetched.append(fetch_detalle(client, pub_id, pdf_dir, base_api=normalized_base_url))
    except ChallengeBlockedError as exc:
        if fetched:
            _flush_manifest()
        _update_checkpoint_extra(
            exc.checkpoint_path,
            {"fetched_ids": [str(row["id"]) for row in fetched if row.get("id") is not None]},
        )
        _emit_challenge_error(exc)
    except Exception:
        if fetched:
            _flush_manifest()
        raise

    meta = _flush_manifest()
    click.echo(json.dumps({"status": "ok", "artifact": meta}, ensure_ascii=False, indent=2))


@main.command("empresas")
@click.option(
    "--mode",
    type=click.Choice(["sample", "live"], case_sensitive=False),
    default="sample",
    show_default=True,
)
@click.option(
    "--input-json",
    default="example/result_426118_439571.json",
    show_default=True,
    type=click.Path(path_type=Path),
)
@click.option(
    "--notebook",
    default="notebook/analisis_seprec.ipynb",
    show_default=True,
    type=click.Path(path_type=Path),
)
@click.option(
    "--gh-pages-geo",
    default=None,
    type=click.Path(path_type=Path),
    help="Optional empresas_geo.json snapshot from the gh-pages branch.",
)
@click.option(
    "--gh-pages-sample",
    default=None,
    type=click.Path(path_type=Path),
    help="Optional empresas_sample.json snapshot from the gh-pages branch.",
)
@click.option("--out-dir", default="data/processed", show_default=True, type=click.Path(path_type=Path))
@click.option(
    "--checkpoint",
    default="data/checkpoints/empresas.json",
    show_default=True,
    type=click.Path(path_type=Path),
)
@click.option("--filtros", default="a,e,i,o,u", show_default=True, help="Comma-separated search terms.")
@click.option("--limit", default=10, show_default=True, type=int)
@click.option("--max-pages", default=None, type=int)
@click.option("--min-interval", default=1.0, show_default=True, type=float)
@click.option("--jitter", default=0.0, show_default=True, type=float, help="Random extra delay (seconds).")
@click.option("--timeout", default=20.0, show_default=True, type=float)
@click.option("--max-retries", default=2, show_default=True, type=int)
@click.option(
    "--base-url",
    default=BASE_API,
    show_default=True,
    envvar=["SEPREC_API_BASE_URL", "SEPREC_BASE_URL"],
    help="Override upstream API base URL (http:// or https://).",
)
def empresas_cmd(
    mode: str,
    input_json: Path,
    notebook: Path,
    gh_pages_geo: Path | None,
    gh_pages_sample: Path | None,
    out_dir: Path,
    checkpoint: Path,
    filtros: str,
    limit: int,
    max_pages: int | None,
    min_interval: float,
    jitter: float,
    timeout: float,
    max_retries: int,
    base_url: str,
) -> None:
    """Normalize SEPREC company records (sample files or live API) without raw contact PII."""
    out_csv = out_dir / "seprec_empresas_resumen.csv"
    out_pq = out_dir / "seprec_empresas_resumen.parquet"

    normalized_base_url = _normalize_base_url(base_url)

    if mode.lower() == "sample":
        verified_rows: list[dict[str, Any]] = []
        if input_json.exists():
            try:
                verified_rows.extend(load_empresa_sample_file(input_json))
            except (ValueError, OSError) as exc:
                raise click.ClickException(str(exc)) from exc
        if notebook.exists():
            verified_rows.extend(extract_embedded_analisis_sample(notebook))
        rows: list[dict[str, Any]] = []
        if gh_pages_geo is not None or gh_pages_sample is not None:
            reserved = {
                m for r in verified_rows if (m := preserve_code_str(r.get("matricula"))) is not None
            }
            try:
                rows.extend(
                    load_gh_pages_empresas_files(
                        geo_path=gh_pages_geo,
                        sample_path=gh_pages_sample,
                        reserved_matriculas=reserved,
                    )
                )
            except (ValueError, OSError, json.JSONDecodeError) as exc:
                raise click.ClickException(str(exc)) from exc
        rows.extend(verified_rows)
        rows = upsert_records_by_id([], rows, sort_desc_numeric_id=True)
        stats: dict[str, Any] = {"mode": "sample", "unique_records_total": len(rows)}
    else:
        filter_list = [f.strip() for f in filtros.split(",") if f.strip()]
        if not filter_list:
            raise click.BadParameter("Provide at least one search filter in --filtros.", param_hint="--filtros")
        try:
            validate_limit(limit)
        except ValueError as exc:
            raise click.BadParameter(str(exc), param_hint="--limit") from exc
        if max_pages is not None and max_pages < 1:
            raise click.BadParameter(f"must be >= 1 (got {max_pages}).", param_hint="--max-pages")
        _validate_http_options(min_interval, jitter, timeout, max_retries)

        existing_rows = read_csv_rows(out_csv)
        merged_by_id: dict[str, dict[str, Any]] = {}
        for existing_row in existing_rows:
            rid = preserve_code_str(existing_row.get("id"))
            if rid is not None:
                merged_by_id[rid] = dict(existing_row)
        new_records_seen = 0

        def _record_partial(batch: list[dict[str, Any]]) -> None:
            nonlocal new_records_seen
            for row in batch:
                rid = preserve_code_str(row.get("id"))
                if rid is not None:
                    merged_by_id[rid] = dict(row)
                    new_records_seen += 1

        try:
            with PoliteSeprecClient(
                timeout=timeout,
                min_interval=min_interval,
                jitter=jitter,
                max_retries=max_retries,
                checkpoint_path=checkpoint,
            ) as client:
                _fetched_rows, stats = fetch_buscar_empresas(
                    client,
                    filtros=filter_list,
                    limite=limit,
                    max_pages_per_filter=max_pages,
                    base_url=f"{normalized_base_url}empresas/buscarEmpresas",
                    on_batch=_record_partial,
                )
        except ChallengeBlockedError as exc:
            flushed_count = 0
            if new_records_seen > 0:
                flushed_rows = upsert_records_by_id(
                    list(merged_by_id.values()), [], sort_desc_numeric_id=True
                )
                write_csv_and_parquet(flushed_rows, EMPRESAS_RESUMEN_COLUMNS, out_csv, out_pq)
                flushed_count = len(flushed_rows)
            _update_checkpoint_extra(
                exc.checkpoint_path,
                {"partial_records_flushed": flushed_count},
            )
            _emit_challenge_error(exc)
        rows = upsert_records_by_id(list(merged_by_id.values()), [], sort_desc_numeric_id=True)
        stats["mode"] = "live"

    meta = write_csv_and_parquet(rows, EMPRESAS_RESUMEN_COLUMNS, out_csv, out_pq)
    click.echo(json.dumps({"status": "ok", "stats": stats, "artifact": meta}, ensure_ascii=False, indent=2))


@main.command("sync-odkn")
@click.option("--knowledge-dir", default="knowledge", show_default=True, type=click.Path(path_type=Path))
@click.option("--data-dir", default="data/processed", show_default=True, type=click.Path(path_type=Path))
def sync_odkn_cmd(knowledge_dir: Path, data_dir: Path) -> None:
    """Validate UTF-8 no-BOM LF CSVs and refresh sha256/byte_size in ODKN frontmatter."""
    try:
        summary = sync_odkn_bundle(knowledge_dir, data_dir)
    except (ValueError, TypeError, yaml.YAMLError, RuntimeError) as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)
    click.echo(json.dumps(summary, ensure_ascii=False, indent=2))
