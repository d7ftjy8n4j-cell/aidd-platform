"""One local worker. A process lock permits crash recovery without double claims."""

import argparse
import json
import time
from filelock import FileLock, Timeout
from v3 import archive, store
from v3.science import run


class Cancelled(Exception):
    pass


def one() -> bool:
    with store.db() as c:
        row = c.execute(
            "SELECT * FROM tasks WHERE status='queued' ORDER BY rowid LIMIT 1"
        ).fetchone()
        if row is None:
            return False
        c.execute(
            "UPDATE tasks SET status='running',message='开始执行' WHERE id=?",
            (row["id"],),
        )
    tid = row["id"]

    def progress(message):
        with store.db() as c:
            if not c.execute(
                "UPDATE tasks SET message=? WHERE id=? AND status='running'",
                (message, tid),
            ).rowcount:
                raise Cancelled()
            c.execute("INSERT INTO events VALUES(?,?,?)", (tid, store.now(), message))

    tmp = store.home() / (tid + ".partial")
    final = store.home() / (tid + ".zip")
    try:
        data = store.project(row["project"])
        record = {
            "project_id": row["project"],
            "task_id": tid,
            "question": data["question"],
            "proposal": data["proposal"],
            **json.loads(row["review"]),
        }
        sources = {}
        captures = {}
        options = record.get("options", {})
        if record["approved_plan"]["route"] == "redock":
            from v3.structure_review import load

            sources = load(record["project_id"], options["structure_snapshot"])
        elif record["approved_plan"]["route"] == "omics":
            # The matrix and the group table live in the project store, not in
            # the options. Without this the worker started with no sources and
            # the route failed at run time with "需要上传 expression.csv".
            from v3.omics_route import load_uploads as load_omics

            sources = load_omics(record["project_id"])
        elif record["approved_plan"]["route"] == "md":
            from v3.md_route import load_uploads as load_md

            sources = load_md(record["project_id"])
        elif record["approved_plan"]["route"] == "literature":
            from v3.literature import load_papers as load_literature

            sources = load_literature(record["project_id"])
        elif record["approved_plan"]["route"] == "docking_batch":
            from v3.docking_batch import load_uploads as load_batch

            sources = load_batch(record["project_id"])
        elif record["approved_plan"]["route"] == "screen" and options.get("candidates_sha"):
            # A researcher-supplied library replaces the archived default deck.
            from v3.screen import load_candidates

            sources = load_candidates(record["project_id"], options["candidates_sha"])
        outputs = run(
            record["approved_plan"]["route"],
            sources,
            offline=False,
            progress=progress,
            options=options,
            captures=captures,
            question=record["question"],
        )
        progress("归档并核对离线复算")
        with store.db() as c:
            record["events"] = [
                dict(e)
                for e in c.execute(
                    "SELECT stamp,message FROM events WHERE task=? ORDER BY rowid",
                    (tid,),
                )
            ]
        tmp.unlink(missing_ok=True)
        archive.write(tmp, record, sources, outputs, captures)
        archive.verify(tmp)
        with store.db() as c:
            if not c.execute(
                "UPDATE tasks SET status='complete',message='复算通过',archive=? WHERE id=? AND status='running'",
                (final.name, tid),
            ).rowcount:
                raise Cancelled()
            tmp.replace(final)
    except Cancelled:
        pass
    except Exception as exc:
        with store.db() as c:
            c.execute(
                "UPDATE tasks SET status='failed',message=? WHERE id=? AND status='running'",
                (f"{type(exc).__name__}: {exc}"[:1000], tid),
            )
    finally:
        tmp.unlink(missing_ok=True)
    return True


def work(once=False):
    with FileLock(store.home() / "worker.lock", timeout=0):
        with store.db() as c:
            c.execute(
                "UPDATE tasks SET status='failed',message='Worker 中断，请审核并重新执行' WHERE status='running'"
            )
        while True:
            processed = one()
            if once:
                return
            if not processed:
                time.sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    try:
        work(parser.parse_args().once)
    except Timeout:
        raise SystemExit("已有 Worker 正在运行")
