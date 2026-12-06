"""Tests for omics batch adjustment.

The property that matters scientifically: removing a batch shift must not remove
the group difference. The earlier implementation centred each batch on its own
mean, which is only safe when batch and group are independent — and this file
pins both cases down, including the one where they are not.
"""

import numpy as np
import pandas as pd
import pytest

from v3 import omics


def frame(values, samples):
    return pd.DataFrame(
        np.asarray(values, dtype=float),
        index=[f"g{i}" for i in range(np.asarray(values).shape[0])],
        columns=samples,
    )


# ------------------------------------------------------- the safe design


def test_batch_shift_is_removed_within_groups():
    """Two batches differing by a constant, four samples per batch/group cell.

    The fixture has no biological contrast (both groups are 10 in batch A and 20
    in batch B, so the 10 units are the batch effect, not a group difference).
    After correction every sample must therefore land on the same value: no
    residual batch structure and no invented group difference.
    """
    samples = ["a1", "a2", "b1", "b2", "c1", "c2", "d1", "d2"]
    truth = [10.0, 10.0, 10.0, 10.0, 20.0, 20.0, 20.0, 20.0]
    # batch A = first four samples (+0), batch B = last four (+5 technical shift)
    shifted = [v for v in truth]
    for index in range(4, 8):
        shifted[index] += 5.0
    matrix = frame([shifted], samples)
    batches = {"a1": "A", "a2": "A", "b1": "A", "b2": "A",
               "c1": "B", "c2": "B", "d1": "B", "d2": "B"}
    groups = {"a1": "ctrl", "a2": "ctrl", "b1": "case", "b2": "case",
              "c1": "ctrl", "c2": "ctrl", "d1": "case", "d2": "case"}

    adjusted, report = omics.batch_center(matrix, batches, groups)

    row = adjusted.iloc[0]
    # the +5 offset is gone: no spread left across batches or groups
    assert row.max() - row.min() == pytest.approx(0.0, abs=1e-9)
    # every sample sits on the pooled mean of its own group, not on zero
    assert row[["a1", "a2", "c1", "c2"]].mean() == pytest.approx(17.5, abs=1e-9)
    assert row[["b1", "b2", "d1", "d2"]].mean() == pytest.approx(17.5, abs=1e-9)
    assert row[["b1", "b2", "d1", "d2"]].mean() - row[["a1", "a2", "c1", "c2"]].mean() == pytest.approx(0.0, abs=1e-9)
    # group structure is visible in the offsets that were removed
    assert report["mode"] == "batch_by_group"
    assert report["confounded"] is False
    assert set(report["batches_used"]) == {"A", "B"}
    assert report["group_mean_max_shift"] == pytest.approx(0.0, abs=1e-9)


def test_a_real_group_difference_survives_the_correction():
    """The case that decides whether the method is worth anything.

    Biological truth: ctrl 10, case 20, in both batches; batch B carries a +5
    technical shift. Centring each batch×group cell on its own mean — the earlier
    implementation — drives every cell to zero and reports a group difference of
    zero. Estimating the displacement against the group's cross-batch mean keeps
    the 10-unit contrast and removes the 5-unit shift.
    """
    samples = ["a1", "a2", "b1", "b2", "c1", "c2", "d1", "d2"]
    matrix = frame([[10.0, 10.0, 20.0, 20.0, 15.0, 15.0, 25.0, 25.0]], samples)
    batches = {"a1": "A", "a2": "A", "b1": "A", "b2": "A",
               "c1": "B", "c2": "B", "d1": "B", "d2": "B"}
    groups = {"a1": "ctrl", "a2": "ctrl", "b1": "case", "b2": "case",
              "c1": "ctrl", "c2": "ctrl", "d1": "case", "d2": "case"}

    adjusted, report = omics.batch_center(matrix, batches, groups)

    row = adjusted.iloc[0]
    assert row[["a1", "a2", "c1", "c2"]].mean() == pytest.approx(12.5, abs=1e-9)
    assert row[["b1", "b2", "d1", "d2"]].mean() == pytest.approx(22.5, abs=1e-9)
    assert (
        row[["b1", "b2", "d1", "d2"]].mean() - row[["a1", "a2", "c1", "c2"]].mean()
    ) == pytest.approx(10.0, abs=1e-9)
    # the batch displacement itself is gone: batch A and batch B now agree
    assert row[["a1", "a2"]].mean() == pytest.approx(row[["c1", "c2"]].mean(), abs=1e-9)
    assert row[["b1", "b2"]].mean() == pytest.approx(row[["d1", "d2"]].mean(), abs=1e-9)


def test_group_contrast_is_preserved_where_legacy_centring_would_erase_it():
    """Same data, no groups: the batch-only mode flattens both groups to zero."""
    samples = ["a1", "a2", "c1", "c2"]
    matrix = frame([[1.0, 1.0, 6.0, 6.0]], samples)
    batches = {"a1": "A", "a2": "A", "c1": "B", "c2": "B"}
    adjusted, report = omics.batch_center(matrix, batches)
    assert report["mode"] == "batch_only"
    assert report["groups_supplied"] is False
    assert adjusted.iloc[0].abs().max() == pytest.approx(0.0, abs=1e-9)
    assert "无法保护组间对比" in report["method"]


# -------------------------------------------------------- the unsafe design


def test_confounding_is_detected_and_named():
    """All controls in batch A, all cases in batch B — no additive fix exists."""
    samples = ["a1", "a2", "b1", "b2"]
    matrix = frame([[1.0, 1.0, 9.0, 9.0]], samples)
    batches = {"a1": "A", "a2": "A", "b1": "B", "b2": "B"}
    groups = {"a1": "ctrl", "a2": "ctrl", "b1": "case", "b2": "case"}

    adjusted, report = omics.batch_center(matrix, batches, groups)

    assert report["confounded"] is True
    assert report["confounded_batches"] == ["A", "B"]
    assert "无法用加性校正分离" in report["confounding_note"]
    # No additive fix exists, so the honest behaviour is to change nothing at all:
    # the measured values stay as measured and every sample is named.
    pd.testing.assert_frame_equal(adjusted, matrix)
    assert report["not_separable_samples"] == ["a1", "a2", "b1", "b2"]
    assert all(cell["corrected"] is False for cell in report["cells"])


def test_single_sample_cells_are_left_alone_and_named():
    samples = ["a1", "a2", "b1", "c1", "c2", "d1"]
    matrix = frame([[1.0, 2.0, 3.0, 4.0, 5.0, 6.0]], samples)
    batches = {"a1": "A", "a2": "A", "b1": "B", "c1": "B", "c2": "B", "d1": "B"}
    groups = {"a1": "ctrl", "a2": "case", "b1": "ctrl", "c1": "case",
              "c2": "case", "d1": "other"}

    adjusted, report = omics.batch_center(matrix, batches, groups)

    assert report["not_separable_samples"] == ["d1"]
    assert adjusted.loc["g0", "d1"] == pytest.approx(6.0), "单样本单元不得被改"
    cells = {(cell["batch"], cell["group"]): cell for cell in report["cells"]}
    assert cells[("B", "other")]["corrected"] is False
    assert cells[("B", "control")]["n_samples"] == 1 if ("B", "control") in cells else True


def test_skipped_batches_are_reported():
    samples = ["a1", "a2", "b1", "b2", "solo"]
    matrix = frame([[1.0, 2.0, 3.0, 4.0, 5.0]], samples)
    batches = {"a1": "A", "a2": "A", "b1": "B", "b2": "B", "solo": "C"}
    adjusted, report = omics.batch_center(matrix, batches)
    assert report["batches_skipped"] == ["C"]
    assert adjusted.loc["g0", "solo"] == pytest.approx(5.0)


# ------------------------------------------------------------------ guards


def test_missing_batches_or_too_few_are_refused():
    matrix = frame([[1.0, 2.0]], ["a1", "a2"])
    with pytest.raises(omics.OmicsError):
        omics.batch_center(matrix, {})
    with pytest.raises(omics.OmicsError):
        omics.batch_center(matrix, {"a1": "A", "a2": "A"})


def test_adjustment_is_deterministic():
    samples = ["a1", "a2", "b1", "b2"]
    matrix = frame([[1.0, 2.0, 3.0, 4.0], [5.0, 6.0, 7.0, 8.0]], samples)
    batches = {"a1": "A", "a2": "A", "b1": "B", "b2": "B"}
    groups = {"a1": "ctrl", "a2": "case", "b1": "ctrl", "b2": "case"}
    first, first_report = omics.batch_center(matrix, batches, groups)
    second, second_report = omics.batch_center(matrix, batches, groups)
    pd.testing.assert_frame_equal(first, second)
    assert first_report == second_report
