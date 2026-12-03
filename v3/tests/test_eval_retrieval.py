"""The retrieval benchmark: structure, determinism, and what it is allowed to say.

The benchmark exists so that "BM25 + LSA fusion" is a measured claim rather than an
adjective. Two things therefore have to be tested: that a run is reproducible, and
that the fixture still discriminates — a benchmark where everything scores 1.0
measures nothing.
"""

import pytest

from v3 import eval_retrieval as ev


def test_the_report_has_the_shape_the_markdown_relies_on():
    report = ev.evaluate(k=5)
    assert report["schema"] == ev.SCHEMA
    assert report["n_queries"] == len(ev.QUERIES)
    assert report["n_documents"] == len(ev.CORPUS)
    for mode in ev.MODES:
        for family in ("verbatim", "paraphrase", "all"):
            row = report["summary"][f"{mode}:{family}"]
            assert row["n"] > 0
            for metric in ("recall@1", "recall@3", "recall@5", "mrr"):
                assert 0.0 <= row[metric] <= 1.0, (mode, family, metric)


def test_every_query_points_at_a_passage_that_exists():
    names = {name for name, _ in ev.CORPUS}
    for _query, expected, family in ev.QUERIES:
        assert expected in names, expected
        assert family in {"verbatim", "paraphrase"}


def test_a_run_is_reproducible():
    first = ev.evaluate(k=5)
    second = ev.evaluate(k=5)
    assert first == second, "同一语料同一查询必须给出同一排名"


def test_the_fixture_still_discriminates():
    """A benchmark on which everything succeeds measures nothing."""
    report = ev.evaluate(k=5)
    assert report["diagnosis"]["misses"], "语料已无难度：所有查询都被检回"
    assert report["diagnosis"]["top1_identical"] <= report["n_queries"]


def test_the_paraphrase_family_actually_differs_from_the_verbatim_family():
    """The two families must not be the same query set wearing different labels."""
    verbatim = {q for q, _e, f in ev.QUERIES if f == "verbatim"}
    paraphrase = {q for q, _e, f in ev.QUERIES if f == "paraphrase"}
    assert verbatim and paraphrase
    assert not (verbatim & paraphrase)


def test_the_markdown_states_the_limits_of_the_measurement():
    markdown = ev.as_markdown(ev.evaluate(k=5))
    assert "构念" in markdown or "constructed" in markdown
    assert "not_a_claim_about" not in markdown, "字段名不应泄进正文"
    assert "上界" in markdown, "必须写明这是干净问题上的上界"
    assert "## 诊断" in markdown


def test_a_miss_is_penalised_rather_than_dropped():
    """A query that never comes back must lower MRR, not vanish from the average."""
    report = ev.evaluate(k=5)
    misses = [q for q in report["queries"] if q["modes"]["lexical"]["rank"] is None]
    if not misses:
        pytest.skip("本语料没有漏检用例")
    for row in misses:
        assert row["modes"]["lexical"]["reciprocal_rank"] == 0.0
    counted = report["summary"]["lexical:all"]["n"]
    assert counted == len(ev.QUERIES), "漏检项仍应计入分母"
