"""Tests for the finger model builder (needs cgx, skipped without it)."""

import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType

import pytest

BUILDER = Path(__file__).parents[1] / "fea" / "build_finger_model.py"
CGX = Path.home() / "src/cgx/CalculiX/cgx_2.24/src/cgx"

# Corner nodes (0-based) of each C3D8/C3D20 face, from the CalculiX manual
CCX_HEX_FACE_CORNERS = {
    "S1": (0, 1, 2, 3),
    "S2": (4, 7, 6, 5),
    "S3": (0, 4, 5, 1),
    "S4": (1, 5, 6, 2),
    "S5": (2, 6, 7, 3),
    "S6": (3, 7, 4, 0),
}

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


def mean_point(
    points: list[tuple[float, float, float]],
) -> tuple[float, float, float]:
    """Return the mean of the points."""
    n = len(points)
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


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


def test_pull_writes_deck_with_sets_and_surfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pull mode writes the deck, its node sets and contact surfaces."""
    run_builder(monkeypatch, tmp_path, "--mode", "pull")

    deck = (tmp_path / "pull.inp").read_text()
    for include in ("all.msh", "pad.msh", "sets.nam", "surfaces.sur"):
        assert f"*INCLUDE, INPUT={include}" in deck
        assert (tmp_path / include).is_file()
    assert "Swall, Spad" in deck
    sets = keyword_blocks(tmp_path / "sets.nam")
    for name in ("Nsymx", "Nsymy", "Nanchor", "Nref"):
        assert sets[f"*NSET, NSET={name}"]
    assert surface_elements(tmp_path / "surfaces.sur", "Swall")
    assert surface_elements(tmp_path / "surfaces.sur", "Spad")


def wall_face_centres(
    out: Path,
) -> list[tuple[tuple[float, float, float], tuple[float, float, float]]]:
    """Return (element centre, face centre) for each Swall face."""
    nodes = node_coordinates(out / "all.msh")
    elements = element_nodes(out / "all.msh")
    rows = keyword_blocks(out / "surfaces.sur")[
        "*SURFACE, NAME=Swall, TYPE=ELEMENT"
    ]
    centres = []
    for row in rows:
        eid, face = (v.strip() for v in row.split(","))
        conn = elements[int(eid)]
        corners = CCX_HEX_FACE_CORNERS[face]
        centres.append(
            (
                mean_point([nodes[n] for n in conn]),
                mean_point([nodes[conn[i]] for i in corners]),
            )
        )
    return centres


def test_pull_moves_finger_outward_against_inner_wall(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Contact faces face -x on the inner wall and fillet; finger moves +x."""
    run_builder(monkeypatch, tmp_path, "--mode", "pull", "--travel", "3")

    deck = keyword_blocks(tmp_path / "pull.inp")
    ref = keyword_blocks(tmp_path / "sets.nam")["*NSET, NSET=Nref"][0]
    assert deck["*BOUNDARY"][-1] == f"{ref}, 1, 1, 3.05"
    centres = wall_face_centres(tmp_path)
    assert centres
    for (ex, ey, ez), (fx, fy, _) in centres:
        assert math.hypot(ex, ey) < 37.5
        assert ez > 1.0
        assert math.degrees(math.atan2(ey, ex)) < 60.0
        assert fx < ex
        assert math.hypot(fx, fy) < math.hypot(ex, ey)


def test_pull_finger_spans_below_rim_to_above_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The 8 mm finger reaches 8 mm below the rim top and past it."""
    run_builder(monkeypatch, tmp_path, "--mode", "pull")

    finger = node_coordinates(tmp_path / "pad.msh")
    zs = [z for _, _, z in finger.values()]
    assert min(zs) == pytest.approx(12.0)
    assert max(zs) == pytest.approx(35.0)
    assert max(x for x, _, _ in finger.values()) == pytest.approx(36.45)
    assert max(y for _, y, _ in finger.values()) == pytest.approx(8.0)


@pytest.mark.parametrize("mode", ["squeeze", "pull"])
def test_finger_elements_are_not_inverted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    """Every rigid finger C3D8 has positive volume at its first corner."""
    run_builder(monkeypatch, tmp_path, "--mode", mode)

    nodes = node_coordinates(tmp_path / "pad.msh")
    rows = keyword_blocks(tmp_path / "pad.msh")[
        "*ELEMENT, TYPE=C3D8, ELSET=Epad"
    ]
    for row in rows:
        n1, n2, _, n4, n5 = (int(v) for v in row.split(",")[1:6])
        a, b, c = (
            [q - p for p, q in zip(nodes[n1], nodes[n], strict=True)]
            for n in (n2, n4, n5)
        )
        cross = (
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        )
        assert sum(x * y for x, y in zip(cross, c, strict=True)) > 0


def test_pull_travel_defaults_to_40_mm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without --travel the finger pulls 40 mm past the gap."""
    run_builder(monkeypatch, tmp_path, "--mode", "pull")

    deck = keyword_blocks(tmp_path / "pull.inp")
    assert deck["*BOUNDARY"][-1].endswith(", 1, 1, 40.05")


def test_pull_step_is_finer_and_contact_softer_than_squeeze(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The 40 mm pull takes 1% steps, more cutbacks and softer contact."""
    run_builder(monkeypatch, tmp_path / "pull", "--mode", "pull")
    run_builder(monkeypatch, tmp_path / "squeeze", "--mode", "squeeze")

    pull = keyword_blocks(tmp_path / "pull" / "pull.inp")
    squeeze = keyword_blocks(tmp_path / "squeeze" / "squeeze.inp")
    assert pull["*STATIC"] == ["0.005, 1., 1e-6, 0.01"]
    assert pull["*CONTROLS, PARAMETERS=TIME INCREMENTATION"]
    assert squeeze["*STATIC"] == ["0.02, 1., 1e-6, 0.05"]
    assert "*STEP, NLGEOM, INC=500" in squeeze
    assert not any(key.startswith("*CONTROLS") for key in squeeze)
    behaviour = "*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR"
    assert pull[behaviour] == ["200."]
    assert squeeze[behaviour] == ["1000."]


@pytest.mark.parametrize(
    ("mode", "dimensions", "folder"),
    [
        ("squeeze", (73.0, 2.0, 20.0), "out-73"),
        ("pull", (73.0, 2.0, 20.0), "out-73-pull"),
        ("squeeze", (74.5, 2.0, 20.0), "out-74_5"),
        ("pull", (73.0, 2.5, 20.0), "out-73-w2_5-pull"),
        ("squeeze", (73.0, 2.0, 25.0), "out-73-h25"),
        ("pull", (73.0, 3.0, 18.5), "out-73-w3-h18_5-pull"),
    ],
)
def test_default_output_folder_names_the_mode_and_non_default_cap(
    mode: str, dimensions: tuple[float, float, float], folder: str
) -> None:
    """Pull and squeeze builds of one cap never share a folder."""
    builder = load_builder()
    out = builder.default_out(builder.Cap(*dimensions), mode)
    assert out == BUILDER.parent / folder


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (1000.0, "1000."),
        (200.0, "200."),
        (1e6, "1000000."),
        (1e7, "10000000."),
        (2.5, "2.5"),
        (0.01, "0.01"),
        (1e-5, "1e-05"),
    ],
)
def test_contact_stiffness_is_written_as_a_calculix_float(
    value: float, text: str
) -> None:
    """No ``1e+06.``: whole numbers end in a point, others are plain."""
    assert load_builder().ccx_float(value) == text


def make_load(builder: ModuleType, mode: str, **sizes: float) -> object:
    """Return the default load of ``mode`` with some sizes changed."""
    if mode == "pull":
        pull = {"radius": 8.0, "depth": 8.0} | sizes
        return builder.Pull(40.0, pull["radius"], pull["depth"], 0.5)
    pad_height = sizes.get("pad_height", 15.0)
    return builder.Squeeze(5.0, pad_height, 11.5, 12.0, 0.5)


@pytest.mark.parametrize(
    ("dimensions", "mode", "sizes", "message"),
    [
        ((73.0, 1.8, 20.0), "squeeze", {}, "wall"),
        ((73.0, 1.5, 20.0), "pull", {}, "wall"),
        ((73.0, 2.0, 20.0), "pull", {"radius": 2.0}, "finger radius"),
        ((73.0, 2.0, 20.0), "squeeze", {"pad_height": 20.5}, "pad height"),
        ((73.0, 2.0, 20.0), "pull", {"depth": 18.0}, "finger depth"),
        ((73.0, 2.0, 20.0), "pull", {"depth": 19.0}, "finger depth"),
    ],
)
def test_build_rejects_geometry_it_cannot_mesh(
    tmp_path: Path,
    dimensions: tuple[float, float, float],
    mode: str,
    sizes: dict[str, float],
    message: str,
) -> None:
    """Thin walls, a solid finger, an over-tall pad, a finger in the floor."""
    builder = load_builder()
    load = make_load(builder, mode, **sizes)
    with pytest.raises(ValueError, match=f"(?i){message}"):
        builder.build(builder.Cap(*dimensions), load, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_build_accepts_the_deepest_pull_finger_above_the_floor(
    tmp_path: Path,
) -> None:
    """A finger reaching to just above the floor still builds."""
    builder = load_builder()
    load = make_load(builder, "pull", depth=17.5)
    builder.build(builder.Cap(73.0, 2.0, 20.0), load, tmp_path)
    assert (tmp_path / "pull.inp").is_file()


def test_dynamic_pull_ramps_finger_in_an_hht_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``--dynamic`` swaps ``*STATIC`` for ``*DYNAMIC``, densities, ramp."""
    run_builder(
        monkeypatch, tmp_path, "--mode", "pull", "--dynamic", "--step-time=2"
    )

    deck = keyword_blocks(tmp_path / "pull.inp")
    assert "*STATIC" not in deck
    assert deck["*DYNAMIC, ALPHA=-0.05"] == ["0.01, 2., 2e-06, 0.02"]
    assert deck["*DENSITY"] == ["1.2e-09", "7.85e-09"]
    assert deck["*AMPLITUDE, NAME=RAMP"] == ["0., 0.", "2., 1."]
    assert deck["*BOUNDARY, AMPLITUDE=RAMP"][0].endswith(", 1, 1, 40.05")
    assert deck["*EL PRINT, ELSET=Eall, TOTALS=ONLY, FREQUENCY=1"] == [
        "ELSE, ELKE"
    ]


def test_static_deck_has_no_dynamic_cards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without --dynamic the deck stays static, with no density or ramp."""
    run_builder(monkeypatch, tmp_path, "--mode", "pull")

    deck = (tmp_path / "pull.inp").read_text()
    assert "*STATIC" in deck
    for card in ("*DYNAMIC", "*DENSITY", "*AMPLITUDE", "ELKE"):
        assert card not in deck


def test_dynamic_output_folder_ends_in_dyn() -> None:
    """A dynamic build never overwrites the static run's folder."""
    builder = load_builder()
    cap = builder.Cap(73.0, 2.0, 20.0)
    out = builder.default_out(cap, "pull", dynamic=True)
    assert out == BUILDER.parent / "out-73-pull-dyn"
