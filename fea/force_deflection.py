"""Write the finger force against squeeze or stretch from a .dat file as CSV.

The quarter model holds half of one finger, so the force of one finger is twice
the reaction at the finger's reference node. The finger moves -x in a squeeze
and +x in a pull. Squeeze is the reduction of the cap's outer diameter and
stretch the increase of the finger-to-finger distance: both are twice the
finger travel after the initial gap has closed.

"""

import argparse
import re
from pathlib import Path

GAP = 0.05
ROW = re.compile(r"^\s*\d+\s+(\S+)\s+\S+\s+\S+\s*$")
DIRECTION = {"squeeze": -1.0, "pull": 1.0}
CSV = {
    "squeeze": ("force_deflection.csv", "squeeze_mm"),
    "pull": ("force_stretch.csv", "stretch_mm"),
}


def read_curve(
    dat: Path, mode: str = "squeeze", gap: float = GAP
) -> list[tuple[float, float]]:
    """Return (squeeze or stretch in mm, finger force in N) per increment."""
    displacements: list[float] = []
    forces: list[float] = []
    target: list[float] | None = None
    for line in dat.read_text().splitlines():
        header = line.lstrip()
        if header.startswith(("displacements", "forces")):
            if "for set NREF" not in line:
                target = None
            elif header.startswith("displacements"):
                target = displacements
            else:
                target = forces
        elif target is not None and (match := ROW.match(line)):
            target.append(float(match.group(1)))
            target = None
    sign = DIRECTION[mode]
    return [
        (2 * max(sign * u - gap, 0.0), 2 * sign * f)
        for u, f in zip(displacements, forces, strict=False)
    ]


def default_csv(dat: Path, mode: str) -> Path:
    """Return the CSV path for the run ``dat`` of load case ``mode``."""
    return dat.with_name(CSV[mode][0])


def write_csv(csv: Path, mode: str, rows: list[tuple[float, float]]) -> None:
    """Write ``rows`` as a force curve CSV for load case ``mode``."""
    lines = [f"{CSV[mode][1]},finger_force_N"] + [
        f"{s:.4f},{f:.4f}" for s, f in rows
    ]
    csv.write_text("\n".join(lines) + "\n")


def add_curve_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the load case and gap options shared by the post-processing."""
    parser.add_argument(
        "--mode",
        choices=sorted(DIRECTION),
        help="load case of the run (default: the .dat name, pull or squeeze)",
    )
    parser.add_argument(
        "--gap",
        type=float,
        default=GAP,
        help="initial finger gap in mm (default: %(default)s)",
    )


def parse_curve_args(parser: argparse.ArgumentParser) -> argparse.Namespace:
    """Parse the arguments, taking the mode from the .dat name if not given."""
    args = parser.parse_args()
    if args.mode is None:
        if args.dat.stem not in DIRECTION:
            parser.error(
                f"cannot tell the load case from {args.dat.name}: "
                f"pass --mode {'|'.join(sorted(DIRECTION))}"
            )
        args.mode = args.dat.stem
    return args


def main() -> None:
    """Print the curve as CSV and write it next to the .dat file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dat", type=Path, help="Path to squeeze.dat or pull.dat"
    )
    add_curve_arguments(parser)
    args = parse_curve_args(parser)
    csv = default_csv(args.dat, args.mode)
    write_csv(csv, args.mode, read_curve(args.dat, args.mode, args.gap))
    print(csv.read_text(), end="")


if __name__ == "__main__":
    main()
