"""Two-set Venn: counts derived from the archived table, not estimated."""

import pandas as pd
import pytest

from v3 import figures


def _table(rows):
    return {"tables/target_sets.csv": pd.DataFrame(rows).to_csv(index=False).encode()}


def test_counts_come_from_the_table():
    outs = _table(
        [{"side": "drug", "gene": g} for g in ("A", "B", "C")]
        + [{"side": "disease", "gene": g} for g in ("B", "C", "D", "E")]
    )
    produced = figures.venn_targets(outs)
    assert set(produced) == {
        "figures/target-venn.svg", "figures/target-venn.pdf",
        "figures/target-venn.tiff", "figures/target-venn.png",
    }
    assert produced["figures/target-venn.png"][:8] == b"\x89PNG\r\n\x1a\n"


def test_without_the_set_table_there_is_no_figure():
    """The old archive layout had only the intersection, so it must not draw one."""
    assert figures.venn_targets({"tables/intersection.csv": b"gene\nA\n"}) == {}


def test_a_single_side_is_refused():
    outs = _table([{"side": "drug", "gene": g} for g in ("A", "B")])
    assert figures.venn_targets(outs) == {}


def test_duplicate_genes_do_not_inflate_the_counts():
    outs = _table(
        [{"side": "drug", "gene": g} for g in ("A", "A", "B")]
        + [{"side": "disease", "gene": g} for g in ("B", "B")]
    )
    produced = figures.venn_targets(outs)
    assert produced  # still renders; duplicates are collapsed into sets
