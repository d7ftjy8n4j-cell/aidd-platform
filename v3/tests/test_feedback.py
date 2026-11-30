import base64
from hashlib import sha256

from fastapi.testclient import TestClient
import pytest

from v3 import store
from v3.api import app
from v3.feedback import measure, replay

META = {"layout": "paired_csv", "unit": "h", "reference": "A", "comparison": "B",
        "endpoint": "test endpoint", "source": "test fixture", "purpose": "method_reference"}
HEADER = "sample_id,condition,replicate_id,value,unit\n"
VALID = "s1,A,1,0,h\ns1,A,2,2,h\ns1,B,1,2,h\ns2,A,1,1,h\ns2,B,1,4,h\n"
H = {"X-YCG-Action": "local"}


def test_collapse_technical_repeats_before_paired_contrast():
    x = measure((HEADER + VALID).encode(), META)
    assert (x["n_pairs"], x["rows"], x["mean_difference"]) == (2, 5, 2)
    assert x["ci95"] == pytest.approx([-10.7062047364, 14.7062047364])


@pytest.mark.parametrize("rows", [VALID.replace("s2,B", "s3,B"), VALID.replace("s1,A,2", "s1,A,1"),
                                  VALID.replace("4,h", "4,min"), VALID.replace("4,h", "NaN,h"),
                                  VALID.replace("s2,B", "s2,C"), VALID.replace("4,h", ",h")])
def test_refuse_invalid_design(rows):
    with pytest.raises(ValueError):
        measure((HEADER + rows).encode(), META)


def test_public_reference_review_and_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("YCG_WORKSPACE", str(tmp_path))
    client = TestClient(app, base_url="http://localhost")
    key = store.create("paired pipeline fixture", {})
    archive = tmp_path / "original.zip"
    archive.write_bytes(b"parent fixture")
    with store.db() as c:
        c.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?)",
                  ("task", key, "{}", "complete", "fixture", store.now(), archive.name))
    base = f"/api/projects/{key}/tasks/task/feedback"
    raw = client.get("/api/feedback-examples/sleep.csv").content
    form = {**META, "layout":"r_sleep", "reference":"1", "comparison":"2",
            "csv_base64":base64.b64encode(raw).decode()}
    def post(url, payload):
        return client.post(url, headers=H, json=payload)
    assert post(base.replace(key, "unrelated"), form).status_code == 404
    assert post(base, {**form, "purpose":"project_experiment"}).status_code == 422
    res = post(base, form)
    assert res.status_code == 201
    record = res.json()
    assert post(base, form).json() == record
    assert len(client.get(base).json()) == 1
    path = base + "/" + record["id"]
    draft = client.get(path + "/evidence").json()
    assert draft["result"] is None and draft["preview"]["n_pairs"] == 10
    with pytest.raises(ValueError):
        replay(draft)
    review = {"reviewer":"pipeline test", "interpretation":"Public method reference only."}
    archive.write_bytes(b"changed parent")
    assert post(path + "/review", review).status_code == 409
    archive.write_bytes(b"parent fixture")
    r = post(path + "/review", review)
    assert r.status_code == 200 and post(path + "/review", review).json() == r.json()
    assert post(path + "/review", {**review, "reviewer":"other"}).status_code == 409
    assert client.get(path.replace(key, "unrelated") + "/evidence").status_code == 404
    doc = client.get(path + "/evidence").json()
    assert doc["csv_sha256"] == sha256(raw).hexdigest()
    stats = replay(doc)
    assert stats["rows"] == 20 and stats["mean_difference"] == pytest.approx(1.58)
    assert stats["ci95"] == pytest.approx([0.7001142, 2.4598858], abs=1e-6)
    doc["result"]["rows"] += 1
    with pytest.raises(ValueError):
        replay(doc)
