"""GEO fetch: parsing, and the one decision it refuses to make for you.

Two classes of test here. The parser and the grouping rules are checked against a
small hand-written series matrix, because a parser is only trustworthy if its
failure modes are pinned (wrong column count, ``null`` cells, unmatched samples).
The live test hits NCBI once and is marked ``network`` so a deterministic run can
exclude it.

The grouping tests are the important ones. GEO titles are free text, and inferring
which samples are tumour and which are normal would silently determine every
downstream statistic. So the contract is: report candidates, refuse to guess,
and make an unmatched sample an error that names the sample.
"""

import gzip

import pytest

from v3 import omics, omics_geo
from v3.dataservices import DataServiceError

MATRIX = "\n".join(
    [
        '!Series_title\t"Smoking and lung adenocarcinoma"',
        '!Series_geo_accession\t"GSE10072"',
        '!Series_platform_id\t"GPL96"',
        '!Series_pubmed_id\t"18297132"',
        '!Series_status\t"Public on Feb 20 2008"',
        '!Sample_title\t"Lung Tumor_A1"\t"Normal Lung_A1"\t"Lung Tumor_A2"\t"Normal Lung_A2"',
        '!Sample_geo_accession\t"GSM1"\t"GSM2"\t"GSM3"\t"GSM4"',
        '!Sample_source_name_ch1\t"lung"\t"lung"\t"lung"\t"lung"',
        '!Sample_characteristics_ch1\t"Gender: Male"\t"Gender: Female"\t"Gender: Male"\t"Gender: Female"',
        '!Sample_characteristics_ch1\t"Stage:IB"\t""\t"Stage:IIA"\t""',
        '"ID_REF"\t"GSM1"\t"GSM2"\t"GSM3"\t"GSM4"',
        '"1007_s_at"\t"10.1"\t"9.2"\t"null"\t"8.8"',
        '"1053_at"\t"7.4"\t"7.1"\t"7.9"\t"7.0"',
        '"117_at"\t"6.1"',
        '"121_at"\t"5.5"\t"5.6"\t"5.7"\t"5.8"',
        "",
    ]
)


def test_the_parser_reads_metadata_samples_and_probes():
    series = omics_geo.parse_series_matrix(MATRIX)
    assert series["schema"] == omics_geo.SCHEMA
    assert series["gse"] == "GSE10072"
    assert series["title"].startswith("Smoking")
    assert series["platform"] == "GPL96"
    assert series["pubmed"] == ["18297132"]
    assert series["n_samples"] == 4
    assert series["n_probes"] == 3, "列数不足的行应被跳过并计数"
    assert series["skipped_rows"] == 1
    assert [s["gsm"] for s in series["samples"]] == ["GSM1", "GSM2", "GSM3", "GSM4"]
    assert series["samples"][0]["title"] == "Lung Tumor_A1"
    assert series["samples"][0]["characteristics"]["Gender"] == "Male"
    assert series["samples"][1]["characteristics"]["Gender"] == "Female"


def test_a_payload_without_a_table_is_refused():
    with pytest.raises(omics_geo.GeoError, match="没有表达表格"):
        omics_geo.parse_series_matrix('!Series_title\t"only metadata"\n')


def test_the_matrix_url_follows_the_three_digit_bucketing():
    assert (
        omics_geo.matrix_url("GSE10072")
        == "https://ftp.ncbi.nlm.nih.gov/geo/series/GSE10nnn/GSE10072/matrix/GSE10072_series_matrix.txt.gz"
    )
    assert "/GSEnnn/GSE123/" in omics_geo.matrix_url("GSE123")
    assert "/GSE1nnn/GSE1234/" in omics_geo.matrix_url("GSE1234")
    with pytest.raises(omics_geo.GeoError):
        omics_geo.matrix_url("SRP000001")


# --------------------------------------------------------------- grouping


def test_candidates_are_reported_without_being_assigned():
    series = omics_geo.parse_series_matrix(MATRIX)
    candidates = omics_geo.group_candidates(series)
    assert {c["label"] for c in candidates} == {"Lung Tumor", "Normal Lung"}
    assert all(c["n_samples"] == 2 for c in candidates)


def test_without_a_rule_the_platform_refuses_to_guess():
    series = omics_geo.parse_series_matrix(MATRIX)
    with pytest.raises(omics_geo.GeoError) as exc:
        omics_geo.to_uploads(series, {})
    message = str(exc.value)
    assert "显式给出分组规则" in message
    assert "Lung Tumor(2)" in message and "Normal Lung(2)" in message


def test_an_explicit_rule_produces_uploads_the_omics_route_accepts():
    series = omics_geo.parse_series_matrix(MATRIX)
    rule = {"Lung Tumor": "tumor", "Normal Lung": "normal"}
    matrix_csv, groups_csv, report = omics_geo.to_uploads(series, rule)

    # the shape is exactly what the omics route parses
    frame = omics.parse_matrix(matrix_csv)
    groups, _batches = omics.parse_groups(groups_csv, list(frame.columns))
    assert list(frame.columns) == ["GSM1", "GSM2", "GSM3", "GSM4"]
    assert groups == {"GSM1": "tumor", "GSM2": "normal", "GSM3": "tumor", "GSM4": "normal"}
    assert report["group_sizes"] == {"normal": 2, "tumor": 2}
    assert report["n_samples_used"] == 4 and report["n_samples_dropped"] == 0
    # "null" becomes an empty cell, which the omics parser treats as incomplete
    assert "null" not in matrix_csv.decode()


def test_an_unmatched_sample_is_an_error_that_names_it():
    series = omics_geo.parse_series_matrix(MATRIX)
    with pytest.raises(omics_geo.GeoError) as exc:
        omics_geo.to_uploads(series, {"Lung Tumor": "tumor"})
    assert "GSM2" in str(exc.value) and "GSM4" in str(exc.value)
    assert "没有匹配任何分组规则" in str(exc.value)


def test_dropping_unmatched_samples_is_allowed_but_counted():
    """A sample outside every rule may be dropped — explicitly, and it is counted."""
    matrix_with_extra = MATRIX.replace(
        '!Sample_title\t"Lung Tumor_A1"\t"Normal Lung_A1"\t"Lung Tumor_A2"\t"Normal Lung_A2"',
        '!Sample_title\t"Lung Tumor_A1"\t"Normal Lung_A1"\t"Lung Tumor_A2"\t"Normal Lung_A2"\t"Unclassified_A9"',
    ).replace(
        '!Sample_geo_accession\t"GSM1"\t"GSM2"\t"GSM3"\t"GSM4"',
        '!Sample_geo_accession\t"GSM1"\t"GSM2"\t"GSM3"\t"GSM4"\t"GSM9"',
    ).replace(
        '!Sample_characteristics_ch1\t"Gender: Male"\t"Gender: Female"\t"Gender: Male"\t"Gender: Female"',
        '!Sample_characteristics_ch1\t"Gender: Male"\t"Gender: Female"\t"Gender: Male"\t"Gender: Female"\t"Gender: Male"',
    ).replace(
        '!Sample_characteristics_ch1\t"Stage:IB"\t""\t"Stage:IIA"\t""',
        '!Sample_characteristics_ch1\t"Stage:IB"\t""\t"Stage:IIA"\t""\t""',
    ).replace(
        '"ID_REF"\t"GSM1"\t"GSM2"\t"GSM3"\t"GSM4"',
        '"ID_REF"\t"GSM1"\t"GSM2"\t"GSM3"\t"GSM4"\t"GSM9"',
    ).replace(
        '"1007_s_at"\t"10.1"\t"9.2"\t"null"\t"8.8"',
        '"1007_s_at"\t"10.1"\t"9.2"\t"null"\t"8.8"\t"7.7"',
    ).replace(
        '"1053_at"\t"7.4"\t"7.1"\t"7.9"\t"7.0"',
        '"1053_at"\t"7.4"\t"7.1"\t"7.9"\t"7.0"\t"6.6"',
    ).replace(
        '"121_at"\t"5.5"\t"5.6"\t"5.7"\t"5.8"',
        '"121_at"\t"5.5"\t"5.6"\t"5.7"\t"5.8"\t"5.9"',
    )
    series = omics_geo.parse_series_matrix(matrix_with_extra)
    matrix_csv, groups_csv, report = omics_geo.to_uploads(
        series, {"Lung Tumor": "tumor", "Normal Lung": "normal"}, drop_unmatched=True
    )
    assert report["n_samples_dropped"] == 1
    assert report["n_samples_used"] == 4
    assert matrix_csv.decode().splitlines()[0] == "gene,GSM1,GSM2,GSM3,GSM4"
    assert "GSM9" not in groups_csv.decode()


def test_overlapping_rules_are_refused_as_ambiguous():
    series = omics_geo.parse_series_matrix(MATRIX)
    with pytest.raises(omics_geo.GeoError, match="同时匹配"):
        omics_geo.to_uploads(
            series, {"Lung": "lung", "Lung Tumor": "tumor", "Normal Lung": "normal"}
        )


def test_a_rule_that_leaves_one_group_is_refused():
    series = omics_geo.parse_series_matrix(MATRIX)
    with pytest.raises(omics_geo.GeoError, match="一组"):
        omics_geo.to_uploads(series, {"Lung Tumor": "tumor", "Normal Lung": "tumor"})


# ------------------------------------------------------------------ fetch


class _Doc:
    def __init__(self, raw, meta=None):
        self.raw = raw
        self.meta = meta or {"sha256": "b" * 64, "retrieved_utc": "2026-12-03T00:00:00Z"}


class _Client:
    def __init__(self, payload, *, fail=None):
        self.payload = payload
        self.fail = fail

    def get(self, url, params=None):
        if self.fail:
            raise DataServiceError(self.fail)
        return _Doc(gzip.compress(self.payload.encode()))


def test_fetch_records_where_the_bytes_came_from():
    series = omics_geo.fetch("GSE10072", client=_Client(MATRIX))
    assert series["source"]["url"].endswith("GSE10072_series_matrix.txt.gz")
    assert series["source"]["sha256"] == "b" * 64
    assert series["truncated"] is False


def test_fetch_can_preview_and_says_it_truncated():
    series = omics_geo.fetch("GSE10072", client=_Client(MATRIX), max_rows=1)
    assert series["n_probes"] == 1
    assert series["truncated"] is True, "截断必须显式记录，不能被当成完整 series"


def test_a_failed_fetch_reports_the_endpoint():
    with pytest.raises(DataServiceError) as exc:
        omics_geo.fetch("GSE10072", client=_Client("", fail="HTTP 503"))
    assert "HTTP 503" in str(exc.value)


def test_an_empty_search_is_not_an_error_but_a_zero_count():
    class _Empty:
        def get(self, url, params=None):
            import json

            return _Doc(json.dumps({"esearchresult": {"idlist": [], "count": "0"}}).encode())

    assert omics_geo.search("no such series", client=_Empty())["n_found"] == 0


# ------------------------------------------------------------------ over HTTP


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from v3 import store
    from v3.api import app

    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    series = omics_geo.parse_series_matrix(MATRIX)
    series["source"] = {"url": "https://example.invalid/x", "sha256": "c" * 64,
                        "retrieved_utc": "2026-12-03T00:00:00Z", "cache": "miss"}
    series["truncated"] = False
    monkeypatch.setattr(omics_geo, "fetch", lambda gse, **kw: series)
    monkeypatch.setattr(
        omics_geo,
        "search",
        lambda term, **kw: {
            "term": term,
            "n_found": 1,
            "series": [{"gse": "GSE10072", "title": "fixture", "n_samples": 4,
                        "platform": "GPL96", "pubmed": ["18297132"], "taxon": "human",
                        "summary": ""}],
        },
    )
    return TestClient(app, base_url="http://localhost"), store


def test_the_search_endpoint_returns_summaries(api):
    client, _store = api
    response = client.get("/api/geo/search", params={"q": "lung adenocarcinoma"})
    assert response.status_code == 200
    assert response.json()["series"][0]["gse"] == "GSE10072"


def test_the_search_endpoint_rejects_a_tiny_query(api):
    client, _store = api
    assert client.get("/api/geo/search", params={"q": "lu"}).status_code == 422


def test_the_series_endpoint_reports_candidates_not_groups(api):
    client, _store = api
    body = client.get("/api/geo/series/GSE10072").json()
    labels = {c["label"] for c in body["candidates"]}
    assert labels == {"Lung Tumor", "Normal Lung"}
    assert body["n_samples"] == 4


def test_the_import_endpoint_stores_both_uploads(api):
    client, store = api
    headers = {"X-YCG-Action": "local"}
    key = client.post(
        "/api/projects",
        headers=headers,
        json={"question": "GEO 导入测试", "method": "manual",
              "manual_plan": {"route": "omics", "rationale": "组学"}},
    ).json()["id"]
    response = client.post(
        f"/api/projects/{key}/geo",
        headers=headers,
        json={"gse": "GSE10072",
              "group_rule": {"Lung Tumor": "tumor", "Normal Lung": "normal"}},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["n_samples"] == 4
    assert body["report"]["group_sizes"] == {"normal": 2, "tumor": 2}
    matrices = store.uploads(key, "expression")
    groups = store.uploads(key, "samples")
    assert len(matrices) == 1 and len(groups) == 1
    assert matrices[0][0].startswith(b"gene,")
    assert groups[0][0].startswith(b"sample,group")


def test_the_import_endpoint_refuses_missing_groups(api):
    client, _store = api
    headers = {"X-YCG-Action": "local"}
    key = client.post(
        "/api/projects",
        headers=headers,
        json={"question": "GEO 导入测试", "method": "manual",
              "manual_plan": {"route": "omics", "rationale": "组学"}},
    ).json()["id"]
    response = client.post(
        f"/api/projects/{key}/geo",
        headers=headers,
        json={"gse": "GSE10072", "group_rule": {}},
    )
    assert response.status_code == 422
    assert "显式给出分组规则" in response.json()["detail"]
