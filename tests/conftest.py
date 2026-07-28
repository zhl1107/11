from __future__ import annotations

import shutil
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo_project"


@pytest.fixture()
def demo_project(tmp_path: Path) -> Path:
    destination = tmp_path / "demo_project"
    shutil.copytree(DEMO, destination, ignore=shutil.ignore_patterns("outputs"))
    return destination


@pytest.fixture(autouse=True)
def isolated_project_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "QMARKER_PROJECT_REGISTRY",
        str(tmp_path / ".qmarker-test-projects.json"),
    )
