"""Trajectory figures: the observables as functions of time.

The dynamics route used to report only its last frame, which cannot show drift —
and drift is the thing a reader looks for. These renderers take the archived
`tables/frames.csv` and `tables/rmsf.csv`, so the figures cannot disagree with
the numbers they draw.
"""

import io

import pandas as pd

from v3 import figures

#: The three series worth a panel each. The surface-area bound is deliberately
#: absent: it depends only on the atom composition, so plotting it against time
#: would draw a flat line and invite the reader to think nothing changed.
SERIES = (
    ("backbone_rmsd_nm", "骨架 RMSD（nm）"),
    ("radius_of_gyration_nm", "回转半径（nm）"),
    ("potential_energy_kj_per_mol", "势能（kJ/mol）"),
)


def _frame(outputs, name):
    raw = outputs.get(name)
    if not raw:
        return None
    try:
        return pd.read_csv(io.BytesIO(raw))
    except Exception:
        return None


def trajectory_curves(outputs):
    """Three stacked panels: RMSD, radius of gyration, potential energy."""
    frames = _frame(outputs, "tables/frames.csv")
    if frames is None or len(frames) < 2 or "time_ps" not in frames.columns:
        return {}
    figures.apply_style()
    fig, axes = figures.plt.subplots(3, 1, sharex=True, figsize=(7.2, 7.6))
    drawn = 0
    for axis, (column, label) in zip(axes, SERIES):
        if column not in frames.columns:
            continue
        axis.plot(
            frames["time_ps"],
            frames[column],
            color=figures.PALETTE["primary"],
            linewidth=1.4,
        )
        axis.set_ylabel(label)
        drawn += 1
    if not drawn:
        figures.plt.close(fig)
        return {}
    axes[-1].set_xlabel("时间（ps）")
    axes[0].set_title(
        "短轨迹可观测量 · 单次运行，不构成稳定性结论", fontsize=10
    )
    return figures.emit(fig, "md-trajectory")


def rmsf_profile(outputs):
    """Per-residue fluctuation along the tracked C-alpha atoms."""
    rmsf = _frame(outputs, "tables/rmsf.csv")
    if rmsf is None or rmsf.empty or "rmsf_nm" not in rmsf.columns:
        return {}
    figures.apply_style()
    fig, axis = figures.plt.subplots(figsize=(7.2, 3.6))
    axis.plot(
        range(1, len(rmsf) + 1),
        rmsf["rmsf_nm"],
        color=figures.PALETTE["accent"],
        linewidth=1.2,
    )
    axis.set_xlabel("残基序号（Cα）")
    axis.set_ylabel("RMSF（nm）")
    axis.set_title(
        f"逐残基涨落（{len(rmsf)} 个 Cα；少于两帧时不计算）", fontsize=10
    )
    return figures.emit(fig, "md-rmsf")


RENDERERS = (trajectory_curves, rmsf_profile)


def render_md(outputs):
    figures_out = {}
    for renderer in RENDERERS:
        figures_out.update(renderer(outputs))
    return figures_out
