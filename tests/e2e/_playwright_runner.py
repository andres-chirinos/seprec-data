"""Standalone Playwright E2E runner for PW-01..PW-10 checks.

Executed directly when `playwright` is importable in the pytest interpreter,
or invoked via `/opt/pyenv/shims/python3` subprocess when pytest runs inside a
venv that does not bundle `playwright`. Emits structured JSON to stdout/file.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import urllib.parse
from pathlib import Path
from typing import Any

EXPECTED_ROUTES = (
    "/seprec-data/",
    "/seprec-data/publicaciones/",
    "/seprec-data/empresas/",
    "/seprec-data/territorio/",
    "/seprec-data/datos/",
)

BANNED_JARGON_RE = re.compile(
    r"\b(ODKN|OKF|ODCS|XKOS|DuckDB|SQL|Crosswalk|Drift|cuarentena|"
    r"RFC[- ]?4180|SHA[- ]?256|SHA256|ine-dpa|Plane\s*0|"
    r"Tier\s*[12](?:\/[12])?|st\/v1|all_varchar|has_personal_data|"
    r"TLP:CLEAR|cf-mitigated|SIN_SUBTIPO|OpenAPI|"
    r"Cloudflare|Turnstile|Base64|JSON-LD)\b"
    r"|(?<![\w/])1:0(?![\w/])"
    r"|\b[a-z][a-z0-9]*_[a-z0-9_]+\b",
    re.IGNORECASE,
)

PII_EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+-]+@(?:gmail|hotmail|yahoo|outlook|live)\.[a-z]{2,}",
    re.IGNORECASE,
)

KNOWN_PII_LITERALS = ("69544001", "lapacenitaoriginal@gmail.com")


def _launch_chromium(pw: Any) -> Any:
    chrome_path = Path("/usr/bin/google-chrome")
    if chrome_path.is_file():
        return pw.chromium.launch(executable_path=str(chrome_path), headless=True)
    if Path("/opt/ms-playwright").is_dir() and not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/opt/ms-playwright"
    return pw.chromium.launch(headless=True)


def _is_localhost(url: str) -> bool:
    if url.startswith(("data:", "blob:", "about:")):
        return True
    parsed = urllib.parse.urlparse(url)
    return parsed.hostname in {"127.0.0.1", "localhost", "::1"}


def _slug_from_route(route: str) -> str:
    stripped = route.strip("/").replace("/", "_")
    return stripped or "root"


def _audit_titles_and_jargon(page: Any) -> dict[str, Any]:
    return page.evaluate(
        """() => {
            const pick = (sel) => Array.from(document.querySelectorAll(sel))
                .filter(el => {
                    const st = window.getComputedStyle(el);
                    if (st.display === 'none' || st.visibility === 'hidden') return false;
                    const rect = el.getBoundingClientRect();
                    return rect.width > 0 || rect.height > 0 || el.offsetParent !== null;
                })
                .map(el => ({
                    tag: el.tagName.toLowerCase(),
                    text: (el.innerText || el.textContent || '').trim()
                }));
            return {
                nav: pick('header nav a'),
                headings: pick('h1, h2, h3'),
                tabs: pick('[role="tab"]'),
                dialogHeadings: pick('dialog[open] h1, dialog[open] h2, dialog[open] h3'),
                innerText: document.body ? (document.body.innerText || '') : '',
                hasMain: Boolean(document.querySelector('main')),
                h1Count: document.querySelectorAll('h1').length,
                navCurrentCount: document.querySelectorAll('header nav a[aria-current="page"]').length,
                fontsLoaded: [],
                scrollWidth: document.documentElement.scrollWidth,
                innerWidth: window.innerWidth,
            };
        }"""
    )


def _check_single_word_items(audit: dict[str, Any], route: str) -> list[str]:
    violations: list[str] = []
    for group in ("nav", "headings", "tabs", "dialogHeadings"):
        for item in audit.get(group, []):
            txt = item["text"].strip()
            words = txt.split()
            if len(words) != 1:
                violations.append(f"{route} [{group} <{item['tag']}>]: {txt!r} ({len(words)} words)")
    return violations


def run_all_checks(
    base_origin: str,
    screenshot_dir: Path,
    public_data_dir: Path | None = None,
) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    screenshot_dir.mkdir(parents=True, exist_ok=True)
    origin_root = base_origin.rstrip("/")
    origin_root = origin_root.removesuffix("/seprec-data")

    results: dict[str, Any] = {
        "pw01_routes": {},
        "pw02_console_errors": [],
        "pw02_page_errors": [],
        "pw03_failed_requests": [],
        "pw03_external_requests": [],
        "pw04_title_violations": [],
        "pw05_jargon_violations": [],
        "pw06_overflow_violations": [],
        "pw07_missing_aria_current": [],
        "pw07_loaded_fonts": {},
        "pw08_interactions": {},
        "pw09_pii_hits": [],
        "pw10_screenshots": [],
    }

    with sync_playwright() as pw:
        browser = _launch_chromium(pw)
        try:
            # Desktop pass (1440x900)
            ctx_desktop = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx_desktop.new_page()

            console_errors: list[str] = []
            page_errors: list[str] = []
            failed_reqs: list[str] = []
            external_reqs: list[str] = []

            page.on(
                "console",
                lambda msg: console_errors.append(f"[{page.url}] {msg.text}")
                if msg.type == "error"
                else None,
            )
            page.on("pageerror", lambda err: page_errors.append(f"[{page.url}] {err}"))
            page.on(
                "requestfailed",
                lambda req: failed_reqs.append(
                    f"FAILED {req.method} {req.url} ({req.failure})"
                ),
            )
            page.on(
                "response",
                lambda resp: failed_reqs.append(f"HTTP {resp.status} {resp.url}")
                if resp.status >= 400
                else None,
            )
            page.on(
                "request",
                lambda req: external_reqs.append(req.url)
                if not _is_localhost(req.url)
                else None,
            )

            for route in EXPECTED_ROUTES:
                url = origin_root + route
                resp = page.goto(url, wait_until="networkidle", timeout=30_000)
                page.wait_for_timeout(300)
                status = resp.status if resp else 0
                audit = _audit_titles_and_jargon(page)

                results["pw01_routes"][route] = {
                    "status": status,
                    "has_main": audit["hasMain"],
                    "h1_count": audit["h1Count"],
                }
                results["pw04_title_violations"].extend(_check_single_word_items(audit, route))

                jargon_hits = sorted({m.group(0) for m in BANNED_JARGON_RE.finditer(audit["innerText"])})
                if jargon_hits:
                    results["pw05_jargon_violations"].append({"route": route, "hits": jargon_hits})

                if audit["scrollWidth"] > audit["innerWidth"] + 1:
                    results["pw06_overflow_violations"].append(
                        {
                            "route": route,
                            "viewport": "1440x900",
                            "scrollWidth": audit["scrollWidth"],
                            "innerWidth": audit["innerWidth"],
                        }
                    )

                if audit["navCurrentCount"] < 1:
                    results["pw07_missing_aria_current"].append(route)

                loaded_fonts = page.evaluate(
                    """async () => {
                        await document.fonts.ready;
                        return Array.from(document.fonts)
                            .filter(f => f.status === 'loaded')
                            .map(f => f.family.replace(/^["']|["']$/g, ''));
                    }"""
                )
                results["pw07_loaded_fonts"][route] = sorted(set(loaded_fonts))

                for lit in KNOWN_PII_LITERALS:
                    if lit.lower() in audit["innerText"].lower():
                        results["pw09_pii_hits"].append(f"{route}: literal {lit!r}")
                for em in PII_EMAIL_RE.findall(audit["innerText"]):
                    results["pw09_pii_hits"].append(f"{route}: email {em!r}")

                shot = screenshot_dir / f"desktop_{_slug_from_route(route)}.png"
                page.screenshot(path=str(shot), full_page=True)
                results["pw10_screenshots"].append(str(shot))

            # PW-08 Interactive checks across routes
            dialog_tested = False
            sort_tested = False
            tabs_tested = False
            filter_tested = False

            for route in EXPECTED_ROUTES:
                page.goto(origin_root + route, wait_until="networkidle", timeout=30_000)
                page.wait_for_timeout(200)

                # Native <dialog> check (Buscar / Filtros trigger)
                if not dialog_tested:
                    trigger = page.locator(
                        "header button:has-text('Buscar'), header button:has-text('Filtros'), "
                        "button[command='show-modal']"
                    ).first
                    if trigger.count() > 0 and trigger.is_visible():
                        trigger.click()
                        page.wait_for_timeout(200)
                        open_dlg = page.locator("dialog[open]")
                        if open_dlg.count() > 0:
                            dlg_audit = _audit_titles_and_jargon(page)
                            results["pw04_title_violations"].extend(
                                _check_single_word_items(
                                    {"dialogHeadings": dlg_audit["dialogHeadings"]},
                                    f"{route} (open dialog)",
                                )
                            )
                            dlg_text = open_dlg.first.inner_text()
                            dlg_jargon = sorted(
                                {m.group(0) for m in BANNED_JARGON_RE.finditer(dlg_text)}
                            )
                            if dlg_jargon:
                                results["pw05_jargon_violations"].append(
                                    {"route": f"{route} (open dialog)", "hits": dlg_jargon}
                                )
                            page.keyboard.press("Escape")
                            page.wait_for_timeout(200)
                            dialog_tested = open_dlg.count() == 0

                # Sortable <th> <button> check
                if not sort_tested:
                    sort_btn = page.locator("table thead th button").first
                    if sort_btn.count() > 0 and sort_btn.is_visible():
                        th = sort_btn.locator("xpath=ancestor::th[1]")
                        sort_btn.click()
                        page.wait_for_timeout(150)
                        first_sort = th.get_attribute("aria-sort")
                        sort_btn.click()
                        page.wait_for_timeout(150)
                        second_sort = th.get_attribute("aria-sort")
                        sort_tested = (
                            first_sort in {"ascending", "descending"}
                            and second_sort in {"ascending", "descending"}
                            and first_sort != second_sort
                        )
                        results["pw08_interactions"]["sort_states"] = [first_sort, second_sort]
                        results["pw08_interactions"]["has_status_region"] = (
                            page.locator("[role='status']").count() > 0
                        )

                # Tabs check (Tabla / Gráfico)
                if not tabs_tested:
                    tabs = page.locator("[role='tab']")
                    if tabs.count() >= 2:
                        second = tabs.nth(1)
                        if second.is_visible():
                            second.click()
                            page.wait_for_timeout(200)
                            sel_after = second.get_attribute("aria-selected")
                            tab_audit = _audit_titles_and_jargon(page)
                            tab_jargon = sorted(
                                {m.group(0) for m in BANNED_JARGON_RE.finditer(tab_audit["innerText"])}
                            )
                            if tab_jargon:
                                results["pw05_jargon_violations"].append(
                                    {"route": f"{route} (tab 2)", "hits": tab_jargon}
                                )
                            tabs_tested = sel_after == "true"

                # Filter input check (<search> or filter <input>/<select>)
                if not filter_tested:
                    search_input = page.locator(
                        "search input, form input[type='search'], form input[type='text'], "
                        "form select"
                    ).first
                    if search_input.count() > 0 and search_input.is_visible():
                        tag = search_input.evaluate("el => el.tagName.toLowerCase()")
                        if tag == "select":
                            opt_count = search_input.locator("option").count()
                            if opt_count >= 2:
                                val = search_input.locator("option").nth(1).get_attribute("value")
                                if val is not None:
                                    search_input.select_option(val)
                                    filter_tested = True
                        else:
                            search_input.fill("a")
                            page.wait_for_timeout(150)
                            filter_tested = True

            # PW-11 Coordinate concentration map checks on /seprec-data/territorio/
            page.goto(origin_root + "/seprec-data/territorio/", wait_until="networkidle", timeout=30_000)
            page.wait_for_timeout(250)
            coord_svg = page.locator("#bolivia-coords-map svg")
            coord_check: dict[str, Any] = {
                "svg_present": coord_svg.count() > 0,
                "svg_nan_hits": [],
                "layers_checked": {},
                "dept_filter_status": "",
                "dept_filter_empty_ok": False,
            }
            if coord_svg.count() > 0:
                svg_markup = coord_svg.first.evaluate("el => el.outerHTML")
                coord_check["svg_nan_hits"] = re.findall(r"\b(?:NaN|Infinity|-Infinity)\b", svg_markup)
                for layer_val in ("agrupacion", "ubicaciones", "concentracion"):
                    radio = page.locator(f"input[name='capa'][value='{layer_val}']")
                    if radio.count() > 0:
                        radio.check()
                        page.wait_for_timeout(150)
                        layer_svg = page.locator("#bolivia-coords-map svg")
                        markup = layer_svg.first.evaluate("el => el.outerHTML") if layer_svg.count() > 0 else ""
                        dots = layer_svg.first.locator("g[aria-label='dot'] circle").count() if layer_svg.count() > 0 else 0
                        coord_check["layers_checked"][layer_val] = {
                            "svg_ok": layer_svg.count() > 0 and not re.search(r"\b(?:NaN|Infinity|-Infinity)\b", markup),
                            "circle_count": dots,
                        }
                # Check department filter (Beni = "08") updates status cleanly (empty or real subset)
                dept_sel = page.locator("#coord-depto")
                if dept_sel.count() > 0:
                    unfiltered_status = (
                        page.locator("#coord-status").inner_text()
                        if page.locator("#coord-status").count() > 0
                        else ""
                    )
                    dept_sel.select_option("08")
                    page.wait_for_timeout(150)
                    status_txt = (
                        page.locator("#coord-status").inner_text()
                        if page.locator("#coord-status").count() > 0
                        else ""
                    )
                    coord_check["dept_filter_status"] = status_txt
                    coord_check["dept_filter_empty_ok"] = (
                        "Sin empresas con coordenadas" in status_txt
                        or (
                            "Mostrando " in status_txt
                            and "georreferenciada" in status_txt
                            and status_txt != unfiltered_status
                        )
                    )
                    dept_sel.select_option("")
                    page.wait_for_timeout(150)
                # Verify rendered page jargon remained clean after switching layers
                after_audit = _audit_titles_and_jargon(page)
                after_jargon = sorted({m.group(0) for m in BANNED_JARGON_RE.finditer(after_audit["innerText"])})
                if after_jargon:
                    results["pw05_jargon_violations"].append(
                        {"route": "/seprec-data/territorio/ (coord layers)", "hits": after_jargon}
                    )
            results["pw11_coord_map"] = coord_check

            results["pw08_interactions"].update(
                {
                    "dialog_tested": dialog_tested,
                    "sort_tested": sort_tested,
                    "tabs_tested": tabs_tested,
                    "filter_tested": filter_tested,
                }
            )
            ctx_desktop.close()

            # Mobile pass (390x844)
            ctx_mobile = browser.new_context(viewport={"width": 390, "height": 844})
            mpage = ctx_mobile.new_page()
            mpage.on(
                "console",
                lambda msg: console_errors.append(f"[mobile {mpage.url}] {msg.text}")
                if msg.type == "error"
                else None,
            )
            mpage.on("pageerror", lambda err: page_errors.append(f"[mobile {mpage.url}] {err}"))
            mpage.on(
                "request",
                lambda req: external_reqs.append(req.url)
                if not _is_localhost(req.url)
                else None,
            )

            for route in EXPECTED_ROUTES:
                url = origin_root + route
                mpage.goto(url, wait_until="networkidle", timeout=30_000)
                mpage.wait_for_timeout(250)
                dims = mpage.evaluate(
                    "() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth})"
                )
                if dims["sw"] > dims["iw"] + 1:
                    results["pw06_overflow_violations"].append(
                        {
                            "route": route,
                            "viewport": "390x844",
                            "scrollWidth": dims["sw"],
                            "innerWidth": dims["iw"],
                        }
                    )
                shot = screenshot_dir / f"mobile_{_slug_from_route(route)}.png"
                mpage.screenshot(path=str(shot), full_page=True)
                results["pw10_screenshots"].append(str(shot))
            ctx_mobile.close()

            results["pw02_console_errors"] = console_errors
            results["pw02_page_errors"] = page_errors
            results["pw03_failed_requests"] = failed_reqs
            results["pw03_external_requests"] = external_reqs
        finally:
            browser.close()

    # PW-09 filesystem check on dashboard/public/data/ (if provided)
    if public_data_dir and public_data_dir.is_dir():
        for p in sorted(public_data_dir.rglob("*")):
            if not p.is_file():
                continue
            if p.suffix.lower() not in {".json", ".csv", ".txt", ".md"}:
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            for lit in KNOWN_PII_LITERALS:
                if lit.lower() in text.lower():
                    results["pw09_pii_hits"].append(f"{p.name}: literal {lit!r}")
            for em in PII_EMAIL_RE.findall(text):
                results["pw09_pii_hits"].append(f"{p.name}: email {em!r}")

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run Playwright PW-01..PW-10 checks.")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--screenshot-dir", required=True)
    parser.add_argument("--public-data-dir", default="")
    parser.add_argument("--output-json", required=True)
    args = parser.parse_args(argv)

    pub_dir = Path(args.public_data_dir) if args.public_data_dir else None
    report = run_all_checks(args.base_url, Path(args.screenshot_dir), pub_dir)
    Path(args.output_json).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
