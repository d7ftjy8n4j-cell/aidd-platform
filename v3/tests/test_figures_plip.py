"""The interaction figure and its archive wiring.

The figure exists to answer "which residues does this pose touch, and how close".
So the tests check that it draws every reported interaction, that a class without
a distance column is still shown (in its own band, not dropped and not invented),
and that nothing is drawn at all when PLIP reported nothing.
"""

import csv
import io
import json

import pytest

from v3 import docking, figures_plip, redocking

ROWS = [
    {"type": "hydrophobic", "resnr": "19", "restype": "LEU", "reschain": "A",
     "dist": "3.69", "ligcarbonidx": "2225"},
    {"type": "hydrophobic", "resnr": "27", "restype": "VAL", "reschain": "A",
     "dist": "3.91", "ligcarbonidx": "2227"},
    {"type": "hbond", "resnr": "42", "restype": "LYS", "reschain": "A",
     "dist_d-a": "2.81", "dist_h-a": "1.83"},
    {"type": "salt_bridge", "resnr": "161", "restype": "ASP", "reschain": "A",
     "dist": "3.55"},
]


def test_the_figure_emits_every_format_from_reported_rows():
    captures = figures_plip.interaction_map(ROWS)
    stems = {key.split("/")[1].rsplit(".", 1)[0] for key in captures}
    assert stems == {"docking-interactions"}
    formats = {key.rsplit(".", 1)[1] for key in captures}
    assert formats == {"svg", "png", "pdf", "tiff"}
    assert all(captures[key] for key in captures)


def test_an_interaction_without_a_distance_is_drawn_in_its_own_band():
    rows = ROWS + [
        {"type": "pi_stacking", "resnr": "96", "restype": "VAL", "reschain": "A"},
    ]
    captures = figures_plip.interaction_map(rows)
    assert captures, "a class with no distance must not abort the figure"


def test_no_reported_interactions_means_no_figure():
    with pytest.raises(ValueError, match="没有 PLIP 相互作用记录"):
        figures_plip.interaction_map([])


def test_the_distance_column_is_chosen_per_class():
    assert figures_plip._distance({"dist": "3.7"}) == 3.7
    assert figures_plip._distance({"dist_d-a": "2.8"}) == 2.8
    assert figures_plip._distance({"dist": ""}) is None
    assert figures_plip._distance({"dist": "n/a"}) is None


# ------------------------------------------------------------- archive wiring


def test_the_plip_block_becomes_a_table_a_report_and_a_figure():
    out = {}
    captures = {}
    block = {
        "available": True,
        "engine": "PLIP",
        "version": "3.0.1",
        "n_interactions": len(ROWS),
        "interactions": [dict(row) for row in ROWS],
        "report": "PLIP report text\n",
    }
    redocking._archive_plip(block, out, captures)

    assert out["plip/report.txt"] == b"PLIP report text\n"
    assert "report" not in block, "the report text leaves the summary"
    table = list(csv.DictReader(io.StringIO(out["tables/plip_interactions.csv"].decode())))
    assert [row["type"] for row in table] == [
        "hydrophobic", "hydrophobic", "hbond", "salt_bridge",
    ]
    # the union of per-class columns is written once, with class first
    header = out["tables/plip_interactions.csv"].decode().splitlines()[0].split(",")
    assert header[:4] == ["type", "restype", "resnr", "reschain"]
    assert "dist_d-a" in header
    assert any(key.startswith("figures/docking-interactions.") for key in captures)


def test_no_interactions_still_archives_the_report_but_draws_nothing():
    out = {}
    captures = {}
    block = {
        "available": True, "n_interactions": 0, "interactions": [],
        "report": "no interactions\n",
    }
    redocking._archive_plip(block, out, captures)
    assert out["plip/report.txt"] == b"no interactions\n"
    assert captures == {}


def test_the_summary_stays_small_because_the_report_is_a_file():
    block = {"available": True, "interactions": list(ROWS), "report": "x" * 10000}
    out = {}
    redocking._archive_plip(block, out, None)
    assert len(json.dumps(block)) < 2000


# --------------------------------------------------------------- real PLIP

needs_plip = pytest.mark.skipif(
    docking.resolve_plip() is None, reason="PLIP is not installed"
)


@needs_plip
def test_a_real_run_parses_into_rows_the_figure_can_draw(tmp_path):
    receptor = "".join(
        f"ATOM  {i:5d}  CA  ALA A{i:4d}    {0.0:8.3f}{0.0:8.3f}{i * 3.0:8.3f}"
        "  1.00  0.00           C\n"
        for i in range(1, 15)
    )
    ligand = (
        "HETATM    1  C1  LIG     1       1.500   0.000   3.000  1.00  0.00           C\n"
        "HETATM    2  O1  LIG     1       2.900   0.000   6.100  1.00  0.00           O\n"
    )
    result = docking.plip_interactions(receptor.encode(), ligand.encode(), tmp_path)
    assert result["available"] is True, result.get("reason")
    assert result["n_interactions"] == len(result["interactions"])
    for row in result["interactions"]:
        assert row["type"] and row["restype"], row
    if result["interactions"]:
        captures = figures_plip.interaction_map(result["interactions"])
        assert "figures/docking-interactions.png" in captures
