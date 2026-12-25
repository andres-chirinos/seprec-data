"""Polite, fail-closed HTTP client for servicios.seprec.gob.bo/api/."""

from __future__ import annotations

import json
import math
import os
import random
import re
import tempfile
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

import httpx

DEFAULT_ORIGIN = "https://gacetadecomercio.gob.bo"
DEFAULT_USER_AGENT = "seprec-data/0.1.0 (+https://github.com/andres-chirinos/seprec-data)"
CHALLENGE_EXIT_CODE = 42
MAX_CHALLENGE_SCAN_BYTES = 2 * 1024 * 1024

TRANSIENT_STATUS_CODES = frozenset({500, 502, 503, 504})
SAFE_HEADER_KEYS = (
    "content-type",
    "cf-mitigated",
    "cf-ray",
    "server",
    "via",
    "retry-after",
    "location",
    "cf-cache-status",
    "x-kong-upstream-latency",
    "x-kong-proxy-latency",
    "access-control-allow-origin",
)
CHALLENGE_BODY_MARKERS = (
    "cf-turnstile",
    "just a moment...",
    "checking your browser",
    "challenge-platform",
    "_cf_chl_opt",
    "cf_chl_opt",
)
_CHARSET_RE = re.compile(r"charset=[\"']?([A-Za-z0-9._-]+)", re.IGNORECASE)
_HTML_START_RE = re.compile(
    r"^(?:<!--|<(?:!doctype\s+html|html|head|body|title|div|script|meta|iframe)\b)",
    re.IGNORECASE,
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in RFC 3339 format."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def save_checkpoint(path: Path, payload: Mapping[str, Any]) -> Path:
    """Persist a checkpoint JSON atomically with UTF-8 (no BOM) and LF endings."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = (json.dumps(dict(payload), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".ckpt_", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return target


def load_checkpoint(path: Path) -> dict[str, Any] | None:
    """Load an existing checkpoint JSON if present."""
    target = Path(path)
    if not target.exists():
        return None
    data = json.loads(target.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"Checkpoint at {target} must be a JSON object")
    return data


def _headers_subset(headers: httpx.Headers) -> dict[str, str]:
    subset: dict[str, str] = {}
    for key in SAFE_HEADER_KEYS:
        value = headers.get(key)
        if value is not None:
            subset[key] = value
    return subset


def _decode_head_text(raw_head: bytes, content_type: str) -> str:
    charset_match = _CHARSET_RE.search(content_type)
    candidates: list[str] = []
    if charset_match:
        declared = charset_match.group(1).lower()
        if declared in ("utf-16", "utf16") and raw_head[:2] not in (b"\xff\xfe", b"\xfe\xff"):
            candidates.append("utf-16-le" if raw_head[1:2] == b"\x00" else "utf-16-be")
        candidates.append(declared)
    elif raw_head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        candidates.append("utf-16")
    candidates.append("utf-8")

    for encoding in candidates:
        try:
            return raw_head.decode(encoding, errors="ignore").lower()
        except LookupError:
            continue
    return raw_head.decode("utf-8", errors="ignore").lower()


def _detect_challenge_reason(response: httpx.Response) -> str | None:
    status = response.status_code
    if status == 403:
        return "http_403_forbidden"
    if status == 429:
        return "http_429_rate_limited"
    if response.headers.get("retry-after"):
        return "retry_after_header"
    cf_mitigated = response.headers.get("cf-mitigated")
    if cf_mitigated is not None and cf_mitigated.strip() != "":
        return f"cf_mitigated:{cf_mitigated.strip().lower()}"
    if 300 <= status < 400:
        location = (response.headers.get("location") or "").lower()
        if any(
            token in location
            for token in (
                "cdn-cgi",
                "challenge-platform",
                "challenges.cloudflare.com",
                "__cf_chl_rt_tk",
            )
        ):
            return "redirect_challenge_location"

    content_type = (response.headers.get("content-type") or "").lower()
    raw_head = response.content[:MAX_CHALLENGE_SCAN_BYTES]
    if not raw_head:
        return None
    mime_type = content_type.split(";", 1)[0].strip()
    is_json_ct = mime_type == "application/json" or mime_type.endswith("+json")
    if is_json_ct:
        return None

    head_text = _decode_head_text(raw_head, content_type)
    stripped_head = head_text.lstrip("\ufeff \t\r\n")
    is_html_ct = mime_type in ("text/html", "application/xhtml+xml")
    looks_html = is_html_ct or _HTML_START_RE.match(stripped_head[:4096]) is not None
    if looks_html:
        for marker in CHALLENGE_BODY_MARKERS:
            if marker in head_text:
                return f"challenge_marker:{marker}"
    return None


class ChallengeBlockedError(RuntimeError):
    """Raised immediately when an upstream WAF/rate-limit challenge is detected."""

    def __init__(
        self,
        status_code: int,
        url: str,
        headers_subset: Mapping[str, str],
        reason: str,
        checkpoint_path: Path | None = None,
    ) -> None:
        self.status_code = status_code
        self.url = url
        self.headers_subset = dict(headers_subset)
        self.reason = reason
        self.checkpoint_path = checkpoint_path
        msg = (
            f"Fail-closed stop on {url} (HTTP {status_code}, reason={reason})"
            + (f"; checkpoint={checkpoint_path}" if checkpoint_path else "")
        )
        super().__init__(msg)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status_code": self.status_code,
            "url": self.url,
            "headers_subset": self.headers_subset,
            "reason": self.reason,
            "checkpoint_path": str(self.checkpoint_path) if self.checkpoint_path else None,
        }


class PoliteSeprecClient:
    """Sequential, throttled HTTP client that fails closed on challenges or 403/429."""

    def __init__(
        self,
        *,
        origin: str = DEFAULT_ORIGIN,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 20.0,
        min_interval: float = 1.0,
        jitter: float = 0.0,
        max_retries: int = 2,
        backoff_base: float = 1.0,
        checkpoint_path: Path | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("timeout must be finite and > 0")
        if not math.isfinite(min_interval) or min_interval < 0:
            raise ValueError("min_interval must be finite and >= 0")
        if not math.isfinite(jitter) or jitter < 0:
            raise ValueError("jitter must be finite and >= 0")
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        self.origin = origin
        self.timeout = timeout
        self.min_interval = min_interval
        self.jitter = jitter
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path is not None else None
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._last_request_at: float | None = None
        self.requests_made: int = 0
        self.last_status_code: int | None = None
        self.last_headers: dict[str, str] = {}
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
            headers={
                "Origin": origin,
                "Accept": "application/json, text/plain, */*",
                "User-Agent": user_agent,
            },
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _throttle(self) -> None:
        if self._last_request_at is not None and (self.min_interval > 0 or self.jitter > 0):
            elapsed = self._monotonic() - self._last_request_at
            target_wait = self.min_interval + (random.uniform(0.0, self.jitter) if self.jitter > 0 else 0.0)
            remaining = target_wait - elapsed
            if remaining > 0:
                self._sleep(remaining)

    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Mapping[str, Any] | None = None,
        checkpoint_context: Mapping[str, Any] | None = None,
    ) -> httpx.Response:
        """Execute a polite HTTP request with immediate fail-closed challenge detection."""
        attempt = 0
        while True:
            self._throttle()
            try:
                response = self._client.request(method, url, params=params, json=json_body)
            except (httpx.TimeoutException, httpx.TransportError):
                self._last_request_at = self._monotonic()
                self.requests_made += 1
                if attempt >= self.max_retries:
                    raise
                self._sleep(self.backoff_base * (2**attempt))
                attempt += 1
                continue

            self._last_request_at = self._monotonic()
            self.requests_made += 1
            subset = _headers_subset(response.headers)
            self.last_status_code = response.status_code
            self.last_headers = subset

            reason = _detect_challenge_reason(response)
            if reason is not None:
                saved_path: Path | None = None
                if self.checkpoint_path is not None:
                    payload: dict[str, Any] = {
                        "status": "blocked_by_challenge",
                        "blocked_at": utc_now_iso(),
                        "method": method.upper(),
                        "url": str(response.request.url),
                        "status_code": response.status_code,
                        "reason": reason,
                        "headers_subset": subset,
                        "requests_made": self.requests_made,
                    }
                    if checkpoint_context:
                        payload["context"] = dict(checkpoint_context)
                    saved_path = save_checkpoint(self.checkpoint_path, payload)
                raise ChallengeBlockedError(
                    status_code=response.status_code,
                    url=str(response.request.url),
                    headers_subset=subset,
                    reason=reason,
                    checkpoint_path=saved_path,
                )

            if response.status_code in TRANSIENT_STATUS_CODES and attempt < self.max_retries:
                self._sleep(self.backoff_base * (2**attempt))
                attempt += 1
                continue

            return response

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        checkpoint_context: Mapping[str, Any] | None = None,
    ) -> httpx.Response:
        return self.request("GET", url, params=params, checkpoint_context=checkpoint_context)

    def post(
        self,
        url: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        checkpoint_context: Mapping[str, Any] | None = None,
    ) -> httpx.Response:
        return self.request("POST", url, json_body=json_body, checkpoint_context=checkpoint_context)
