"""Tier 3 — Playwright browser E2E verification suite (PW-01..PW-10, 10 tests).

Serves built `dashboard/dist/` strictly mounted at `/seprec-data/` and runs
headless Chromium against both desktop (`1440x900`) and mobile (`390x844`).

Executes `_playwright_runner.py` directly when `playwright` is installed in the
pytest interpreter, or delegates cleanly to `/opt/pyenv/shims/python3` (where
Playwright 1.65.2 + `/usr/bin/google-chrome` 158 are pre-installed). Fails
explicitly if neither interpreter provides Playwright — never silently skips.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from _helpers import EXPECTED_ROUTES


def _run_playwright_suite(
    served_dashboard_origin: str,
    dashboard_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, Any]:
    runner = Path(__file__).with_name("_playwright_runner.py")
    shot_dir = tmp_path_factory.mktemp("pw_screenshots")
    out_json = shot_dir / "pw_report.json"
    pub_data = dashboard_dir / "public" / "data"

    # Prefer current interpreter if playwright is importable; else use pre-installed pyenv python3
    try:
        import playwright  # noqa: F401

        py_exe = sys.executable
    except ImportError:
        pyenv_py = Path("/opt/pyenv/shims/python3")
        if pyenv_py.is_file():
            probe = subprocess.run(
                [str(pyenv_py), "-c", "import playwright"],
                capture_output=True,
                check=False,
            )
            if probe.returncode == 0:
                py_exe = str(pyenv_py)
            else:
                pytest.fail(
                    "Playwright is not importable in either current Python or /opt/pyenv/shims/python3."
                )
        else:
            pytest.fail(
                "Playwright is not installed in the active Python environment. "
                "Install `playwright` or ensure `/opt/pyenv/shims/python3` is available."
            )

    res = subprocess.run(
        [
            py_exe,
            str(runner),
            "--base-url",
            served_dashboard_origin,
            "--screenshot-dir",
            str(shot_dir),
            "--public-data-dir",
            str(pub_data) if pub_data.is_dir() else "",
            "--output-json",
            str(out_json),
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert res.returncode == 0, (
        f"Playwright runner failed (exit {res.returncode}):\n"
        f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
    )
    assert out_json.is_file(), "Playwright runner did not emit pw_report.json"
    return json.loads(out_json.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def pw_report(
    served_dashboard_origin: str,
    dashboard_dir: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, Any]:
    return _run_playwright_suite(served_dashboard_origin, dashboard_dir, tmp_path_factory)


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw01_all_routes_http_200_with_main_and_h1(pw_report: dict[str, Any]) -> None:
    routes = pw_report["pw01_routes"]
    for route in EXPECTED_ROUTES:
        assert route in routes, f"Route {route} not visited"
        info = routes[route]
        assert info["status"] == 200, f"{route}: expected HTTP 200, got {info['status']}"
        assert info["has_main"] is True, f"{route}: missing <main>"
        assert info["h1_count"] >= 1, f"{route}: missing <h1>"


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw02_zero_console_errors_and_pageerrors_all_routes(pw_report: dict[str, Any]) -> None:
    assert pw_report["pw02_console_errors"] == [], (
        f"Console errors detected: {pw_report['pw02_console_errors']}"
    )
    assert pw_report["pw02_page_errors"] == [], (
        f"Uncaught page errors detected: {pw_report['pw02_page_errors']}"
    )


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw03_offline_first_zero_failed_and_zero_external_requests(
    pw_report: dict[str, Any],
) -> None:
    assert pw_report["pw03_failed_requests"] == [], (
        f"Failed/4xx/5xx network requests: {pw_report['pw03_failed_requests']}"
    )
    assert pw_report["pw03_external_requests"] == [], (
        f"External (non-localhost) network requests violate offline-first contract: "
        f"{pw_report['pw03_external_requests']}"
    )


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw04_single_word_spanish_titles_all_routes_and_open_dialogs(
    pw_report: dict[str, Any],
) -> None:
    assert pw_report["pw04_title_violations"] == [], (
        "Multi-word or empty titles detected:\n" + "\n".join(pw_report["pw04_title_violations"])
    )


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw05_zero_banned_jargon_in_inner_text_all_routes_tabs_dialogs(
    pw_report: dict[str, Any],
) -> None:
    assert pw_report["pw05_jargon_violations"] == [], (
        f"Banned technical jargon found in visible innerText: "
        f"{pw_report['pw05_jargon_violations']}"
    )


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw06_zero_horizontal_overflow_desktop_1440_and_mobile_390(
    pw_report: dict[str, Any],
) -> None:
    assert pw_report["pw06_overflow_violations"] == [], (
        f"Horizontal overflow detected: {pw_report['pw06_overflow_violations']}"
    )


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw07_nav_aria_current_page_and_local_fonts_loaded(
    pw_report: dict[str, Any],
) -> None:
    assert pw_report["pw07_missing_aria_current"] == [], (
        f"Routes missing aria-current='page' on nav link: {pw_report['pw07_missing_aria_current']}"
    )
    fonts_by_route = pw_report["pw07_loaded_fonts"]
    for route, fonts in fonts_by_route.items():
        joined = " | ".join(fonts).lower()
        assert "source serif" in joined, f"{route}: Source Serif 4 not loaded ({fonts})"
        assert "inter" in joined, f"{route}: Inter font not loaded ({fonts})"


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw08_interactive_dialog_sortable_table_tabs_and_filters(
    pw_report: dict[str, Any],
) -> None:
    inter = pw_report["pw08_interactions"]
    assert inter.get("dialog_tested") is True, (
        "Interactive native <dialog> trigger/open/Escape close could not be verified"
    )
    assert inter.get("sort_tested") is True, (
        "Sortable <th> <button> aria-sort toggle (ascending <-> descending) failed"
    )
    assert inter.get("tabs_tested") is True, (
        "Tabbed panel switch ([role='tab'] aria-selected='true') failed"
    )
    assert inter.get("filter_tested") is True, (
        "Search/filter control (<search> input or <select>) could not be exercised"
    )


@pytest.mark.tier3
@pytest.mark.playwright
@pytest.mark.privacy
def test_pw09_no_pii_emails_or_phones_rendered_or_in_public_data(
    pw_report: dict[str, Any],
) -> None:
    assert pw_report["pw09_pii_hits"] == [], (
        f"Potential PII leaked into UI or dashboard/public/data/: {pw_report['pw09_pii_hits']}"
    )


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw10_visual_screenshots_desktop_and_mobile_saved(
    pw_report: dict[str, Any],
) -> None:
    shots = pw_report["pw10_screenshots"]
    expected_count = len(EXPECTED_ROUTES) * 2
    assert len(shots) == expected_count, (
        f"Expected {expected_count} screenshots (desktop + mobile), got {len(shots)}"
    )
    for shot in shots:
        p = Path(shot)
        assert p.is_file() and p.stat().st_size > 1024, f"Missing/empty screenshot {p}"


@pytest.mark.tier3
@pytest.mark.playwright
def test_pw11_coordinate_concentration_map_layers_and_filter(
    pw_report: dict[str, Any],
) -> None:
    coord = pw_report["pw11_coord_map"]
    assert coord["svg_present"] is True, "#bolivia-coords-map must render an inline SVG"
    assert coord["svg_nan_hits"] == [], f"Coordinate map SVG contains NaN/Infinity: {coord['svg_nan_hits']}"
    layers = coord["layers_checked"]
    for layer in ("concentracion", "agrupacion", "ubicaciones"):
        assert layer in layers, f"Missing layer toggle {layer!r} in coordinate map"
        assert layers[layer]["svg_ok"] is True, f"Layer {layer!r} failed SVG integrity check"
        assert layers[layer]["circle_count"] >= 1, f"Layer {layer!r} rendered no coordinate circles"
    assert coord["dept_filter_empty_ok"] is True, (
        f"Unexpected department filter status for Beni: {coord['dept_filter_status']!r}"
    )
