"""Tests for route-level offline packs.

The claim under test: a pack built from one archived run contains exactly what
that run read — no more, and never less. "Never less" is the important half: an
incomplete pack verifies fine and then fails offline, hours later, in front of
someone who cannot fix it.
"""

import base64
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from v3 import offline_pack as pack

CACHE_SCHEMA = pack.CACHE_SCHEMA


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _write_cache(root: Path, entries):
    cache = root / "http-cache"
    cache.mkdir(parents=True, exist_ok=True)
    for name, payload, url in entries:
        body = {
            "schema": CACHE_SCHEMA,
            "meta": {
                "url": url,
                "params": {},
                "sha256": _sha(payload),
                "retrieved_utc": "2026-12-01T00:00:00+00:00",
                "fetched_epoch": 1764547200.0,
                "source": "cached",
                "version": None,
            },
            "payload_b64": base64.b64encode(payload).decode("ascii"),
        }
        (cache / f"{name}.json").write_text(json.dumps(body), encoding="utf-8")
    return cache


def _write_archive(path: Path, used, review=None):
    index = {
        name: {"sha256": _sha(payload), "url": url} for name, payload, url in used
    }
    with ZipFile(path, "w") as z:
        z.writestr("source-index.json", json.dumps(index))
        z.writestr(
            "review.json",
            json.dumps(review or {"route": "target", "task_id": "task-1"}),
        )
    return path


ENTRIES = [
    ("alpha", b'{"a": 1}', "https://example.test/alpha.json"),
    ("beta", b'{"b": 2}', "https://example.test/beta.json"),
    ("gamma", b'{"c": 3}', "https://example.test/gamma.json"),
]


# --------------------------------------------------------------- route scope


def test_route_scope_reads_the_archive_not_a_url_table(tmp_path):
    archive = _write_archive(tmp_path / "run.zip", ENTRIES[:2])
    scope = pack.route_scope(archive)
    assert scope["route"] == "target"
    assert scope["task_id"] == "task-1"
    assert scope["archive"] == "run.zip"
    assert scope["keys"] == {_sha(payload) for _, payload, _ in ENTRIES[:2]}
    assert scope["urls"] == sorted(url for _, _, url in ENTRIES[:2])


def test_route_scope_needs_the_review_member(tmp_path):
    path = tmp_path / "broken.zip"
    with ZipFile(path, "w") as z:
        z.writestr("source-index.json", json.dumps({"a": {"sha256": "0" * 64}}))
    with pytest.raises(pack.PackError):
        pack.route_scope(path)


def test_route_scope_rejects_an_empty_index(tmp_path):
    path = tmp_path / "empty.zip"
    with ZipFile(path, "w") as z:
        z.writestr("source-index.json", json.dumps({}))
        z.writestr("review.json", json.dumps({"route": "target"}))
    with pytest.raises(pack.PackError):
        pack.route_scope(path)


# ------------------------------------------------------------------- export


def test_route_pack_contains_only_what_the_run_read(tmp_path):
    _write_cache(tmp_path, ENTRIES)
    archive = _write_archive(tmp_path / "run.zip", ENTRIES[:2])
    target = tmp_path / "route-pack"
    manifest = pack.export_route(target, archive, client_root=tmp_path)

    assert len(manifest["entries"]) == 2
    assert manifest["scope"]["route"] == "target"
    assert manifest["scope"]["task_id"] == "task-1"
    assert "keys" not in manifest["scope"], "摘要集合不应写进清单"

    kept = {entry["key"] for entry in manifest["entries"]}
    assert kept == {"alpha", "beta"}
    assert not (target / "blobs" / _sha(ENTRIES[2][1])).exists()

    summary = pack.verify(target)
    assert summary["entries"] == 2
    assert summary["urls"] == sorted(url for _, _, url in ENTRIES[:2])


def test_route_pack_installs_only_its_own_entries(tmp_path):
    _write_cache(tmp_path, ENTRIES)
    archive = _write_archive(tmp_path / "run.zip", ENTRIES[1:])
    target = tmp_path / "route-pack"
    pack.export_route(target, archive, client_root=tmp_path)

    fresh = tmp_path / "fresh"
    result = pack.install(target, client_root=fresh)
    assert result["installed"] == 2
    installed = sorted(p.name for p in (fresh / "http-cache").glob("*.json"))
    assert installed == ["beta.json", "gamma.json"]


def test_incomplete_coverage_fails_and_names_the_gap(tmp_path):
    _write_cache(tmp_path, ENTRIES[:2])  # gamma missing from the cache
    archive = _write_archive(tmp_path / "run.zip", ENTRIES)
    with pytest.raises(pack.PackError) as excinfo:
        pack.export_route(tmp_path / "route-pack", archive, client_root=tmp_path)
    message = str(excinfo.value)
    assert "缺少" in message
    assert "example.test" in message


def test_full_export_still_covers_everything(tmp_path):
    _write_cache(tmp_path, ENTRIES)
    manifest = pack.export(tmp_path / "full-pack", client_root=tmp_path)
    assert len(manifest["entries"]) == 3
    assert "scope" not in manifest


def test_route_pack_still_detects_a_tampered_blob(tmp_path):
    _write_cache(tmp_path, ENTRIES)
    archive = _write_archive(tmp_path / "run.zip", ENTRIES[:2])
    target = tmp_path / "route-pack"
    manifest = pack.export_route(target, archive, client_root=tmp_path)

    victim = target / "blobs" / manifest["entries"][0]["sha256"]
    victim.write_bytes(b"tampered")
    with pytest.raises(pack.PackError):
        pack.verify(target)
