"""Install the pinned Pharm-Lab source and the UI-decoupling patch locally."""

import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
PHARM = ROOT / "vendor" / "pharm-lab"
BASE = "47e5e87ccc0d30322e8b94cc088722a959ebbbac"
ORIGIN = "https://github.com/d7ftjy8n4j-cell/pharm-lab.git"
# Pharm-Lab declares only `* text=auto`, so a Windows checkout with the common
# core.autocrlf=true silently rewrites LF to CRLF and breaks every pinned hash.
# Pin the byte representation at clone time instead of trusting the host config.
LF = ("-c", "core.autocrlf=false", "-c", "core.eol=lf", "-c", "core.safecrlf=false")


def setup(origin: str = ORIGIN) -> None:
    patch = ROOT / "patches/pharm-core.patch"

    def git(*args, cwd=None, lf=False):
        return subprocess.check_output(["git", *(LF if lf else ()), *args], cwd=cwd)

    def verify(folder):
        if git("rev-parse", "HEAD", cwd=folder).decode().strip() != BASE:
            raise RuntimeError("Unexpected Pharm-Lab baseline")
        git("apply", "--reverse", "--check", str(patch), cwd=folder)
        for name, expected in CORE_HASHES.items():
            raw = (folder / name).read_bytes()
            actual = sha256(raw).hexdigest()
            if actual == expected:
                continue
            if sha256(raw.replace(b"\r\n", b"\n")).hexdigest() == expected:
                raise RuntimeError(
                    f"Pharm-Lab 文件被行尾转换（CRLF）：{name}。"
                    "请设置 core.autocrlf=false 后删除 v3/vendor 重新引导。"
                )
            raise RuntimeError(f"Pharm-Lab source changed: {name}")

    if PHARM.exists():
        verify(PHARM)
        return
    PHARM.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=PHARM.parent) as tmp:
        staged = Path(tmp) / "checkout"
        git("clone", "--quiet", "--no-checkout", origin, str(staged), lf=True)
        git("config", "core.autocrlf", "false", cwd=staged)
        git("config", "core.eol", "lf", cwd=staged)
        git("checkout", "--quiet", "--detach", BASE, cwd=staged, lf=True)
        git("apply", str(patch), cwd=staged, lf=True)
        verify(staged)
        staged.rename(PHARM)


CORE_HASHES = {
    "lab/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "lab/analysis.py": "b411c564b356cafc87780b441723f131faef39a1898793b85eaac91056dbb6b5",
    "lab/providers.py": "ba39991b32c522ad86f6e4bf5c4a8ec54db146e4ea44e5213e9bfd4f7870240d",
    "lab/research.py": "c3fcdd0f6a3cea1032e36b72002ccdffe902d2e1e7328fb02323a5a278dc7de1",
    "lab/workflow.py": "4c152c8e3053897e95964d8e0e6c4650d20ef06d0997a7b885ef5e2c7bff2388",
}
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=ORIGIN)
    setup(parser.parse_args().source)
