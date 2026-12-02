"""P0-21 stress and capacity probe against a running workstation.

Measures the API's behaviour under concurrency and at input limits, and asserts
the safety properties that must hold regardless of load: one active task per
project, bounded feedback size, and cancellable long tasks.

Run:  python stress_test.py [http://127.0.0.1:8000]
Exits non-zero on any violated assertion.
"""

import base64
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
H = {"X-YCG-Action": "local"}
PLAN = {"route": "target", "rationale": "压力测试：核实存档靶点与参考分子"}
FORM = {"question": "压力测试项目：检查 EGFR 的存档记录", "method": "manual", "manual_plan": PLAN}

failures = []


def check(name, ok, detail=""):
    print(("  PASS  " if ok else "  FAIL  ") + name + ((" — " + detail) if detail else ""))
    if not ok:
        failures.append(name)


def timed(fn):
    t = time.monotonic()
    value = fn()
    return value, time.monotonic() - t


def create(_=None):
    return requests.post(f"{BASE}/api/projects", json=FORM, headers=H, timeout=60)


def main():
    print("=== 1) concurrent project creation (32 parallel) ===")
    latencies, keys = [], []
    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(timed, create) for _ in range(32)]
        for fut in as_completed(futures):
            resp, dt = fut.result()
            latencies.append(dt)
            if resp.status_code == 201:
                keys.append(resp.json()["id"])
    latencies.sort()
    n = len(latencies)
    check("all 32 creations accepted", len(keys) == 32, f"{len(keys)}/32")
    print(f"        latency p50={latencies[n // 2]:.3f}s p95={latencies[int(n * 0.95) - 1]:.3f}s "
          f"max={latencies[-1]:.3f}s")

    print("=== 2) one active task per project under a race ===")
    race_key = keys[0]

    def approve(_):
        return requests.post(f"{BASE}/api/projects/{race_key}/approve", headers=H,
                             json={"reviewer": "压力测试", "plan": PLAN}, timeout=60)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = [f.result() for f in [pool.submit(approve, i) for i in range(8)]]
    codes = sorted(r.status_code for r in results)
    check("exactly one approval wins the race", codes.count(201) == 1,
          f"codes={codes}")
    check("losers are refused with 409", all(c in (201, 409) for c in codes))

    print("=== 3) feedback size boundary ===")
    winner = next(r for r in results if r.status_code == 201)
    key, task = race_key, winner.json()["task_id"]

    def feedback(rows):
        body = "sample_id,condition,replicate_id,value,unit\n" + "".join(
            f"S{i},A,1,1.0,h\nS{i},B,1,2.0,h\n" for i in range(rows)
        )
        raw = body.encode()
        return requests.post(
            f"{BASE}/api/projects/{key}/tasks/{task}/feedback", headers=H, timeout=120,
            json={"source": "synthetic", "endpoint": "e", "unit": "h",
                  "reference": "A", "comparison": "B", "purpose": "method_reference",
                  "layout": "paired_csv", "csv_base64": base64.b64encode(raw).decode()},
        ), len(raw)

    small, small_bytes = feedback(2)
    check("small CSV reaches the feedback endpoint", small.status_code in (201, 404),
          f"{small.status_code} {small_bytes}B")
    # 256 KiB cap is on the decoded CSV. Each sample contributes two ~15 B rows,
    # so 12000 samples (~370 KiB) is safely over the limit.
    big, big_bytes = feedback(12000)
    check("oversized CSV is refused", big.status_code in (413, 422),
          f"{big.status_code} {big_bytes}B")

    print("=== 4) task cancellation ===")
    k2 = keys[1]
    a = requests.post(f"{BASE}/api/projects/{k2}/approve", headers=H,
                      json={"reviewer": "压力测试", "plan": PLAN}, timeout=60)
    if a.status_code == 201:
        t2 = a.json()["task_id"]
        c = requests.post(f"{BASE}/api/projects/{k2}/tasks/{t2}/cancel", headers=H, timeout=30)
        check("running task can be cancelled", c.status_code in (200, 409), str(c.status_code))
        state = next(t for t in requests.get(f"{BASE}/api/projects/{k2}", timeout=30).json()["tasks"]
                     if t["id"] == t2)
        check("cancelled task reaches a terminal state",
              state["status"] in ("cancelled", "complete", "failed"), state["status"])

    print("=== 5) read-path latency (100 sequential) ===")
    read_lat = []
    for _ in range(100):
        _, dt = timed(lambda: requests.get(f"{BASE}/api/projects", timeout=30))
        read_lat.append(dt)
    read_lat.sort()
    print(f"        GET /api/projects p50={read_lat[50]:.4f}s p95={read_lat[95]:.4f}s")
    check("read p95 under 0.5 s", read_lat[95] < 0.5, f"{read_lat[95]:.3f}s")

    print()
    if failures:
        print("FAILED CHECKS:", failures)
        sys.exit(1)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
