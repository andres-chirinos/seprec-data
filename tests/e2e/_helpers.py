"""Shared opaque-box E2E test helpers derived from project specifications.

Sources of truth:
- .agents/teamwork/ORIGINAL_REQUEST.md
- PROJECT.md (Feature Inventory & Interface Contracts)
- Survey 1 (existing repo layout, notebook bugs, example JSON, INE DPA codes)
- Survey 2 (ODKN v0.4 / OKF v0.3 schemas & validation CLI contracts)
- Survey 3 (editorial-data-explorer & modern-web-guidance dashboard specs)

Only Python stdlib is imported at module import time so `pytest --collect-only`
succeeds in any Python 3.11+ environment. Optional runtime packages (`yaml`,
`duckdb`, `pyarrow`) are imported inside helper functions and fail explicitly
with actionable messages rather than silently skipping.
"""

from __future__ import annotations

import base64
import csv
import functools
import hashlib
import http.server
import io
import json
import os
import posixpath
import re
import shutil
import socketserver
import subprocess
import sys
import threading
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

# ---------------------------------------------------------------------------
# Authoritative constants from specifications
# ---------------------------------------------------------------------------

EXPECTED_SUBCOMMANDS = ("gaceta", "gaceta-detail", "empresas", "sync-odkn")

EXPECTED_ROUTES = (
    "/seprec-data/",
    "/seprec-data/publicaciones/",
    "/seprec-data/empresas/",
    "/seprec-data/territorio/",
    "/seprec-data/datos/",
)

# Verified against andres-chirinos/datos-bo:knowledge/bundles/ine-dpa/departamentos.csv
INE_DPA_CODES = frozenset({"01", "02", "03", "04", "05", "06", "07", "08", "09"})

# Only internal SEPREC department IDs verified in local repo files
# (analisis_seprec.ipynb:225 and example/result_426118_439571.json:34-36)
VERIFIED_SEPREC_DEPT_MAP = {
    "420": "02",  # LA PAZ
    "421": "03",  # COCHABAMBA
}

# Known PII strings directly from example/result_426118_439571.json contactos[]
KNOWN_PII_STRINGS = (
    "69544001",
    "lapacenitaoriginal@gmail.com",
)

# Exact Survey 3 §2.3 banned jargon regex (plus explicit prose-level bans
# Cloudflare/Turnstile/Base64/JSON-LD listed in Survey 3 §2.3 items 1–3)
BANNED_JARGON_PATTERN = (
    r"\b(ODKN|OKF|ODCS|XKOS|DuckDB|SQL|Crosswalk|Drift|cuarentena|"
    r"RFC[- ]?4180|SHA[- ]?256|SHA256|ine-dpa|Plane\s*0|"
    r"Tier\s*[12](?:\/[12])?|st\/v1|all_varchar|has_personal_data|"
    r"TLP:CLEAR|cf-mitigated|SIN_SUBTIPO|OpenAPI|"
    r"Cloudflare|Turnstile|Base64|JSON-LD)\b"
    r"|(?<![\w/])1:0(?![\w/])"
    r"|\b[a-z][a-z0-9]*_[a-z0-9_]+\b"
)
BANNED_JARGON_RE = re.compile(BANNED_JARGON_PATTERN, re.IGNORECASE)

# Crosswalk formula-injection triggers (ODKN-W015)
FORMULA_PREFIXES = ("=", "+", "@", "\t", "\r")
PURE_NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$")

# Fabricated/placeholder leak heuristics
PLACEHOLDER_STRINGS = (
    "lorem ipsum",
    "example.com",
    "foo@bar.com",
    "todo: replace",
    "placeholder",
)

# Bundle limits from odkn fs_bundle.py & crosswalk_rules.py
BUNDLE_MAX_BYTES = 50 << 20        # 50 MiB
BUNDLE_MAX_FILES = 2000
CONTROL_PLANE_MAX_BYTES = 4 << 20  # 4 MiB
CROSSWALK_MAX_BYTES = 10 << 20     # 10 MiB
CROSSWALK_MAX_ROWS = 200_000

RAW_GITHUB_PREFIX = (
    "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/"
)

BUNDLE_ONLY_KEYS = frozenset(
    {"base_uri", "prefixes", "type_map", "did", "trust_policy", "tlp_ceiling"}
)
CONCEPT_ONLY_X_ODKN_KEYS = frozenset(
    {
        "class",
        "metadata",
        "contracts",
        "lineage",
        "relations",
        "drift",
        "labels",
        "in_series",
        "distributions",
        "coverage",
    }
)
ALLOWED_CARDINALITIES = frozenset({"1:1", "1:N", "N:1", "M:N", "1:0", "0:1"})

EXPECTED_GACETA_DETAIL_COLUMNS = (
    "id",
    "codigo",
    "codigo_anterior",
    "texto_completo",
    "tiene_pdf",
    "sha256_pdf",
    "bytes_pdf",
)

# Exact verbatim real Gaceta records captured in task-34 (ORIGINAL_REQUEST.md Follow-up)
REAL_GACETA_233224 = {
    "id": "233224",
    "codigo": "128330/2026",
    "titulo": "Transferencia de Cuotas de Capital",
    "resumen": (
        "ESCRITURA PÚBLICA SOBRE TRANSFERENCIA DE CUOTAS DE CAPITAL Y "
        "CONSIGUIENTE MODIFICACION DE LA ESCRITURA CONSTITUTIVA."
    ),
    "fechaPublicacion": "2026-12-24T21:18:06.000Z",
    "empresa": {
        "matricula": "159972023",
        "matriculaAnterior": "00144389",
        "razonSocial": "RPOTOSI IMPORT EXPORT & REPRESENTACIONES  S.R.L.",
    },
    "fechaPublicacionFormato": "2026/12/24",
}

REAL_GACETA_39241 = {
    "id": "39241",
    "codigo": "PUBAZMB00103",
    "titulo": "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: YURA INVERSIONES BOLIVIA S.A.",
    "resumen": (
        "PUBLICACIÓN DE LA MEMORIA ANUAL DE LA SOCIEDAD: "
        "YURA INVERSIONES BOLIVIA S.A. DE LA GESTIÓN:2016"
    ),
    "fechaPublicacion": "2017-06-14T04:00:00.000Z",
    "empresa": {
        "matricula": "291416028",
        "matriculaAnterior": "00321046",
        "razonSocial": "YURA INVERSIONES BOLIVIA S.A.",
    },
    "fechaPublicacionFormato": "2017/06/14",
}

# Exact observed parametric catalog subsets (3 of 13 for Cat 1; 3 of 9 for Cat 2)
REAL_CATALOGO_CAT1 = [
    {
        "idParametrica": 1009,
        "nombreParametrica": "Aumento de Capital Social",
        "codigoParametrica": "1001",
        "idParametricaCategoria": 1001,
        "nombreParametricaCategoria": "INSTRUMENTOS",
        "codigoParametricaCategoria": "1",
    },
    {
        "idParametrica": 1002,
        "nombreParametrica": (
            "Constitución de Sociedad Comercial S.A., Sociedad en Comandita por Acciones "
            "Constituidas por Acto Único o por Suscripción Pública de Acciones"
        ),
        "codigoParametrica": "1002",
        "idParametricaCategoria": 1001,
        "nombreParametricaCategoria": "INSTRUMENTOS",
        "codigoParametricaCategoria": "1",
    },
    {
        "idParametrica": 1001,
        "nombreParametrica": (
            "Constitución de Sociedad Comercial S.R.L., Sociedad Colectiva o "
            "Sociedad en Comandita Simple"
        ),
        "codigoParametrica": "1003",
        "idParametricaCategoria": 1001,
        "nombreParametricaCategoria": "INSTRUMENTOS",
        "codigoParametricaCategoria": "1",
    },
]

REAL_CATALOGO_CAT2 = [
    {
        "idParametrica": 1019,
        "nombreParametrica": "Cancelación Anticipada de Títulos",
        "codigoParametrica": "2000",
        "idParametricaCategoria": 1002,
        "nombreParametricaCategoria": "CONVOCATORIAS Y AVISOS",
        "codigoParametricaCategoria": "2",
    },
    {
        "idParametrica": 1016,
        "nombreParametrica": "Convocatoria a Asamblea/Junta General",
        "codigoParametrica": "2001",
        "idParametricaCategoria": 1002,
        "nombreParametricaCategoria": "CONVOCATORIAS Y AVISOS",
        "codigoParametricaCategoria": "2",
    },
    {
        "idParametrica": 1014,
        "nombreParametrica": "Notificación de Cambio de Dirección",
        "codigoParametrica": "2002",
        "idParametricaCategoria": 1002,
        "nombreParametricaCategoria": "CONVOCATORIAS Y AVISOS",
        "codigoParametricaCategoria": "2",
    },
]

EXPECTED_CAT1_CODES = frozenset({"1001", "1002", "1003"})
EXPECTED_CAT2_CODES = frozenset({"2000", "2001", "2002"})



# ---------------------------------------------------------------------------
# Optional dependency loaders (explicit failure — never silent skips)
# ---------------------------------------------------------------------------

def require_yaml() -> Any:
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError as exc:
        pytest.fail(
            f"PyYAML is required to run this test ({exc}). "
            "Run inside the project uv environment: `uv run pytest`."
        )
    return yaml


def require_duckdb() -> Any:
    try:
        import duckdb  # type: ignore[import-not-found]
    except ImportError as exc:
        pytest.fail(
            f"duckdb is required to run this test ({exc}). "
            "Run inside the project uv environment: `uv run pytest`."
        )
    return duckdb


def require_pyarrow_parquet() -> Any:
    try:
        import pyarrow.parquet as pq  # type: ignore[import-not-found]
    except ImportError as exc:
        pytest.fail(
            f"pyarrow is required to run this test ({exc}). "
            "Run inside the project uv environment: `uv run pytest`."
        )
    return pq


def require_jsonschema() -> Any:
    try:
        import jsonschema  # type: ignore[import-untyped]
    except ImportError as exc:
        pytest.fail(
            f"jsonschema is required to run this test ({exc}). "
            "Run inside the project uv environment: `uv run pytest`."
        )
    return jsonschema


# ---------------------------------------------------------------------------
# Filesystem, encoding, hash & markdown frontmatter helpers
# ---------------------------------------------------------------------------

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def assert_utf8_no_bom_lf(path: Path) -> str:
    """Assert file bytes are valid UTF-8 without BOM and contain no CR/CRLF."""
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), (
        f"{path} starts with UTF-8 BOM (EF BB BF); triggers ODKN-E014 in datos-bo"
    )
    assert b"\r" not in raw, f"{path} contains CR/CRLF line endings; LF required"
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AssertionError(f"{path} is not valid UTF-8: {exc}") from exc


def split_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    """Parse leading YAML frontmatter block if present."""
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return None, text
    lines = text.splitlines(keepends=True)
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return None, text
    yaml = require_yaml()
    fm_text = "".join(lines[1:end_idx])
    data = yaml.safe_load(fm_text)
    if data is None:
        data = {}
    assert isinstance(data, dict), f"Frontmatter must be a YAML mapping, got {type(data)}"
    body = "".join(lines[end_idx + 1 :])
    return data, body


def read_frontmatter(path: Path) -> tuple[dict[str, Any] | None, str]:
    text = assert_utf8_no_bom_lf(path)
    return split_frontmatter(text)


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    text = assert_utf8_no_bom_lf(path)
    reader = csv.DictReader(io.StringIO(text))
    assert reader.fieldnames is not None, f"CSV {path} has no header row"
    return list(reader.fieldnames), list(reader)


def extract_fenced_blocks(markdown_body: str, lang: str | None = None) -> list[tuple[str, str]]:
    """Return list of (info_string, content) for fenced code blocks."""
    pattern = re.compile(r"```([^\n`]*)\n(.*?)```", re.DOTALL)
    blocks = [(m.group(1).strip(), m.group(2)) for m in pattern.finditer(markdown_body)]
    if lang is not None:
        lang_low = lang.lower()
        blocks = [(info, code) for info, code in blocks if info.lower().startswith(lang_low)]
    return blocks


def is_single_word(text: str) -> bool:
    stripped = text.strip()
    return len(stripped) > 0 and len(stripped.split()) == 1


def find_banned_jargon(text: str) -> list[str]:
    return sorted({m.group(0) for m in BANNED_JARGON_RE.finditer(text)})


def check_formula_cell(value: str) -> bool:
    """Return True if value looks like a spreadsheet formula (ODKN-W015)."""
    if not value:
        return False
    if value[0] in FORMULA_PREFIXES:
        return True
    return value[0] == "-" and not PURE_NUMBER_RE.match(value)


# ---------------------------------------------------------------------------
# Binary & CLI discovery helpers
# ---------------------------------------------------------------------------

def resolve_cli_command(repo_root: Path) -> list[str]:
    """Locate `seprec-data` CLI executable for opaque-box subprocess runs."""
    override = os.environ.get("SEPREC_DATA_BIN")
    if override:
        return [override]
    for candidate in (
        repo_root / ".venv" / "bin" / "seprec-data",
        Path(sys.executable).parent / "seprec-data",
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return [str(candidate)]
    found = shutil.which("seprec-data")
    if found:
        return [found]
    venv_py = repo_root / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return [str(venv_py), "-m", "seprec_data"]
    pytest.fail(
        "seprec-data CLI not found. Install/sync the project venv (`uv sync`) "
        "or set SEPREC_DATA_BIN=/path/to/seprec-data."
    )


def resolve_odkn_command(repo_root: Path) -> list[str]:
    override = os.environ.get("ODKN_BIN")
    if override:
        return [override]
    for candidate in (
        repo_root / ".venv" / "bin" / "odkn",
        Path(sys.executable).parent / "odkn",
    ):
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return [str(candidate)]
    found = shutil.which("odkn")
    if found:
        return [found]
    pytest.fail(
        "odkn CLI not found. Install `odkn==0.5.0` in the project venv "
        "or set ODKN_BIN=/path/to/odkn."
    )


def resolve_okf_validate_py(repo_root: Path) -> Path:
    """Locate upstream OKF v0.3 validate.py script (never silently skipped)."""
    override = os.environ.get("OKF_VALIDATE_PY")
    if override:
        p = Path(override)
        assert p.is_file(), f"OKF_VALIDATE_PY does not exist: {p}"
        return p
    for candidate in (
        repo_root / "scripts" / "validate.py",
        repo_root / "tools" / "validate.py",
        repo_root / ".cache" / "okf" / "validate.py",
        Path.home() / ".cache" / "okf" / "validate.py",
    ):
        if candidate.is_file():
            return candidate
    pytest.fail(
        "OKF v0.3 validate.py not found locally. Set OKF_VALIDATE_PY=/path/to/validate.py "
        "(fetched from https://raw.githubusercontent.com/andres-chirinos/odkn/main/"
        "skills/okf-generate/scripts/validate.py)."
    )


def run_cli(
    repo_root: Path,
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    timeout: int = 60,
) -> subprocess.CompletedProcess[str]:
    cmd = [*resolve_cli_command(repo_root), *args]
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(repo_root),
        env=merged_env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def discover_base_url_option(repo_root: Path, subcommand: str) -> str | None:
    """Discover a base-URL flag from `<subcommand> --help` without reading source."""
    env_flag = os.environ.get("SEPREC_E2E_BASE_URL_FLAG")
    if env_flag:
        return env_flag
    res = run_cli(repo_root, [subcommand, "--help"])
    assert res.returncode == 0, (
        f"`seprec-data {subcommand} --help` failed (exit {res.returncode}): {res.stderr}"
    )
    for flag in ("--base-url", "--api-base-url", "--endpoint-base", "--api-url"):
        if re.search(rf"(?<!\w){re.escape(flag)}(?!\w)", res.stdout):
            return flag
    return None


def make_base_url_args_and_env(
    repo_root: Path, subcommand: str, mock_base_url: str
) -> tuple[list[str], dict[str, str]]:
    """Return CLI args and env vars to point a subcommand at the local mock server."""
    flag = discover_base_url_option(repo_root, subcommand)
    extra_env = {
        "SEPREC_API_BASE_URL": mock_base_url,
        "SEPREC_BASE_URL": mock_base_url,
    }
    if flag:
        return [flag, mock_base_url], extra_env
    # Explicit failure if neither flag nor known env var contract exists —
    # wait: callers pass extra_env so env-var-configured CLIs still work.
    return [], extra_env


def make_minimal_pdf(label: str = "SEPREC E2E") -> bytes:
    """Construct a minimal syntactically valid PDF 1.4 byte payload."""
    body = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] "
        b"/Contents 4 0 R >> endobj\n"
    )
    stream = f"BT /F1 10 Tf 10 50 Td ({label}) Tj ET\n".encode("latin-1")
    obj4 = (
        f"4 0 obj << /Length {len(stream)} >>\nstream\n".encode("ascii")
        + stream
        + b"endstream\nendobj\n"
    )
    trailer = (
        b"xref\n0 5\n0000000000 65535 f \n"
        b"trailer << /Size 5 /Root 1 0 R >>\nstartxref\n0\n%%EOF\n"
    )
    return body + obj4 + trailer


# ---------------------------------------------------------------------------
# Local mock SEPREC / Gaceta HTTP server (for fail-closed & E2E tests)
# ---------------------------------------------------------------------------

@dataclass
class RecordedRequest:
    method: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    body_text: str


@dataclass
class MockSeprecState:
    mode: str = "normal"
    # Modes: "normal", "403_cf_challenge", "403_turnstile_html",
    # "429_rate_limit", "503_once_then_200", "204_empty_catalogs",
    # "overlap_incremental", "empresas_bugfix"
    requests: list[RecordedRequest] = field(default_factory=list)
    pdf_bytes: bytes = field(default_factory=lambda: make_minimal_pdf("Gaceta 233224"))
    _transient_503_fired: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def reset(self, mode: str = "normal") -> None:
        with self._lock:
            self.mode = mode
            self.requests.clear()
            self._transient_503_fired = False

    def record(self, req: RecordedRequest) -> None:
        with self._lock:
            self.requests.append(req)

    def snapshot_requests(self) -> list[RecordedRequest]:
        with self._lock:
            return list(self.requests)


class _ReusableThreadingTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _sample_publication(
    pub_id: str,
    fecha_iso: str,
    fecha_fmt: str,
    razon: str,
    matricula: str,
    titulo: str,
) -> dict[str, Any]:
    return {
        "id": pub_id,
        "codigo": f"PUB-{pub_id}",
        "titulo": titulo,
        "resumen": f"Resumen de {titulo}",
        "fechaPublicacion": fecha_iso,
        "empresa": {
            "matricula": matricula,
            "matriculaAnterior": "00029556",
            "razonSocial": razon,
        },
        "fechaPublicacionFormato": fecha_fmt,
    }


def start_mock_seprec_server(
    state: MockSeprecState,
) -> tuple[_ReusableThreadingTCPServer, str]:
    """Start a local HTTP server mimicking servicios.seprec.gob.bo/api/."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(
            self, status: int, payload: Any, extra_headers: dict[str, str] | None = None
        ) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _send_html(
            self, status: int, html: str, extra_headers: dict[str, str] | None = None
        ) -> None:
            raw = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _handle(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            content_len = int(self.headers.get("Content-Length", "0") or "0")
            body_bytes = self.rfile.read(content_len) if content_len > 0 else b""
            body_text = body_bytes.decode("utf-8", errors="replace")
            headers_lc = {k.lower(): v for k, v in self.headers.items()}
            state.record(
                RecordedRequest(
                    method=self.command,
                    path=parsed.path,
                    query=urllib.parse.parse_qs(parsed.query),
                    headers=headers_lc,
                    body_text=body_text,
                )
            )
            mode = state.mode

            # Global fail-closed fault modes
            if mode == "403_cf_challenge":
                self._send_json(
                    403,
                    {"finalizado": False, "mensaje": "Forbidden"},
                    extra_headers={"cf-mitigated": "challenge", "server": "cloudflare"},
                )
                return
            if mode == "403_turnstile_html":
                self._send_html(
                    403,
                    "<html><body><title>Just a moment...</title>"
                    "<div class='cf-turnstile'>Challenge</div></body></html>",
                    extra_headers={"server": "cloudflare"},
                )
                return
            if mode == "429_rate_limit":
                self._send_json(
                    429,
                    {"finalizado": False, "mensaje": "Too Many Requests"},
                    extra_headers={"Retry-After": "120"},
                )
                return
            if mode == "503_once_then_200":
                with state._lock:
                    should_fail = not state._transient_503_fired
                    state._transient_503_fired = True
                if should_fail:
                    self._send_json(503, {"finalizado": False, "mensaje": "Upstream busy"})
                    return

            # Route dispatch
            if parsed.path.endswith("/publicaciones/catalogos/lista") and self.command == "POST":
                payload = json.loads(body_text or "{}")
                codigo = str(payload.get("codigo", ""))
                if codigo in {"3", "4"} or mode == "204_empty_catalogs":
                    self.send_response(204)
                    self.end_headers()
                    return
                if codigo == "1":
                    datos = REAL_CATALOGO_CAT1
                elif codigo == "2":
                    datos = REAL_CATALOGO_CAT2
                else:
                    datos = []
                self._send_json(200, {"finalizado": True, "mensaje": "OK", "datos": datos})
                return

            if parsed.path.endswith("/publicaciones/aranceles/lista") and self.command == "GET":
                # Note: aranceles returned empty/challenge in task-34; mock returns
                # empty array by default unless explicitly needed, never fabricating fees.
                self._send_json(200, {"finalizado": True, "mensaje": "OK", "datos": []})
                return

            if parsed.path.endswith("/publicaciones") and self.command == "POST":
                payload = json.loads(body_text or "{}")
                limite = int(payload.get("limite", 10))
                pagina = int(payload.get("pagina", 1))
                categoria = str(payload.get("categoria", ""))
                tipo_pub = str(payload.get("tipoPublicacion", ""))
                fecha_ini = str(payload.get("fechaInicial", ""))
                fecha_fin = str(payload.get("fechaFinal", ""))

                if limite < 10:
                    self._send_json(
                        400,
                        {
                            "finalizado": False,
                            "codigo": 400,
                            "timestamp": 1798154976,
                            "mensaje": (
                                "La solicitud no se puede completar, "
                                "existen errores de validación."
                            ),
                            "datos": {"errores": ["limite no debe ser menor que 10."]},
                        },
                    )
                    return
                if limite > 100:
                    self._send_json(
                        400,
                        {
                            "finalizado": False,
                            "codigo": 400,
                            "timestamp": 1798154976,
                            "mensaje": (
                                "La solicitud no se puede completar, "
                                "existen errores de validación."
                            ),
                            "datos": {"errores": ["limite no debe ser mayor que 100."]},
                        },
                    )
                    return
                if pagina < 1:
                    self._send_json(
                        400,
                        {"finalizado": False, "mensaje": "Parametros fuera de rango"},
                    )
                    return

                rows: list[dict[str, Any]] = []
                if mode == "overlap_incremental":
                    # Subtype "1001" = Aumento de Capital Social (Cat 1, verified verbatim)
                    if categoria == "1" and tipo_pub == "1001":
                        if fecha_ini <= "2025-06-30" and fecha_fin >= "2025-06-15":
                            rows.append(
                                _sample_publication(
                                    "100101",
                                    "2025-06-15T12:00:00.000Z",
                                    "2025/06/15",
                                    "EMPRESA ALFA S.R.L.",
                                    "0001001",
                                    "Aumento Alfa",
                                )
                            )
                        if fecha_ini <= "2025-07-10" <= fecha_fin:
                            rows.append(
                                _sample_publication(
                                    "100102",
                                    "2025-07-10T12:00:00.000Z",
                                    "2025/07/10",
                                    "EMPRESA BETA S.A.",
                                    "0001002",
                                    "Aumento Beta",
                                )
                            )
                    elif categoria == "1" and not tipo_pub:
                        # General pass returns existing subtype rows PLUS orphan 100103 (no subtype -> SIN_SUBTIPO)
                        if fecha_ini <= "2025-06-30" and fecha_fin >= "2025-06-15":
                            rows.append(
                                _sample_publication(
                                    "100101",
                                    "2025-06-15T12:00:00.000Z",
                                    "2025/06/15",
                                    "EMPRESA ALFA S.R.L.",
                                    "0001001",
                                    "Aumento Alfa",
                                )
                            )
                        if fecha_ini <= "2025-07-10" <= fecha_fin:
                            rows.append(
                                _sample_publication(
                                    "100102",
                                    "2025-07-10T12:00:00.000Z",
                                    "2025/07/10",
                                    "EMPRESA BETA S.A.",
                                    "0001002",
                                    "Aumento Beta",
                                )
                            )
                            rows.append(
                                _sample_publication(
                                    "100103",
                                    "2025-09-20T12:00:00.000Z",
                                    "2025/09/20",
                                    "EMPRESA GAMMA LTDA.",
                                    "0001003",
                                    "Aviso Sin Subtipo",
                                )
                            )
                    elif categoria == "3" and not tipo_pub and fecha_fin >= "2025-07-01":
                        rows.append(
                            _sample_publication(
                                "300101",
                                "2025-08-05T12:00:00.000Z",
                                "2025/08/05",
                                "EMPRESA DELTA S.A.",
                                "0003001",
                                "Memoria Anual 2025",
                            )
                        )
                else:
                    rows.append(REAL_GACETA_233224)
                    if not categoria or categoria == "3":
                        rows.append(REAL_GACETA_39241)

                sliced = rows[(pagina - 1) * limite : pagina * limite]
                self._send_json(
                    200,
                    {
                        "finalizado": True,
                        "mensaje": "OK",
                        "datos": {"filas": sliced, "total": len(rows)},
                    },
                )
                return

            m_det = re.search(r"/publicaciones/(\d+)$", parsed.path)
            if m_det and self.command == "GET":
                pub_id = m_det.group(1)
                pdf_b64 = base64.b64encode(state.pdf_bytes).decode("ascii")
                # Exact verbatim 11-key detail shape observed for GET /api/publicaciones/233224
                self._send_json(
                    200,
                    {
                        "finalizado": True,
                        "mensaje": "OK",
                        "datos": {
                            "id": str(pub_id),
                            "codigo": "128330/2026" if pub_id == "233224" else f"COD-{pub_id}",
                            "codigoAnterior": None,
                            "titulo": REAL_GACETA_233224["titulo"],
                            "resumen": REAL_GACETA_233224["resumen"],
                            "textoCompleto": None,
                            "fechaPublicacion": REAL_GACETA_233224["fechaPublicacion"],
                            "archivo": f"/opt/seprec/sistema/tmp-files/mock-{pub_id}.pdf",
                            "empresa": REAL_GACETA_233224["empresa"],
                            "fechaPublicacionFormato": REAL_GACETA_233224["fechaPublicacionFormato"],
                            "documento": pdf_b64,
                        },
                    },
                )
                return

            if parsed.path.endswith("/empresas/buscarEmpresas") and self.command == "GET":
                qs = urllib.parse.parse_qs(parsed.query)
                pagina = int(qs.get("pagina", ["1"])[0])
                limite = int(qs.get("limite", ["10"])[0])
                total = 20  # Exact multiple of limite=10 to test maxpages off-by-one bug!
                if pagina > 2:
                    self._send_json(
                        200,
                        {"finalizado": True, "mensaje": "OK", "datos": {"filas": [], "total": total}},
                    )
                    return
                filas = []
                for idx in range(limite):
                    rec_num = (pagina - 1) * limite + idx + 1
                    row: dict[str, Any] = {
                        "id": str(50000 + rec_num),
                        "idEstablecimiento": str(60000 + rec_num),
                        "estado": "ACTIVO",
                        "matricula": None if rec_num == 1 else f"{rec_num:010d}",
                        "matriculaAnterior": "00029556" if rec_num == 1 else f"{rec_num:08d}",
                        "razonSocial": f"\n  EMPRESA MOCK {rec_num}  \n",
                        "codEstadoActualizacion": {"id": 16, "codigo": "2", "nombre": "MATRICULA RENOVADA"},
                        "codTipoUnidadEconomica": {"id": 18, "codigo": "01", "nombre": "EMPRESA UNIPERSONAL"},
                    }
                    # Deliberately omit `direccion` on record 2 to test jsonpath misalignment bug fix!
                    if rec_num != 2:
                        row["direccion"] = {
                            "id": str(70000 + rec_num),
                            "codDepartamento": {
                                "id": 420 if rec_num % 2 == 1 else 421,
                                "codigo": "02" if rec_num % 2 == 1 else "03",
                                "nombre": "LA PAZ" if rec_num % 2 == 1 else "COCHABAMBA",
                            },
                        }
                    else:
                        row["direccion"] = None
                    filas.append(row)
                self._send_json(
                    200,
                    {"finalizado": True, "mensaje": "OK", "datos": {"filas": filas, "total": total}},
                )
                return

            self._send_json(404, {"finalizado": False, "mensaje": f"Not found: {parsed.path}"})

        def do_GET(self) -> None:
            self._handle()

        def do_POST(self) -> None:
            self._handle()

    server = _ReusableThreadingTCPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}/api"


# ---------------------------------------------------------------------------
# Local static HTTP server mounting dashboard/dist strictly at /seprec-data/
# ---------------------------------------------------------------------------

def start_dashboard_server(
    dist_dir: Path, mount_prefix: str = "/seprec-data"
) -> tuple[_ReusableThreadingTCPServer, str]:
    """Serve `dist_dir` strictly beneath `mount_prefix/` (404 outside it)."""
    resolved_root = dist_dir.resolve()
    prefix = "/" + mount_prefix.strip("/")

    class MountHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def translate_path(self, path: str) -> str:
            parsed = urllib.parse.urlparse(path)
            req_path = posixpath.normpath(urllib.parse.unquote(parsed.path))
            if req_path == prefix:
                rel = ""
            elif req_path.startswith(prefix + "/"):
                rel = req_path[len(prefix) + 1 :]
            else:
                # Force 404 for any request escaping mount_prefix (catches hardcoded `/` URLs!)
                return str(resolved_root / "__not_under_mount_prefix__")
            candidate = (resolved_root / rel).resolve()
            if candidate != resolved_root and resolved_root not in candidate.parents:
                return str(resolved_root / "__traversal_blocked__")
            return str(candidate)

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == prefix:
                self.send_response(301)
                self.send_header("Location", prefix + "/")
                self.end_headers()
                return
            super().do_GET()

    handler_cls = functools.partial(MountHandler, directory=str(resolved_root))
    server = _ReusableThreadingTCPServer(("127.0.0.1", 0), handler_cls)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}{prefix}/"
