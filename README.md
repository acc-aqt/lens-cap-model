# lens-cap-model

## Description

A tool to build 3D-printable CAD models for slip-over camera lens caps.

<img src="./images/model.png" width="300">

## Squeeze simulation

The cap squeezed between two fingers in CalculiX (TPU 95A, 10 mm squeeze across
the diameter, von Mises stress in MPa). See [fea/README.md](./fea/README.md).

Mesh and boundary conditions:

<img src="./images/boundary-conditions.png" width="700">

Deformation:

<img src="./images/squeeze.gif" width="500">

## Pull simulation

The cap pulled open by two fingers hooked inside the rim (TPU 95A, max
principal stress in MPa, scale capped at 8 MPa). The finger has a rounded tip
and the whole inner wall is in contact, so the wall cannot wrap round a sharp
finger edge. The run stops converging at 30.9 mm of stretch (15.5 mm per
finger) of the 80 mm asked for, once the cap snaps as it folds along the pull
axis. Up to there neither tear threshold is crossed: the highest max principal
stress is 7.5 MPa on the outer wall beside the finger, and the force peaks at
77 N per finger. This is an estimate from stress thresholds, not a fracture
prediction. See
[fea/README.md](./fea/README.md#pull-simulation).

Mesh and boundary conditions:

<img src="./images/pull-boundary-conditions.png" width="700">

Deformation:

<img src="./images/pull.gif" width="500">

Force per finger against stretch (increase in finger-to-finger distance):

<img src="./images/pull-force.png" width="500">

## Prerequisites
Make sure you have `pip` and `python3` installed on your system. You can check by running on the command line:

```
python3 --version
pip --version
```

## Installation

Clone the repository and install the package using pip:

```
git clone https://github.com/acc-aqt/lens-cap-model
cd lens-cap-model
pip install .
```

## Execution

Call `build-lens-cap -h` to see available arguments.

## Development Setup (if needed)

If you are developing or testing and need to use the source code directly:

- Run `make setup-venv` to create and activate a virtual environment. The python interpreter is located in `.venv/bin/python3`.

- Run `make install` to install the project in develop mode.

- Run `make test` to run the tests.