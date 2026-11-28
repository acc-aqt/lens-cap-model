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


def cut(text: str, start: str, end: str) -> str:
    """Remove the lines from the one with ``start`` to before ``end``."""
    lines = text.splitlines(keepends=True)
    first = next(i for i, line in enumerate(lines) if start in line)
    last = next(i for i, line in enumerate(lines) if end in line)
    return "".join(lines[:first] + lines[last:])


@pytest.fixture(name="check_files")
def fixture_check_files(
    tear: ModuleType, tmp_path: Path
) -> Callable[[str, str], Any]:
    """Return a tear check of edited copies of the pull fixtures."""

    def check_files(dat: str, frd: str) -> Any:  # noqa: ANN401
        (tmp_path / "pull.dat").write_text(dat)
        (tmp_path / "pull.frd").write_text(frd)
        return tear.check(tmp_path / "pull.dat", tmp_path / "pull.frd", "pull")

    return check_files


DAT = (FIXTURES / "pull.dat").read_text()
FRD = (FIXTURES / "pull.frd").read_text()
FRD_INCREMENT_2 = "    1PSTEP                        4"
FRD_INCREMENT_3 = "    1PSTEP                        7"


def test_results_saved_every_other_increment_pair_by_increment(
    check_files: Callable[[str, str], Any],
) -> None:
    """Without increment 2 in the .frd, increment 3 keeps its own stretch."""
    frd = cut(FRD, FRD_INCREMENT_2, FRD_INCREMENT_3)
    report = check_files(DAT, frd)
    assert report.szz.increment == 3
    assert (report.szz.stretch, report.szz.force) == pytest.approx((6.0, 8.0))
    assert report.max_principal.increment == 3


def test_frd_increment_missing_from_the_dat_is_an_error(
    check_files: Callable[[str, str], Any],
) -> None:
    """An .frd increment the .dat lacks cannot be given a force."""
    dat = cut(DAT, "INCREMENT     2", "INCREMENT     3")
    with pytest.raises(ValueError, match=r"(?i)increment 2.*not in"):
        check_files(dat, FRD)


def test_frd_and_dat_times_must_agree(
    check_files: Callable[[str, str], Any],
) -> None:
    """Increment 2 at t = 0.6 in the .frd but 0.5 in the .dat is an error."""
    frd = FRD.replace("  100CL  102 5.00000E-01", "  100CL  102 6.00000E-01")
    with pytest.raises(ValueError, match=r"(?i)time"):
        check_files(DAT, frd)


def test_frd_increment_after_the_last_dat_increment_is_ignored(
    check_files: Callable[[str, str], Any],
) -> None:
    """A stopped run writes its unconverged state only to the .frd."""
    dat = DAT[: DAT.index("INCREMENT     3")]
    report = check_files(dat, FRD)
    assert report.max_principal.increment == 2
    assert report.szz is None
    assert report.peak_szz.increment == 2
