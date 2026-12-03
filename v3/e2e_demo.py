"""End-to-end demonstration against a real API process and a real worker.

What this proves, and what it does not
--------------------------------------
It starts the same two processes ``v3.start`` starts (``uvicorn v3.api:app`` and
``v3.worker``) in a **fresh temporary workspace**, then drives the whole chain over
HTTP: create a project, approve a plan, let the worker run it, read the result,
download the research package, and re-verify every member of that package.

It does *not* click the React UI. The browser layer is covered only by the frontend
build plus ``test_hardening``'s route check; saying "the UI works end to end" would
need a browser run, which this script deliberately does not claim.

Failures exit non-zero and print the child processes' logs, because a demo that
prints green no matter what is worse than no demo.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTION = "端到端演示：用仓库内 ChEMBL SMILES 语料训练字符级生成模型并核对科研包复算"
PLAN = {
    "route": "generate",
    "rationale": "端到端演示：训练字符级 SMILES 语言模型并对采样结构做过滤，全程不联网",
    "hypotheses": [],
    "discrimination": "",
}
#: Small enough to finish inside a demo, large enough that the loss actually moves.
OPTIONS = {"epochs": 6, "n_generate": 80, "threads": 8}


class Failed(RuntimeError):
    pass


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _request(base: str, path: str, *, payload=None, timeout: float = 60.0):
    url = base + path
    headers = {"X-YCG-Action": "local"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), dict(exc.headers)


def _json(raw: bytes):
    return json.loads(raw.decode("utf-8"))


class Transcript:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.started = time.perf_counter()

    def ok(self, name: str, detail: str) -> None:
        stamp = time.perf_counter() - self.started
        line = f"[{stamp:6.2f}s] OK   {name} — {detail}"
        self.lines.append(line)
        print(line, flush=True)

    def note(self, name: str, detail: str) -> None:
        line = f"[{'':6}] ..   {name} — {detail}"
        self.lines.append(line)
        print(line, flush=True)


def _wait_ready(base: str, timeout: float = 120.0) -> None:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        try:
            status, raw, _ = _request(base, "/api/routes", timeout=5)
            if status == 200 and _json(raw):
                return
            last = f"status {status}"
        except Exception as exc:  # server still starting
            last = f"{type(exc).__name__}: {exc}"
        time.sleep(0.5)
    raise Failed(f"服务未在 {timeout:.0f}s 内就绪（最后错误：{last}）")


def run(keep: bool = False) -> int:
    transcript = Transcript()
    workspace = Path(tempfile.mkdtemp(prefix="ycg-e2e-"))
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "YCG_WORKSPACE": str(workspace),
        "YCG_OFFLINE": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    log_dir = workspace / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    children: list[tuple[str, subprocess.Popen, object]] = []
    code = 0
    try:
        for name, args in (
            ("worker", ["-m", "v3.worker"]),
            ("api", ["-m", "uvicorn", "v3.api:app", "--host", "127.0.0.1",
                     "--port", str(port), "--log-level", "warning"]),
        ):
            handle = (log_dir / f"{name}.log").open("w", encoding="utf-8")
            children.append((name, subprocess.Popen(
                [sys.executable, *args], cwd=str(ROOT), env=env,
                stdout=handle, stderr=subprocess.STDOUT,
            ), handle))
        transcript.note("workspace", str(workspace))
        transcript.note("base", base)

        _wait_ready(base)
        transcript.ok("服务就绪", "uvicorn + worker 均已启动")

        status, raw, _ = _request(base, "/")
        if status != 200 or b"<script" not in raw.lower():
            raise Failed(f"首页未返回已构建前端（status {status}, {len(raw)} bytes）")
        transcript.ok("GET /", f"{status} · {len(raw)} bytes 静态前端")

        status, raw, _ = _request(base, "/api/routes")
        routes = _json(raw)
        if status != 200 or len(routes) != 13:
            raise Failed(f"路线数不符：{len(routes)}（期望 13）")
        transcript.ok("GET /api/routes", f"{status} · {len(routes)} 条路线")

        status, raw, _ = _request(base, "/api/system")
        system = _json(raw)
        if status != 200 or b"sk-" in raw:
            raise Failed("系统接口异常或疑似泄露密钥")
        transcript.ok("GET /api/system", f"{status} · {len(system)} 个字段 · 不含密钥")

        status, raw, _ = _request(base, "/api/projects", payload={
            "question": QUESTION, "method": "manual", "manual_plan": PLAN,
        })
        if status != 201:
            raise Failed(f"建项目失败：{status} {raw[:200]!r}")
        project = _json(raw)
        key = project["id"]
        transcript.ok("POST /api/projects", f"{status} · key={key[:12]}…")

        status, raw, _ = _request(base, f"/api/projects/{key}/approve", payload={
            "plan": PLAN, "reviewer": "e2e-demo", "options": OPTIONS,
        })
        if status != 201:
            raise Failed(f"审核失败：{status} {raw[:300]!r}")
        task = _json(raw)["task_id"]
        transcript.ok("POST …/approve", f"{status} · task={task[:12]}…")

        deadline = time.time() + 300
        state, message = "", ""
        while time.time() < deadline:
            status, raw, _ = _request(base, f"/api/projects/{key}")
            tasks = _json(raw).get("tasks") or []
            state = tasks[0]["status"] if tasks else ""
            message = (tasks[0].get("message") or "") if tasks else ""
            if state in {"complete", "failed", "cancelled"}:
                break
            time.sleep(1.0)
        if state != "complete":
            raise Failed(f"任务终态为 {state!r}，期望 complete；worker 说：{message[:400]}")
        transcript.ok("任务执行", f"status={state}")

        status, raw, _ = _request(base, f"/api/projects/{key}/tasks/{task}/result")
        result = _json(raw)
        summary = result.get("summary") or {}
        report = result.get("report") or ""
        if status != 200 or summary.get("route") != "generate":
            raise Failed(f"结果接口异常：{status} · route={summary.get('route')!r}")
        if summary.get("no_activity_prediction") is not True:
            raise Failed("生成路线未声明 no_activity_prediction=true")
        if "这不是活性预测" not in report:
            raise Failed("报告缺少「这不是活性预测」声明")
        handoff = result.get("handoff") or {}
        if (handoff.get("signature") or {}).get("signed_by_platform") is not False:
            raise Failed("交接未声明「平台未签署」")
        metrics = summary.get("metrics") or {}
        transcript.ok(
            "GET …/result",
            f"{status} · 有效性 {metrics.get('validity', 0):.1%} · "
            f"新颖性 {metrics.get('novelty', 0):.1%} · 报告 {len(report)} 字符",
        )

        status, raw, headers = _request(base, f"/api/projects/{key}/tasks/{task}/archive")
        if status != 200 or not raw.startswith(b"PK"):
            raise Failed(f"科研包下载失败：{status} · {len(raw)} bytes")
        package = workspace / "research-package.zip"
        package.write_bytes(raw)
        transcript.ok("GET …/archive", f"{status} · {len(raw)} bytes zip")

        from v3 import archive

        verdict = archive.verify(package)
        if verdict["verdict"] != "byte-identical":
            raise Failed(f"复算结论为 {verdict['verdict']!r}")
        transcript.ok(
            "archive.verify",
            f"{verdict['verdict']} · {len(verdict['matched_outputs'])} 成员全一致 · "
            f"偏差 {verdict['max_relative_deviation']}",
        )

        status, raw, _ = _request(base, f"/api/projects/{key}/tasks/{task}/feedback")
        records = _json(raw)
        if status != 200 or records != []:
            raise Failed(f"实验回流列表异常：{status} · {records!r}")
        transcript.ok("GET …/feedback", f"{status} · 初始为空（尚无回流数据）")

        transcript.ok("结论", "全链路通过：建项目 → 审核 → 运行 → 归档 → 逐成员复算")
    except Failed as exc:
        print(f"\n[FAIL] {exc}", file=sys.stderr)
        code = 1
    except Exception as exc:  # noqa: BLE001 - a demo must report, not crash silently
        print(f"\n[FAIL] 未预期异常：{type(exc).__name__}: {exc}", file=sys.stderr)
        code = 1
    finally:
        for _name, process, handle in children:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            handle.close()
        if code:
            for name, _process, _handle in children:
                log = (log_dir / f"{name}.log").read_text(encoding="utf-8", errors="replace")
                if log.strip():
                    print(f"\n--- {name}.log ---\n{log[-2000:]}", file=sys.stderr)
        if keep:
            print(f"\n工作区保留：{workspace}")
            (workspace / "transcript.txt").write_text(
                "\n".join(transcript.lines) + "\n", encoding="utf-8"
            )
        elif code == 0:
            import shutil

            shutil.rmtree(workspace, ignore_errors=True)
    return code


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="保留临时工作区与转录")
    return run(keep=parser.parse_args(argv).keep)


if __name__ == "__main__":
    sys.exit(main())
