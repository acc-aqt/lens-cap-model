"""Tests for the finger model builder (needs cgx, skipped without it)."""

import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType

import pytest

BUILDER = Path(__file__).parents[1] / "fea" / "build_finger_model.py"
CGX = Path.home() / "src/cgx/CalculiX/cgx_2.24/src/cgx"

pytestmark = pytest.mark.skipif(not CGX.is_file(), reason="cgx not found")


def load_builder() -> ModuleType:
    """Import the builder script as a module."""
    spec = importlib.util.spec_from_file_location(
        "build_finger_model", BUILDER
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_builder(
    monkeypatch: pytest.MonkeyPatch, out: Path, *args: str
) -> None:
    """Run the builder's command line into ``out``."""
    argv = ["build_finger_model.py", "--out", str(out), *args]
    monkeypatch.setattr(sys, "argv", argv)
    load_builder().main()


def keyword_blocks(path: Path) -> dict[str, list[str]]:
    """Map each keyword line of a CalculiX file to its data lines."""
    blocks: dict[str, list[str]] = {}
    rows: list[str] = []
    for line in path.read_text().splitlines():
        if line.startswith("*"):
            rows = blocks.setdefault(line, [])
        elif line.strip():
            rows.append(line)
    return blocks


def node_coordinates(path: Path) -> dict[int, tuple[float, float, float]]:
    """Read node coordinates from a mesh file."""
    nodes = {}
    for key, rows in keyword_blocks(path).items():
        if key.upper().startswith("*NODE"):
            for row in rows:
                n, x, y, z = (float(v) for v in row.split(",")[:4])
                nodes[int(n)] = (x, y, z)
    return nodes


def surface_elements(path: Path, name: str) -> list[int]:
    """Return the element ids of a named element surface."""
    rows = keyword_blocks(path)[f"*SURFACE, NAME={name}, TYPE=ELEMENT"]
    return [int(row.split(",")[0]) for row in rows]


def element_nodes(path: Path) -> dict[int, list[int]]:
    """Read element connectivity from a cgx mesh file."""
    elements: dict[int, list[int]] = {}
    ids: list[int] = []
    for key, rows in keyword_blocks(path).items():
        if key.upper().startswith("*ELEMENT"):
            for row in rows:
                ids += [int(v) for v in row.split(",") if v.strip()]
    while ids:
        elements[ids[0]] = ids[1:21]
        ids = ids[21:]
    return elements


def test_squeeze_writes_deck_with_sets_and_surfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Squeeze mode writes the deck, its node sets and contact surfaces."""
    run_builder(monkeypatch, tmp_path, "--mode", "squeeze")

    deck = (tmp_path / "squeeze.inp").read_text()
    for include in ("all.msh", "pad.msh", "sets.nam", "surfaces.sur"):
        assert f"*INCLUDE, INPUT={include}" in deck
        assert (tmp_path / include).is_file()
    assert "Swall, Spad" in deck
    sets = keyword_blocks(tmp_path / "sets.nam")
    for name in ("Nsymx", "Nsymy", "Nanchor", "Nref"):
        assert sets[f"*NSET, NSET={name}"]
    assert surface_elements(tmp_path / "surfaces.sur", "Swall")
    assert surface_elements(tmp_path / "surfaces.sur", "Spad")


def test_squeeze_pushes_pad_on_outer_wall_towards_axis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pad touches the outer wall near +x and moves by gap + travel."""
    run_builder(monkeypatch, tmp_path, "--mode", "squeeze", "--travel", "3")

    deck = keyword_blocks(tmp_path / "squeeze.inp")
    ref = keyword_blocks(tmp_path / "sets.nam")["*NSET, NSET=Nref"][0]
    assert deck["*BOUNDARY"][-1] == f"{ref}, 1, 1, -3.05"
    nodes = node_coordinates(tmp_path / "all.msh")
    elements = element_nodes(tmp_path / "all.msh")
    for eid in surface_elements(tmp_path / "surfaces.sur", "Swall"):
        x, y, _ = (
            sum(nodes[n][i] for n in elements[eid]) / 20 for i in range(3)
        )
        assert math.hypot(x, y) > 36.5
        assert math.degrees(math.atan2(y, x)) < 60.0


def test_pull_is_not_implemented(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pull mode is accepted but not built yet."""
    with pytest.raises(NotImplementedError, match="pull"):
        run_builder(monkeypatch, tmp_path, "--mode", "pull")
