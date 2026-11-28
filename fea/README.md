# Finger-squeeze and finger-pull FEA (CalculiX)

Simulates squeezing the elastomer lens cap between two fingers, and pulling its
rim outward with two fingers ([Pull simulation](#pull-simulation)).

## Model

- **Geometry:** the cap profile from `src/lens_cap_model/main.py`, including all
  four fillets. One quarter (x ≥ 0, y ≥ 0) is meshed with C3D20R hexahedra in cgx.
  The planes x = 0 and y = 0 are symmetry planes, which also stand in for the
  second finger at −x.
- **Material:** TPU 95A as Neo-Hookean (E = 26 MPa, ν = 0.48, giving C10 = 4.39 MPa
  and D1 = 0.0092 /MPa).
- **Finger:** a rigid pad with its face curved in z like a fingertip (radius 10 mm,
  15 mm tall, centred at z = 11.5 mm). It touches the outer wall through
  surface-to-surface contact with friction μ = 0.5 and moves `--travel` mm towards
  the axis, so the diameter shrinks by twice that.
- **Support:** none apart from symmetry. The fingers hold the cap. A 0.01 N/mm
  spring in z at the floor centre only removes the free z motion before the
  fingers grip.
- Large deformations (`NLGEOM`).

## Run

```sh
../.venv/bin/python build_finger_model.py --mode squeeze   # writes out-73/
cd out-73 && ccx -i squeeze                           # a few minutes
../../.venv/bin/python ../force_deflection.py squeeze.dat   # force_deflection.csv
../../.venv/bin/python ../tear_check.py squeeze.dat   # CSV, plot, tear thresholds
cgx squeeze.frd squeeze.inp                           # view the results
```

`build_finger_model.py -h` lists the options (load case, output folder, cap
size, travel, pad position, friction). `--mode squeeze` is the default.

`--mode pull` writes `pull.inp` to `out-73-pull/`; see
[Pull simulation](#pull-simulation). The default folder also names the wall and
height when they are not the defaults, e.g. `out-73-w2_5-h25-pull/`. The
builder expects cgx at `~/src/cgx/CalculiX/cgx_2.24/src/cgx`. The finger force
in `force_deflection.csv` is for one finger, already doubled from the half-pad
in the quarter model.

Both scripts take `--mode squeeze|pull`; without it the mode comes from the
file name (`squeeze.dat` or `pull.dat`). Pull runs write `force_stretch.csv`. `tear_check.py` also reads the run's `.frd` and reports
the first increment where the cap's max principal stress exceeds
`--max-principal` (35 MPa) and σzz exceeds `--szz` (17 MPa), plus the peak
strain, and writes a plot PNG next to the CSV. It needs the `fea` extra
(`pip install -e ".[fea]"`).

## Pull simulation

Two fingers hooked inside the rim pull it outward, as when the cap is forced
over a lens that is too large or pulled off by the rim.

### Model

- **Geometry, mesh, material, symmetry and support:** as in the squeeze model
  (same cap, quarter model, TPU 95A Neo-Hookean, soft z spring at the floor
  centre, `NLGEOM`).
- **Finger:** a rigid upright cylinder, radius `--finger-radius` (8 mm), meshed
  as a 2 mm shell over half its circumference (the quarter model holds half of
  the finger). It starts 0.05 mm from the inner wall at +x and reaches from
  `--finger-depth` mm below the rim top (8 mm, so z = 12) to 15 mm above it, so
  the tilting wall can slide up it without slipping off its end. Only its x
  motion is free; it moves +x by the gap plus `--travel` (40 mm).
- **Contact:** surface-to-surface with friction `--friction` (μ = 0.5) on the
  inner-wall faces that face −x within 60° of the finger. The
  pressure-overclosure slope is 200 MPa/mm, softer than the squeeze's
  1000 MPa/mm: with the stiffer slope the run stopped converging at 11.5 mm of
  travel, when the wall above the finger wraps onto it.
- **Load step:** at most 1% of the travel per increment (0.4 mm), up to 10
  cutbacks, output every increment, so a run that stops early is still usable.
  With the shared 5% limit the run stopped at 8.3 mm.
- **Stretch and force:** stretch is the increase in finger-to-finger distance,
  twice the finger travel after the gap closes; force is for one finger, twice
  the reaction at the finger's reference node.

### Run

```sh
../.venv/bin/python build_finger_model.py --mode pull   # writes out-73-pull/
cd out-73-pull && ccx -i pull                         # about 6 minutes
../../.venv/bin/python ../tear_check.py --mode pull pull.dat   # CSV, plot, tear thresholds
cgx pull.frd pull.inp                                 # view the results
```

### Results (73 mm cap)

The run stops converging after 43 increments, at 16.7 mm of travel (33.3 mm
stretch) of the 40 mm asked for. Instead of ovalising, the cap folds along the
pull axis like a taco: by the last increment the inner rim at ±y is 4.4 mm
from the axis, and the contact pressure under the finger rises sharply. The
stretching stage after the fold is not reached.

`tear_check.py --mode pull` on that run:

```
max principal stress > 35 MPa: not reached, highest at increment 43, stretch 33.34 mm, force 195.39 N, peak 12.1 MPa at node 2 at (36.39, 0.00, 2.40)
szz > 17 MPa: not reached, highest at increment 43, stretch 33.34 mm, force 195.39 N, peak 7.91 MPa at node 2927 at (37.76, 7.51, 13.67)
peak strain: increment 43, stretch 33.34 mm, force 195.39 N, peak 0.558 at node 2697 at (36.40, 2.69, 13.67)
```

Neither tear threshold is crossed up to 33.3 mm stretch and 195 N per finger.
The highest max principal stress, 12.1 MPa, is in the inner wall–floor corner
under the finger; the highest σzz, 7.91 MPa, is in the outer wall at the height
of the finger's lower end.

This is an estimate of where the cap tears, based on two stress thresholds
from generic TPU 95A datasheets, not a fracture prediction. The model does not
simulate crack growth, Neo-Hookean is rough above about 100% strain, and the
folded cap's two sides would touch each other soon after the last increment,
which the model does not include.

Media in `../images/`: `pull.gif` (max principal stress, scale capped at
35 MPa, whole cap mirrored, true scale), `pull-boundary-conditions.png` and
`pull-force.png` (the force–stretch plot from `tear_check.py`). An MP4 copy of
the animation stays in `out-73-pull/video/`.
