"""Tests for the force-curve reader in both modes."""

from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def test_squeeze_csv_matches_the_published_run(
    fea: ModuleType, run: Callable[..., None], tmp_path: Path
) -> None:
    """The first rows of out-73/force_deflection.csv, byte for byte."""
    dat = tmp_path / "squeeze.dat"
    dat.write_text((FIXTURES / "squeeze.dat").read_text())
    run(fea, str(dat))
    assert (tmp_path / "force_deflection.csv").read_text() == (
        "squeeze_mm,finger_force_N\n"
        "0.1020,0.0353\n"
        "0.3040,0.1082\n"
        "0.6070,0.2147\n"
    )


def test_pull_rows_are_twice_travel_after_gap_and_twice_reaction(
    fea: ModuleType,
) -> None:
    """Stretch is 0 until the gap closes; force is positive."""
    rows = fea.read_curve(FIXTURES / "pull.dat", mode="pull")
    assert [list(row) for row in rows] == [
        pytest.approx(row) for row in ([0.0, 0.0], [2.0, 3.0], [6.0, 8.0])
    ]


def test_pull_cli_writes_force_stretch_csv(
    fea: ModuleType, run: Callable[..., None], tmp_path: Path
) -> None:
    """Pull mode writes force_stretch.csv next to the .dat file."""
    dat = tmp_path / "pull.dat"
    dat.write_text((FIXTURES / "pull.dat").read_text())
    run(fea, str(dat), "--mode", "pull")
    assert (tmp_path / "force_stretch.csv").read_text() == (
        "stretch_mm,finger_force_N\n"
        "0.0000,0.0000\n"
        "2.0000,3.0000\n"
        "6.0000,8.0000\n"
    )


def test_mode_defaults_to_the_dat_file_name(
    fea: ModuleType, run: Callable[..., None], tmp_path: Path
) -> None:
    """pull.dat without --mode is read as a pull run."""
    dat = tmp_path / "pull.dat"
    dat.write_text((FIXTURES / "pull.dat").read_text())
    run(fea, str(dat))
    assert (tmp_path / "force_stretch.csv").is_file()
    assert not (tmp_path / "force_deflection.csv").exists()


def test_mode_is_required_for_other_dat_names(
    fea: ModuleType,
    run: Callable[..., None],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A .dat not called pull or squeeze needs --mode."""
    dat = tmp_path / "run.dat"
    dat.write_text((FIXTURES / "pull.dat").read_text())
    with pytest.raises(SystemExit):
        run(fea, str(dat))
    assert "--mode" in capsys.readouterr().err
    run(fea, str(dat), "--mode", "pull")
    assert (tmp_path / "force_stretch.csv").is_file()


def test_increment_without_a_force_is_an_error(
    fea: ModuleType, tmp_path: Path
) -> None:
    """A displacement without its reaction is not dropped silently."""
    text = (FIXTURES / "pull.dat").read_text()
    lines = text.splitlines(keepends=True)
    start = next(
        i
        for i, line in enumerate(lines)
        if "forces" in line and "5.0000000E-01" in line
    )
    dat = tmp_path / "pull.dat"
    dat.write_text("".join(lines[:start] + lines[start + 3 :]))
    with pytest.raises(ValueError, match=r"(?i)increment 2"):
        fea.read_curve(dat, mode="pull")
