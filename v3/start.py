"""Start the local API, built React workspace, and one supervised worker."""

import argparse
import socket
import subprocess
import sys
import time
from v3.bootstrap import ROOT, PHARM


def main(port):
    if not (ROOT / "frontend/dist/index.html").is_file() or not PHARM.exists():
        raise SystemExit(
            "请先执行 python -m v3.bootstrap，并在 v3/frontend 执行 npm ci 与 npm run build。"
        )
    with socket.socket() as s:
        s.bind(("127.0.0.1", port))
    processes = []
    try:
        for args in [
            ["-m", "v3.worker"],
            ["-m", "uvicorn", "v3.api:app", "--host", "127.0.0.1", "--port", str(port)],
        ]:
            processes.append(subprocess.Popen([sys.executable, *args], cwd=ROOT.parent))
        while all(p.poll() is None for p in processes):
            time.sleep(1)
        raise SystemExit("服务进程退出，请检查上方日志")
    except KeyboardInterrupt:
        pass
    finally:
        for p in processes:
            if p.poll() is None:
                p.terminate()
        for p in processes:
            try:
                p.wait(timeout=8)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    main(parser.parse_args().port)
