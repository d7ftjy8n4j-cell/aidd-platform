"""Exercise the real API with explicitly identified engineering-test approval."""

import argparse
from pathlib import Path
import time

import requests

QUESTIONS = {
    "network": "研究甘草和 2 型糖尿病的 STRING 网络及 GO/KEGG 富集",
    "herb_disease": "甘草与 2 型糖尿病的关联靶点是否包含 EGFR？请核查参考分子的记录。",
    "egfr_rf": "请用存档的人类 EGFR IC50 数据训练随机森林并检查骨架留出结果。",
    "target": "核查人类 EGFR 靶点的 CHEMBL50 参考结构和 IC50 记录。",
}


def demo(route: str, method: str, destination: Path, base: str) -> None:
    api = base.rstrip("/") + "/api/projects"
    headers = {"X-YCG-Action": "local"}
    plan = {
        "route": route,
        "rationale": "工程验收按所选案例检查跨库标识、原始数据及离线复算。",
    }
    payload = {"question": QUESTIONS[route], "method": method}
    if method == "manual":
        payload["manual_plan"] = plan
    response = requests.post(api, json=payload, headers=headers, timeout=75)
    response.raise_for_status()
    project = response.json()
    print("project", project["id"], "proposal", project["proposal"]["plan"], flush=True)
    url = api + "/" + project["id"]
    response = requests.post(
        url + "/approve",
        headers=headers,
        json={"reviewer": "自动化工程验收（非研究者签署）", "plan": plan},
        timeout=10,
    )
    response.raise_for_status()
    task = response.json()["task_id"]
    deadline = time.monotonic() + 300
    previous = None
    while time.monotonic() < deadline:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        state = next(t for t in response.json()["tasks"] if t["id"] == task)
        if previous != state["message"]:
            print(task, state["status"], state["message"], flush=True)
            previous = state["message"]
        if state["status"] == "complete":
            response = requests.get(f"{url}/tasks/{task}/archive", timeout=30)
            response.raise_for_status()
            with destination.open("xb") as f:
                f.write(response.content)
            return
        if state["status"] in {"failed", "cancelled"}:
            raise RuntimeError(state["message"])
        time.sleep(1)
    raise TimeoutError("任务仍未完成，请在工作台检查 Worker")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("route", choices=QUESTIONS)
    p.add_argument("output", type=Path)
    p.add_argument("--method", choices=("manual", "llm"), default="manual")
    p.add_argument("--base", default="http://127.0.0.1:8000")
    args = p.parse_args()
    demo(args.route, args.method, args.output, args.base)
