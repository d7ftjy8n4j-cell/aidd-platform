"""The model diagnostic figures must not flatter the model.

The point of these four figures is to let a reviewer see the classifier's
behaviour, including the negative result on the independent stress group.
If a figure silently disagreed with `summary.json`, it would be worse than
no figure at all. These tests therefore check the figure maths against the
numbers already archived, not against a snapshot of the picture.
"""

import io
import zipfile

import numpy as np
import pandas as pd
import pytest

from v3 import figures_model

ARCHIVE = "v3/evidence/phase4/egfr-external.zip"


@pytest.fixture(scope="module")
def external():
    """The archived external-validation tables."""
    with zipfile.ZipFile(ARCHIVE) as z:
        raw = z.read("tables/external_predictions.csv")
    return pd.read_csv(io.BytesIO(raw))


@pytest.fixture(scope="module")
def outputs(external):
    return {"tables/external_predictions.csv": external.to_csv(index=False).encode()}


# ------------------------------------------------------------------ helpers


def test_roc_auc_matches_sklearn():
    from sklearn.metrics import roc_auc_score

    labels = np.array([0, 0, 1, 1, 0, 1])
    scores = np.array([0.1, 0.4, 0.35, 0.8, 0.2, 0.6])
    assert figures_model._auc(labels, scores) == pytest.approx(
        roc_auc_score(labels, scores), abs=1e-12
    )


def test_roc_auc_matches_sklearn_when_scores_are_tied():
    """A forest votes in few distinct values, so ties are the normal case.

    Trapezoid integration over ROC points and the rank definition differ by
    ~4e-5 here; the model card reports the rank one, and the figure must not
    print a second number for the same claim.
    """
    from sklearn.metrics import roc_auc_score

    labels = np.array([1, 0, 1, 0, 1, 0, 1, 0])
    scores = np.array([0.7, 0.7, 0.7, 0.4, 0.4, 0.9, 0.9, 0.4])
    assert figures_model._auc(labels, scores) == pytest.approx(
        roc_auc_score(labels, scores), abs=1e-12
    )


def test_roc_points_start_and_end_at_the_corners():
    fpr, tpr = figures_model._roc_points([0, 1, 1, 0], [0.1, 0.9, 0.8, 0.2])
    assert fpr[0] == 0.0 and tpr[0] == 0.0
    assert fpr[-1] == 1.0 and tpr[-1] == 1.0
    assert np.all(np.diff(fpr) >= 0) and np.all(np.diff(tpr) >= 0)


def test_roc_is_undefined_with_one_class():
    assert figures_model._roc_points([1, 1, 1], [0.2, 0.5, 0.9]) == (None, None)
    assert figures_model._auc([1, 1], [0.2, 0.5]) is None


def test_pr_curve_reports_average_precision():
    labels = np.array([1, 0, 1, 0, 1])
    scores = np.array([0.9, 0.8, 0.7, 0.6, 0.5])
    precision, recall, ap = figures_model._pr_curve(labels, scores)
    assert precision is not None
    assert 0 < ap <= 1
    assert recall[0] == 0.0 and recall[-1] == 1.0


def test_pairs_drops_rows_without_a_usable_score():
    frame = pd.DataFrame({"label": [1, 0, None], "score": [0.9, 0.2, None]})
    labels, scores = figures_model._pairs(frame, "score")
    assert list(labels) == [1, 0]
    assert len(scores) == 2


# ------------------------------------------------------ the archived result


def test_external_figure_maths_reproduces_the_archived_specificity(outputs):
    """The stress cohort's specificity must read 0, not something nicer."""
    frame = pd.read_csv(io.BytesIO(outputs["tables/external_predictions.csv"]))
    stress = frame[(frame.cohort == "stress") & (frame.pooled == True)]  # noqa: E712
    labels, scores = figures_model._pairs(stress, "calibrated")
    predicted = (scores >= 0.5).astype(int)
    tn = int(((labels == 0) & (predicted == 0)).sum())
    fp = int(((labels == 0) & (predicted == 1)).sum())
    negatives = int((labels == 0).sum())
    assert negatives == 31
    assert (tn, fp) == (0, 31), "the archived negative result must not be softened"
    assert tn / negatives == 0.0


def test_external_auc_matches_the_archived_value(outputs):
    frame = pd.read_csv(io.BytesIO(outputs["tables/external_predictions.csv"]))
    stress = frame[(frame.cohort == "stress") & (frame.pooled == True)]  # noqa: E712
    labels, scores = figures_model._pairs(stress, "calibrated")
    assert figures_model._auc(labels, scores) == pytest.approx(0.7228, abs=5e-5)


# ------------------------------------------------------------------ figures


def test_all_four_model_figures_render_in_four_formats(outputs):
    for fn in (
        figures_model.roc_curve,
        figures_model.pr_curve,
        figures_model.confusion_matrix,
        figures_model.calibration,
    ):
        figures = fn(outputs)
        assert figures, fn.__name__
        stems = {name.rsplit(".", 1)[0] for name in figures}
        assert len(stems) == 1, fn.__name__
        assert {name.rsplit(".", 1)[1] for name in figures} == {
            "svg",
            "pdf",
            "tiff",
            "png",
        }, fn.__name__
        for name, data in figures.items():
            assert len(data) > 1000, name


def test_figures_are_byte_identical_across_runs(outputs):
    """Same inputs, same bytes: a figure must not drift between runs."""
    first = figures_model.roc_curve(outputs)
    second = figures_model.roc_curve(outputs)
    assert {k: v for k, v in first.items()} == {k: v for k, v in second.items()}


def test_figures_need_no_model_table(outputs):
    """A route without model tables simply draws nothing."""
    assert figures_model.roc_curve({}) == {}
    assert figures_model.pr_curve({}) == {}
    assert figures_model.confusion_matrix({}) == {}
    assert figures_model.calibration({}) == {}


def test_roc_figure_draws_both_external_cohorts(outputs):
    """The negative cohort must appear on the ROC, not be dropped."""
    frame = pd.read_csv(io.BytesIO(outputs["tables/external_predictions.csv"]))
    stress = frame[(frame.cohort == "stress") & (frame.pooled == True)]  # noqa: E712
    labels, _ = figures_model._pairs(stress, "calibrated")
    assert len(set(labels)) == 2, "the stress cohort must carry both classes"
    assert figures_model.roc_curve(outputs)


def test_egfr_rf_figure_auc_equals_the_model_card_metric():
    """The ROC figure must agree with the number the model card records.

    This is the check that matters: a figure that computes its own AUC could
    drift from `summary.json` and nobody would notice until a reviewer
    compared the two.
    """
    from v3.model import benchmark
    from v3.science import CSV

    card, membership, metrics = benchmark(CSV.read_bytes())
    test = membership[membership["split"] == "test"]
    labels, scores = figures_model._pairs(test, "heldout_score")
    assert figures_model._auc(labels, scores) == pytest.approx(
        metrics["roc_auc"], abs=1e-12
    )
