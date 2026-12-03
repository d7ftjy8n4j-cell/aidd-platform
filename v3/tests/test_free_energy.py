"""The MM-GBSA convergence gate: what may be quoted, and what must be withheld.

These tests are about refusal as much as arithmetic. A drifting trajectory still has
a mean and a standard error; the gate's job is to notice that the mean is not
settled yet, and to stop it from being printed as "the binding free energy".
"""

import json
import math

import pytest

from v3 import free_energy as fe

UNIT = "kJ/mol"


def converging(n=120, centre=-100.0, noise=1.0, seed=5):
    """A run that has settled: constant mean plus small noise."""
    import random

    rng = random.Random(seed)
    return [centre + rng.gauss(0.0, noise) for _ in range(n)]


def drifting(n=120, start=-60.0, step=-0.5):
    """A run that is still falling: the mean keeps moving."""
    return [start + step * index for index in range(n)]


def test_per_frame_subtracts_the_components_and_adds_solvation():
    values = fe.per_frame([10.0, 20.0], [4.0, 8.0], [2.0, 4.0], [-1.0, -2.0])
    assert values == [3.0, 6.0], "ΔG = complex − receptor − ligand + solvation"


def test_misaligned_series_are_refused():
    with pytest.raises(fe.FreeEnergyError, match="长度必须一致"):
        fe.per_frame([1.0, 2.0], [1.0], [1.0, 2.0], [0.0, 0.0])


def test_non_finite_components_are_refused():
    with pytest.raises(fe.FreeEnergyError, match="非有限"):
        fe.per_frame([1.0, float("nan")], [0.0, 0.0], [0.0, 0.0], [0.0, 0.0])


def test_the_unit_must_be_stated_and_is_never_converted():
    with pytest.raises(fe.FreeEnergyError, match="单位"):
        fe.estimate([-1.0] * 50, unit="kcal")


def test_a_settled_series_is_usable_and_reports_its_error():
    result = fe.estimate(converging(), unit=UNIT)
    assert result["usable"] is True, result["reasons"]
    assert result["verdict"] == "converged"
    assert result["n_frames"] == 120
    assert result["mean"] == pytest.approx(-100.0, abs=1.0)
    assert result["sem"] < 1.0
    assert result["blocks"] == fe.BLOCKS
    assert len(result["block_means"]) == fe.BLOCKS
    assert "不是实验结合自由能" in result["note"]
    json.dumps(result)


def test_a_drifting_series_is_refused_with_the_drift_named():
    result = fe.estimate(drifting(), unit=UNIT)
    assert result["usable"] is False
    assert result["verdict"] == "not_converged"
    assert result["drift"] < 0
    reasons = " ".join(result["reasons"])
    assert "趋势" in reasons and "漂移" in reasons
    assert fe.headline(result).startswith("不给自由能估计值")


def test_too_few_frames_is_insufficient_not_converged():
    result = fe.estimate(converging(n=10), unit=UNIT)
    assert result["usable"] is False
    assert result["verdict"] == "insufficient_frames"
    assert "少于最低要求" in " ".join(result["reasons"])


def test_an_empty_series_is_refused():
    with pytest.raises(fe.FreeEnergyError, match="没有可用的帧"):
        fe.estimate([], unit=UNIT)


def test_the_headline_quotes_mean_and_sem_when_usable():
    result = fe.estimate(converging(), unit=UNIT)
    line = fe.headline(result)
    assert line.startswith("ΔG_bind =")
    assert "SEM" in line and "n=120" in line


def test_the_figure_is_emitted_in_four_formats_when_converged():
    emitted = fe.figure(fe.estimate(converging(), unit=UNIT))
    assert set(emitted) == {
        "figures/md-free-energy.svg",
        "figures/md-free-energy.pdf",
        "figures/md-free-energy.tiff",
        "figures/md-free-energy.png",
    }
    assert emitted["figures/md-free-energy.png"].startswith(b"\x89PNG")


def test_the_figure_refuses_an_unconverged_run():
    with pytest.raises(fe.FreeEnergyError, match="不出自由能图"):
        fe.figure(fe.estimate(drifting(), unit=UNIT))


def test_the_estimate_is_reproducible():
    a = fe.estimate(converging(), unit=UNIT)
    b = fe.estimate(converging(), unit=UNIT)
    assert a == b


# ------------------------------------------------------------------ CLI / files


def write_series(tmp_path, rows, header="complex,receptor,ligand,solvation"):
    path = tmp_path / "energies.csv"
    body = [header] + [",".join(str(cell) for cell in row) for row in rows]
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return path


def test_a_series_file_round_trips_through_the_estimator(tmp_path):
    rows = [(-5000.0, -4000.0, -900.0, 0.0)] * 60
    columns = fe.load_series(write_series(tmp_path, rows))
    values = fe.per_frame(
        columns["complex"], columns["receptor"], columns["ligand"], columns["solvation"]
    )
    assert values == [pytest.approx(-100.0)] * 60
    result = fe.estimate(values, unit=UNIT)
    assert result["mean"] == pytest.approx(-100.0)
    assert result["usable"] is True, result["reasons"]


def test_a_header_in_another_order_is_refused(tmp_path):
    path = write_series(tmp_path, [(1, 2, 3, 4)], header="receptor,complex,ligand,solvation")
    with pytest.raises(fe.FreeEnergyError, match="表头"):
        fe.load_series(path)


def test_a_non_numeric_cell_is_refused_with_its_line(tmp_path):
    path = write_series(tmp_path, [(1, 2, 3, 4), (1, "oops", 3, 4)])
    with pytest.raises(fe.FreeEnergyError, match="第 3 行"):
        fe.load_series(path)


def test_the_cli_exits_zero_when_converged_and_two_when_not(tmp_path, capsys):
    good = write_series(tmp_path, [(-5000.0, -4000.0, -900.0, 0.0)] * 60)
    assert fe.main(["--series", str(good), "--unit", UNIT]) == 0
    assert "ΔG_bind" in capsys.readouterr().out

    bad = write_series(
        tmp_path, [(-5000.0 - 5.0 * i, -4000.0, -900.0, 0.0) for i in range(60)]
    )
    assert fe.main(["--series", str(bad), "--unit", UNIT]) == 2
    assert "不给自由能估计值" in capsys.readouterr().out
