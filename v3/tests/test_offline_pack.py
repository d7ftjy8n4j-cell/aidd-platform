"""Offline packs: ship real bytes, verify digests, and refuse tampered packs."""

import base64
import hashlib
import json

import pytest

from v3 import dataservices, offline_pack


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _seed_cache(root, url="https://example.invalid/doc.json", params=None, raw=b'{"ok":1}',
                age_s=0, declared_sha=None):
    cache = root / "http-cache"
    cache.mkdir(parents=True, exist_ok=True)
    key = dataservices._key(url, params)
    body = {
        "schema": dataservices.CACHE_SCHEMA,
        "meta": {
            "url": url,
            "params": params or {},
            "retrieved_utc": "2026-01-01T00:00:00+00:00",
            "fetched_epoch": 1767225600 - age_s,
            "sha256": declared_sha or _sha(raw),
            "bytes": len(raw),
            "source": "fixture",
            "version": "v1",
        },
        "payload_b64": base64.b64encode(raw).decode("ascii"),
    }
    (cache / (key + ".json")).write_text(json.dumps(body), encoding="utf-8")
    return key


def test_export_then_verify_roundtrip(tmp_path):
    root = tmp_path / "workspace"
    key = _seed_cache(root)
    pack = tmp_path / "pack"
    manifest = offline_pack.export(pack, root)
    assert len(manifest["entries"]) == 1
    assert manifest["entries"][0]["key"] == key
    summary = offline_pack.verify(pack)
    assert summary["entries"] == 1
    assert summary["urls"] == ["https://example.invalid/doc.json"]


def test_export_refuses_a_cache_whose_digest_does_not_match(tmp_path):
    root = tmp_path / "workspace"
    _seed_cache(root, declared_sha="0" * 64)
    with pytest.raises(offline_pack.PackError, match="摘要"):
        offline_pack.export(tmp_path / "pack", root)


def test_export_refuses_an_empty_cache(tmp_path):
    root = tmp_path / "workspace"
    (root / "http-cache").mkdir(parents=True)
    with pytest.raises(offline_pack.PackError, match="为空"):
        offline_pack.export(tmp_path / "pack", root)


def test_verify_detects_a_tampered_blob(tmp_path):
    root = tmp_path / "workspace"
    _seed_cache(root)
    pack = tmp_path / "pack"
    offline_pack.export(pack, root)
    blob = next((pack / "blobs").iterdir())
    blob.write_bytes(b"tampered")
    with pytest.raises(offline_pack.PackError):
        offline_pack.verify(pack)


def test_verify_detects_a_missing_blob(tmp_path):
    root = tmp_path / "workspace"
    _seed_cache(root)
    pack = tmp_path / "pack"
    offline_pack.export(pack, root)
    next((pack / "blobs").iterdir()).unlink()
    with pytest.raises(offline_pack.PackError, match="缺少负载"):
        offline_pack.verify(pack)


def test_install_writes_a_cache_that_offline_reads(tmp_path):
    source_root = tmp_path / "source"
    _seed_cache(source_root, raw=b'{"target":"CHEMBL203"}')
    pack = tmp_path / "pack"
    offline_pack.export(pack, source_root)

    target_root = tmp_path / "target"
    result = offline_pack.install(pack, target_root)
    assert result["installed"] == 1

    client = dataservices.Client(root=target_root, offline=True)
    document = client.get("https://example.invalid/doc.json")
    assert document.raw == b'{"target":"CHEMBL203"}'
    assert document.meta["cache"] == "hit"


def test_offline_uses_a_stale_copy_and_says_so(tmp_path):
    """A present, digest-verified copy must not expire just because it is old."""
    root = tmp_path / "workspace"
    _seed_cache(root, age_s=10 * 24 * 3600)  # ten days old
    client = dataservices.Client(root=root, offline=True)
    document = client.get("https://example.invalid/doc.json")
    assert document.raw == b'{"ok":1}'
    assert document.meta["freshness"] == "stale"
    assert document.meta["cache_age_s"] >= 10 * 24 * 3600 - 5


def test_online_refetches_when_the_copy_is_stale(tmp_path):
    """TTL still applies online: freshness is a policy for live fetching only."""
    root = tmp_path / "workspace"
    _seed_cache(root, age_s=10 * 24 * 3600)
    calls = []

    def transport(url, params, timeout):
        calls.append(url)
        return b'{"fresh":1}', {"etag": "v2"}

    client = dataservices.Client(root=root, transport=transport, offline=False)
    document = client.get("https://example.invalid/doc.json")
    assert calls == ["https://example.invalid/doc.json"]
    assert document.meta["cache"] == "miss"
    assert document.raw == b'{"fresh":1}'


def test_offline_without_any_copy_still_refuses(tmp_path):
    client = dataservices.Client(root=tmp_path / "empty", offline=True)
    with pytest.raises(dataservices.DataServiceError, match="缺少缓存"):
        client.get("https://example.invalid/missing.json")
