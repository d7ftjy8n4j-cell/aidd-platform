"""Export one experiment as a structured record an ELN or LIMS could ingest.

The platform has no laboratory and no instrument connection, and this module says
so in the document itself rather than in a footnote. What it does have is a chain
that a downstream system cannot reconstruct on its own: which question was asked,
who approved the plan, which archive holds the computed evidence, which uploaded
measurements were reviewed, and what those measurements produced.

Two rules shape the export:

* **Only reviewed measurements appear.** An unreviewed upload is a draft; a LIMS
  importing a draft would be importing numbers nobody signed off on.
* **Nothing is invented.** Every field is copied from the project record, the
  task's ``summary.json`` or a reviewed feedback result. A field the platform does
  not have is absent, not defaulted.

The schema is versioned (``ycg.eln/1``) and :func:`validate` checks it, so a
consumer can reject a malformed record instead of silently importing a partial one.
"""

import json
from zipfile import ZipFile

from v3 import feedback, store

SCHEMA = "ycg.eln/1"

#: Fields a consumer may rely on. Anything else is informative only.
REQUIRED = (
    "schema",
    "experiment",
    "project",
    "plan",
    "computed_evidence",
    "measurements",
    "device_integration",
)

DEVICE_NOTE = (
    "本平台未接入任何实验设备、ELN 或 LIMS。本记录是导出契约，"
    "不是设备回传；measurements 中的数值全部来自研究者上传并已审核的文件。"
)


class ElnError(ValueError):
    """A record that cannot be produced honestly."""


def _task_row(key, task):
    with store.db() as c:
        row = c.execute(
            "SELECT id,project,status,message,created,archive FROM tasks "
            "WHERE project=? AND id=?",
            (key, task),
        ).fetchone()
    if row is None:
        raise ElnError(f"找不到任务 {task}")
    return dict(row)


def _summary(archive_path):
    try:
        with ZipFile(archive_path) as zf:
            if "summary.json" not in zf.namelist():
                return None
            return json.loads(zf.read("summary.json"))
    except (OSError, KeyError, ValueError):
        return None


def build(key, task, *, operator=None, instrument=None):
    """Assemble the record for one completed task.

    ``operator`` and ``instrument`` are free-text fields the caller supplies when
    the work was done somewhere real. They stay ``None`` here rather than being
    filled with a plausible default: this platform did not run the experiment.
    """
    row = _task_row(key, task)
    if row["status"] != "complete":
        raise ElnError(
            f"任务状态为 {row['status']}，只有已完成的任务才有可导出的证据"
        )
    project_row = store.project(key)
    archive_path = store.home() / row["archive"]
    if not archive_path.is_file():
        raise ElnError("科研包缺失，拒绝导出")
    summary = _summary(archive_path)
    if summary is None:
        raise ElnError("科研包内没有 summary.json，无法给出可核对的证据引用")

    measurements = []
    for record in feedback.records(key, task):
        if not record["reviewed"]:
            continue
        with store.db() as c:
            detail = c.execute(
                "SELECT result, review FROM feedback WHERE id=?", (record["id"],)
            ).fetchone()
        result = json.loads(detail["result"]) if detail and detail["result"] else None
        review = json.loads(detail["review"]) if detail and detail["review"] else None
        if result is None or review is None:
            continue
        measurements.append(
            {
                "feedback_id": record["id"],
                "recorded_utc": record["created"],
                "reviewer": review.get("reviewer"),
                "reviewed_utc": review.get("reviewed_utc"),
                "interpretation": review.get("interpretation"),
                "unit": result.get("unit"),
                "design": (record["metadata"] or {}).get("layout"),
                "result": result,
                "note": "数值来自研究者上传文件，已审核并逐条可复算",
            }
        )

    record = {
        "schema": SCHEMA,
        "experiment": {
            "task_id": row["id"],
            "state": row["status"],
            "created_utc": row["created"],
            "operator": operator,
            "instrument": instrument,
        },
        "project": {
            "key": key,
            "question": project_row.get("question"),
            "created_utc": project_row.get("created"),
        },
        "plan": {
            "route": summary.get("route"),
            "approved_by": _reviewer(archive_path),
        },
        "computed_evidence": {
            "archive": row["archive"],
            "summary_digest_fields": {
                key_name: summary[key_name]
                for key_name in ("route", "evidence_level", "limitations")
                if key_name in summary
            },
            "handoff": "handoff.json" if _has(archive_path, "handoff.json") else None,
            "tables": _members(archive_path, "tables/"),
            "figures": _members(archive_path, "figures/"),
        },
        "measurements": measurements,
        "device_integration": {
            "connected": False,
            "instruments": [],
            "note": DEVICE_NOTE,
        },
        "notes": [
            "计算证据与实测数据在同一记录内并列，但证据等级不同，不得相加成一个结论。",
            "本记录不含任何密钥与个人信息。",
        ],
    }
    validate(record)
    return record


def _has(archive_path, member):
    with ZipFile(archive_path) as zf:
        return member in zf.namelist()


def _reviewer(archive_path):
    """Who approved the plan, from the archive's own review record.

    The reviewer lives in ``review.json`` beside the results, not in ``summary.json``
    — reading it from the same archive keeps the export reproducible from the pack
    alone. Absent or unreadable means ``None``, never a placeholder name.
    """
    try:
        with ZipFile(archive_path) as zf:
            if "review.json" not in zf.namelist():
                return None
            body = json.loads(zf.read("review.json"))
    except (OSError, KeyError, ValueError):
        return None
    if isinstance(body, dict):
        return body.get("reviewer")
    return None


def _members(archive_path, prefix):
    with ZipFile(archive_path) as zf:
        return sorted(
            name for name in zf.namelist() if name.startswith(prefix) and not name.endswith("/")
        )


def validate(record):
    """Check the contract; returns True or raises with the first missing field."""
    if not isinstance(record, dict):
        raise ElnError("记录必须是对象")
    for field in REQUIRED:
        if field not in record:
            raise ElnError(f"缺少必需字段：{field}")
    if record["schema"] != SCHEMA:
        raise ElnError(f"schema 必须是 {SCHEMA}")
    if record["device_integration"].get("connected") is not False:
        raise ElnError("本平台没有接入设备，connected 必须为 false")
    if not record["experiment"].get("task_id"):
        raise ElnError("experiment.task_id 不能为空")
    for measurement in record["measurements"]:
        if not measurement.get("reviewer"):
            raise ElnError("measurements 中每条都必须有审核人")
        if measurement.get("result") is None:
            raise ElnError("measurements 中每条都必须有结果")
    json.dumps(record, allow_nan=False)
    return True
