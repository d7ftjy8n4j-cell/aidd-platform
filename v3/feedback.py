"""Reviewed two-condition, paired measurements and offline feedback replay."""
import base64
import binascii
import csv
from collections import defaultdict
from hashlib import sha256, file_digest
from io import StringIO
import json
import math
from pathlib import Path
from statistics import mean, stdev
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from scipy.stats import t

from v3 import store

router = APIRouter(prefix="/api/projects/{key}/tasks/{task}/feedback")
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
MAX_BYTES = 256 * 1024


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Label
    endpoint: Label
    unit: Label
    reference: Label
    comparison: Label
    purpose: Literal["method_reference", "project_experiment"] = "method_reference"
    layout: Literal["paired_csv", "r_sleep", "long_csv"] = "paired_csv"
    #: The kind of wet-lab endpoint the data describe. Recorded so the
    #: analysis says what was measured, not just what the numbers are.
    assay: Literal[
        "cell_viability", "enzyme_activity", "qpcr", "western_blot",
        "elisa", "binding", "other",
    ] = "other"
    csv_base64: str = Field(min_length=4, max_length=4 * ((MAX_BYTES + 2) // 3))


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer: Label
    interpretation: Label


def decode(value):
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("CSV 编码无效") from exc
    if len(raw) > MAX_BYTES:
        raise ValueError("CSV 上限为 256 KiB")
    return raw


def measure(raw, meta):
    ref, comp = meta["reference"], meta["comparison"]
    if ref == comp:
        raise ValueError("两个条件名称必须不同")
    public = meta["layout"] == "r_sleep"
    if public and (meta["purpose"], meta["unit"], ref, comp) != ("method_reference", "h", "1", "2"):
        raise ValueError("R sleep 只用于方法核验，单位 h，条件为 1 和 2")
    if public and sha256(raw).hexdigest() != "5563ff4da6cf477df91551d9455f905dd0090cd82948fca985eda8a5440e548f":
        raise ValueError("R sleep 方法核验须使用随附的原始数据文件")
    fields = (["rownames", "extra", "group", "ID"] if public else
              ["sample_id", "condition", "replicate_id", "value", "unit"])
    reader = csv.DictReader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames != fields:
        raise ValueError("CSV 表头应为 " + ",".join(fields))
    samples = defaultdict(dict)
    rows = 0
    for line, record in enumerate(reader, start=2):
        rows += 1
        if None in record or any(v is None or not v.strip() for v in record.values()):
            raise ValueError(f"第 {line} 行字段数错误或含缺失值")
        if public:
            subject, condition, replicate, val = (record[k].strip() for k in ("ID", "group", "rownames", "extra"))
        else:
            subject, condition, replicate, val, unit = (record[k].strip() for k in fields)
            if unit != meta["unit"]:
                raise ValueError(f"第 {line} 行单位与声明不一致")
        if condition not in (ref, comp):
            raise ValueError(f"第 {line} 行条件与声明不一致")
        if replicate in samples[subject, condition] or (public and samples[subject, condition]):
            raise ValueError(f"第 {line} 行重复标识冲突")
        v = float(val)
        if not math.isfinite(v):
            raise ValueError(f"第 {line} 行含非有限数值")
        samples[subject, condition][replicate] = v
    ids = sorted({subject for subject, _ in samples})
    if len(ids) < 2 or any((subject, group) not in samples for subject in ids for group in (ref, comp)):
        raise ValueError("至少需要两个完整配对的独立样本，每个样本须有两个条件")
    pairs = []
    for subject in ids:
        a = mean(samples[subject, ref].values())
        b = mean(samples[subject, comp].values())
        if not math.isfinite(b - a):
            raise ValueError("差值超出数字范围")
        pairs.append({"sample_id": subject, "reference_mean": a, "comparison_mean": b, "difference": b - a})
    delta = [pair["difference"] for pair in pairs]
    center = mean(delta)
    sd = stdev(delta)
    # With no observable between-pair variance, report the effect only.
    interval = None
    if sd > 0:
        margin = float(t.ppf(0.975, len(ids) - 1)) * sd / math.sqrt(len(ids))
        interval = [center - margin, center + margin]
    result = {"rows": rows, "n_pairs": len(ids), "pair_means": pairs, "mean_difference": center,
              "ci95": interval, "unit": meta["unit"], "contrast": [comp, ref]}
    json.dumps(result, allow_nan=False)
    return result


def checked_measure(raw, meta):
    try:
        if meta.get("layout") == "long_csv":
            from v3 import wetlab

            try:
                return wetlab.analyse(raw, meta)
            except wetlab.WetLabError as exc:
                raise ValueError(str(exc)) from exc
        return measure(raw, meta)
    except (UnicodeError, csv.Error, ArithmeticError, ValueError) as exc:
        raise ValueError(f"数据校验失败：{exc}") from exc


def parent_digest(c, key, task):
    row = c.execute("SELECT archive FROM tasks WHERE project=? AND id=? AND status='complete'", (key, task)).fetchone()
    if row is None or not row["archive"]:
        raise HTTPException(404, "找不到当前项目已完成的科研任务")
    try:
        with (store.home() / row["archive"]).open("rb") as src:
            return file_digest(src, "sha256").hexdigest()
    except FileNotFoundError as exc:
        raise HTTPException(409, "父任务科研包缺失") from exc


@router.post("", status_code=201)
def ingest(key: str, task: str, form: Form):
    meta = form.model_dump(exclude={"csv_base64"})
    try:
        raw = decode(form.csv_base64)
        preview = checked_measure(raw, meta)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    metadata = json.dumps(meta, ensure_ascii=False, sort_keys=True)
    with store.db() as c:
        parent = parent_digest(c, key, task)
        digest = sha256(raw).hexdigest()
        token = sha256(json.dumps([key, task, parent, metadata, digest]).encode()).hexdigest()
        c.execute("INSERT OR IGNORE INTO feedback(id,task,parent_sha,metadata,raw,raw_sha,created) VALUES(?,?,?,?,?,?,?)",
                  (token, task, parent, metadata, raw, digest, store.now()))
    if meta.get("layout") == "long_csv":
        return {"id": token, "csv_sha256": digest, "rows": preview["n_rows"],
                "n_conditions": preview["n_conditions"],
                "n_comparisons": len(preview["comparisons"]),
                "outliers_flagged": len(preview["outliers_flagged"])}
    return {"id": token, "csv_sha256": digest, "n_pairs": preview["n_pairs"], "rows": preview["rows"]}


def lookup(c, key, task, token):
    row = c.execute("SELECT f.* FROM feedback f JOIN tasks t ON t.id=f.task WHERE t.project=? AND t.id=? AND f.id=?",
                    (key, task, token)).fetchone()
    if row is None:
        raise HTTPException(404, "实验回流记录不存在")
    return row


@router.get("")
def records(key: str, task: str):
    with store.db() as c:
        rows = c.execute("SELECT f.id,f.metadata,f.created,f.review FROM feedback f JOIN tasks t ON t.id=f.task "
                         "WHERE t.project=? AND t.id=? ORDER BY f.rowid DESC", (key, task))
        return [{"id": r["id"], "metadata": json.loads(r["metadata"]), "created": r["created"],
                 "reviewed": r["review"] is not None} for r in rows]


@router.post("/{token}/review")
def approve(key: str, task: str, token: str, form: Review):
    with store.db() as c:
        row = lookup(c, key, task, token)
        if parent_digest(c, key, task) != row["parent_sha"] or sha256(row["raw"]).hexdigest() != row["raw_sha"]:
            raise HTTPException(409, "原始数据或父任务科研包校验失败")
        if row["review"]:
            old = json.loads(row["review"])
            if any(old[k] != v for k, v in form.model_dump().items()):
                raise HTTPException(409, "该快照已经审核，请保留原审核记录")
            return json.loads(row["result"])
        result = checked_measure(row["raw"], json.loads(row["metadata"]))
        c.execute("UPDATE feedback SET review=?, result=? WHERE id=?",
                  (json.dumps({**form.model_dump(), "reviewed_utc": store.now()}, ensure_ascii=False),
                   json.dumps(result, allow_nan=False), token))
    return result


@router.get("/{token}/evidence")
def evidence(key: str, task: str, token: str):
    with store.db() as c:
        row = lookup(c, key, task, token)
        return {"schema": "ycg.paired-feedback.v1", "project": key, "task": task, "id": token,
                "parent_sha256": row["parent_sha"], "csv_sha256": row["raw_sha"], "created": row["created"],
                "metadata": json.loads(row["metadata"]), "csv_base64": base64.b64encode(row["raw"]).decode(),
                "preview": checked_measure(row["raw"], json.loads(row["metadata"])) if row["review"] is None else None,
                "review": json.loads(row["review"] or "null"), "result": json.loads(row["result"] or "null")}


@router.get("/{token}/figure")
def figure(key: str, task: str, token: str, kind: str = "paired"):
    """PNG of the reviewed result, drawn from the stored numbers only.

    An unreviewed snapshot is refused: the figure is an evidence artifact, and
    evidence that nobody signed off on is not evidence. The numbers come from the
    stored result, not from a fresh recomputation, so the picture cannot drift
    away from the archived statistics.

    ``kind=dose`` draws the dose-response panel for a long-table analysis that
    carries a dose column; ``paired`` is the paired-difference panel.
    """
    if kind not in ("paired", "dose"):
        raise HTTPException(422, "kind 只能是 paired 或 dose")
    with store.db() as c:
        row = lookup(c, key, task, token)
        if row["result"] is None:
            raise HTTPException(409, "该实验记录尚未审核，不能出图")
        result = json.loads(row["result"])
    from v3 import figures_wetlab

    try:
        if kind == "dose":
            emitted = figures_wetlab.dose_response(result)
            name = "figures/wetlab-dose-response.png"
        else:
            emitted = figures_wetlab.paired_effect(result)
            name = "figures/wetlab-paired-effect.png"
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(content=emitted[name], media_type="image/png")


def replay(doc):
    if doc["schema"] != "ycg.paired-feedback.v1" or not doc["review"]:
        raise ValueError("需要已审核的 v1 实验记录")
    raw = decode(doc["csv_base64"])
    digest = sha256(raw).hexdigest()
    metadata = json.dumps(doc["metadata"], ensure_ascii=False, sort_keys=True)
    token = sha256(json.dumps([doc["project"], doc["task"], doc["parent_sha256"], metadata, digest]).encode()).hexdigest()
    if digest != doc["csv_sha256"] or token != doc["id"] or checked_measure(raw, doc["metadata"]) != doc["result"]:
        raise ValueError("数据摘要、快照或复算结果不一致")
    return doc["result"]


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="离线复算已审核的配对实验")
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--parent", type=Path, help="同时核对父任务 ZIP")
    args = parser.parse_args()
    doc = json.loads(args.evidence.read_text(encoding="utf-8"))
    if args.parent:
        with args.parent.open("rb") as f:
            if file_digest(f, "sha256").hexdigest() != doc["parent_sha256"]:
                parser.error("父任务科研包摘要不一致")
    print(json.dumps(replay(doc), ensure_ascii=False))
