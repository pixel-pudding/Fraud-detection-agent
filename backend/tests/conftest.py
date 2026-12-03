"""Shared fixtures: a small synthetic snapshot built once per test session."""
from __future__ import annotations

from pathlib import Path

import pytest

from pvfic.bench.generator import generate_dataset
from pvfic.bench.storage import build_duckdb_snapshot

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def snapshot(tmp_path_factory) -> Path:
    """A 12-case snapshot, independent of whatever is in data/."""
    root = tmp_path_factory.mktemp("pvfic_snapshot")
    bundles, _manifest = generate_dataset(
        total_cases=12, master_seed=42,
        cases_dir=root / "cases", processed_dir=root / "processed",
    )
    path = root / "snapshots" / "pvfic_snapshot.duckdb"
    build_duckdb_snapshot(bundles, snapshot_path=path)
    return path


@pytest.fixture(scope="session")
def first_case(snapshot) -> str:
    from pvfic.pipeline import list_cases
    return list_cases(snapshot, limit=1)[0]["case_id"]
