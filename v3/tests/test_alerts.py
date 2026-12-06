"""Structural alerts: hits are flagged, never presented as verdicts."""

import pytest

from v3 import alerts

#: A quinone: a classic PAINS pattern (redox cycling, aggregation).
QUINONE = "O=C1C=CC(=O)C=C1"
#: Phenol: no alert in either catalog.
PHENOL = "c1ccccc1O"


def test_both_catalogs_load_with_entries():
    loaded = alerts.available()
    assert set(loaded) == {"PAINS", "BRENK"}
    assert loaded["PAINS"] > 50
    assert loaded["BRENK"] > 50


def test_a_known_pains_structure_is_flagged():
    result = alerts.scan(QUINONE)
    assert result["parsed"] is True
    assert result["clean"] is False
    assert result["alert_count"] >= 1
    catalogs = {hit["catalog"] for hit in result["alerts"]}
    assert "PAINS" in catalogs
    assert all(hit["description"] for hit in result["alerts"])


def test_a_clean_structure_reports_clean_not_merely_empty():
    result = alerts.scan(PHENOL)
    assert result["parsed"] is True
    assert result["alert_count"] == 0
    assert result["clean"] is True
    assert result["problem"] is None


def test_an_unparsable_structure_is_not_reported_as_clean():
    result = alerts.scan("not-a-structure")
    assert result["parsed"] is False
    assert result["alert_count"] is None
    assert result["clean"] is None, "an unreadable structure is not a clean one"
    assert "无法解析" in result["problem"]


def test_an_empty_structure_is_refused_explicitly():
    for blank in ("", "   ", None):
        result = alerts.scan(blank)
        assert result["parsed"] is False
        assert result["alert_count"] is None
        assert result["problem"]


def test_the_summary_keeps_unparsed_apart_from_clean():
    results = [
        alerts.scan(QUINONE),
        alerts.scan(PHENOL),
        alerts.scan("not-a-structure"),
    ]
    summary = alerts.summarise(results)
    assert summary["structures"] == 3
    assert summary["scanned"] == 2
    assert summary["flagged"] == 1
    assert summary["clean"] == 1
    assert summary["unparsed"] == 1
    assert summary["hits_per_catalog"]["PAINS"] >= 1
    assert "不是结论" in summary["interpretation"]


def test_the_table_cell_says_which_catalog_fired():
    flagged = alerts.annotate(alerts.scan(QUINONE))
    assert "PAINS:" in flagged
    assert alerts.annotate(alerts.scan(PHENOL)) == ""
    assert alerts.annotate(alerts.scan("nope")) == "未筛查（结构无法解析）"


def test_an_unknown_catalog_is_refused():
    with pytest.raises(alerts.AlertError):
        alerts._catalog("TOX21")
