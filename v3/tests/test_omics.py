"""Omics-Lab: the analysis must be appropriate to the data, and honest.

The central rule these tests protect: a count matrix must not receive a
t-test. The platform refuses that analysis and says why. The second rule:
nothing is dropped silently — every filter is counted and reported.
"""

import io

import numpy as np
import pandas as pd
import pytest

from v3 import omics


def matrix_csv(rows, samples=None):
    """Build the expression matrix; the sample count follows the rows."""
    if samples is None:
        n = len(rows[0]) - 1
        samples = tuple(f"s{i + 1}" for i in range(n))
    buf = io.StringIO()
    buf.write("gene," + ",".join(samples) + "\n")
    for row in rows:
        buf.write(",".join(str(v) for v in row) + "\n")
    return buf.getvalue().encode("utf-8")


def groups_csv(assignments):
    buf = io.StringIO()
    buf.write("sample,group,batch\n")
    for sample, group, batch in assignments:
        buf.write(f"{sample},{group},{batch}\n")
    return buf.getvalue().encode("utf-8")


LOG_ROWS = [
    ("G1", 5.0, 5.2, 4.9, 5.1, 9.0, 9.3, 8.8, 9.1),
    ("G2", 3.0, 3.1, 2.9, 3.0, 3.2, 3.1, 3.0, 3.3),
    ("G3", 7.0, 7.2, 6.8, 7.1, 2.0, 2.1, 1.9, 2.2),
    ("G4", 4.0, 4.1, 3.9, 4.0, 4.2, 4.0, 4.1, 4.3),
    ("G5", 6.0, 6.1, 5.9, 6.0, 6.2, 6.1, 5.9, 6.3),
    ("G6", 1.0, 1.1, 0.9, 1.0, 1.2, 1.1, 0.9, 1.3),
]

GROUPS = [
    ("s1", "control", "b1"), ("s2", "control", "b1"),
    ("s3", "control", "b2"), ("s4", "control", "b2"),
    ("s5", "treated", "b1"), ("s6", "treated", "b1"),
    ("s7", "treated", "b2"), ("s8", "treated", "b2"),
]


# ------------------------------------------------------------------ parsing


def test_parse_matrix_reads_features_and_samples():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    assert frame.shape == (6, 8)
    assert list(frame.index) == [r[0] for r in LOG_ROWS]
    assert list(frame.columns) == ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"]


def test_parse_matrix_accepts_tab_separated_data():
    raw = b"gene\ts1\ts2\nG1\t1.0\t2.0\nG2\t3.0\t4.0\n"
    frame = omics.parse_matrix(raw)
    assert frame.shape == (2, 2)


def test_parse_matrix_rejects_a_duplicate_feature():
    raw = matrix_csv([("G1", 1.0, 2.0, 3.0, 4.0), ("G1", 5.0, 6.0, 7.0, 8.0)])
    with pytest.raises(omics.OmicsError):
        omics.parse_matrix(raw)


def test_parse_matrix_rejects_ragged_rows():
    raw = b"gene,s1,s2\nG1,1.0\n"
    with pytest.raises(omics.OmicsError):
        omics.parse_matrix(raw)


def test_parse_matrix_rejects_an_empty_file():
    with pytest.raises(omics.OmicsError):
        omics.parse_matrix(b"   \n")


def test_parse_groups_reads_groups_and_batches():
    samples = [f"s{i}" for i in range(1, 9)]
    groups, batches = omics.parse_groups(groups_csv(GROUPS), samples)
    assert groups["s1"] == "control"
    assert batches["s1"] == "b1"


def test_parse_groups_rejects_a_missing_sample():
    with pytest.raises(omics.OmicsError):
        omics.parse_groups(groups_csv(GROUPS), ["s1"])


def test_parse_groups_rejects_an_unknown_sample():
    with pytest.raises(omics.OmicsError):
        omics.parse_groups(groups_csv(GROUPS), ["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9"])


def test_parse_groups_rejects_a_missing_column():
    with pytest.raises(omics.OmicsError):
        omics.parse_groups(b"sample,group2\ns1,a\n", ["s1"])


# -------------------------------------------------------------- data type


def test_detect_data_type_recognises_counts():
    frame = omics.parse_matrix(matrix_csv([("G1", 10, 12, 11, 9)]))
    assert omics.detect_data_type(frame) == "counts"


def test_detect_data_type_recognises_log_scale():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    assert omics.detect_data_type(frame) == "log"


def test_detect_data_type_refuses_negative_values():
    frame = omics.parse_matrix(matrix_csv([("G1", -1.0, 2.0, 3.0, 4.0)]))
    with pytest.raises(omics.OmicsError):
        omics.detect_data_type(frame)


# ---------------------------------------------------------------------- QC


def test_quality_control_reports_instead_of_cleaning():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    qc = omics.quality_control(frame, groups)
    assert qc["n_features"] == 6
    assert qc["n_samples"] == 8
    assert qc["groups"] == {"control": 4, "treated": 4}
    assert "只报告不删除" in qc["note"]


def test_quality_control_flags_a_sample_with_abnormal_total_signal():
    # High in one sample only, so that sample's total signal stands out.
    rows = list(LOG_ROWS) + [("G9", 900.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)]
    frame = omics.parse_matrix(matrix_csv(rows))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    qc = omics.quality_control(frame, groups)
    assert qc["sample_outliers"], "the extreme sample must be flagged"
    assert qc["sample_outliers"][0]["sample"] in set(frame.columns)


def test_quality_control_reports_small_groups():
    rows = LOG_ROWS[:1]
    frame = omics.parse_matrix(matrix_csv(rows))
    groups = {"s1": "control", "s2": "control", "s3": "treated", "s4": "treated"}
    qc = omics.quality_control(frame, groups)
    # Two samples per group is below the rule's threshold of three.
    assert sorted(qc["small_groups"]) == ["control", "treated"]


def test_quality_control_counts_low_information_genes():
    rows = LOG_ROWS + [("FLAT", 5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0, 5.0)]
    frame = omics.parse_matrix(matrix_csv(rows))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    qc = omics.quality_control(frame, groups)
    assert qc["features_dropped_low_variance"] >= 1


# -------------------------------------------------------------- normalise


def test_counts_are_normalised_by_cpm_and_log2():
    frame = omics.parse_matrix(matrix_csv([("G1", 10, 20, 30, 40)]))
    out = omics.normalise(frame, "counts")
    expected = np.log2(np.array([10, 20, 30, 40]) / 100 * 1e6 + 1)
    assert np.allclose(out.to_numpy()[0], expected)


def test_log_scale_is_centred_per_gene():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    out = omics.normalise(frame, "log")
    assert np.allclose(np.nanmedian(out.to_numpy(), axis=1), 0.0, atol=1e-9)


# --------------------------------------------------------------------- PCA


def test_pca_projects_every_sample():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    normalised = omics.normalise(frame, "log")
    result = omics.pca(normalised)
    assert len(result["coordinates"]) == 8
    assert len(result["explained_variance_ratio"]) == 2
    assert 0 < result["explained_variance_ratio"][0] <= 1


def test_pca_needs_enough_samples():
    frame = omics.parse_matrix(matrix_csv([("G1", 1.0, 2.0), ("G2", 3.0, 4.0)]))
    normalised = omics.normalise(frame, "log")
    with pytest.raises(omics.OmicsError):
        omics.pca(normalised)


# ----------------------------------------------------------- differential


def test_differential_finds_the_strong_genes():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    normalised = omics.normalise(frame, "log")
    table = omics.differential(normalised, groups, "log")
    assert set(table["feature"]) == {"G1", "G2", "G3", "G4", "G5", "G6"}
    significant = set(table[table["significant"]]["feature"])
    assert "G1" in significant, "the strongly changed gene must be found"
    assert "G2" not in significant, "the unchanged gene must not be called"
    assert "q_value" in table.columns


def test_differential_refuses_a_count_matrix():
    """The rule that matters: no t-test on counts."""
    frame = omics.parse_matrix(
        matrix_csv([("G1", 10, 12, 11, 9), ("G2", 20, 22, 21, 19),
                    ("G3", 30, 32, 31, 29), ("G4", 40, 42, 41, 39)])
    )
    groups = {"s1": "control", "s2": "control", "s3": "treated", "s4": "treated"}
    with pytest.raises(omics.OmicsError) as exc:
        omics.differential(frame, groups, "counts")
    assert "负二项" in str(exc.value)


def test_differential_refuses_more_than_two_groups():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups = {c: ["a", "a", "a", "a", "b", "b", "c", "c"][i] for i, c in enumerate(frame.columns)}
    with pytest.raises(omics.OmicsError):
        omics.differential(frame, groups, "log")


def test_differential_needs_two_samples_per_group():
    # One sample per group is below the rule's minimum of two.
    frame = omics.parse_matrix(
        matrix_csv([("G1", 1.0, 2.0), ("G2", 2.0, 3.0)])
    )
    groups = {"s1": "control", "s2": "treated"}
    with pytest.raises(omics.OmicsError):
        omics.differential(frame, groups, "log")


def test_q_values_are_never_below_the_p_values():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    normalised = omics.normalise(frame, "log")
    table = omics.differential(normalised, groups, "log")
    assert (table["q_value"] >= table["p_value"] - 1e-12).all()


# ----------------------------------------------------------------- cross


def test_cross_with_targets_reports_the_overlap():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    normalised = omics.normalise(frame, "log")
    table = omics.differential(normalised, groups, "log")
    cross = omics.cross_with_targets(table, ["G1", "IL6", "TNF"])
    assert cross["n_targets"] == 3
    assert cross["n_overlapping_genes"] == 1
    assert cross["overlapping_genes"] == ["G1"]
    assert cross["n_significant_overlapping"] == 1
    assert "不说明该基因是靶点" in cross["note"]


def test_cross_without_targets_says_so():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    normalised = omics.normalise(frame, "log")
    table = omics.differential(normalised, groups, "log")
    cross = omics.cross_with_targets(table, [])
    assert cross["n_targets"] == 0
    assert "无法交叉" in cross["note"]


def test_cross_is_case_insensitive():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    normalised = omics.normalise(frame, "log")
    table = omics.differential(normalised, groups, "log")
    cross = omics.cross_with_targets(table, ["g1"])
    assert cross["overlapping_genes"] == ["G1"]


# ---------------------------------------------------------------- figures


def test_volcano_and_heatmap_render():
    frame = omics.parse_matrix(matrix_csv(LOG_ROWS))
    groups, _ = omics.parse_groups(groups_csv(GROUPS), list(frame.columns))
    normalised = omics.normalise(frame, "log")
    table = omics.differential(normalised, groups, "log")
    volcano = omics.volcano(table)
    assert volcano is not None
    heat = omics.heatmap(table)
    assert heat is not None
