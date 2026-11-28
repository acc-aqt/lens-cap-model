# Finger-squeeze FEA (CalculiX)

Simulates squeezing the elastomer lens cap between two fingers.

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
size, travel, pad position, friction). `--mode squeeze` is the default; `--mode
pull` is not implemented yet. It expects cgx at
`~/src/cgx/CalculiX/cgx_2.24/src/cgx`. The finger force in
`force_deflection.csv` is for one finger, already doubled from the half-pad in
the quarter model.

Both scripts take `--mode squeeze|pull` (default squeeze); pull runs write
`force_stretch.csv`. `tear_check.py` also reads the run's `.frd` and reports
the first increment where the cap's max principal stress exceeds
`--max-principal` (35 MPa) and σzz exceeds `--szz` (17 MPa), plus the peak
strain, and writes a plot PNG next to the CSV. It needs the `fea` extra
(`pip install -e ".[fea]"`).
