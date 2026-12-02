"""Graded replay comparison: float drift may degrade, everything else may not."""

import json

import pytest

from v3 import replay_compare as rc


def j(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()


def test_identical_bytes_is_the_strongest_verdict():
    payload = j({"a": 1.5, "b": [1, 2]})
    c = rc.compare("summary.json", payload, payload)
    assert c.verdict == rc.BYTE_IDENTICAL
    assert c.ok and c.max_relative_deviation == 0.0


def test_ulp_scale_float_drift_degrades_to_numeric_equivalence():
    left = j({"brier": 0.016142822162265015})
    right = j({"brier": 0.016142822162265036})
    assert left != right
    c = rc.compare("summary.json", left, right)
    assert c.verdict == rc.NUMERIC_EQUIVALENT
    assert c.ok
    assert c.max_relative_deviation == pytest.approx(1.3e-15, rel=0.5)
    assert c.float_fields == 1


def test_scientifically_meaningful_float_change_is_divergent():
    c = rc.compare("summary.json", j({"auc": 0.7228}), j({"auc": 0.7300}))
    assert c.verdict == rc.DIVERGENT
    assert not c.ok
    assert "容差" in c.reason


def test_integer_change_is_never_excused_as_float_drift():
    c = rc.compare("summary.json", j({"positives": 71}), j({"positives": 70}))
    assert c.verdict == rc.DIVERGENT
    assert "整数" in c.reason


def test_label_change_is_divergent():
    c = rc.compare("summary.json", j({"taxon": "9606"}), j({"taxon": "10090"}))
    assert c.verdict == rc.DIVERGENT
    assert "取值不同" in c.reason


def test_missing_key_is_divergent():
    c = rc.compare("summary.json", j({"a": 1, "b": 2}), j({"a": 1}))
    assert c.verdict == rc.DIVERGENT
    assert "键集合" in c.reason


def test_array_length_change_is_divergent():
    c = rc.compare("summary.json", j({"v": [1.0, 2.0]}), j({"v": [1.0]}))
    assert c.verdict == rc.DIVERGENT
    assert "长度" in c.reason


def test_type_change_is_divergent():
    c = rc.compare("summary.json", j({"a": "1"}), j({"a": 1}))
    assert c.verdict == rc.DIVERGENT


def test_nan_equals_nan():
    c = rc.compare("summary.json", j({"auc": float("nan")}), j({"auc": float("nan")}))
    # json emits NaN for both; identical bytes win before any float logic runs.
    assert c.verdict in (rc.BYTE_IDENTICAL, rc.NUMERIC_EQUIVALENT)


def test_csv_float_drift_is_numeric_equivalence():
    left = b"id,score\nA,0.873539156369807\nB,1\n"
    right = b"id,score\nA,0.8735391563698068\nB,1\n"
    c = rc.compare("tables/pred.csv", left, right)
    assert c.verdict == rc.NUMERIC_EQUIVALENT
    assert c.float_fields == 1


def test_csv_text_cell_change_is_divergent():
    c = rc.compare(
        "tables/pred.csv", b"gene,label\nEGFR,active\n", b"gene,label\nEGFR,inactive\n"
    )
    assert c.verdict == rc.DIVERGENT
    assert "单元格" in c.reason


def test_csv_row_count_change_is_divergent():
    c = rc.compare("tables/pred.csv", b"a\n1\n2\n", b"a\n1\n")
    assert c.verdict == rc.DIVERGENT
    assert "行数" in c.reason


def test_csv_header_change_is_divergent():
    c = rc.compare("tables/pred.csv", b"a,b\n1,2\n", b"a,c\n1,2\n")
    assert c.verdict == rc.DIVERGENT
    assert "表头" in c.reason


def test_binary_member_difference_is_divergent():
    c = rc.compare("models/tree.bin", b"\x00\x01", b"\x00\x02")
    assert c.verdict == rc.DIVERGENT
    assert "二进制" in c.reason


def test_text_report_change_is_divergent():
    # Markdown has no numeric structure, so any changed byte must fail.
    c = rc.compare("report.md", b"# \xe7\xbb\x93\xe6\x9e\x9c A", b"# \xe7\xbb\x93\xe6\x9e\x9c B")
    assert c.verdict == rc.DIVERGENT
    assert not c.ok


def test_undecodable_json_member_is_uncomparable_not_passing():
    c = rc.compare("summary.json", b"\xff\xfe", b"\xfd\xfc")
    assert c.verdict == rc.UNCOMPARABLE
    assert not c.ok


def test_malformed_json_member_is_uncomparable():
    c = rc.compare("summary.json", b"{not json", b"{still not json")
    assert c.verdict == rc.UNCOMPARABLE
    assert not c.ok


def test_tolerance_is_configurable_but_default_stays_tight():
    left, right = j({"x": 1.0}), j({"x": 1.0000001})
    assert not rc.compare("s.json", left, right).ok
    assert rc.compare("s.json", left, right, rel_tol=1e-5).ok


def test_comparison_serialises_for_audit():
    c = rc.compare("summary.json", j({"a": 1.0}), j({"a": 1.0}))
    payload = c.as_dict()
    assert set(payload) == {
        "verdict",
        "reason",
        "max_relative_deviation",
        "float_fields_compared",
    }
    assert json.dumps(payload)  # must stay JSON-serialisable for the report
