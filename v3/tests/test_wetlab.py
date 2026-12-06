"""Extended wet-lab analysis: multi-group, dose-response, effect sizes.

The checks that matter here are the ones about honesty:

* an outlier is flagged, never deleted;
* a replicate count is what the file says;
* the fitted dose-response reproduces a curve that was generated from a known
  4PL, so the fit can be checked against ground truth rather than against a
  picture.
"""

import csv
import io
import math

import numpy as np
import pytest

from v3 import wetlab

META = {"unit": "fold", "endpoint": "viability"}


def long_csv(rows):
    """Build the long table text from (sample, condition, dose, value, rep)."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(wetlab.FIELDS)
    for sample, condition, dose, value, replicate, batch in rows:
        writer.writerow([sample, condition, dose, value, META["unit"], replicate, batch])
    return buf.getvalue().encode("utf-8")


def analyse(rows, **meta):
    return wetlab.analyse(long_csv(rows), {**META, **meta})


# ------------------------------------------------------------------ 4PL fit


def test_four_pl_shape():
    y = wetlab.four_pl(np.array([1.0, 10.0, 100.0]), 0.0, 100.0, 10.0, 1.0)
    assert y.shape == (3,)
    assert wetlab.four_pl(np.array([1e-9]), 0.0, 100.0, 10.0, 1.0)[0] > 99.0
    assert wetlab.four_pl(np.array([1e12]), 0.0, 100.0, 10.0, 1.0)[0] < 1.0


def test_fit_recovers_known_parameters():
    """Ground truth first: generate from a known 4PL, then fit it back."""
    truth = dict(bottom=5.0, top=95.0, ec50=3.7, hill=1.8)
    doses = np.array([0.01, 0.1, 0.5, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0])
    values = wetlab.four_pl(doses, **truth)
    fit = wetlab.fit_dose_response(doses, values)
    assert fit is not None
    assert fit["ec50"] == pytest.approx(truth["ec50"], rel=1e-3)
    assert fit["top"] == pytest.approx(truth["top"], rel=1e-3)
    assert fit["bottom"] == pytest.approx(truth["bottom"], abs=0.5)
    assert fit["hill"] == pytest.approx(truth["hill"], rel=1e-2)
    assert fit["r_squared"] > 0.999


def test_fit_refuses_a_series_with_too_few_doses():
    assert wetlab.fit_dose_response([1.0, 10.0], [5.0, 50.0]) is None


def test_fit_refuses_non_positive_doses():
    assert wetlab.fit_dose_response([0.0, 1.0, 10.0, 100.0], [1.0, 2.0, 3.0, 4.0]) is None


def test_fit_refuses_non_finite_results():
    assert wetlab.fit_dose_response([1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0]) is None


def test_the_ec50_interval_brackets_the_truth_it_was_generated_from():
    """Noise around a known curve: the interval must contain the real EC50."""
    truth = dict(bottom=5.0, top=95.0, ec50=3.7, hill=1.8)
    doses = np.array([0.01, 0.1, 0.5, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0])
    clean = wetlab.four_pl(doses, **truth)
    rng = np.random.default_rng(3)
    values = clean + rng.normal(0.0, 2.0, len(doses))

    fit = wetlab.fit_dose_response(doses, values)
    assert fit is not None
    interval = fit["ec50_ci95"]
    assert interval is not None, fit["bootstrap"]
    low, high = interval
    assert low < fit["ec50"] < high
    assert low <= truth["ec50"] <= high
    assert fit["bootstrap"]["successful"] > fit["bootstrap"]["requested"] // 2
    assert fit["bootstrap"]["method"].startswith("nonparametric bootstrap")


def test_the_ec50_interval_is_reproducible():
    doses = np.array([0.01, 0.1, 1.0, 3.0, 10.0, 100.0, 1000.0])
    values = wetlab.four_pl(doses, 5.0, 95.0, 3.7, 1.8)
    first = wetlab.fit_dose_response(doses, values)
    second = wetlab.fit_dose_response(doses, values)
    assert first["ec50_ci95"] == second["ec50_ci95"]
    assert first["bootstrap"] == second["bootstrap"]


@pytest.mark.parametrize(
    "doses, values, needle",
    [
        ([1.0, 10.0], [5.0, 50.0], "至少需要 4 个"),
        ([1.0, 1.0, 1.0, 1.0], [5.0, 6.0, 7.0, 8.0], "不同浓度"),
        ([0.0, 1.0, 10.0, 100.0], [5.0, 6.0, 7.0, 8.0], "非正浓度"),
        ([1.0, 2.0, 3.0, 4.0], [5.0, 5.0, 5.0, 5.0], "不可辨识"),
    ],
)
def test_every_refusal_carries_its_reason(doses, values, needle):
    """A None fit without a reason is unreadable to a reviewer."""
    assert wetlab.fit_dose_response(doses, values) is None
    assert needle in wetlab.explain_dose_failure(doses, values)


def test_the_analysis_archives_the_points_it_fitted_alongside_the_curve():
    doses = [0.1, 1.0, 10.0, 100.0, 1000.0]
    truth = dict(bottom=0.0, top=100.0, ec50=10.0, hill=2.0)
    rows = []
    for condition in ("vehicle", "drug"):
        for index, dose in enumerate(doses):
            value = wetlab.four_pl(np.array([dose]), **truth)[0]
            if condition == "vehicle":
                value = 100.0
            rows.append((f"s{index}", condition, dose, float(value), "r1", ""))
    summary = analyse(rows)
    assert set(summary["dose_response"]) >= {"drug"}
    points = [p for p in summary["dose_curve"] if p["condition"] == "drug"]
    assert [p["dose"] for p in points] == pytest.approx(doses)
    assert all(p["n"] == 1 for p in points)
    # vehicle is flat: the fit cannot identify a curve, and says why
    assert "vehicle" in summary["dose_response_failures"]
    assert "不可辨识" in summary["dose_response_failures"]["vehicle"]


# --------------------------------------------------------------- effect size


def test_hedges_g_matches_a_known_case():
    """Hedges' g for two groups with known means and variances."""
    a = [1.0, 2.0, 3.0, 4.0]
    b = [4.0, 5.0, 6.0, 7.0]
    result = wetlab.hedges_g(a, b)
    # Cohen's d is 3/sqrt(1.6667) = 2.3238; Hedges' J = 1-3/(4*6-1) = 0.8696
    # corrects the small-sample bias downwards.
    assert result["hedges_g"] == pytest.approx(2.0207, abs=1e-3)
    assert result["hedges_g"] < 2.3238, "Hedges' correction must shrink Cohen's d"
    assert result["n_a"] == 4 and result["n_b"] == 4


def test_hedges_g_needs_two_replicates():
    with pytest.raises(wetlab.WetLabError):
        wetlab.hedges_g([1.0], [2.0, 3.0])


def test_hedges_g_reports_zero_variance_explicitly():
    result = wetlab.hedges_g([1.0, 1.0], [2.0, 2.0])
    assert result["hedges_g"] == 0.0
    assert "无定义" in result["note"]


def test_hedges_g_interval_brackets_the_point_estimate():
    result = wetlab.hedges_g([1.0, 2.0, 3.0, 4.0, 5.0], [4.0, 5.0, 6.0, 7.0, 8.0])
    low, high = result["ci95"]
    assert low < result["hedges_g"] < high


def test_bootstrap_is_deterministic():
    a = [1.0, 2.0, 3.0]
    b = [4.0, 5.0, 6.0]
    assert wetlab.bootstrap_effect(a, b) == wetlab.bootstrap_effect(a, b)


def test_small_effect_flag():
    # The two groups differ by 0.01 against a within-group spread of ~1.
    result = wetlab.hedges_g([1.0, 2.0, 3.0], [1.01, 2.01, 3.01])
    assert abs(result["hedges_g"]) < 0.2
    assert result["small_effect"] is True


# ------------------------------------------------------------------ BH


def test_benjamini_hochberg_matches_a_known_table():
    q = wetlab.benjamini_hochberg([0.01, 0.02, 0.03, 0.04, 0.05])
    assert q[0] == pytest.approx(0.05)
    assert q[1] == pytest.approx(0.05)
    assert q[-1] == pytest.approx(0.05)


def test_benjamini_hochberg_is_monotone():
    # Input p-values: 0.5, 0.001, 0.9, 0.02 -> the adjusted values must follow
    # the same order as the p-values they correct.
    q = wetlab.benjamini_hochberg([0.5, 0.001, 0.9, 0.02])
    assert all(0 <= v <= 1 for v in q)
    assert q[1] < q[3] < q[0] < q[2]


def test_benjamini_hochberg_handles_an_empty_list():
    assert wetlab.benjamini_hochberg([]) == []


# ------------------------------------------------------------------ parsing


def test_parse_rejects_a_wrong_header():
    with pytest.raises(wetlab.WetLabError):
        wetlab.parse_long(b"a,b,c\n1,2,3\n", META)


def test_parse_rejects_a_unit_mismatch():
    raw = long_csv([("s1", "treat", "", "1.0", "r1", "b1")]).replace(b"fold", b"nM")
    with pytest.raises(wetlab.WetLabError):
        wetlab.parse_long(raw, META)


def test_parse_rejects_a_duplicate_identifier():
    rows = [("s1", "treat", "", "1.0", "r1", "b1"), ("s1", "treat", "", "2.0", "r1", "b1")]
    with pytest.raises(wetlab.WetLabError):
        wetlab.parse_long(long_csv(rows), META)


def test_parse_rejects_a_non_finite_value():
    raw = long_csv([("s1", "treat", "", "nan", "r1", "b1")])
    with pytest.raises(wetlab.WetLabError):
        wetlab.parse_long(raw, META)


def test_parse_rejects_a_non_positive_dose():
    raw = long_csv([("s1", "treat", "-1", "1.0", "r1", "b1")])
    with pytest.raises(wetlab.WetLabError):
        wetlab.parse_long(raw, META)


# ---------------------------------------------------------------- analysis


def _two_group_rows():
    rows = []
    for i in range(4):
        rows.append((f"c{i}", "control", "", f"{10 + i * 0.1}", "r1", "b1"))
        rows.append((f"c{i}", "control", "", f"{10.2 + i * 0.1}", "r2", "b1"))
        rows.append((f"t{i}", "treated", "", f"{5 + i * 0.1}", "r1", "b1"))
        rows.append((f"t{i}", "treated", "", f"{5.2 + i * 0.1}", "r2", "b1"))
    return rows


def test_two_group_analysis_reports_the_contrast():
    summary = analyse(_two_group_rows())
    assert summary["n_conditions"] == 2
    assert len(summary["comparisons"]) == 1
    comparison = summary["comparisons"][0]
    assert comparison["a"] == "control" and comparison["b"] == "treated"
    assert comparison["difference"] < 0
    assert comparison["p_value"] < 0.05
    assert comparison["q_value"] is not None
    assert comparison["significant_after_bh"] is True
    assert comparison["hedges_g"] < 0


def test_analysis_needs_two_conditions():
    rows = [("s1", "only", "", "1.0", "r1", "b1"), ("s2", "only", "", "2.0", "r1", "b1")]
    with pytest.raises(wetlab.WetLabError):
        analyse(rows)


def test_analysis_rejects_an_empty_file():
    with pytest.raises(wetlab.WetLabError):
        analyse([])


def test_replicate_count_is_what_the_file_says():
    rows = [
        ("s1", "control", "", "10", "r1", "b1"),
        ("s2", "control", "", "12", "r1", "b1"),
        ("t1", "treated", "", "5", "r1", "b1"),
        ("t2", "treated", "", "5.5", "r1", "b1"),
    ]
    summary = analyse(rows)
    assert summary["comparisons"][0]["n_a"] == 2
    assert summary["comparisons"][0]["n_b"] == 2


def test_multi_group_analysis_compares_every_pair():
    rows = []
    for condition, base in (("a", 10.0), ("b", 7.0), ("c", 4.0)):
        for i in range(3):
            rows.append((f"{condition}{i}", condition, "", f"{base}", "r1", "b1"))
            rows.append((f"{condition}{i}", condition, "", f"{base + 0.1}", "r2", "b1"))
    summary = analyse(rows)
    assert summary["n_conditions"] == 3
    assert len(summary["comparisons"]) == 3
    pairs = {(c["a"], c["b"]) for c in summary["comparisons"]}
    assert pairs == {("a", "b"), ("a", "c"), ("b", "c")}


def test_bh_is_applied_across_the_comparisons():
    rows = []
    for condition, base in (("a", 10.0), ("b", 7.0), ("c", 4.0)):
        for i in range(3):
            rows.append((f"{condition}{i}", condition, "", f"{base}", "r1", "b1"))
            rows.append((f"{condition}{i}", condition, "", f"{base + 0.1}", "r2", "b1"))
    summary = analyse(rows)
    for comparison in summary["comparisons"]:
        assert comparison["q_value"] >= comparison["p_value"] - 1e-12


def test_dose_response_is_fitted_when_a_condition_has_doses():
    rows = []
    truth = dict(bottom=0.0, top=100.0, ec50=5.0, hill=1.0)
    doses = [0.1, 0.5, 1.0, 3.0, 10.0, 30.0, 100.0, 300.0]
    for dose in doses:
        value = wetlab.four_pl(np.array([dose]), **truth)[0]
        rows.append((f"d{dose}", "treated", dose, f"{value:.6f}", "r1", "b1"))
        rows.append((f"c{dose}", "control", "", "50", "r1", "b1"))
        rows.append((f"c{dose}", "control", "", "50.1", "r2", "b1"))
    summary = analyse(rows)
    assert "treated" in summary["dose_response"]
    fit = summary["dose_response"]["treated"]
    assert fit["ec50"] == pytest.approx(truth["ec50"], rel=1e-2)
    assert fit["top"] == pytest.approx(truth["top"], rel=1e-2)


# --------------------------------------------------------------- outliers


def test_outliers_are_flagged_and_never_removed():
    rows = _two_group_rows()
    rows.append(("wild", "treated", "", "9999", "r1", "b1"))
    summary = analyse(rows)
    assert summary["outliers_removed"] == 0
    assert summary["outliers_flagged"], "the extreme row must be flagged"
    flagged = summary["outliers_flagged"][0]
    assert flagged["condition"] == "treated"
    assert flagged["value"] == 9999
    # The analysis with and without the flagged row is both present.
    assert "comparisons_excluding_flagged" in summary
    assert len(summary["comparisons_excluding_flagged"]) == 1


def test_a_clean_dataset_flags_nothing():
    summary = analyse(_two_group_rows())
    assert summary["outliers_flagged"] == []
    assert "comparisons_excluding_flagged" not in summary


def test_outlier_rule_is_stated():
    summary = analyse(_two_group_rows())
    assert "只标记不删除" in summary["note"]
    assert summary["outliers_removed"] == 0


def test_analysis_never_reports_a_non_finite_number():
    rows = _two_group_rows()
    summary = analyse(rows)
    import json

    json.dumps(summary, allow_nan=False)
