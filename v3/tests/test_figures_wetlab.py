"""Tests for the wet-lab paired figure.

The figure's guarantee is narrow and testable: it renders only an audited
result, and it never invents an interval it could not estimate.
"""

import base64

import pytest
from fastapi.testclient import TestClient

from v3 import figures_wetlab, store
from v3.api import app

META = {
    "layout": "paired_csv",
    "unit": "h",
    "reference": "A",
    "comparison": "B",
    "endpoint": "test endpoint",
    "source": "test fixture",
    "purpose": "method_reference",
}
HEADER = "sample_id,condition,replicate_id,value,unit\n"
VALID = "s1,A,1,0,h\ns1,A,2,2,h\ns1,B,1,2,h\ns2,A,1,1,h\ns2,B,1,4,h\n"
H = {"X-YCG-Action": "local"}

RESULT = {
    "rows": 5,
    "n_pairs": 2,
    "pair_means": [
        {"sample_id": "s1", "reference_mean": 1.0, "comparison_mean": 2.0, "difference": 1.0},
        {"sample_id": "s2", "reference_mean": 1.0, "comparison_mean": 4.0, "difference": 3.0},
    ],
    "mean_difference": 2.0,
    "ci95": [-10.7062047364, 14.7062047364],
    "unit": "h",
    "contrast": ["B", "A"],
}


# ----------------------------------------------------------------- renderer


def test_paired_figure_is_emitted_in_four_formats():
    emitted = figures_wetlab.paired_effect(RESULT)
    assert set(emitted) == {
        "figures/wetlab-paired-effect.svg",
        "figures/wetlab-paired-effect.pdf",
        "figures/wetlab-paired-effect.tiff",
        "figures/wetlab-paired-effect.png",
    }
    assert emitted["figures/wetlab-paired-effect.png"].startswith(b"\x89PNG")


def test_paired_figure_needs_at_least_two_pairs():
    with pytest.raises(ValueError):
        figures_wetlab.paired_effect({**RESULT, "pair_means": RESULT["pair_means"][:1]})


def test_paired_figure_rejects_an_incomplete_pair():
    broken = {
        **RESULT,
        "pair_means": [
            {"sample_id": "s1", "reference_mean": 1.0, "difference": 1.0},
            RESULT["pair_means"][1],
        ],
    }
    with pytest.raises(ValueError):
        figures_wetlab.paired_effect(broken)


def test_paired_figure_handles_an_unestimable_interval():
    """No between-sample variance means no interval — not a zero-width one."""
    flat = {
        **RESULT,
        "ci95": None,
        "pair_means": [
            {"sample_id": "s1", "reference_mean": 1.0, "comparison_mean": 2.0, "difference": 1.0},
            {"sample_id": "s2", "reference_mean": 3.0, "comparison_mean": 4.0, "difference": 1.0},
        ],
    }
    emitted = figures_wetlab.paired_effect(flat)
    svg = emitted["figures/wetlab-paired-effect.svg"]
    assert b"CI not estimable" in svg


def test_paired_figure_labels_both_conditions():
    svg = figures_wetlab.paired_effect(RESULT)["figures/wetlab-paired-effect.svg"]
    assert b"Paired means" in svg
    assert b"s1" in svg and b"s2" in svg


# ------------------------------------------------------------------ endpoint


def test_figure_requires_a_reviewed_record(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    client = TestClient(app, base_url="http://localhost")
    key = store.create("wetlab figure fixture", {})
    archive = tmp_path / "original.zip"
    archive.write_bytes(b"parent fixture")
    with store.db() as c:
        c.execute(
            "INSERT INTO tasks VALUES(?,?,?,?,?,?,?)",
            ("task", key, "{}", "complete", "fixture", store.now(), archive.name),
        )
    base = f"/api/projects/{key}/tasks/task/feedback"
    form = {**META, "csv_base64": base64.b64encode((HEADER + VALID).encode()).decode()}
    created = client.post(base, headers=H, json=form)
    assert created.status_code == 201
    path = base + "/" + created.json()["id"]

    # before review: refuse to draw
    assert client.get(path + "/figure").status_code == 409

    review = {"reviewer": "figure test", "interpretation": "Paired fixture."}
    assert client.post(path + "/review", headers=H, json=review).status_code == 200

    drawn = client.get(path + "/figure")
    assert drawn.status_code == 200
    assert drawn.headers["content-type"] == "image/png"
    assert drawn.content.startswith(b"\x89PNG")

    # a token from another project must not resolve
    assert client.get(path.replace(key, "unrelated") + "/figure").status_code == 404
