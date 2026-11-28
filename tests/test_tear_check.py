"""Tests for the tear-threshold check from small .dat/.frd fixtures."""

from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def check_pull(tear: ModuleType, **thresholds: float) -> Any:  # noqa: ANN401
    """Run the tear check on the pull fixtures."""
    return tear.check(
        FIXTURES / "pull.dat", FIXTURES / "pull.frd", "pull", **thresholds
    )


def test_first_max_principal_crossing_is_found_on_the_cap(
    tear: ModuleType,
) -> None:
    """Node 2 reaches 40 MPa from in-plane shear; finger nodes are ignored."""
    crossing = check_pull(tear).max_principal
    assert crossing.increment == 2
    assert (crossing.stretch, crossing.force) == pytest.approx((2.0, 3.0))
    assert crossing.value == pytest.approx(40.0)
    assert crossing.node == 2
    assert crossing.coordinates == pytest.approx((36.5, 0.0, 20.0))


def test_first_szz_crossing_ignores_compression(tear: ModuleType) -> None:
    """Node 3 reaches 18 MPa in increment 3; node 1 is at -50 MPa."""
    crossing = check_pull(tear).szz
    assert crossing.increment == 3
    assert (crossing.stretch, crossing.force) == pytest.approx((6.0, 8.0))
    assert crossing.value == pytest.approx(18.0)
    assert crossing.node == 3
    assert crossing.coordinates == pytest.approx((0.0, 36.5, 2.8))


def test_thresholds_are_options(tear: ModuleType) -> None:
    """Higher limits are never crossed; a lower one is crossed earlier."""
    report = check_pull(tear, max_principal_limit=45.0, szz_limit=5.0)
    assert report.max_principal is None
    assert report.szz.increment == 2


def test_peak_strain_is_the_largest_cap_principal_strain(
    tear: ModuleType,
) -> None:
    """Node 4 reaches 0.6 in increment 3; the finger's 5.0 is ignored."""
    peak = check_pull(tear).peak_strain
    assert (peak.increment, peak.node) == (3, 4)
    assert peak.value == pytest.approx(0.6)
    assert (peak.stretch, peak.force) == pytest.approx((6.0, 8.0))


def test_tear_cli_writes_csv_and_plot_and_reports_crossings(
    tear: ModuleType,
    run: Callable[..., None],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The run's .frd is found next to its .dat file."""
    for name in ("pull.dat", "pull.frd"):
        (tmp_path / name).write_text((FIXTURES / name).read_text())
    run(tear, str(tmp_path / "pull.dat"), "--mode", "pull")
    assert (
        (tmp_path / "force_stretch.csv")
        .read_text()
        .startswith("stretch_mm,finger_force_N\n0.0000,0.0000\n")
    )
    assert (tmp_path / "force_stretch.png").read_bytes()[:4] == b"\x89PNG"
    report = capsys.readouterr().out
    assert "max principal stress > 35 MPa: increment 2" in report
    assert "stretch 2.00 mm, force 3.00 N" in report
    assert "peak 40 MPa at node 2 at (36.50, 0.00, 20.00)" in report
    assert "szz > 17 MPa: increment 3" in report
    assert "peak strain: increment 3" in report
    assert "peak 0.6 at node 4" in report


def test_tear_cli_reports_thresholds_that_are_not_crossed(
    tear: ModuleType,
    run: Callable[..., None],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Options set the limits and the plot path."""
    plot = tmp_path / "plot.png"
    run(
        tear,
        str(FIXTURES / "pull.dat"),
        "--mode",
        "pull",
        "--max-principal",
        "50",
        "--szz",
        "20",
        "--csv",
        str(tmp_path / "curve.csv"),
        "--plot",
        str(plot),
    )
    report = capsys.readouterr().out
    assert (
        "max principal stress > 50 MPa: not reached, highest at increment 2,"
        in report
    )
    assert "peak 40 MPa at node 2" in report
    assert "szz > 20 MPa: not reached, highest at increment 3," in report
    assert plot.read_bytes()[:4] == b"\x89PNG"
    assert (tmp_path / "curve.csv").is_file()


def test_tear_cli_takes_the_mode_from_the_dat_file_name(
    tear: ModuleType,
    run: Callable[..., None],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """pull.dat without --mode reports stretch, not squeeze."""
    for name in ("pull.dat", "pull.frd"):
        (tmp_path / name).write_text((FIXTURES / name).read_text())
    run(tear, str(tmp_path / "pull.dat"))
    assert (tmp_path / "force_stretch.csv").is_file()
    assert "stretch 2.00 mm" in capsys.readouterr().out


def test_tear_cli_needs_mode_for_other_dat_names(
    tear: ModuleType,
    run: Callable[..., None],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A .dat not called pull or squeeze needs --mode."""
    (tmp_path / "run.dat").write_text((FIXTURES / "pull.dat").read_text())
    with pytest.raises(SystemExit):
        run(tear, str(tmp_path / "run.dat"))
    assert "--mode" in capsys.readouterr().err


def test_material_name_is_matched_ignoring_case(tear: ModuleType) -> None:
    """Ccx writes material names in capitals; --material tpu95a works."""
    report = tear.check(
        FIXTURES / "pull.dat", FIXTURES / "pull.frd", "pull", material="tpu95a"
    )
    assert report.max_principal.node == 2


def test_unknown_material_is_an_error(tear: ModuleType) -> None:
    """No cap nodes means a wrong --material, not a safe cap."""
    with pytest.raises(ValueError, match=r"(?i)no nodes.*PLA.*TPU95A"):
        tear.check(
            FIXTURES / "pull.dat",
            FIXTURES / "pull.frd",
            "pull",
            material="PLA",
        )
