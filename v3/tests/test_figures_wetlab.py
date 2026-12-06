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

    # the dose panel is a different picture, and this record has no dose series
    assert client.get(path + "/figure?kind=dose").status_code == 422
    assert client.get(path + "/figure?kind=bogus").status_code == 422


# ------------------------------------------------------- dose-response panel

DOSE_RESULT = {
    "unit": "fold",
    "dose_curve": [
        {"condition": "drug", "dose": 0.1, "mean": 4.0, "n": 1},
        {"condition": "drug", "dose": 1.0, "mean": 13.9, "n": 1},
        {"condition": "drug", "dose": 10.0, "mean": 50.0, "n": 1},
        {"condition": "drug", "dose": 100.0, "mean": 86.1, "n": 1},
        {"condition": "drug", "dose": 1000.0, "mean": 96.1, "n": 1},
    ],
    "dose_response": {
        "drug": {
            "bottom": 0.0, "top": 100.0, "ec50": 10.0, "hill": 2.0,
            "ec50_ci95": [7.5, 13.4], "r_squared": 0.999,
            "dose_range": [0.1, 1000.0], "n_points": 5,
            "bootstrap": {"method": "x", "requested": 200, "successful": 190, "seed": 7},
        }
    },
    "dose_response_failures": {"vehicle": "各浓度响应完全一致，曲线不可辨识"},
}


def test_dose_figure_is_emitted_in_four_formats():
    emitted = figures_wetlab.dose_response(DOSE_RESULT)
    assert set(emitted) == {
        "figures/wetlab-dose-response.svg",
        "figures/wetlab-dose-response.pdf",
        "figures/wetlab-dose-response.tiff",
        "figures/wetlab-dose-response.png",
    }
    assert emitted["figures/wetlab-dose-response.png"].startswith(b"\x89PNG")


def test_dose_figure_labels_the_interval_and_the_failure():
    svg = figures_wetlab.dose_response(DOSE_RESULT)["figures/wetlab-dose-response.svg"]
    # Labels are ASCII: this environment's matplotlib has no CJK font, so a
    # Chinese label would come out as empty boxes.
    assert b"EC50=10" in svg
    assert b"7.5" in svg and b"13.4" in svg
    assert b"not fitted" in svg and b"vehicle" in svg


def test_dose_figure_says_so_when_there_is_no_interval():
    without = {
        **DOSE_RESULT,
        "dose_response": {
            "drug": {**DOSE_RESULT["dose_response"]["drug"], "ec50_ci95": None}
        },
    }
    svg = figures_wetlab.dose_response(without)["figures/wetlab-dose-response.svg"]
    assert b"no interval" in svg


def test_dose_figure_refuses_a_result_without_a_series():
    with pytest.raises(ValueError, match="没有剂量序列"):
        figures_wetlab.dose_response({"dose_curve": []})
