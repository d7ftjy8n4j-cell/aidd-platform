"""Interaction figure for a docked/complexed ligand, drawn from PLIP's table.

The figure answers one question — *which residues does this pose touch, and how
close* — and refuses to answer any other. It has no score, no colour gradient
that implies affinity, and no interaction that PLIP did not report.

One panel, one marker per reported interaction: x is the residue (ordered by
chain and number), y the reported distance in Å, the marker shape and colour the
interaction class. An interaction class whose report carries no distance column
is drawn in a separate band under the axis marked "no distance" rather than being
placed at a made-up height or quietly dropped.
"""

import matplotlib.pyplot as plt

from v3 import figures

#: Distance column per PLIP class, in the order PLIP names them. Water bridges
#: report donor–acceptor distance; hydrophobic contacts report the C–C(π) gap.
DISTANCE_COLUMNS = ("dist", "dist_d-a", "dist_h-a", "dist_donor-acceptor")

#: Marker per class: shape carries the class too, so the figure survives being
#: printed in grayscale.
MARKERS = {
    "hydrophobic": "o",
    "hbond": "^",
    "water_bridge": "s",
    "salt_bridge": "D",
    "pi_stacking": "P",
    "pi_cation": "X",
    "halogen_bond": "h",
    "metal_complex": "*",
}

#: English labels on purpose: this machine's matplotlib has no CJK font, so a
#: Chinese label would render as empty boxes — an unreadable figure is worse than
#: an English one, and every other figure in the studio already labels axes in
#: English.
LABELS = {
    "hydrophobic": "hydrophobic",
    "hbond": "H-bond",
    "water_bridge": "water bridge",
    "salt_bridge": "salt bridge",
    "pi_stacking": "pi-stacking",
    "pi_cation": "pi-cation",
    "halogen_bond": "halogen bond",
    "metal_complex": "metal complex",
}

#: Fixed colour per class, drawn from the studio palette rather than a gradient:
#: a reader must be able to say "the blue dots are hydrophobic contacts" without
#: consulting a scale. An unrecognised class falls back to muted grey.
COLOURS = {
    "hydrophobic": "#8a949e",
    "hbond": "#1f4e79",
    "water_bridge": "#2aa198",
    "salt_bridge": "#c0392b",
    "pi_stacking": "#5b6f9e",
    "pi_cation": "#7a5f9e",
    "halogen_bond": "#4f7a52",
    "metal_complex": "#8a7a3a",
}


def _distance(row):
    for column in DISTANCE_COLUMNS:
        raw = row.get(column)
        if raw in (None, ""):
            continue
        try:
            return float(raw)
        except (TypeError, ValueError):
            continue
    return None


def _residue_key(row):
    chain = str(row.get("reschain") or "")
    try:
        number = int(str(row.get("resnr") or "0").strip())
    except ValueError:
        number = 0
    return (chain, number, str(row.get("restype") or ""))


def interaction_map(rows, *, stem: str = "docking-interactions"):
    """Render the PLIP interaction table as a residue × distance panel."""
    if not rows:
        raise ValueError("没有 PLIP 相互作用记录，无法出图")

    prepared = []
    for row in rows:
        chain, number, restype = _residue_key(row)
        prepared.append(
            {
                "tick": f"{restype}{number}",
                "label": f"{restype}{number}{(':' + chain) if chain else ''}",
                "key": (chain, number),
                "type": str(row.get("type") or "unknown"),
                "distance": _distance(row),
            }
        )

    residues = sorted({item["key"] for item in prepared})
    position = {key: index for index, key in enumerate(residues)}
    ticks = {}
    for item in prepared:
        ticks.setdefault(item["key"], item["tick"])
    kinds = sorted({item["type"] for item in prepared})

    figures.apply_style()
    fig, axis = plt.subplots(figsize=(max(5.0, 0.42 * len(residues) + 2.6), 3.6))

    with_distance = [item for item in prepared if item["distance"] is not None]
    without = [item for item in prepared if item["distance"] is None]
    band = -0.8 if without else None

    for kind in kinds:
        for group, height_key in ((with_distance, "distance"), (without, None)):
            subset = [item for item in group if item["type"] == kind]
            if not subset:
                continue
            colour = COLOURS.get(kind, figures.PALETTE["muted"])
            axis.scatter(
                [position[item["key"]] for item in subset],
                [
                    item["distance"] if height_key else band
                    for item in subset
                ],
                marker=MARKERS.get(kind, "o"),
                color=colour,
                s=34,
                label=LABELS.get(kind, kind),
                zorder=3,
            )

    axis.set_xticks(list(range(len(residues))))
    axis.set_xticklabels(
        [ticks[key] for key in residues],
        rotation=90,
        fontsize=6,
    )
    axis.set_ylabel("reported distance (Å)")
    axis.set_xlim(-0.6, len(residues) - 0.4)
    counts = ", ".join(
        f"{LABELS.get(kind, kind)} {sum(1 for i in prepared if i['type'] == kind)}"
        for kind in kinds
    )
    axis.set_title(f"PLIP interactions ({len(prepared)}): {counts}", fontsize=7)
    axis.axhline(0, color=figures.PALETTE["grid"], linewidth=0.6)
    if without:
        axis.axhline(band + 0.45, color=figures.PALETTE["grid"], linewidth=0.5,
                     linestyle=":")
        axis.text(
            len(residues) - 0.55,
            band + 0.5,
            "no distance reported",
            fontsize=5,
            ha="right",
            color=figures.PALETTE["muted"],
        )
    axis.legend(fontsize=5, frameon=False, ncol=min(4, max(1, len(kinds))),
                loc="upper right")
    axis.text(
        0.0,
        -0.42,
        "Geometric criteria from PLIP for this static structure; not a binding affinity.",
        transform=axis.transAxes,
        fontsize=5,
        color=figures.PALETTE["muted"],
    )

    return figures.emit(fig, stem)
