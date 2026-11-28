"""Fixtures for the fea post-processing scripts (no cgx/ccx needed)."""

import importlib
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

FEA = Path(__file__).parents[1] / "fea"


@pytest.fixture(name="fea")
def fixture_fea(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Put the fea scripts on the path and return the force-curve reader."""
    monkeypatch.syspath_prepend(str(FEA))
    return importlib.import_module("force_deflection")


@pytest.fixture(name="tear")
def fixture_tear(fea: ModuleType) -> ModuleType:
    """Return the tear-threshold check, which imports the reader."""
    assert fea
    return importlib.import_module("tear_check")


@pytest.fixture(name="run")
def fixture_run(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., None]:
    """Return a runner for a script's command line."""

    def run(module: ModuleType, *args: str) -> None:
        monkeypatch.setattr(sys, "argv", ["script", *args])
        module.main()

    return run
