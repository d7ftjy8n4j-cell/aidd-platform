"""Uploading a paper: text only, decoded and length-checked at the boundary."""

import base64

import pytest
from fastapi.testclient import TestClient

from v3.api import app

HEADERS = {"X-YCG-Action": "local"}
PLAN = {"route": "literature", "rationale": "上传文献建索引", "hypotheses": [],
        "discrimination": ""}
TEXT = (
    "EGFR 抑制剂耐药机制包括 T790M 突变。\n\n"
    "C797S 突变去除共价锚点，MET 扩增构成旁路激活，两者均需重新活检确认。"
)


@pytest.fixture(scope="module")
def client():
    with TestClient(app, base_url="http://localhost") as client:
        yield client


@pytest.fixture(scope="module")
def project(client):
    response = client.post(
        "/api/projects",
        headers=HEADERS,
        json={"question": "检索 EGFR 耐药文献并索引上传综述", "method": "manual",
              "manual_plan": PLAN},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_utf8_text_is_accepted_and_content_addressed(client, project):
    payload = base64.b64encode(TEXT.encode("utf-8")).decode()
    response = client.post(
        f"/api/projects/{project}/paper-files", headers=HEADERS,
        json={"name": "review.txt", "content_base64": payload},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["kind"] == "paper"
    assert len(body["sha256"]) == 64
    assert body["chars"] == len(TEXT)


def test_pdf_without_a_usable_text_layer_is_refused_with_a_reason(client, project):
    """A PDF is routed to the PDF backend, never decoded as UTF-8."""
    payload = base64.b64encode(b"%PDF-1.7 binary junk \xff\xfe").decode()
    response = client.post(
        f"/api/projects/{project}/paper-files", headers=HEADERS,
        json={"name": "paper.pdf", "content_base64": payload},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    # missing backend, encrypted, or unparsable — all three name the PDF path
    assert "PDF" in detail


def test_non_pdf_binary_is_refused_as_not_text(client, project):
    payload = base64.b64encode(b"\x00\x01\x02\xff\xfe").decode()
    response = client.post(
        f"/api/projects/{project}/paper-files", headers=HEADERS,
        json={"name": "blob.bin", "content_base64": payload},
    )
    assert response.status_code == 422
    assert "UTF-8" in response.json()["detail"]


def test_short_text_is_refused(client, project):
    payload = base64.b64encode("太短".encode("utf-8")).decode()
    response = client.post(
        f"/api/projects/{project}/paper-files", headers=HEADERS,
        json={"name": "tiny.txt", "content_base64": payload},
    )
    assert response.status_code == 422
