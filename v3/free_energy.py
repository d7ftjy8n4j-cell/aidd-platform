"""Binding free energy by MM-GBSA, with a convergence gate in front of the number.

The arithmetic is the easy part:

    ΔG_bind(frame) = E_complex − E_receptor − E_ligand + ΔG_solvation

The hard part — the part that decides whether the number means anything — is
whether the trajectory sampled enough to estimate its own mean. A 5 ns run that is
still drifting produces a ΔG with a small standard error around a value that would
keep moving if you ran longer. Reporting that as "the binding free energy" is the
single most common way this method gets abused, so it is gated here:

* at least :data:`MIN_FRAMES` frames are required;
* the series is split into :data:`BLOCKS` blocks and the block means are compared —
  a systematic drift shows up as a trend, not as noise;
* the standard error of the mean must be small relative to the mean
  (``|SE / mean| ≤ MAX_RELATIVE_SE``) and the drift must be small
  (``|slope × frames| ≤ MAX_DRIFT_FRACTION × |mean|``).

Failing any of these, :func:`estimate` returns ``usable: False`` with the numbers
that failed and a plain-language reason. :func:`figure` refuses outright, because a
plot of an unconverged series invites the reader to read a number off it.

Errors are in the engine's own units (OpenMM reports kJ/mol; MM-GBSA literature
usually quotes kcal/mol). This module **never converts silently**: the unit is a
required argument and is echoed in the result.
"""

import math

SCHEMA = "ycg.mmgbsa.v1"

#: Below this, block statistics are not even attempted.
MIN_FRAMES = 20
#: Block count for the drift test. Five blocks give four comparisons without
#: making each block so short that its own mean is noise.
BLOCKS = 5
#: Standard error of the mean, relative to the mean.
MAX_RELATIVE_SE = 0.10
#: Total drift across the window, relative to the mean.
MAX_DRIFT_FRACTION = 0.15

UNITS = ("kJ/mol", "kcal/mol")


class FreeEnergyError(ValueError):
    """A request that cannot be honoured, with the reason in the message."""


def per_frame(complex_energies, receptor_energies, ligand_energies, solvation):
    """Frame-by-frame ΔG from the four component series.

    All four must be the same length: a misaligned series would silently pair one
    frame's complex energy with another frame's ligand energy.
    """
    series = [complex_energies, receptor_energies, ligand_energies, solvation]
    lengths = {len(item) for item in series}
    if len(lengths) != 1:
        raise FreeEnergyError(
            f"四条能量序列长度必须一致，当前为 {sorted(lengths)}"
        )
    values = []
    for index in range(lengths.pop()):
        parts = [float(item[index]) for item in series]
        if not all(math.isfinite(part) for part in parts):
            raise FreeEnergyError(f"第 {index + 1} 帧含非有限数值")
        values.append(parts[0] - parts[1] - parts[2] + parts[3])
    return values


def _mean(values):
    return sum(values) / len(values)


def _block_means(values, blocks):
    size = len(values) // blocks
    if size < 1:
        raise FreeEnergyError("帧数不足以切块")
    return [_mean(values[i * size:(i + 1) * size]) for i in range(blocks)]


def _slope(values):
    """Least-squares slope per frame; the drift test uses slope × length."""
    n = len(values)
    xs = list(range(n))
    mean_x = (n - 1) / 2
    mean_y = _mean(values)
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, values))
    denominator = sum((x - mean_x) ** 2 for x in xs)
    return numerator / denominator if denominator else 0.0


def estimate(values, *, unit, blocks=BLOCKS):
    """Aggregate a per-frame ΔG series and decide whether it may be quoted."""
    if unit not in UNITS:
        raise FreeEnergyError(f"单位必须是 {UNITS} 之一，未做任何隐式换算")
    series = [float(value) for value in values]
    if not series:
        raise FreeEnergyError("没有可用的帧")
    if not all(math.isfinite(value) for value in series):
        raise FreeEnergyError("序列含非有限数值")

    count = len(series)
    center = _mean(series)
    spread = (
        math.sqrt(sum((value - center) ** 2 for value in series) / (count - 1))
        if count > 1
        else 0.0
    )
    sem = spread / math.sqrt(count) if count else float("nan")

    result = {
        "schema": SCHEMA,
        "unit": unit,
        "n_frames": count,
        "mean": round(center, 6),
        "sd": round(spread, 6),
        "sem": round(sem, 6),
        "blocks": None,
        "block_means": None,
        "block_sem": None,
        "drift": None,
        "usable": False,
        "reasons": [],
        "series": [round(value, 6) for value in series],
    }

    if count < MIN_FRAMES:
        result["reasons"].append(
            f"只有 {count} 帧，少于最低要求 {MIN_FRAMES} 帧，无法做收敛判断"
        )
        result["verdict"] = "insufficient_frames"
        return result

    block_values = _block_means(series, blocks)
    block_sem = (
        math.sqrt(
            sum((value - _mean(block_values)) ** 2 for value in block_values)
            / (blocks - 1)
        )
        / math.sqrt(blocks)
        if blocks > 1
        else 0.0
    )
    slope = _slope(series)
    drift = slope * (count - 1)
    result.update(
        {
            "blocks": blocks,
            "block_means": [round(value, 6) for value in block_values],
            "block_sem": round(block_sem, 6),
            "drift": round(drift, 6),
        }
    )

    relative_se = abs(sem / center) if center else float("inf")
    relative_drift = abs(drift / center) if center else float("inf")
    result["relative_sem"] = round(relative_se, 6)
    result["relative_drift"] = round(relative_drift, 6)

    if relative_se > MAX_RELATIVE_SE:
        result["reasons"].append(
            f"均值标准误相对值 {relative_se:.3f} 超过阈值 {MAX_RELATIVE_SE}"
            f"（{unit}，SEM={sem:.4g}，均值={center:.4g}）"
        )
    if relative_drift > MAX_DRIFT_FRACTION:
        result["reasons"].append(
            f"序列仍有趋势：窗口内漂移 {drift:.4g} {unit}（相对 {relative_drift:.3f}），"
            f"超过阈值 {MAX_DRIFT_FRACTION}，延长采样后均值可能继续变化"
        )
    spread_of_blocks = max(block_values) - min(block_values)
    if center and abs(spread_of_blocks / center) > 2 * MAX_DRIFT_FRACTION:
        result["reasons"].append(
            f"分块均值跨度 {spread_of_blocks:.4g} {unit}，远大于均值的 "
            f"{2 * MAX_DRIFT_FRACTION:.0%}，说明块间差异主导"
        )

    result["usable"] = not result["reasons"]
    result["verdict"] = "converged" if result["usable"] else "not_converged"
    result["note"] = (
        "MM-GBSA 是近似自由能：隐式溶剂、无熵项、力场相关。"
        "即使判定为收敛，它也不是实验结合自由能。"
    )
    return result


def headline(result):
    """The one-line number, or a refusal that says why it is not given."""
    if not result.get("usable"):
        return (
            "不给自由能估计值：" + "；".join(result.get("reasons") or ["未通过收敛判据"])
        )
    return f"ΔG_bind = {result['mean']:.2f} ± {result['sem']:.2f} {result['unit']} (SEM, n={result['n_frames']})"


def figure(result, *, stem="md-free-energy"):
    """Running mean ± SEM and the per-frame series — only for a converged run.

    Refusing here is the point: an unconverged profile drawn to scale looks like
    evidence, and a reader will read a number off it.
    """
    import matplotlib.pyplot as plt

    from v3 import figures

    if not result.get("usable"):
        raise FreeEnergyError(
            "未通过收敛判据，不出自由能图："
            + "；".join(result.get("reasons") or ["未通过"])
        )
    series = result["series"]
    unit = result["unit"]
    running, sem_running = [], []
    for index in range(len(series)):
        window = series[: index + 1]
        mean = sum(window) / len(window)
        running.append(mean)
        if len(window) > 1:
            var = sum((value - mean) ** 2 for value in window) / (len(window) - 1)
            sem_running.append(math.sqrt(var / len(window)))
        else:
            sem_running.append(0.0)

    figures.apply_style()
    fig, axis = plt.subplots(figsize=(6.0, 3.4))
    frames = list(range(1, len(series) + 1))
    axis.plot(frames, series, color=figures.PALETTE["grid"], linewidth=0.8,
              label="per frame")
    axis.plot(frames, running, color=figures.PALETTE["primary"], linewidth=1.2,
              label="running mean")
    axis.fill_between(
        frames,
        [m - s for m, s in zip(running, sem_running)],
        [m + s for m, s in zip(running, sem_running)],
        color=figures.PALETTE["accent"],
        alpha=0.25,
        label="± SEM",
    )
    axis.axhline(result["mean"], color=figures.PALETTE["muted"], linestyle="--",
                 linewidth=0.7)
    axis.set_xlabel("frame")
    axis.set_ylabel(f"ΔG_bind ({unit})")
    axis.set_title(
        f"MM-GBSA (converged): {result['mean']:.2f} ± {result['sem']:.2f} {unit}",
        fontsize=7,
    )
    axis.legend(fontsize=5, frameon=False)
    axis.text(
        0.0,
        -0.28,
        "Implicit solvent, no entropy term; an approximation, not a measured affinity.",
        transform=axis.transAxes,
        fontsize=5,
        color=figures.PALETTE["muted"],
    )
    return figures.emit(fig, stem)


def load_series(path):
    """Read a CSV with columns ``complex,receptor,ligand,solvation``.

    The column names are fixed on purpose: a free-form header invites the reader to
    wonder which column was which, and this is a subtraction where order matters.
    """
    import csv

    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        fields = [field.strip() for field in (reader.fieldnames or [])]
        required = ["complex", "receptor", "ligand", "solvation"]
        if fields != required:
            raise FreeEnergyError(
                "能量序列表头必须是 " + ",".join(required) + f"，当前为 {fields}"
            )
        columns = {name: [] for name in required}
        for index, row in enumerate(reader, start=2):
            for name in required:
                try:
                    columns[name].append(float(row[name]))
                except (TypeError, ValueError):
                    raise FreeEnergyError(
                        f"第 {index} 行 {name} 不是数值：{row[name]!r}"
                    ) from None
    return columns


def main(argv=None):
    """``python -m v3.free_energy --series runs/energies.csv --unit kJ/mol``."""
    import argparse
    import json as jsonlib

    parser = argparse.ArgumentParser(description="MM-GBSA 聚合与收敛判据")
    parser.add_argument("--series", required=True, help="complex,receptor,ligand,solvation")
    parser.add_argument("--unit", required=True, choices=UNITS)
    parser.add_argument("--blocks", type=int, default=BLOCKS)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    columns = load_series(args.series)
    values = per_frame(
        columns["complex"], columns["receptor"], columns["ligand"], columns["solvation"]
    )
    result = estimate(values, unit=args.unit, blocks=args.blocks)
    if args.json:
        print(jsonlib.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(headline(result))
    if result.get("block_means"):
        print("分块均值：", result["block_means"])
        print("窗口内漂移：", result["drift"], result["unit"])
    for reason in result.get("reasons") or []:
        print("未通过：", reason)
    return 0 if result.get("usable") else 2


if __name__ == "__main__":
    raise SystemExit(main())
