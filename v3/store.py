"""Local single-researcher SQLite project and task store."""

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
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
          CREATE TABLE IF NOT EXISTS candidates(project TEXT NOT NULL REFERENCES projects(id), sha TEXT NOT NULL, payload BLOB NOT NULL, meta TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(project,sha));
          CREATE TABLE IF NOT EXISTS uploads(project TEXT NOT NULL REFERENCES projects(id), kind TEXT NOT NULL, sha TEXT NOT NULL, payload BLOB NOT NULL, meta TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(project,kind,sha));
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
        from v3 import orchestrator

        # 角色序列存进归档记录：审阅者能直接看到本次选了哪些角色、为什么，
        # 以及其余角色为什么被跳过——而不是事后去猜这条路线走过哪些环节。
        review["role_plan"] = orchestrator.plan_roles(
            project_row["question"], plan["route"]
        )
        options = options or {}
        if plan["route"] == "redock":
            snapshot = options.get("structure_snapshot")
            engine = options.get("engine", "vina")
            if (
                set(options) - {"structure_snapshot", "engine", "plip"}
                or engine not in {"vina", "smina"}
                or not isinstance(options.get("plip", False), bool)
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
        elif plan["route"] == "literature":
            allowed = {"search_term", "page_size"}
            if set(options) - allowed:
                raise ValueError("文献路线只接受 search_term、page_size")
            if "page_size" in options and not 1 <= options["page_size"] <= 50:
                raise ValueError("page_size 必须是 1-50 的整数")
            if "search_term" in options:
                term = options["search_term"].strip()
                if not 2 <= len(term) <= 500:
                    raise ValueError("search_term 长度须在 2-500 字符之间")
        elif plan["route"] == "screen":
            allowed = {"max_screen", "top_k", "ro5_only", "ranking", "candidates_sha",
                       "projection"}
            if set(options) - allowed:
                raise ValueError(
                    "筛选路线只接受 max_screen、top_k、ro5_only、ranking、candidates_sha、projection"
                )
            if "projection" in options and options["projection"] not in ("pca", "umap"):
                raise ValueError("projection 只能是 pca 或 umap")
            if "max_screen" in options and not 100 <= options["max_screen"] <= 10_000:
                raise ValueError("max_screen 必须是 100–10000 的整数")
            if "top_k" in options and not 10 <= options["top_k"] <= 200:
                raise ValueError("top_k 必须是 10–200 的整数")
            if "ro5_only" in options and not isinstance(options["ro5_only"], bool):
                raise ValueError("ro5_only 必须是布尔值")
            if "ranking" in options and options["ranking"] not in ("score", "scaffold"):
                raise ValueError("ranking 只能是 score 或 scaffold")
            if "candidates_sha" in options:
                if not c.execute(
                    "SELECT 1 FROM candidates WHERE project=? AND sha=?",
                    (key, options["candidates_sha"]),
                ).fetchone():
                    raise ValueError("请先上传化合物库并确认其摘要")
        elif plan["route"] == "omics":
            if set(options) - {"batch_adjust"}:
                raise ValueError("组学路线只接受 batch_adjust；表达矩阵与基因集由上传入口提供")
            if "batch_adjust" in options and not isinstance(options["batch_adjust"], bool):
                raise ValueError("batch_adjust 必须是布尔值")
        elif plan["route"] == "docking_batch":
            from v3.docking_batch import options_from

            try:
                options_from(options)
            except ValueError as exc:
                raise ValueError(str(exc)) from exc
            for kind in ("dock-receptor", "dock-ligands"):
                if not c.execute(
                    "SELECT 1 FROM uploads WHERE project=? AND kind=?", (key, kind)
                ).fetchone():
                    raise ValueError("请先上传受体 PDB 与配体库（SDF 或 SMILES）")
        elif plan["route"] == "md":
            allowed = {"ps", "seed"}
            if set(options) - allowed:
                raise ValueError("分子动力学路线只接受 ps、seed")
            if "ps" in options:
                length = options["ps"]
                if type(length) not in (int, float) or not 0 < length <= 100:
                    raise ValueError("ps 必须是 0–100 之间的数值")
            if "seed" in options:
                seed = options["seed"]
                if type(seed) is not int or not 0 <= seed <= 2**31 - 1:
                    raise ValueError("seed 必须是 0 至 2^31-1 的整数")
            for kind in ("md-receptor", "md-ligand"):
                if not c.execute(
                    "SELECT 1 FROM uploads WHERE project=? AND kind=?", (key, kind)
                ).fetchone():
                    raise ValueError("请先上传受体 PDB 与配体 SDF")
        elif plan["route"] == "generate":
            allowed = {"epochs", "n_generate", "temperature", "threads"}
            extra = set(options) - allowed
            if extra:
                raise ValueError(
                    "分子生成路线只接受 epochs、n_generate、temperature、threads"
                    f"（收到 {sorted(extra)}）"
                )
            bounds = {"epochs": (1, 60), "n_generate": (1, 1000),
                      "temperature": (0.3, 1.6), "threads": (1, 16)}
            for name, (low, high) in bounds.items():
                if name in options:
                    value = options[name]
                    if type(value) not in (int, float) or not low <= value <= high:
                        raise ValueError(f"{name} 必须在 [{low}, {high}] 内")
            for name in ("epochs", "n_generate", "threads"):
                if name in options and type(options[name]) is not int:
                    raise ValueError(f"{name} 必须是整数")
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


def add_candidates(project_id: str, raw: bytes, meta: dict) -> str:
    """Store an uploaded compound library, keyed by its own SHA-256."""
    key = sha256(raw).hexdigest()
    with db() as c:
        if c.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
            raise KeyError(project_id)
        c.execute(
            "INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?)",
            (project_id, key, raw, json.dumps(meta, ensure_ascii=False, sort_keys=True), now()),
        )
    return key


def candidates(project_id: str, key: str | None = None) -> tuple[bytes, dict, str]:
    """Return (raw, meta, sha) for the newest upload, or for a named one."""
    with db() as c:
        if key:
            row = c.execute(
                "SELECT payload, meta, sha FROM candidates WHERE project=? AND sha=?",
                (project_id, key),
            ).fetchone()
        else:
            row = c.execute(
                "SELECT payload, meta, sha FROM candidates "
                "WHERE project=? ORDER BY rowid DESC LIMIT 1",
                (project_id,),
            ).fetchone()
    if row is None:
        raise ValueError("当前项目没有已上传的化合物库")
    return row["payload"], json.loads(row["meta"]), row["sha"]


def add_upload(project_id: str, kind: str, raw: bytes, meta: dict) -> str:
    """Store one uploaded file (an expression matrix, a group table)."""
    key = sha256(raw).hexdigest()
    with db() as c:
        if c.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
            raise KeyError(project_id)
        c.execute(
            "INSERT OR IGNORE INTO uploads VALUES(?,?,?,?,?,?)",
            (project_id, kind, key, raw, json.dumps(meta, ensure_ascii=False, sort_keys=True), now()),
        )
    return key


def uploads(project_id: str, kind: str) -> list[tuple[bytes, dict, str]]:
    """Every uploaded file of one kind, oldest first.

    The literature route indexes all uploaded papers, so it needs the list; the
    single-file routes keep using `upload` and get the newest one.
    """
    with db() as c:
        rows = c.execute(
            "SELECT payload, meta, sha FROM uploads WHERE project=? AND kind=? "
            "ORDER BY rowid",
            (project_id, kind),
        ).fetchall()
    return [(row["payload"], json.loads(row["meta"]), row["sha"]) for row in rows]


def upload(project_id: str, kind: str) -> tuple[bytes, dict, str]:
    """The newest uploaded file of one kind, with its metadata."""
    with db() as c:
        row = c.execute(
            "SELECT payload, meta, sha FROM uploads WHERE project=? AND kind=? "
            "ORDER BY rowid DESC LIMIT 1",
            (project_id, kind),
        ).fetchone()
    if row is None:
        raise ValueError(f"当前项目没有已上传的 {kind}")
    return row["payload"], json.loads(row["meta"]), row["sha"]


def cancel(project_id: str, task_id: str) -> bool:
    with db() as c:
        return bool(
            c.execute(
                "UPDATE tasks SET status='cancelled',message='已取消' WHERE id=? AND project=? AND status IN ('queued','running')",
                (task_id, project_id),
            ).rowcount
        )
