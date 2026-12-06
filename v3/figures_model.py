"""Diagnostic figures for the model routes: ROC, PR, confusion matrix, calibration.

These four answer one reviewer question: *can this classifier be used?* They
are deliberately drawn from the negative results as well as the positive ones.
The `egfr_external` route has a measured specificity of 0 on its independent
negative stress group; a figure set that hid that would be worse than no
figure set at all.

Inputs are the tables the routes already archive:

* `tables/model_membership.csv` — scaffold-held-out split with `label` and
  `heldout_score` (egfr_rf);
* `tables/external_predictions.csv` — per-assay predictions with `label`,
  `raw`, `calibrated`, `cohort` and `pooled` (egfr_external).

Everything is computed from those archived columns, so the figures cannot
disagree with the numbers they accompany.

No Streamlit, no network, no global state.
"""

import io

import matplotlib

matplotlib.use("Agg")  # must precede pyplot; keeps this module importable headless

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from v3.figures import FIG_H, FIG_W, PALETTE, _emit, _read, apply_style


def _style_figure():
    apply_style()


def _roc_points(labels, scores):
    """ROC curve as (false positive rate, true positive rate) steps.

    Computed here rather than imported so the figure depends on nothing but
    the archived columns, and so the threshold sweep is visible.
    """
    labels = np.asarray(labels, dtype=int)
    scores = np.asarray(scores, dtype=float)
    order = np.argsort(-scores, kind="stable")
    labels, scores = labels[order], scores[order]
    positives = int(labels.sum())
    negatives = int((1 - labels).sum())
    if positives == 0 or negatives == 0:
        return None, None
    tpr = [0.0]
    fpr = [0.0]
    tp = fp = 0
    for i in range(len(labels)):
        if labels[i] == 1:
            tp += 1
        else:
            fp += 1
        tpr.append(tp / positives)
        fpr.append(fp / negatives)
    return np.asarray(fpr), np.asarray(tpr)


def _auc(labels, scores):
    """AUC with the rank (Mann-Whitney) definition, ties averaged.

    The model card reports `sklearn.metrics.roc_auc_score`, which is this
    statistic. Trapezoid integration over the ROC points agrees only when no
    two molecules share a score; a random forest with three-vote ties does not
    satisfy that, and the figure then disagreed with the card in the fifth
    decimal — two numbers for one claim. Same definition here, so they agree.
    """
    labels = np.asarray(labels, dtype=int)
    scores = np.asarray(scores, dtype=float)
    positives = int(labels.sum())
    negatives = int(len(labels) - positives)
    if positives == 0 or negatives == 0:
        return None
    order = np.argsort(scores, kind="stable")
    ordered = scores[order]
    ranks = np.empty(len(scores), dtype=float)
    start = 0
    while start < len(ordered):
        end = start
        while end + 1 < len(ordered) and ordered[end + 1] == ordered[start]:
            end += 1
        # Average rank for a tied group: (first + last) / 2, 1-based.
        ranks[order[start:end + 1]] = (start + end) / 2.0 + 1.0
        start = end + 1
    positive_rank_sum = float(ranks[labels == 1].sum())
    return (positive_rank_sum - positives * (positives + 1) / 2.0) / (
        positives * negatives
    )


def _pr_curve(labels, scores):
    """Precision-recall curve plus average precision."""
    labels = np.asarray(labels, dtype=int)
    scores = np.asarray(scores, dtype=float)
    order = np.argsort(-scores, kind="stable")
    labels = labels[order]
    positives = int(labels.sum())
    if positives == 0:
        return None, None
    tp = fp = 0
    precision, recall = [1.0], [0.0]
    for i in range(len(labels)):
        if labels[i] == 1:
            tp += 1
        else:
            fp += 1
        precision.append(tp / (tp + fp))
        recall.append(tp / positives)
    precision = np.asarray(precision)
    recall = np.asarray(recall)
    order = np.argsort(recall, kind="stable")
    precision, recall = precision[order], recall[order]
    ap = float(np.trapezoid(precision, recall))
    return precision, recall, ap


def _pairs(rows, score_column, label_column="label"):
    """(labels, scores) from a frame, dropping rows without a usable score."""
    frame = rows[
        rows[label_column].notna() & rows[score_column].notna()
    ].copy()
    if frame.empty:
        return None, None
    frame[score_column] = frame[score_column].astype(float)
    frame = frame[np.isfinite(frame[score_column])]
    if frame.empty:
        return None, None
    return frame[label_column].astype(int).to_numpy(), frame[score_column].to_numpy()


def roc_curve(outputs):
    """ROC of the held-out scaffold split and of the external cohorts."""
    membership = _read(outputs, "tables/model_membership.csv")
    external = _read(outputs, "tables/external_predictions.csv")
    if (membership is None or membership.empty) and (
        external is None or external.empty
    ):
        return {}

    series = []
    if membership is not None and not membership.empty:
        test = membership[membership["split"] == "test"]
        labels, scores = _pairs(test, "heldout_score")
        if labels is not None:
            series.append(("held-out scaffold split", labels, scores, PALETTE["primary"]))
    if external is not None and not external.empty:
        for cohort, label, color in (
            ("initial", "external, pooled initial", PALETTE["accent"]),
            ("stress", "external, negative stress", PALETTE["warn"]),
        ):
            part = external[
                (external["cohort"] == cohort) & (external["pooled"] == True)  # noqa: E712
            ]
            labels, scores = _pairs(part, "calibrated")
            if labels is not None and len(set(labels)) == 2:
                series.append((label, labels, scores, color))

    if not series:
        return {}

    _style_figure()
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H))
    ax.plot([0, 1], [0, 1], color=PALETTE["muted"], linewidth=0.8, linestyle="--")
    for label, labels, scores, color in series:
        fpr, tpr = _roc_points(labels, scores)
        if fpr is None:
            continue
        auc = _auc(labels, scores)
        ax.plot(fpr, tpr, color=color, linewidth=1.4,
                label=f"{label} (AUC {auc:.3f}, n={len(labels)})")
    ax.set_xlabel("false positive rate")
    ax.set_ylabel("true positive rate")
    ax.set_title("Receiver operating characteristic")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.02)
    ax.legend(loc="lower right", fontsize=8)
    return _emit(fig, "model-roc")


def pr_curve(outputs):
    """Precision-recall curve with the prevalence baseline."""
    membership = _read(outputs, "tables/model_membership.csv")
    external = _read(outputs, "tables/external_predictions.csv")
    if (membership is None or membership.empty) and (
        external is None or external.empty
    ):
        return {}

    series = []
    if membership is not None and not membership.empty:
        test = membership[membership["split"] == "test"]
        labels, scores = _pairs(test, "heldout_score")
        if labels is not None:
            series.append(("held-out scaffold split", labels, scores, PALETTE["primary"]))
    if external is not None and not external.empty:
        for cohort, label, color in (
            ("initial", "external, pooled initial", PALETTE["accent"]),
            ("stress", "external, negative stress", PALETTE["warn"]),
        ):
            part = external[
                (external["cohort"] == cohort) & (external["pooled"] == True)  # noqa: E712
            ]
            labels, scores = _pairs(part, "calibrated")
            if labels is not None and len(set(labels)) == 2:
                series.append((label, labels, scores, color))

    if not series:
        return {}

    _style_figure()
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H))
    for label, labels, scores, color in series:
        precision, recall, ap = _pr_curve(labels, scores)
        if precision is None:
            continue
        prevalence = labels.mean()
        ax.plot(recall, precision, color=color, linewidth=1.4,
                label=f"{label} (AP {ap:.3f}, n={len(labels)})")
        ax.axhline(prevalence, color=color, linewidth=0.7, linestyle=":")
    ax.set_xlabel("recall")
    ax.set_ylabel("precision")
    ax.set_title("Precision-recall (dotted: class prevalence)")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.02)
    ax.legend(loc="lower left", fontsize=8)
    return _emit(fig, "model-pr")


def confusion_matrix(outputs):
    """Confusion matrix at the fixed 0.5 threshold, per cohort."""
    external = _read(outputs, "tables/external_predictions.csv")
    membership = _read(outputs, "tables/model_membership.csv")
    panels = []
    if membership is not None and not membership.empty:
        test = membership[membership["split"] == "test"]
        labels, scores = _pairs(test, "heldout_score")
        if labels is not None:
            panels.append(("held-out scaffold split", labels, scores))
    if external is not None and not external.empty:
        for cohort, name in (
            ("initial", "external, pooled initial"),
            ("stress", "external, negative stress"),
        ):
            part = external[
                (external["cohort"] == cohort) & (external["pooled"] == True)  # noqa: E712
            ]
            labels, scores = _pairs(part, "calibrated")
            if labels is not None:
                panels.append((name, labels, scores))

    if not panels:
        return {}

    _style_figure()
    fig, axes = plt.subplots(
        1, len(panels), figsize=(FIG_W, FIG_H * 0.72), squeeze=False
    )
    for ax, (name, labels, scores) in zip(axes[0], panels):
        predicted = (scores >= 0.5).astype(int)
        matrix = np.zeros((2, 2), dtype=int)
        for truth, guess in zip(labels, predicted):
            matrix[truth, guess] += 1
        ax.imshow(matrix, cmap="Blues", vmin=0, vmax=max(1, matrix.max()))
        for truth in range(2):
            for guess in range(2):
                ax.text(guess, truth, str(matrix[truth, guess]), ha="center",
                        va="center", fontsize=11,
                        color="white" if matrix[truth, guess] > matrix.max() / 2 else "black")
        ax.set_xticks([0, 1], ["predicted negative", "predicted positive"])
        ax.set_yticks([0, 1], ["actual negative", "actual positive"])
        ax.set_title(f"{name}\nthreshold 0.5", fontsize=8)
        ax.grid(False)
    fig.suptitle("Confusion matrices", fontsize=10)
    return _emit(fig, "model-confusion")


def calibration(outputs):
    """Reliability diagram: predicted probability against observed frequency."""
    external = _read(outputs, "tables/external_predictions.csv")
    if external is None or external.empty:
        return {}

    part = external[external["pooled"] == True]  # noqa: E712
    labels, scores = _pairs(part, "calibrated")
    if labels is None or len(labels) < 5:
        return {}

    _style_figure()
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H * 0.78))
    bins = np.linspace(0, 1, 11)
    index = np.clip(np.digitize(scores, bins) - 1, 0, len(bins) - 2)
    ax.plot([0, 1], [0, 1], color=PALETTE["muted"], linewidth=0.9, linestyle="--",
            label="perfect calibration")
    observed = []
    binned = []
    counts = []
    for b in range(len(bins) - 1):
        members = labels[index == b]
        if len(members) == 0:
            continue
        centre = (bins[b] + bins[b + 1]) / 2
        binned.append(centre)
        observed.append(float(members.mean()))
        counts.append(len(members))
    if not binned:
        return {}
    ax.plot(binned, observed, color=PALETTE["primary"], linewidth=1.4, marker="o",
            markersize=5, label="observed")
    for x, y, n in zip(binned, observed, counts):
        ax.annotate(str(n), (x, y), textcoords="offset points", xytext=(4, 4),
                    fontsize=7, color=PALETTE["muted"])
    ax.set_xlabel("predicted probability (calibrated)")
    ax.set_ylabel("observed frequency")
    ax.set_title(
        f"Calibration, pooled external (n={len(labels)}; labels are the numbers)"
    )
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.02)
    ax.legend(loc="upper left", fontsize=8)
    return _emit(fig, "model-calibration")
