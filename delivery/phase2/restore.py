"""Restore into a new local checkout without accessing a remote service."""
from hashlib import sha256
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parent
target = root / "workstation"
if target.exists():
    raise SystemExit("workstation already exists; extract into a fresh directory to restore again.")
manifest = json.loads((root / "delivery.json").read_text(encoding="utf-8"))
for name, expected in manifest["files"].items():
    if sha256((root / name).read_bytes()).hexdigest() != expected:
        raise SystemExit(f"Delivery checksum failed: {name}")
with tempfile.TemporaryDirectory(dir=root) as tmp:
    project = Path(tmp) / "workstation"
    subprocess.run(["git", "clone", "-b", "research/prometheus-phase2",
                    str(root / "history/studio.bundle"), str(project)], check=True)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=project, text=True).strip()
    if commit != manifest["commit"]:
        raise SystemExit("Unexpected AIDD/V3 commit")
    subprocess.run([sys.executable, "-m", "v3.bootstrap", "--source",
                    str(root / "history/pharm-lab.bundle")], cwd=project, check=True)
    shutil.copytree(root / "web", project / "v3/frontend/dist")
    local=project/"v3/local"
    local.mkdir(exist_ok=True)
    shutil.copyfile(root/"examples/studio.sqlite",local/"studio.sqlite")
    for route,name in json.loads((root/"examples/cases.json").read_text()).items():
        shutil.copyfile(root/"cases"/(route+".zip"),local/name)
    project.rename(target)
print("Recovered workstation. See START.md for Windows and Linux commands.")
