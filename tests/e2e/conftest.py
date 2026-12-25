"""Pytest configuration and shared fixtures for opaque-box E2E tests."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

_E2E_DIR = str(Path(__file__).resolve().parent)
if _E2E_DIR not in sys.path:
    sys.path.insert(0, _E2E_DIR)

from _helpers import (
    MockSeprecState,
    start_dashboard_server,
    start_mock_seprec_server,
)


def pytest_configure(config: pytest.Config) -> None:
    markers = [
        "tier1: Tier 1 isolated happy-path feature coverage tests",
        "tier2: Tier 2 boundary, corner-case, encoding, and fail-closed tests",
        "tier3: Tier 3 pairwise cross-feature integration tests",
        "tier4: Tier 4 real-world end-to-end workload scenarios",
        "playwright: Browser E2E tests (PW-01..PW-10) against dashboard/dist/",
        "odkn: ODKN v0.4 / OKF v0.3 knowledge bundle tests",
        "cli: src/seprec_data CLI and HTTP client tests",
        "ci: GitHub Actions workflow tests",
        "docs: README and datos-bo/bundles.yaml documentation tests",
        "data: data/processed/ schema, encoding, and provenance tests",
        "privacy: PII exclusion and repository cleanliness tests",
    ]
    for marker in markers:
        config.addinivalue_line("markers", marker)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def knowledge_dir(repo_root: Path) -> Path:
    return repo_root / "knowledge"


@pytest.fixture(scope="session")
def processed_dir(repo_root: Path) -> Path:
    return repo_root / "data" / "processed"


@pytest.fixture(scope="session")
def dashboard_dir(repo_root: Path) -> Path:
    return repo_root / "dashboard"


@pytest.fixture(scope="session")
def dashboard_dist_dir(dashboard_dir: Path) -> Path:
    return dashboard_dir / "dist"


@pytest.fixture
def mock_seprec() -> Iterator[tuple[MockSeprecState, str]]:
    """Isolated local mock server mimicking servicios.seprec.gob.bo/api/."""
    state = MockSeprecState()
    server, base_url = start_mock_seprec_server(state)
    try:
        yield state, base_url
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="session")
def served_dashboard_origin(dashboard_dist_dir: Path) -> Iterator[str]:
    """Serve built dashboard/dist/ strictly mounted at /seprec-data/."""
    if not dashboard_dist_dir.is_dir():
        pytest.fail(
            f"dashboard/dist/ not found at {dashboard_dist_dir}. "
            "Build the Astro explorer first (`cd dashboard && npm run build`)."
        )
    server, base_url = start_dashboard_server(dashboard_dist_dir, "/seprec-data")
    try:
        yield base_url
    finally:
        server.shutdown()
        server.server_close()
