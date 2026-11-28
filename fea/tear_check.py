"""Find the first increment where the cap's stress crosses a tear threshold.

Reads the force curve from the run's .dat file and the nodal stresses from its
.frd file, increment by increment. Only nodes of the cap material count, so the
rigid finger is left out. The thresholds are an estimate of where the cap
tears, not a fracture prediction.

"""

import argparse
import math
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt
from force_deflection import (
    CSV,
    GAP,
    Point,
    add_curve_arguments,
    default_csv,
    parse_curve_args,
    read_curve,
    read_points,
    write_csv,
)

MATERIAL = "TPU95A"
MAX_PRINCIPAL = 35.0
SZZ = 17.0
FIELD = 12
# .frd times have 6 significant digits, .dat times 8
TIME_TOLERANCE = 1e-5

Array = npt.NDArray[np.float64]


@dataclass(frozen=True)
class Crossing:
    """The peak of one quantity in one increment, with the curve point."""

    increment: int
    stretch: float
    force: float
    value: float
    node: int
    coordinates: tuple[float, float, float]


@dataclass(frozen=True)
class Report:
    """First crossings of the stress thresholds."""

    max_principal: Crossing | None
    szz: Crossing | None
    peak_max_principal: Crossing | None
    peak_szz: Crossing | None
    peak_strain: Crossing | None


@dataclass(frozen=True)
class Block:
    """One nodal result block of an .frd file."""

    step: int
    increment: int
    time: float
    name: str
    nodes: npt.NDArray[np.int64]
    values: Array


def values(line: str) -> list[float]:
    """Return the fixed-width numbers after the node number of a -1 row."""
    return [
        float(line[i : i + FIELD])
        for i in range(13, len(line.rstrip()), FIELD)
    ]


class Frd:
    """Mesh and streamed nodal results of a CalculiX .frd file."""

    def __init__(self, path: Path, material: str = MATERIAL) -> None:
        """Read the nodes and the nodes of elements made of ``material``.

        The material name is matched ignoring case.

        """
        self.path = path
        self.coordinates: dict[int, tuple[float, float, float]] = {}
        materials: dict[int, str] = {}
        self.cap: set[int] = set()
        with path.open() as lines:
            section = ""
            in_material = False
            for line in lines:
                if line.startswith("    1UMAT"):
                    materials[int(line[9:14])] = line[14:].strip()
                elif line.startswith(("    2C", "    3C")):
                    section = line[4:6]
                elif line.startswith(" -3"):
                    if section == "3C":
                        break
                    section = ""
                elif section == "2C" and line.startswith(" -1"):
                    x, y, z = values(line)
                    self.coordinates[int(line[3:13])] = (x, y, z)
                elif section == "3C" and line.startswith(" -1"):
                    in_material = (
                        materials.get(int(line[23:28]), "").upper()
                        == material.upper()
                    )
                elif section == "3C" and in_material:
                    self.cap.update(
                        int(line[i : i + 10])
                        for i in range(3, len(line.rstrip()), 10)
                    )
        if not self.cap:
            raise ValueError(
                f"No nodes of material {material} in {path}; its materials "
                f"are {', '.join(sorted(set(materials.values())))}."
            )

    def blocks(self, names: set[str]) -> Iterator[Block]:
        """Yield the cap's result blocks called one of ``names``."""
        step = increment = 0
        time = 0.0
        name = ""
        nodes: list[int] = []
        rows: list[list[float]] = []
        with self.path.open() as lines:
            for line in lines:
                if line.startswith("    1PSTEP"):
                    increment, step = (int(v) for v in line.split()[2:4])
                elif line.startswith("  100CL"):
                    time = float(line.split()[2])
                elif line.startswith(" -4"):
                    name = line.split()[1]
                elif name in names and line.startswith(" -1"):
                    node = int(line[3:13])
                    if node in self.cap:
                        nodes.append(node)
                        rows.append(values(line))
                elif name and line.startswith(" -3"):
                    if name in names:
                        yield Block(
                            step,
                            increment,
                            time,
                            name,
                            np.array(nodes),
                            np.array(rows),
                        )
                    name, nodes, rows = "", [], []


def max_principal(tensors: Array) -> Array:
    """Return the largest principal value of xx, yy, zz, xy, yz, zx rows."""
    xx, yy, zz, xy, yz, zx = tensors.T
    matrices = np.stack(
        [
            np.stack([xx, xy, zx], axis=-1),
            np.stack([xy, yy, yz], axis=-1),
            np.stack([zx, yz, zz], axis=-1),
        ],
        axis=-2,
    )
    return np.linalg.eigvalsh(matrices)[:, -1]


QUANTITIES = {
    "max_principal": ("STRESS", max_principal),
    "szz": ("STRESS", lambda tensors: tensors[:, 2]),
    "strain": ("TOSTRAIN", max_principal),
}


def curve_point(curve: list[Point], block: Block, frd: Path) -> Point | None:
    """Return the curve point of the block's increment, None if after the end.

    An .frd increment after the last .dat increment is the unconverged state
    CalculiX writes when a run stops, and has no force.

    """
    key = (block.step, block.increment)
    if key > (curve[-1].step, curve[-1].increment):
        return None
    point = next((p for p in curve if (p.step, p.increment) == key), None)
    if point is None:
        raise ValueError(
            f"{frd}: step {block.step} increment {block.increment} is not in "
            "the .dat file"
        )
    if not math.isclose(block.time, point.time, rel_tol=TIME_TOLERANCE):
        raise ValueError(
            f"{frd}: step {block.step} increment {block.increment} is at "
            f"time {block.time:g}, the .dat file has {point.time:g}"
        )
    return point


def peaks(curve: list[Point], results: Frd) -> Iterator[tuple[str, Crossing]]:
    """Yield the peak of each quantity per increment of the force curve."""
    for block in results.blocks({"STRESS", "TOSTRAIN"}):
        point = curve_point(curve, block, results.path)
        if point is None:
            break
        for quantity, (name, measure) in QUANTITIES.items():
            if name != block.name:
                continue
            field = measure(block.values)
            peak = int(np.argmax(field))
            node = int(block.nodes[peak])
            yield (
                quantity,
                Crossing(
                    block.increment,
                    point.stretch,
                    point.force,
                    float(field[peak]),
                    node,
                    results.coordinates[node],
                ),
            )


def check(  # noqa: PLR0913
    dat: Path,
    frd: Path,
    mode: str,
    gap: float = GAP,
    max_principal_limit: float = MAX_PRINCIPAL,
    szz_limit: float = SZZ,
    material: str = MATERIAL,
) -> Report:
    """Return the first increment over each threshold and the peak strain."""
    limits = {"max_principal": max_principal_limit, "szz": szz_limit}
    first: dict[str, Crossing] = {}
    highest: dict[str, Crossing] = {}
    for quantity, crossing in peaks(
        read_points(dat, mode, gap), Frd(frd, material)
    ):
        if quantity not in highest or crossing.value > highest[quantity].value:
            highest[quantity] = crossing
        if quantity not in first and crossing.value > limits.get(
            quantity, np.inf
        ):
            first[quantity] = crossing
    return Report(
        first.get("max_principal"),
        first.get("szz"),
        highest.get("max_principal"),
        highest.get("szz"),
        highest.get("strain"),
    )


def abscissa(mode: str) -> str:
    """Return the name of the curve's x quantity, squeeze or stretch."""
    return CSV[mode][1].removesuffix("_mm")


def location(crossing: Crossing, unit: str, mode: str) -> str:
    """Return where on the curve and on the cap a peak sits."""
    x, y, z = crossing.coordinates
    return (
        f"increment {crossing.increment}, "
        f"{abscissa(mode)} {crossing.stretch:.2f} mm, "
        f"force {crossing.force:.2f} N, "
        f"peak {crossing.value:.3g}{unit} at node {crossing.node} "
        f"at ({x:.2f}, {y:.2f}, {z:.2f})"
    )


def describe(
    label: str,
    crossing: Crossing | None,
    unit: str,
    mode: str,
    highest: Crossing | None = None,
) -> str:
    """Return one report line for a first crossing or, if none, the peak."""
    if crossing is not None:
        return f"{label}: {location(crossing, unit, mode)}"
    if highest is not None:
        return (
            f"{label}: not reached, highest at {location(highest, unit, mode)}"
        )
    return f"{label}: not reached"


def plot(  # noqa: PLR0913
    png: Path,
    mode: str,
    curve: list[tuple[float, float]],
    report: Report,
    max_principal_limit: float,
    szz_limit: float,
) -> None:
    """Plot the force curve with a marker at each first crossing."""
    import matplotlib as mpl  # noqa: PLC0415

    mpl.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415

    fig, ax = plt.subplots(figsize=(7, 4.5), layout="constrained")
    ax.plot(*zip(*curve, strict=True), color="#257de0", linewidth=2)
    markers = (
        (
            report.max_principal,
            f"max principal > {max_principal_limit:g} MPa",
            "o",
            "#f47230",
        ),
        (report.szz, f"szz > {szz_limit:g} MPa", "s", "#00b894"),
    )
    for crossing, label, marker, color in markers:
        if crossing is not None:
            ax.plot(
                crossing.stretch,
                crossing.force,
                marker,
                markersize=9,
                color=color,
                markeredgecolor="white",
                label=f"{label} (increment {crossing.increment})",
            )
    ax.set_xlabel(f"{abscissa(mode)} (mm)")
    ax.set_ylabel("force per finger (N)")
    ax.grid(color="#e5e5e5")
    ax.spines[["top", "right"]].set_visible(False)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(frameon=False)
    fig.savefig(png, dpi=150)
    plt.close(fig)


def main() -> None:
    """Check a run, write the force curve CSV and plot, print the report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dat", type=Path, help="Path to squeeze.dat or pull.dat"
    )
    add_curve_arguments(parser)
    parser.add_argument(
        "--frd", type=Path, help="results file (default: next to the .dat)"
    )
    parser.add_argument(
        "--max-principal",
        type=float,
        default=MAX_PRINCIPAL,
        help="bulk tensile limit in MPa (default: %(default)s)",
    )
    parser.add_argument(
        "--szz",
        type=float,
        default=SZZ,
        help="interlayer limit for szz in MPa (default: %(default)s)",
    )
    parser.add_argument(
        "--material",
        default=MATERIAL,
        help="material name of the cap in the .frd (default: %(default)s)",
    )
    parser.add_argument(
        "--csv", type=Path, help="CSV path (default: next to the .dat)"
    )
    parser.add_argument(
        "--plot", type=Path, help="PNG path (default: next to the .dat)"
    )
    args = parse_curve_args(parser)
    csv = args.csv or default_csv(args.dat, args.mode)
    curve = read_curve(args.dat, args.mode, args.gap)
    report = check(
        args.dat,
        args.frd or args.dat.with_suffix(".frd"),
        args.mode,
        args.gap,
        args.max_principal,
        args.szz,
        args.material,
    )
    write_csv(csv, args.mode, curve)
    plot(
        args.plot or csv.with_suffix(".png"),
        args.mode,
        curve,
        report,
        args.max_principal,
        args.szz,
    )
    for label, crossing, highest, unit in (
        (
            f"max principal stress > {args.max_principal:g} MPa",
            report.max_principal,
            report.peak_max_principal,
            " MPa",
        ),
        (f"szz > {args.szz:g} MPa", report.szz, report.peak_szz, " MPa"),
        ("peak strain", report.peak_strain, None, ""),
    ):
        print(describe(label, crossing, unit, args.mode, highest))


if __name__ == "__main__":
    main()
