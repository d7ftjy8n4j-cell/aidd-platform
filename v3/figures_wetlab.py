"""Wet-lab figures, drawn only from an already-audited measurement result.

The figure has one rule: it never sees raw uploads. It takes the ``result`` dict
that :func:`v3.feedback.measure` produced *and* a reviewer approved, so the plot
cannot disagree with the archived statistics — same numbers, different view.

Two panels, because they answer different questions:

* left — the paired means, per sample. This shows whether the effect is carried
  by a few samples or is consistent across them;
* right — the mean difference with its 95% interval, or an explicit
  "not estimable" when the pairs show no between-sample variance.

No smoothing, no jitter, no significance stars. A star would imply a decision the
figure is not entitled to make.
"""

import matplotlib.pyplot as plt

from v3 import figures


def paired_effect(result: dict, *, stem: str = "wetlab-paired-effect"):
    """Render the paired design as a dumbbell plus an interval estimate."""
    pairs = result.get("pair_means") or []
    if len(pairs) < 2:
        raise ValueError("配对实测图至少需要 2 个完整配对样本")
    for pair in pairs:
        for key in ("sample_id", "reference_mean", "comparison_mean", "difference"):
            if key not in pair:
                raise ValueError(f"配对记录缺少字段 {key}")

    unit = result.get("unit") or ""
    contrast = result.get("contrast") or ["reference", "comparison"]
    ordered = sorted(pairs, key=lambda item: item["difference"])

    figures.apply_style()
    fig, (left, right) = plt.subplots(
        1,
        2,
        figsize=(7.4, max(2.8, 0.3 * len(ordered) + 1.4)),
        gridspec_kw={"width_ratios": [2.4, 1.0]},
    )

    positions = list(range(len(ordered)))
    for position, pair in zip(positions, ordered):
        left.plot(
            [pair["reference_mean"], pair["comparison_mean"]],
            [position, position],
            color=figures.PALETTE["grid"],
            linewidth=1.4,
            zorder=1,
        )
    left.scatter(
        [pair["reference_mean"] for pair in ordered],
        positions,
        s=24,
        color=figures.PALETTE["muted"],
        label=str(contrast[1]),
        zorder=2,
    )
    left.scatter(
        [pair["comparison_mean"] for pair in ordered],
        positions,
        s=24,
        color=figures.PALETTE["accent"],
        label=str(contrast[0]),
        zorder=3,
    )
    left.set_yticks(positions)
    left.set_yticklabels([str(pair["sample_id"]) for pair in ordered], fontsize=6)
    left.set_xlabel(f"measured value ({unit})" if unit else "measured value")
    left.set_title(f"Paired means (n={len(ordered)})", fontsize=8)
    left.legend(loc="best", fontsize=6, frameon=False)

    center = float(result["mean_difference"])
    interval = result.get("ci95")
    if interval:
        lower, upper = float(interval[0]), float(interval[1])
        right.errorbar(
            [0],
            [center],
            yerr=[[center - lower], [upper - center]],
            fmt="o",
            color=figures.PALETTE["primary"],
            capsize=4,
            markersize=5,
        )
        caption = f"{center:.3g} · 95% CI [{lower:.3g}, {upper:.3g}]"
    else:
        right.errorbar(
            [0], [center], fmt="o", color=figures.PALETTE["primary"], markersize=5
        )
        caption = f"{center:.3g} · CI not estimable"
    right.axhline(0.0, color=figures.PALETTE["muted"], linewidth=0.8, linestyle="--")
    right.set_xlim(-0.6, 0.6)
    right.set_xticks([])
    right.set_ylabel(f"difference, {contrast[0]} − {contrast[1]} ({unit})")
    right.set_title(caption, fontsize=6)

    return figures.emit(fig, stem)


def dose_response(result: dict, *, stem: str = "wetlab-dose-response"):
    """Draw the measured dose series and, where it fitted, the 4PL curve.

    The curve is drawn **only across the doses that were actually measured**. A
    4PL extrapolates smoothly past its data and would look equally convincing if
    it were extended to 10× the top concentration, which is exactly why it is not:
    the panel ends where the experiment ended.

    EC50 is annotated with its bootstrap interval when one exists, and labelled
    "no interval" when the resampling did not support one.
    """
    points = result.get("dose_curve") or []
    if not points:
        raise ValueError("结果中没有剂量序列，无法出剂量-响应图")
    curves = result.get("dose_response") or {}
    unit = result.get("unit") or ""

    conditions = []
    for point in points:
        if point["condition"] not in conditions:
            conditions.append(point["condition"])

    figures.apply_style()
    fig, axis = plt.subplots(figsize=(5.4, 3.4))
    palette = [figures.PALETTE["primary"], figures.PALETTE["accent"],
               figures.PALETTE["warn"], figures.PALETTE["muted"]]

    for index, condition in enumerate(conditions):
        series = sorted(
            (p for p in points if p["condition"] == condition),
            key=lambda p: p["dose"],
        )
        colour = palette[index % len(palette)]
        axis.scatter(
            [p["dose"] for p in series],
            [p["mean"] for p in series],
            color=colour,
            s=26,
            label=condition,
            zorder=3,
        )
        fit = curves.get(condition)
        if not fit:
            continue
        # Fit evaluated inside the measured range only.
        low = fit["dose_range"][0]
        high = fit["dose_range"][1]
        grid = [low * (high / low) ** (i / 120) for i in range(121)]
        axis.plot(
            grid,
            [
                fit["bottom"]
                + (fit["top"] - fit["bottom"])
                / (1.0 + (dose / fit["ec50"]) ** fit["hill"])
                for dose in grid
            ],
            color=colour,
            linewidth=1.1,
            zorder=2,
        )
        interval = fit.get("ec50_ci95")
        label = (
            f"{condition} EC50={fit['ec50']:.3g}"
            + (
                f" [{interval[0]:.3g}, {interval[1]:.3g}]"
                if interval
                else " (no interval)"
            )
            + f", R²={fit['r_squared']:.3f}"
        )
        axis.annotate(
            label,
            xy=(fit["ec50"], fit["bottom"] + 0.55 * (fit["top"] - fit["bottom"])),
            fontsize=5,
            color=colour,
            ha="center",
        )

    axis.set_xscale("log")
    axis.set_xlabel(f"concentration ({unit})" if unit else "concentration")
    axis.set_ylabel("measured response")
    axis.set_title(
        "Dose-response (curve drawn only across the measured range)", fontsize=7
    )
    axis.legend(fontsize=5, frameon=False)

    failed = result.get("dose_response_failures") or {}
    if failed:
        axis.text(
            0.0,
            -0.3,
            "not fitted: " + "; ".join(f"{k} ({v})" for k, v in sorted(failed.items())),
            transform=axis.transAxes,
            fontsize=5,
            color=figures.PALETTE["muted"],
        )
    return figures.emit(fig, stem)
