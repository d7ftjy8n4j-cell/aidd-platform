"""Live GEO checks: search, then a bounded download of a real series.

This file exists so the deterministic run can skip it. It talks to NCBI twice: an
E-Search/E-Summary pair (fast) and one series matrix download with ``max_rows`` set,
so the test does not pull 13 MB every time. The full download is exercised manually
and its numbers are recorded in ``docs/GATES.md`` and the changelog.
"""

import pytest

from v3 import omics, omics_geo


def test_a_real_search_finds_the_series_it_is_named_after():
    result = omics_geo.search("GSE10072[ACCN]", retmax=3)
    accessions = [item["gse"] for item in result["series"]]
    assert "GSE10072" in accessions, result


def test_a_real_download_parses_into_uploads_the_route_accepts():
    series = omics_geo.fetch("GSE10072", max_rows=200)
    assert series["gse"] == "GSE10072"
    assert series["n_samples"] > 0
    assert series["truncated"] is True, "max_rows 必须显式标记截断"
    assert series["source"]["url"].endswith("GSE10072_series_matrix.txt.gz")
    assert series["source"]["sha256"], "下载必须记摘要"

    candidates = omics_geo.group_candidates(series)
    labels = {candidate["label"] for candidate in candidates}
    # The lung adenocarcinoma series carries tumour and normal lung samples.
    assert any("Lung" in label for label in labels), labels

    rule = {"Lung Tumor": "tumor", "Normal Lung": "normal"}
    matrix_csv, groups_csv, report = omics_geo.to_uploads(series, rule)
    frame = omics.parse_matrix(matrix_csv)
    groups, _ = omics.parse_groups(groups_csv, list(frame.columns))
    assert set(groups.values()) == {"tumor", "normal"}
    assert report["group_sizes"]["tumor"] > 0 and report["group_sizes"]["normal"] > 0
    assert report["truncated"] is True


def test_an_unknown_accession_fails_with_the_endpoint_named():
    with pytest.raises(Exception) as exc:
        omics_geo.fetch("GSE999999")
    assert "GSE999999" in str(exc.value) or "ftp" in str(exc.value).lower()
