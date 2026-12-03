"""Publication-grade figures rendered from already-archived tables.

Why these live in `captures/` and not `outputs/`:

A figure is a *view* of the numbers, not a second copy of them. SVG/PDF/TIFF
bytes depend on the renderer version, font availability and DPI rounding, so
requiring byte-identical reproduction on replay would make every archive expire
whenever matplotlib or a font changes — the same failure mode we already fixed
for float drift. Storing them as captures keeps them inside the content-addressed
archive (a reviewer can open them) while replay re-derives the *numbers* and
skips re-rendering.

Every figure is produced from an archived table with fixed size, DPI, palette and
timestamp-free metadata, so the same inputs on the same host give the same bytes.

No Streamlit, no network, no global state.
"""

import io

import matplotlib

matplotlib.use("Agg")  # must precede pyplot; keeps this module importable headless

import matplotlib.pyplot as plt
import pandas as pd

SCREEN_DPI = 300
PRINT_DPI = 600
TIFF_DPI = 600
FIG_W, FIG_H = 7.2, 4.6

PALETTE = {
    "primary": "#1f4e79",
    "accent": "#2aa198",
    "muted": "#8a949e",
    "warn": "#c0392b",
    "grid": "#d8dde3",
}

_STYLE = {
    "font.size": 9,
    "axes.titlesize": 10,
    "axes.labelsize": 9,
    "axes.edgecolor": PALETTE["muted"],
    "axes.linewidth": 0.8,
    "axes.grid": True,
    "grid.color": PALETTE["grid"],
    "grid.linewidth": 0.6,
    "legend.frameon": False,
    "figure.autolayout": False,
    "svg.hashsalt": "ycg",
    "pdf.compression": 9,
}


def _figure():
    plt.rcParams.update(_STYLE)
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H))
    return fig, ax


def apply_style():
    """Apply the shared figure style.

    Exposed so a second figure module renders with exactly the same sizes,
    palette and metadata handling instead of drifting apart.
    """
    plt.rcParams.update(_STYLE)


def _emit(fig, stem):
    """Render one figure to SVG / PDF / TIFF / PNG with metadata stripped of clocks."""
    out = {}
    for fmt, dpi, kwargs in (
        ("svg", SCREEN_DPI, {"metadata": {"Date": None}}),
        ("pdf", SCREEN_DPI, {"metadata": {"CreationDate": None}}),
        ("tiff", TIFF_DPI, {"pil_kwargs": {"compression": "tiff_lzw"}}),
        ("png", SCREEN_DPI, {}),
    ):
        buf = io.BytesIO()
        fig.savefig(buf, format=fmt, dpi=dpi, bbox_inches="tight", **kwargs)
        out[f"figures/{stem}.{fmt}"] = buf.getvalue()
    plt.close(fig)
    return out


def emit(fig, stem):
    """Public name for the shared renderer (SVG/PDF/TIFF/PNG, clock-free)."""
    return _emit(fig, stem)


def _read(outputs, name):
    raw = outputs.get(name)
    if raw is None:
        return None
    return pd.read_csv(io.BytesIO(raw))


def _model_renderers():
    """Diagnostic figures for the model routes.

    Imported lazily so the network and screen routes do not pay for the
    matplotlib work when they never draw a model diagnostic.
    """
    from v3.figures_model import calibration, confusion_matrix, pr_curve, roc_curve

    return (roc_curve, pr_curve, confusion_matrix, calibration)


def enrichment_bubble(outputs):
    """Bubble plot of q-value vs gene ratio, one panel per collection."""
    df = _read(outputs, "tables/enrichment.csv")
    if df is None or df.empty:
        return {}
    fig, axes = plt.subplots(1, df["collection"].nunique() or 1, figsize=(FIG_W, FIG_H), squeeze=False)
    for ax, (name, part) in zip(axes[0], df.groupby("collection")):
        top = part[part["k"] > 0].nsmallest(12, "q_value")
        if top.empty:
            ax.set_visible(False)
            continue
        q = top["q_value"].clip(lower=1e-300)
        sizes = 24 + 260 * (top["k"] / max(top["k"].max(), 1))
        colors = -q.map(lambda v: __import__("math").log10(v))
        sc = ax.scatter(top["gene_ratio"], q, s=sizes, c=colors,
                        cmap="viridis", edgecolor=PALETTE["primary"], linewidth=0.4)
        ax.set_yscale("log")
        ax.invert_yaxis()
        ax.set_xlabel("gene ratio (k / annotated input)")
        ax.set_ylabel("BH-adjusted q")
        ax.set_title(f"{name} · top 12 by q")
        ax.axhline(0.05, color=PALETTE["warn"], linewidth=0.8, linestyle="--")
        fig.colorbar(sc, ax=ax, label="-log10(q)")
    fig.suptitle("Pathway enrichment (dashed line: q = 0.05)", fontsize=10)
    return _emit(fig, "enrichment-bubble")


def core_targets(outputs):
    """Horizontal bar chart of the top core targets by mean rank."""
    df = _read(outputs, "tables/ranking.csv")
    if df is None or df.empty:
        return {}
    top = df.nsmallest(15, "mean_rank").iloc[::-1]
    fig, ax = _figure()
    bars = ax.barh(top["gene"], top["mean_rank"], color=PALETTE["primary"], height=0.7)
    ax.set_xlabel("mean rank (lower = more central; 1 is best)")
    ax.set_title("Core targets by equal-weight mean of degree / betweenness / closeness")
    for bar, degree in zip(bars, top["degree"]):
        ax.text(bar.get_width() + 0.15, bar.get_y() + bar.get_height() / 2,
                f"deg {degree:g}", va="center", fontsize=7, color=PALETTE["muted"])
    ax.set_xlim(0, top["mean_rank"].max() * 1.18)
    return _emit(fig, "core-targets")


def screen_scores(outputs):
    """Model score distribution split by applicability domain, plus the cut line."""
    df = _read(outputs, "tables/screen_predictions.csv")
    if df is None or df.empty:
        return {}
    fig, ax = _figure()
    inside = df[df["in_domain"]]["score"]
    outside = df[~df["in_domain"]]["score"]
    bins = [i / 20 for i in range(21)]
    ax.hist([inside, outside], bins=bins, stacked=True, label=["in domain", "outside domain"],
            color=[PALETTE["primary"], PALETTE["muted"]], edgecolor="white", linewidth=0.3)
    ax.axvline(0.5, color=PALETTE["warn"], linestyle="--", linewidth=0.9)
    ax.text(0.505, ax.get_ylim()[1] * 0.92, "decision threshold 0.5", fontsize=7,
            color=PALETTE["warn"])
    ax.set_xlabel("frozen-model score")
    ax.set_ylabel("molecules")
    ax.set_title(f"Screen scores (n={len(df)}; in domain {len(inside)}, outside {len(outside)})")
    ax.legend(loc="upper center")
    return _emit(fig, "screen-scores")


def venn_targets(outputs):
    """Two-set Venn of the drug side and the disease side, counts from the table.

    GAPS listed this as blocked: the archive only held the intersection, so a
    Venn would have been an estimate. `tables/target_sets.csv` now carries both
    sides, and this figure re-derives every number from it, so the picture cannot
    disagree with the table.
    """
    df = _read(outputs, "tables/target_sets.csv")
    if df is None or df.empty or not {"side", "gene"} <= set(df.columns):
        return {}
    sets = {side: set(group["gene"].dropna().astype(str)) for side, group in df.groupby("side")}
    if len(sets) != 2:
        return {}
    (left_name, left), (right_name, right) = sorted(sets.items())
    shared = left & right
    left_only, right_only = left - right, right - left

    fig, ax = plt.subplots(figsize=(FIG_W * 0.8, FIG_H * 0.8))
    ax.add_patch(plt.Circle((0.38, 0.5), 0.3, alpha=0.45, color=PALETTE["primary"]))
    ax.add_patch(plt.Circle((0.62, 0.5), 0.3, alpha=0.45, color=PALETTE["accent"]))
    ax.text(0.28, 0.5, str(len(left_only)), ha="center", va="center", fontsize=12)
    ax.text(0.50, 0.5, str(len(shared)), ha="center", va="center", fontsize=12, weight="bold")
    ax.text(0.72, 0.5, str(len(right_only)), ha="center", va="center", fontsize=12)
    ax.text(0.22, 0.88, f"{left_name} ({len(left)})", ha="center", fontsize=9)
    ax.text(0.78, 0.88, f"{right_name} ({len(right)})", ha="center", fontsize=9)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(
        f"Target sets: {len(left)} vs {len(right)}, shared {len(shared)}"
    )
    return _emit(fig, "target-venn")


def chemical_space(outputs):
    """PCA projection of the deck with the shortlisted molecules marked.

    The projection is PCA over Morgan bit vectors, not UMAP or t-SNE; the axis
    labels carry the explained variance so a reader can see how much of the
    picture the first two components actually account for.
    """
    df = _read(outputs, "tables/screen_space.csv")
    if df is None or df.empty:
        return {}
    import json

    summary = json.loads(outputs["summary.json"]) if "summary.json" in outputs else {}
    space = (summary.get("cheminformatics") or {}).get("chemical_space") or {}
    ratio = space.get("explained_variance_ratio") or [None, None]
    labels = space.get("axis_labels") or []
    method_label = (space.get("method_id") or "pca").upper()
    fig, ax = _figure()
    picked = df[df["highlight"].astype(str).str.lower().isin(("true", "1"))]
    rest = df.drop(picked.index)
    ax.scatter(rest["pc1"], rest["pc2"], s=8, color=PALETTE["muted"],
               label=f"scored deck (n={len(rest)})", linewidth=0)
    if len(picked):
        ax.scatter(picked["pc1"], picked["pc2"], s=22, color=PALETTE["accent"],
                   edgecolor=PALETTE["primary"], linewidth=0.4,
                   label=f"shortlist (n={len(picked)})")
    if len(labels) == 2:
        ax.set_xlabel(labels[0])
        ax.set_ylabel(labels[1])
    else:
        first = "PC1" if ratio[0] is None else f"PC1 ({ratio[0]:.1%})"
        second = "PC2" if ratio[1] is None else f"PC2 ({ratio[1]:.1%})"
        ax.set_xlabel(f"{first} of Morgan-bit PCA")
        ax.set_ylabel(f"{second} of Morgan-bit PCA")
    ax.set_title(f"Chemical space ({method_label}, n={len(df)})")
    ax.legend(loc="best")
    return _emit(fig, "screen-chemical-space")


def shap_importance(outputs):
    """Mean |SHAP| per descriptor across the explained molecules.

    Attribution of the model's arithmetic, not a mechanism: the axis says so.
    """
    df = _read(outputs, "tables/shap_contributions.csv")
    if df is None or df.empty:
        return {}
    means = (
        df.assign(absolute=df["shap"].abs())
        .groupby("feature")["absolute"]
        .mean()
        .sort_values()
    )
    fig, ax = _figure()
    ax.barh(means.index, means.values, color=PALETTE["accent"],
            edgecolor=PALETTE["primary"], linewidth=0.4)
    ax.set_xlabel("mean |SHAP| over explained molecules (model score units)")
    ax.set_title(f"Model attribution (n={df['molecule'].nunique()} molecules)")
    ax.grid(axis="y", visible=False)
    return _emit(fig, "screen-shap")


def druglikeness(outputs):
    """Lipinski property spread of the shortlisted candidates."""
    df = _read(outputs, "tables/screen_shortlist.csv")
    if df is None or df.empty:
        return {}
    fig, axes = plt.subplots(1, 3, figsize=(FIG_W, FIG_H * 0.72), squeeze=False)
    for ax, (col, label, limit) in zip(
        axes[0],
        (("MW", "molecular weight (Da)", 500), ("LogP", "cLogP", 5), ("TPSA", "TPSA (Å²)", 140)),
    ):
        if col not in df:
            ax.set_visible(False)
            continue
        ax.scatter(range(len(df)), df[col], s=14, color=PALETTE["accent"],
                   edgecolor=PALETTE["primary"], linewidth=0.3)
        ax.axhline(limit, color=PALETTE["warn"], linestyle="--", linewidth=0.8)
        ax.set_xlabel("shortlisted rank")
        ax.set_ylabel(label)
        ax.set_title(f"{label} (limit {limit})")
    fig.suptitle("Shortlist drug-likeness (dashed: Lipinski / TPSA limits)", fontsize=10)
    return _emit(fig, "druglikeness")


RENDERERS = {
    "network": (enrichment_bubble, core_targets, venn_targets),
    "screen": (screen_scores, druglikeness, chemical_space, shap_importance),
    "herb_disease": (venn_targets,),
}


def gsea(outputs):
    """Ranked normalised enrichment scores, coloured by adjusted significance.

    Only gene sets that could actually be tested appear. A set skipped for being
    too small is reported in the summary as skipped — drawing it as a zero bar
    would invent a result for a test that never ran.

    The axis is NES, not effect size, and colour is a BH-adjusted q-value, so the
    picture answers "which sets ranked high, and did they survive correction",
    not "how big is the biology".
    """
    df = _read(outputs, "tables/gsea.csv")
    if df is None or df.empty:
        return {}
    df = df.copy()
    for column in ("nes", "q_value"):
        if column in df.columns:
            df[column] = pd.to_numeric(df[column], errors="coerce")
    if "nes" not in df.columns:
        return {}
    df = df.dropna(subset=["nes"])
    if df.empty:
        return {}
    top = df.loc[df["nes"].abs().sort_values(ascending=False).index].head(15)
    top = top.sort_values("nes")
    fig, ax = _figure()
    colours = [
        PALETTE["accent"] if (q == q and q is not None and q <= 0.05) else PALETTE["muted"]
        for q in top.get("q_value", pd.Series([float("nan")] * len(top)))
    ]
    ax.barh(top["gene_set"].astype(str), top["nes"], color=colours, height=0.7)
    ax.axvline(0.0, color=PALETTE["primary"], linewidth=0.8)
    ax.set_xlabel("Normalized enrichment score (NES)")
    ax.set_ylabel("")
    ax.set_title(
        f"GSEA · top {len(top)} gene sets by |NES| (accent = q ≤ 0.05)", fontsize=8
    )
    ax.tick_params(axis="y", labelsize=6)
    return _emit(fig, "omics-gsea")


def render(route, outputs):
    """Return {archive_path: bytes} for every figure this route can draw."""
    figures = {}
    for renderer in RENDERERS.get(route, ()):
        figures.update(renderer(outputs))
    return figures


def render_model(outputs):
    """Diagnostic figures for the model routes (egfr_rf / egfr_external)."""
    figures = {}
    for renderer in _model_renderers():
        figures.update(renderer(outputs))
    return figures


def render_omics(table):
    """Volcano plot and heatmap for the omics route.

    The table is the differential-expression result the route already
    archived, so the figures cannot disagree with it.
    """
    from v3 import omics as om

    figures = {}
    for fig, stem in ((om.volcano(table), "omics-volcano"),
                      (om.heatmap(table), "omics-heatmap")):
        figures.update(_emit(fig, stem))
    return figures
