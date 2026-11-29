"""Build a CalculiX model of a slip-on lens cap loaded by two fingers.

The cap profile matches ``src/lens_cap_model/main.py``. The quarter of the cap
with x and y >= 0 is meshed with cgx; a rigid body stands in for the finger at
+x. The planes x = 0 and y = 0 are symmetry planes, so the second finger at -x
is implied.

Modes: ``squeeze`` pushes a pad on the outer wall towards the axis; ``pull``
hooks an upright finger cylinder inside the rim and pulls it outward.

"""

import argparse
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

CGX = Path.home() / "src/cgx/CalculiX/cgx_2.24/src/cgx"

# Fillet radii from main.py
R_IN = 0.8
R_OUT = 1.0
R_TOP_OUT = 0.9
R_TOP_IN = 0.9

# TPU 95A, Neo-Hookean: E ~ 26 MPa, nu = 0.48
YOUNGS = 26.0
POISSON = 0.48

TOL = 1e-6

DEFAULT_ID = 73.0
DEFAULT_WALL = 2.0
DEFAULT_HEIGHT = 20.0

# Grounded z spring at the floor centre: removes the free z translation
# before the fingers grip, without carrying load afterwards.
ANCHOR_STIFFNESS = 0.01

C3D20_LINE_LENGTH = 21  # element id + 20 nodes
# Wall faces within this angle of the finger, facing outward, may touch it
CONTACT_SECTOR_DEG = 60.0
MIN_OUTWARD = 0.5

# C3D8/C3D20 faces by corner node positions (0-based), ccx numbering S1..S6
HEX_FACES = (
    (0, 1, 2, 3),
    (4, 7, 6, 5),
    (0, 4, 5, 1),
    (1, 5, 6, 2),
    (2, 6, 7, 3),
    (3, 7, 4, 0),
)


@dataclass(frozen=True)
class Cap:
    """Cap dimensions in mm."""

    inner_diameter: float
    wall: float
    height: float

    @property
    def r_in(self) -> float:
        """Inner wall radius."""
        return self.inner_diameter / 2

    @property
    def r_out(self) -> float:
        """Outer wall radius."""
        return self.r_in + self.wall


@dataclass(frozen=True)
class Squeeze:
    """Finger pad size, position and travel in mm."""

    travel: float
    pad_height: float
    pad_centre_z: float
    pad_half_width: float
    friction: float
    pad_radius: float = 10.0
    gap: float = 0.05


@dataclass(frozen=True)
class Pull:
    """Upright finger cylinder size, reach and travel in mm."""

    travel: float
    radius: float
    depth: float
    friction: float
    above_rim: float = 15.0
    gap: float = 0.05


@dataclass(frozen=True)
class Increments:
    """Automatic incrementation of the load step, as fractions of the step."""

    initial: float = 0.02
    maximum: float = 0.05
    count: int = 500
    cutbacks: int | None = None


# The pulled cap folds a lot and the wall above the finger wraps onto it.
# Coarser increments and the stiffer squeeze contact stop converging early.
PULL_INCREMENTS = Increments(
    initial=0.005, maximum=0.01, count=2000, cutbacks=10
)
PULL_CONTACT_STIFFNESS = 200.0
FINGER_SHELL = 2.0  # thickness of the meshed finger cylinder wall
# Rounded fingertip: height, latitude rings, lowest meshed latitude
FINGER_TIP = 3.0
TIP_LEVELS = 6
TIP_ANGLE_DEG = 80.0

# Implicit dynamics (HHT-alpha). Densities in t/mm^3 for mm, N, s.
#
# Kept as an experiment: in CalculiX 2.24 no --dynamic pull run got past
# its first ~10 ms, so it cannot carry the pull past the fold snap.
# - After a static contact step: at the start of a dynamic step ccx works
#   out initial accelerations without the contact springs, so any contact
#   preload turns into huge accelerations (nodes jump ~36 mm). *DYNAMIC
#   has no option to skip this.
# - From unloaded: the cap ovalises so softly (~0.3 N/mm) that the contact
#   nodes chatter between open and closed. ALPHA down to -1/3, contact
#   stiffness 50-200 MPa/mm, *CONTROLS and *CONTACT DAMPING did not help.
# Explicit dynamics or another solver may get past the snap.
TPU_DENSITY = 1.2e-9
PAD_DENSITY = 7.85e-9
HHT_ALPHA = -0.05
DEFAULT_STEP_TIME = 1.0


@dataclass(frozen=True)
class Finger:
    """A meshed rigid finger, the faces where it meets the cap, its motion."""

    title: str
    nodes: dict[int, tuple[float, ...]]
    elements: dict[int, list[int]]
    ref: int
    rot: int
    cap_faces: list[tuple[int, int]]
    finger_faces: list[tuple[int, int]]
    x_displacement: float
    friction: float
    increments: Increments = Increments()
    contact_stiffness: float = 1000.0


def cap_fbd(cap: Cap) -> str:
    """Return the cgx script that meshes a quarter of the cap."""
    r_f = cap.r_in - R_IN
    z_w0 = cap.wall + R_IN
    z_g = cap.height - R_TOP_OUT
    z_h = cap.height - R_TOP_IN
    core = 14.0
    core_corner = 11.0
    r_m = r_f / math.sqrt(2)
    o, w, h = cap.r_out, cap.wall, cap.height
    return f"""\
pnt pO 0 0 0
pnt pA {r_f} 0 0
pnt pB {o - R_OUT} 0 0
pnt pBc {o - R_OUT} 0 {R_OUT}
pnt pC {o} 0 {R_OUT}
pnt pD {o} 0 {z_w0}
pnt pE {cap.r_in} 0 {z_w0}
pnt pEc {r_f} 0 {z_w0}
pnt pF {r_f} 0 {w}
pnt pG {o} 0 {z_g}
pnt pGc {o - R_TOP_OUT} 0 {z_g}
pnt pI {o - R_TOP_OUT} 0 {h}
pnt pJ {cap.r_in + R_TOP_IN} 0 {h}
pnt pHc {cap.r_in + R_TOP_IN} 0 {z_h}
pnt pH {cap.r_in} 0 {z_h}
line lAF pA pF 4
line lFE pF pE pEc 6
line lED pE pD 4
line lDC pD pC 2
line lCB pC pB pBc 2
line lBA pB pA 2
lcmb cbot + lDC + lCB + lBA
surf scor blend lAF lFE lED cbot
line lDG pD pG 24
line lGH pG pH 4
line lHE pH pE 24
surf swal blend lED lDG lGH lHE
line lGI pG pI pGc 2
line lIJ pI pJ 4
line lJH pJ pH pHc 2
surf srim blend lGH lGI lIJ lJH
seta prof s scor swal srim
swep prof prof2 rot z 90 64
pnt pP1 {core} 0 0
pnt pCc {core_corner} {core_corner} 0
pnt pP2 0 {core} 0
pnt pRM {r_m} {r_m} 0
pnt pR2 0 {r_f} 0
line lOP1 pO pP1 32
line lP1C pP1 pCc 32
line lCP2 pCc pP2 32
line lP2O pP2 pO 32
line lP1R pP1 pA 16
line lRRM pA pRM pO 32
line lRMC pRM pCc 16
line lRMR2 pRM pR2 pO 32
line lR2P2 pR2 pP2 16
surf sco blend lOP1 lP1C lCP2 lP2O
surf sfa blend lP1R lRRM lRMC lP1C
surf sfb blend lRMC lRMR2 lR2P2 lCP2
seta flr s sco sfa sfb
swep flr flr2 tra 0 0 {w} 4
elty all he20r
mesh all
merg n all 0.001
send all abq
"""


def read_msh(
    path: Path,
) -> tuple[dict[int, tuple[float, ...]], dict[int, list[int]]]:
    """Read nodes and C3D20R elements from a cgx abq mesh."""
    nodes: dict[int, tuple[float, ...]] = {}
    elements: dict[int, list[int]] = {}
    block = ""
    pending: list[int] = []
    for raw in path.read_text().splitlines():
        line = raw.strip().rstrip(",")
        if not line:
            continue
        if line.startswith("*"):
            block = line.split(",")[0].upper()
            continue
        values = [v for v in line.split(",") if v.strip()]
        if block == "*NODE":
            nodes[int(values[0])] = tuple(float(v) for v in values[1:4])
        elif block == "*ELEMENT":
            pending += [int(v) for v in values]
            if len(pending) == C3D20_LINE_LENGTH:
                elements[pending[0]] = pending[1:]
                pending = []
    return nodes, elements


def free_faces(elements: dict[int, list[int]]) -> list[tuple[int, int]]:
    """Return (element, face number) for faces that belong to one element."""
    owners: dict[frozenset[int], list[tuple[int, int]]] = {}
    for eid, conn in elements.items():
        for number, corners in enumerate(HEX_FACES, start=1):
            key = frozenset(conn[i] for i in corners)
            owners.setdefault(key, []).append((eid, number))
    return [faces[0] for faces in owners.values() if len(faces) == 1]


def centroid(points: list[tuple[float, ...]]) -> tuple[float, float, float]:
    """Return the mean of the points."""
    n = len(points)
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


def outward_direction(
    nodes: dict[int, tuple[float, ...]], conn: list[int], face: int
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Return a face's centroid and unit vector from element to face centre."""
    corners = conn[:8]
    fc = centroid([nodes[corners[i]] for i in HEX_FACES[face - 1]])
    ec = centroid([nodes[n] for n in corners])
    d = tuple(f - e for f, e in zip(fc, ec, strict=True))
    length = math.sqrt(sum(c * c for c in d))
    return fc, (d[0] / length, d[1] / length, d[2] / length)


def contact_faces(
    nodes: dict[int, tuple[float, ...]],
    elements: dict[int, list[int]],
    cap: Cap,
    squeeze: Squeeze,
) -> list[tuple[int, int]]:
    """Return outer-wall faces the finger pad can reach."""
    z_lo = squeeze.pad_centre_z - squeeze.pad_height / 2 - 2.0
    z_hi = squeeze.pad_centre_z + squeeze.pad_height / 2 + 2.0
    selected = []
    for eid, face in free_faces(elements):
        fc, d = outward_direction(nodes, elements[eid], face)
        r = math.hypot(fc[0], fc[1])
        if r < cap.r_out - R_OUT or not z_lo <= fc[2] <= z_hi:
            continue
        theta = math.degrees(math.atan2(fc[1], fc[0]))
        radial = (d[0] * fc[0] + d[1] * fc[1]) / r
        if theta < CONTACT_SECTOR_DEG and radial > MIN_OUTWARD:
            selected.append((eid, face))
    return selected


def inner_wall_faces(
    nodes: dict[int, tuple[float, ...]],
    elements: dict[int, list[int]],
    cap: Cap,
) -> list[tuple[int, int]]:
    """Return inner-wall and inner-rim faces facing the finger (-x).

    The whole inner wall above the floor counts, so the wall below the
    fingertip cannot wrap round it unresisted.

    """
    z_lo = cap.wall
    selected = []
    for eid, face in free_faces(elements):
        fc, d = outward_direction(nodes, elements[eid], face)
        r = math.hypot(fc[0], fc[1])
        if r > cap.r_in + R_TOP_IN or fc[2] < z_lo:
            continue
        theta = math.degrees(math.atan2(fc[1], fc[0]))
        radial = (d[0] * fc[0] + d[1] * fc[1]) / r
        if theta < CONTACT_SECTOR_DEG and radial < -MIN_OUTWARD:
            selected.append((eid, face))
    return selected


def pad_mesh(
    cap: Cap, squeeze: Squeeze, first_node: int, first_element: int
) -> tuple[dict[int, tuple[float, ...]], dict[int, list[int]], int, int]:
    """Mesh the rigid finger pad and return nodes, C3D8s, ref and rot node.

    The pad face is curved in z (radius ``pad_radius``) like a fingertip, so
    the cap never meets a sharp pad edge.

    """
    x0 = cap.r_out + squeeze.gap
    ny, nz = 4, 12
    z0 = squeeze.pad_centre_z - squeeze.pad_height / 2
    ys = [squeeze.pad_half_width * j / ny for j in range(ny + 1)]
    zs = [z0 + squeeze.pad_height * k / nz for k in range(nz + 1)]
    ids: dict[tuple[int, int, int], int] = {}
    nodes: dict[int, tuple[float, ...]] = {}
    nid = first_node
    for k, z in enumerate(zs):
        dz = z - squeeze.pad_centre_z
        face = (
            x0 + squeeze.pad_radius - math.sqrt(squeeze.pad_radius**2 - dz**2)
        )
        for i, x in enumerate((face, face + 2.0)):
            for j, y in enumerate(ys):
                ids[i, j, k] = nid
                nodes[nid] = (x, y, z)
                nid += 1
    elements: dict[int, list[int]] = {}
    eid = first_element
    for j in range(ny):
        for k in range(nz):
            elements[eid] = [
                ids[0, j, k],
                ids[0, j + 1, k],
                ids[0, j + 1, k + 1],
                ids[0, j, k + 1],
                ids[1, j, k],
                ids[1, j + 1, k],
                ids[1, j + 1, k + 1],
                ids[1, j, k + 1],
            ]
            eid += 1
    ref, rot = nid, nid + 1
    nodes[ref] = (x0, 0.0, squeeze.pad_centre_z)
    nodes[rot] = (x0, 0.0, squeeze.pad_centre_z)
    return nodes, elements, ref, rot


def pad_contact_faces(
    nodes: dict[int, tuple[float, ...]], elements: dict[int, list[int]]
) -> list[tuple[int, int]]:
    """Return the pad faces that point towards the cap (-x)."""
    selected = []
    for eid, face in free_faces(elements):
        _, d = outward_direction(nodes, elements[eid], face)
        if d[0] < -MIN_OUTWARD:
            selected.append((eid, face))
    return selected


def finger_levels(
    z0: float, z1: float, radius: float
) -> list[tuple[float, float, float, float]]:
    """Return (inner r, inner z, outer r, outer z) of each finger mesh ring.

    From the tip at ``z0`` up: a rounded tip ``FINGER_TIP`` tall, then the
    straight cylinder to ``z1``. The tip spans the latitudes up to
    ``TIP_ANGLE_DEG`` below its equator, leaving a small hole at its pole.

    """
    z_tip = z0 + FINGER_TIP
    top = math.radians(TIP_ANGLE_DEG)
    levels = []
    for k in range(TIP_LEVELS, 0, -1):
        theta = top * k / TIP_LEVELS
        drop = math.sin(theta) / math.sin(top)
        levels.append(
            (
                (radius - FINGER_SHELL) * math.cos(theta),
                z_tip - (FINGER_TIP - FINGER_SHELL) * drop,
                radius * math.cos(theta),
                z_tip - FINGER_TIP * drop,
            )
        )
    nz = round(z1 - z_tip)
    for k in range(nz + 1):
        z = z_tip + (z1 - z_tip) * k / nz
        levels.append((radius - FINGER_SHELL, z, radius, z))
    return levels


def cylinder_mesh(
    cap: Cap, pull: Pull, first_node: int, first_element: int
) -> tuple[dict[int, tuple[float, ...]], dict[int, list[int]], int, int]:
    """Mesh the rigid finger cylinder and return nodes, C3D8s, ref and rot.

    The finger is a 2 mm thick shell of the cylinder half at y >= 0, from the
    inner wall side (+x) round to slightly past -x of its axis, so the wall can
    wrap round it. The quarter model holds half of the finger. It ends in a
    rounded tip, so the wall never meets a sharp finger edge.

    """
    cx = cap.r_in - pull.gap - pull.radius
    z0 = cap.height - pull.depth
    z1 = cap.height + pull.above_rim
    levels = finger_levels(z0, z1, pull.radius)
    n_arc = 20
    arc = math.radians(100.0)
    ids: dict[tuple[int, int, int], int] = {}
    nodes: dict[int, tuple[float, ...]] = {}
    nid = first_node
    for k, (r_in, z_in, r_out, z_out) in enumerate(levels):
        for i, (radius, z) in enumerate(((r_in, z_in), (r_out, z_out))):
            for j in range(n_arc + 1):
                phi = arc * j / n_arc
                ids[i, j, k] = nid
                nodes[nid] = (
                    cx + radius * math.cos(phi),
                    radius * math.sin(phi),
                    z,
                )
                nid += 1
    elements: dict[int, list[int]] = {}
    eid = first_element
    for j in range(n_arc):
        for k in range(len(levels) - 1):
            elements[eid] = [
                ids[0, j, k],
                ids[0, j + 1, k],
                ids[0, j + 1, k + 1],
                ids[0, j, k + 1],
                ids[1, j, k],
                ids[1, j + 1, k],
                ids[1, j + 1, k + 1],
                ids[1, j, k + 1],
            ]
            eid += 1
    ref, rot = nid, nid + 1
    nodes[ref] = (cx, 0.0, (z0 + z1) / 2)
    nodes[rot] = (cx, 0.0, (z0 + z1) / 2)
    return nodes, elements, ref, rot


def cylinder_contact_faces(
    nodes: dict[int, tuple[float, ...]],
    elements: dict[int, list[int]],
    axis_x: float,
    z_tip: float,
) -> list[tuple[int, int]]:
    """Return the finger faces on the outside of the cylinder and its tip.

    Outside means facing away from the axis, or below ``z_tip`` away from the
    tip's centre on the axis.

    """
    selected = []
    for eid, face in free_faces(elements):
        fc, d = outward_direction(nodes, elements[eid], face)
        v = (fc[0] - axis_x, fc[1], min(fc[2] - z_tip, 0.0))
        length = math.sqrt(sum(c * c for c in v))
        if (
            sum(a * b for a, b in zip(d, v, strict=True)) / length
            > MIN_OUTWARD
        ):
            selected.append((eid, face))
    return selected


def pull_finger(
    nodes: dict[int, tuple[float, ...]],
    elements: dict[int, list[int]],
    cap: Cap,
    pull: Pull,
) -> Finger:
    """Return the finger cylinder inside the rim, pulled away from the axis."""
    finger_nodes, finger_elements, ref, rot = cylinder_mesh(
        cap, pull, max(nodes) + 1, max(elements) + 1
    )
    return Finger(
        title="Lens cap pulled open by two fingers: quarter model, "
        "rigid finger cylinder at +x.",
        nodes=finger_nodes,
        elements=finger_elements,
        ref=ref,
        rot=rot,
        cap_faces=inner_wall_faces(nodes, elements, cap),
        finger_faces=cylinder_contact_faces(
            finger_nodes,
            finger_elements,
            cap.r_in - pull.gap - pull.radius,
            cap.height - pull.depth + FINGER_TIP,
        ),
        x_displacement=pull.travel + pull.gap,
        friction=pull.friction,
        increments=PULL_INCREMENTS,
        contact_stiffness=PULL_CONTACT_STIFFNESS,
    )


def squeeze_finger(
    nodes: dict[int, tuple[float, ...]],
    elements: dict[int, list[int]],
    cap: Cap,
    squeeze: Squeeze,
) -> Finger:
    """Return the pad on the outer wall, pushed towards the axis."""
    pad_nodes, pad_elements, ref, rot = pad_mesh(
        cap, squeeze, max(nodes) + 1, max(elements) + 1
    )
    return Finger(
        title="Lens cap squeezed between two fingers: quarter model, "
        "rigid pad at +x.",
        nodes=pad_nodes,
        elements=pad_elements,
        ref=ref,
        rot=rot,
        cap_faces=contact_faces(nodes, elements, cap, squeeze),
        finger_faces=pad_contact_faces(pad_nodes, pad_elements),
        x_displacement=-(squeeze.travel + squeeze.gap),
        friction=squeeze.friction,
    )


def make_finger(
    nodes: dict[int, tuple[float, ...]],
    elements: dict[int, list[int]],
    cap: Cap,
    load: Squeeze | Pull,
) -> Finger:
    """Return the finger for the load case."""
    if isinstance(load, Pull):
        return pull_finger(nodes, elements, cap, load)
    return squeeze_finger(nodes, elements, cap, load)


def write_lines(path: Path, header: str, rows: list[str]) -> None:
    """Write a keyword line followed by data lines."""
    path.write_text("\n".join([header, *rows]) + "\n")


def id_rows(ids: list[int]) -> list[str]:
    """Format ids eight per line."""
    return [
        ", ".join(str(i) for i in ids[n : n + 8])
        for n in range(0, len(ids), 8)
    ]


def ccx_float(value: float) -> str:
    """Format a number as a CalculiX float: ``1000.``, ``2.5``, ``1e-05``."""
    if value.is_integer():
        return f"{int(value)}."
    return repr(value)


def step_controls(increments: Increments) -> str:
    """Return the ``*CONTROLS`` card raising the cutback limit, if set."""
    if increments.cutbacks is None:
        return ""
    return (
        "*CONTROLS, PARAMETERS=TIME INCREMENTATION\n"
        f"4, 8, 9, 16, 10, 4, 0, {increments.cutbacks}\n"
    )


def density(value: float, step_time: float | None) -> str:
    """Return the ``*DENSITY`` card for a dynamic step, else nothing."""
    if step_time is None:
        return ""
    return f"*DENSITY\n{value}\n"


def linear_ramp(step_time: float) -> str:
    """Return an amplitude rising linearly from 0 to 1 over the step.

    A dynamic step applies a boundary value at once unless an amplitude says
    otherwise.

    """
    return f"*AMPLITUDE, NAME=RAMP\n0., 0.\n{ccx_float(step_time)}, 1.\n"


def dynamic_procedure(increments: Increments, step_time: float) -> str:
    """Return the ``*DYNAMIC`` card with increments scaled to ``step_time``."""
    t = step_time
    return (
        f"*DYNAMIC, ALPHA={HHT_ALPHA}\n"
        f"{increments.initial * t:g}, {ccx_float(t)}, {1e-6 * t:g}, "
        f"{increments.maximum * t:g}\n"
    )


def boundary(ref: int, x_displacement: float, amplitude: str = "") -> str:
    """Return the ``*BOUNDARY`` card moving the finger to ``x_displacement``."""
    option = f", AMPLITUDE={amplitude}" if amplitude else ""
    return f"*BOUNDARY{option}\n{ref}, 1, 1, {x_displacement}\n"


def step(header: str, motion: str, energy: bool = False) -> str:
    """Return one ``*STEP`` with the finger motion and the output requests."""
    energy_print = (
        "*EL PRINT, ELSET=Eall, TOTALS=ONLY, FREQUENCY=1\nELSE, ELKE\n"
        if energy
        else ""
    )
    return f"""\
{header}{motion}*NODE PRINT, NSET=Nref, FREQUENCY=1
U, RF
*NODE PRINT, NSET=Nanchor, FREQUENCY=1
U
{energy_print}*NODE FILE
U, RF
*EL FILE
S, E
*CONTACT FILE
CDIS, CSTR
*END STEP
"""


def static_steps(finger: Finger) -> str:
    """Return the single static step over the whole travel."""
    inc = finger.increments
    header = (
        f"*STEP, NLGEOM, INC={inc.count}\n"
        + step_controls(inc)
        + f"*STATIC\n{inc.initial}, 1., 1e-6, {inc.maximum}\n"
    )
    return step(header, boundary(finger.ref, finger.x_displacement))


def dynamic_steps(finger: Finger, step_time: float) -> str:
    """Return the dynamic step over the travel, the finger at constant speed.

    The finger closes the gap within the first increment, as in the static
    step. A smooth start would leave the cap nearly unloaded for many
    increments, where the convergence check, relative to the average force,
    keeps cutting back.

    """
    inc = finger.increments
    header = (
        f"*STEP, NLGEOM, INC={inc.count}\n"
        + step_controls(inc)
        + dynamic_procedure(inc, step_time)
    )
    motion = boundary(finger.ref, finger.x_displacement, amplitude="RAMP")
    return linear_ramp(step_time) + step(header, motion, energy=True)


def deck(
    finger: Finger, spring: int, anchor: int, step_time: float | None = None
) -> str:
    """Return the root CalculiX deck, dynamic over ``step_time`` s if given."""
    shear = YOUNGS / (2 * (1 + POISSON))
    bulk = YOUNGS / (3 * (1 - 2 * POISSON))
    c10 = shear / 2
    d1 = 2 / bulk
    steps = (
        static_steps(finger)
        if step_time is None
        else dynamic_steps(finger, step_time)
    )
    return f"""\
** {finger.title}
*INCLUDE, INPUT=all.msh
*INCLUDE, INPUT=pad.msh
*INCLUDE, INPUT=sets.nam
*INCLUDE, INPUT=surfaces.sur
*MATERIAL, NAME=TPU95A
*HYPERELASTIC, NEO HOOKE
{c10:.4f}, {d1:.5f}
{density(TPU_DENSITY, step_time)}*SOLID SECTION, ELSET=Eall, MATERIAL=TPU95A
*MATERIAL, NAME=PAD
*ELASTIC
210000., 0.3
{density(PAD_DENSITY, step_time)}*SOLID SECTION, ELSET=Epad, MATERIAL=PAD
*RIGID BODY, NSET=Npad, REF NODE={finger.ref}, ROT NODE={finger.rot}
*ELEMENT, TYPE=SPRING1, ELSET=Eanchor
{spring}, {anchor}
*SPRING, ELSET=Eanchor
3
{ANCHOR_STIFFNESS}
*SURFACE INTERACTION, NAME=FINGER
*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE=LINEAR
{ccx_float(finger.contact_stiffness)}
*FRICTION
{finger.friction}, 100.
*CONTACT PAIR, INTERACTION=FINGER, TYPE=SURFACE TO SURFACE
Swall, Spad
*BOUNDARY
Nsymx, 1, 1
Nsymy, 2, 2
{finger.ref}, 2, 3
{finger.rot}, 1, 3
{steps}"""


def validate(cap: Cap, load: Squeeze | Pull) -> None:
    """Raise ValueError for a cap or finger that cannot be meshed."""
    if cap.wall <= R_TOP_OUT + R_TOP_IN:
        raise ValueError(
            f"Wall ({cap.wall:g} mm) must be thicker than the rim fillets "
            f"({R_TOP_OUT + R_TOP_IN:g} mm)."
        )
    if isinstance(load, Pull):
        if load.radius <= FINGER_SHELL:
            raise ValueError(
                f"Finger radius ({load.radius:g} mm) must be larger than "
                f"the finger shell thickness ({FINGER_SHELL:g} mm)."
            )
        if load.depth >= cap.height - cap.wall:
            raise ValueError(
                f"Finger depth ({load.depth:g} mm) must be less than the "
                f"height above the floor ({cap.height - cap.wall:g} mm)."
            )
    elif load.pad_height > 2 * load.pad_radius:
        raise ValueError(
            f"Pad height ({load.pad_height:g} mm) must not exceed the pad "
            f"face diameter ({2 * load.pad_radius:g} mm)."
        )


def build(
    cap: Cap,
    load: Squeeze | Pull,
    out: Path,
    step_time: float | None = None,
) -> None:
    """Mesh the cap, add the finger and sets, and write the deck to ``out``.

    With ``step_time`` the step is implicit dynamic over that many seconds.

    """
    validate(cap, load)
    out.mkdir(parents=True, exist_ok=True)
    (out / "cap.fbd").write_text(cap_fbd(cap))
    subprocess.run(  # noqa: S603
        [str(CGX), "-bg", "cap.fbd"],
        cwd=out,
        check=True,
        capture_output=True,
    )
    nodes, elements = read_msh(out / "all.msh")

    finger = make_finger(nodes, elements, cap, load)
    node_rows = [
        f"{n}, {x:.6f}, {y:.6f}, {z:.6f}"
        for n, (x, y, z) in finger.nodes.items()
    ]
    element_rows = [
        f"{e}, " + ", ".join(str(n) for n in conn)
        for e, conn in finger.elements.items()
    ]
    (out / "pad.msh").write_text(
        "\n".join(
            [
                "*NODE, NSET=Npad",
                *node_rows,
                "*ELEMENT, TYPE=C3D8, ELSET=Epad",
                *element_rows,
            ]
        )
        + "\n"
    )

    symx = [n for n, p in nodes.items() if abs(p[0]) < TOL]
    symy = [n for n, p in nodes.items() if abs(p[1]) < TOL]
    anchor = [n for n, p in nodes.items() if max(map(abs, p)) < TOL]
    sets = []
    for name, ids in (
        ("Nsymx", symx),
        ("Nsymy", symy),
        ("Nanchor", anchor),
        ("Nref", [finger.ref]),
    ):
        sets += [f"*NSET, NSET={name}", *id_rows(sorted(ids))]
    (out / "sets.nam").write_text("\n".join(sets) + "\n")

    wall = finger.cap_faces
    pad = finger.finger_faces
    (out / "surfaces.sur").write_text(
        "\n".join(
            [
                "*SURFACE, NAME=Swall, TYPE=ELEMENT",
                *(f"{e}, S{f}" for e, f in sorted(wall)),
                "*SURFACE, NAME=Spad, TYPE=ELEMENT",
                *(f"{e}, S{f}" for e, f in sorted(pad)),
            ]
        )
        + "\n"
    )
    spring = max(finger.elements) + 1
    job = out / f"{'pull' if isinstance(load, Pull) else 'squeeze'}.inp"
    job.write_text(deck(finger, spring, anchor[0], step_time))

    print(
        f"{job}: {len(nodes)} cap nodes, {len(elements)} "
        f"C3D20R, symx={len(symx)} symy={len(symy)} anchor={len(anchor)} "
        f"wall faces={len(wall)} pad faces={len(pad)}"
    )


def tag(value: float) -> str:
    """Format a dimension for a folder name: 74.5 -> 74_5."""
    return f"{value:g}".replace(".", "_")


def default_out(cap: Cap, mode: str, dynamic: bool = False) -> Path:
    """Return the output folder for ``mode``, e.g. ``fea/out-73-pull``.

    Wall and height appear only when they differ from the defaults; a dynamic
    run ends in ``-dyn``.

    """
    parts = [f"out-{tag(cap.inner_diameter)}"]
    if cap.wall != DEFAULT_WALL:
        parts.append(f"w{tag(cap.wall)}")
    if cap.height != DEFAULT_HEIGHT:
        parts.append(f"h{tag(cap.height)}")
    if mode != "squeeze":
        parts.append(mode)
    if dynamic:
        parts.append("dyn")
    return Path(__file__).parent / "-".join(parts)


def main() -> None:
    """Parse arguments and build the model."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=("squeeze", "pull"),
        default="squeeze",
        help="Load case",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Output folder (default: fea/out-<id>, plus -w<wall> and "
        "-h<height> if not the defaults, plus -pull for pull)",
    )
    parser.add_argument(
        "--id", type=float, default=DEFAULT_ID, help="Inner diameter (mm)"
    )
    parser.add_argument(
        "--wall", type=float, default=DEFAULT_WALL, help="Wall thickness (mm)"
    )
    parser.add_argument(
        "--height", type=float, default=DEFAULT_HEIGHT, help="Height (mm)"
    )
    parser.add_argument(
        "--travel",
        type=float,
        help="Finger travel (mm, default: 5 for squeeze, 40 for pull)",
    )
    parser.add_argument("--pad-height", type=float, default=15.0)
    parser.add_argument(
        "--pad-z", type=float, default=11.5, help="Pad centre height (mm)"
    )
    parser.add_argument("--pad-half-width", type=float, default=12.0)
    parser.add_argument(
        "--finger-radius",
        type=float,
        default=8.0,
        help="Pull finger radius (mm)",
    )
    parser.add_argument(
        "--finger-depth",
        type=float,
        default=8.0,
        help="Pull finger reach below the rim top (mm)",
    )
    parser.add_argument(
        "--friction",
        type=float,
        default=0.5,
        help="Finger friction coefficient",
    )
    parser.add_argument(
        "--dynamic",
        action="store_true",
        help="Implicit dynamic step (HHT-alpha) instead of static; "
        "experimental, does not converge in ccx 2.24",
    )
    parser.add_argument(
        "--step-time",
        type=float,
        default=DEFAULT_STEP_TIME,
        help="Duration of the dynamic step in s (default: %(default)s)",
    )
    args = parser.parse_args()

    cap = Cap(args.id, args.wall, args.height)
    load: Squeeze | Pull
    if args.mode == "pull":
        load = Pull(
            40.0 if args.travel is None else args.travel,
            args.finger_radius,
            args.finger_depth,
            args.friction,
        )
    else:
        load = Squeeze(
            5.0 if args.travel is None else args.travel,
            args.pad_height,
            args.pad_z,
            args.pad_half_width,
            args.friction,
        )
    step_time = args.step_time if args.dynamic else None
    out = args.out or default_out(cap, args.mode, args.dynamic)
    build(cap, load, out, step_time)


if __name__ == "__main__":
    main()
