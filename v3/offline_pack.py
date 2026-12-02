"""Offline data packs: ship the upstream bytes a route needs, with their digests.

Why this exists: `YCG_OFFLINE=1` is honest — it refuses to fetch and refuses to
substitute — but it also means a fresh run fails unless the local HTTP cache
already holds every document. A reviewer on another machine therefore cannot
re-run a route offline, only replay an existing archive.

A pack fixes exactly that and nothing more:

* ``export`` copies the cache entries (raw payloads, content-addressed) plus a
  manifest of url / params / digest / retrieval time into one directory;
* ``install`` verifies every digest and writes the entries back into a workspace
  cache, so ``YCG_OFFLINE=1`` finds them;
* ``verify`` re-checks a pack without installing it.

The manifest keeps the retrieval timestamps from upstream, so an installed pack
reports how old each document is instead of pretending it was fetched today.
"""

import argparse
import base64
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "ycg-offline-pack/1"
CACHE_SCHEMA = "ycg.http-cache.v1"


class PackError(ValueError):
    """Raised when a pack is malformed, tampered with, or claims the impossible."""


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cache_root(client_root):
    from v3 import dataservices

    root = Path(client_root) if client_root else dataservices.default_root()
    return root / "http-cache"


def export(pack_dir, client_root=None):
    """Write every cached document under ``pack_dir`` with a verified manifest."""
    cache = _cache_root(client_root)
    if not cache.is_dir():
        raise PackError(f"缓存目录不存在：{cache}")
    pack = Path(pack_dir)
    blobs = pack / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    entries = []
    for path in sorted(cache.glob("*.json")):
        try:
            body = json.loads(path.read_bytes().decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise PackError(f"缓存文件不是有效 JSON：{path.name}（{exc}）") from exc
        if body.get("schema") != CACHE_SCHEMA:
            raise PackError(f"缓存文件 schema 不符：{path.name}")
        try:
            raw = base64.b64decode(body["payload_b64"], validate=True)
        except (KeyError, ValueError) as exc:
            raise PackError(f"缓存负载不是有效 base64：{path.name}") from exc
        meta = body.get("meta") or {}
        digest = _sha(raw)
        if meta.get("sha256") and meta["sha256"] != digest:
            raise PackError(
                f"缓存声明的摘要与实际负载不一致：{path.name}"
                "（缓存可能被改动过，导出会把这个矛盾传下去）"
            )
        (blobs / digest).write_bytes(raw)
        entries.append({
            "key": path.stem,
            "url": meta.get("url"),
            "params": meta.get("params") or {},
            "sha256": digest,
            "bytes": len(raw),
            "source": meta.get("source"),
            "retrieved_utc": meta.get("retrieved_utc"),
            "fetched_epoch": meta.get("fetched_epoch"),
            "version": meta.get("version"),
        })
    if not entries:
        raise PackError(f"缓存目录为空，无法导出：{cache}")
    manifest = {
        "schema": SCHEMA,
        "created_utc": _utc(),
        "entries": entries,
        "note": (
            "负载按内容寻址保存；安装时会逐个校验 SHA-256。"
            "retrieved_utc 是原始抓取时间，安装后仍按该时间报告数据年龄。"
        ),
    }
    (pack / "pack.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return manifest


def _manifest(pack_dir):
    path = Path(pack_dir) / "pack.json"
    if not path.is_file():
        raise PackError(f"离线包缺少 pack.json：{pack_dir}")
    try:
        manifest = json.loads(path.read_bytes().decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise PackError(f"pack.json 不是有效 JSON：{exc}") from exc
    if manifest.get("schema") != SCHEMA:
        raise PackError(f"离线包 schema 不符：{manifest.get('schema')!r}")
    if not manifest.get("entries"):
        raise PackError("离线包没有任何条目")
    for entry in manifest["entries"]:
        if not entry.get("key") or not entry.get("sha256"):
            raise PackError("离线包条目缺少 key 或 sha256")
    return manifest


def verify(pack_dir):
    """Check every blob against the manifest; return a summary, never "probably fine"."""
    pack = Path(pack_dir)
    manifest = _manifest(pack)
    checked = []
    for entry in manifest["entries"]:
        blob = pack / "blobs" / entry["sha256"]
        if not blob.is_file():
            raise PackError(f"缺少负载文件：{entry['sha256']}（{entry.get('url')}）")
        raw = blob.read_bytes()
        if _sha(raw) != entry["sha256"]:
            raise PackError(f"负载摘要不符：{entry['sha256']}（{entry.get('url')}）")
        if "bytes" in entry and len(raw) != entry["bytes"]:
            raise PackError(f"负载长度不符：{entry['sha256']}")
        checked.append(entry["key"])
    return {
        "schema": SCHEMA,
        "entries": len(checked),
        "bytes": sum(
            (pack / "blobs" / entry["sha256"]).stat().st_size
            for entry in manifest["entries"]
        ),
        "created_utc": manifest.get("created_utc"),
        "urls": sorted({entry.get("url") for entry in manifest["entries"]}),
    }


def install(pack_dir, client_root=None):
    """Install a verified pack into a workspace cache; returns what was written."""
    pack = Path(pack_dir)
    summary = verify(pack)
    cache = _cache_root(client_root)
    cache.mkdir(parents=True, exist_ok=True)
    written = []
    for entry in _manifest(pack)["entries"]:
        raw = (pack / "blobs" / entry["sha256"]).read_bytes()
        body = {
            "schema": CACHE_SCHEMA,
            "meta": {
                "url": entry.get("url"),
                "params": entry.get("params") or {},
                "retrieved_utc": entry.get("retrieved_utc"),
                "fetched_epoch": entry.get("fetched_epoch"),
                "sha256": entry["sha256"],
                "bytes": len(raw),
                "source": entry.get("source"),
                "version": entry.get("version"),
                "installed_from_pack_utc": _utc(),
            },
            "payload_b64": base64.b64encode(raw).decode("ascii"),
        }
        target = cache / (entry["key"] + ".json")
        temporary = target.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(body, ensure_ascii=False, sort_keys=True), encoding="utf-8"
        )
        temporary.replace(target)
        written.append(entry["key"])
    return {**summary, "installed": len(written), "cache": str(cache)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线数据包：导出 / 校验 / 安装")
    sub = parser.add_subparsers(dest="command", required=True)
    p_export = sub.add_parser("export", help="把当前缓存导出为离线包")
    p_export.add_argument("pack", type=Path)
    p_export.add_argument("--root", default=None, help="工作区根（默认 v3/local）")
    p_verify = sub.add_parser("verify", help="校验离线包摘要")
    p_verify.add_argument("pack", type=Path)
    p_install = sub.add_parser("install", help="把离线包安装进工作区缓存")
    p_install.add_argument("pack", type=Path)
    p_install.add_argument("--root", default=None, help="工作区根（默认 v3/local）")
    args = parser.parse_args(argv)

    try:
        if args.command == "export":
            result = export(args.pack, args.root)
            print(json.dumps({"entries": len(result["entries"]), "pack": str(args.pack)},
                             ensure_ascii=False))
        elif args.command == "verify":
            print(json.dumps(verify(args.pack), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(install(args.pack, args.root), ensure_ascii=False, indent=2))
    except PackError as exc:
        print(f"离线包错误：{exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
