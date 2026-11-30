"""Local single-researcher SQLite project and task store."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from v3.bootstrap import ROOT


def home() -> Path:
    folder = Path(os.getenv("YCG_WORKSPACE", ROOT / "local")).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def db():
    conn = sqlite3.connect(home() / "studio.sqlite", timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript("""
          CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, question TEXT NOT NULL, proposal TEXT NOT NULL, created TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id), review TEXT NOT NULL,
            status TEXT NOT NULL, message TEXT NOT NULL, created TEXT NOT NULL, archive TEXT);
          CREATE TABLE IF NOT EXISTS events(task TEXT NOT NULL REFERENCES tasks(id), stamp TEXT NOT NULL, message TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS structures(project TEXT NOT NULL REFERENCES projects(id), snapshot TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(project,snapshot));
          CREATE TABLE IF NOT EXISTS feedback(id TEXT PRIMARY KEY, task TEXT NOT NULL REFERENCES tasks(id),
            parent_sha TEXT NOT NULL, metadata TEXT NOT NULL, raw BLOB NOT NULL, raw_sha TEXT NOT NULL,
            created TEXT NOT NULL, review TEXT, result TEXT);
          CREATE UNIQUE INDEX IF NOT EXISTS one_active ON tasks(project) WHERE status IN ('queued','running');
        """)
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    finally:
        conn.close()


def create(question: str, proposal: dict) -> str:
    key = uuid4().hex
    with db() as c:
        c.execute(
            "INSERT INTO projects VALUES(?,?,?,?)",
            (key, question, json.dumps(proposal, ensure_ascii=False), now()),
        )
    return key


def project(key: str) -> dict:
    with db() as c:
        row = c.execute("SELECT * FROM projects WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError(key)
        return {
            **dict(row),
            "proposal": json.loads(row["proposal"]),
            "tasks": [
                {**dict(t), "review": json.loads(t["review"])}
                for t in c.execute(
                    "SELECT * FROM tasks WHERE project=? ORDER BY rowid DESC", (key,)
                )
            ],
        }


def submit(key: str, plan: dict, reviewer: str, options: dict | None = None) -> str:
    from v3.science import ROUTES
    from v3.planner import Plan, route_issue

    plan = Plan.model_validate(plan).model_dump()
    if plan["route"] not in ROUTES or not reviewer.strip():
        raise ValueError("请选择可执行路线并填写审核人")
    task = uuid4().hex
    review = {
        "approved_plan": plan,
        "options": options or {},
        "reviewer": reviewer.strip(),
        "reviewed_utc": now(),
        "experiment_id": uuid4().hex,
    }
    with db() as c:
        project_row = c.execute(
            "SELECT question FROM projects WHERE id=?", (key,)
        ).fetchone()
        if project_row is None:
            raise KeyError(key)
        issue = route_issue(project_row["question"], plan)
        if issue:
            raise ValueError(issue)
        options = options or {}
        if plan["route"] == "redock":
            snapshot = options.get("structure_snapshot")
            if (
                set(options) != {"structure_snapshot"}
                or not c.execute(
                    "SELECT 1 FROM structures WHERE project=? AND snapshot=?",
                    (key, snapshot),
                ).fetchone()
            ):
                raise ValueError("请先核对并确认当前项目的结构与口袋快照")
        elif plan["route"] == "network":
            minimum = options.get("ppi_min", 700)
            if (
                set(options) - {"ppi_min", "background"}
                or type(minimum) is not int
                or not 150 <= minimum <= 1000
                or options.get("background", "library") not in {"library", "drug"}
            ):
                raise ValueError("PPI 阈值或富集背景无效")
        elif options:
            raise ValueError("当前路线不接受附加计算参数")
        try:
            c.execute(
                "INSERT INTO tasks VALUES(?,?,?,?,?,?,NULL)",
                (
                    task,
                    key,
                    json.dumps(review, ensure_ascii=False),
                    "queued",
                    "等待科研 Worker",
                    now(),
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("项目已有待执行或运行中的任务") from exc
        c.execute("INSERT INTO events VALUES(?,?,?)", (task, now(), "审核通过并排队"))
    return task


def cancel(project_id: str, task_id: str) -> bool:
    with db() as c:
        return bool(
            c.execute(
                "UPDATE tasks SET status='cancelled',message='已取消' WHERE id=? AND project=? AND status IN ('queued','running')",
                (task_id, project_id),
            ).rowcount
        )
