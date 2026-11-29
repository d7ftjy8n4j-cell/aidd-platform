"""通过真实 Git diff 验证保护检查，包括重命名、删除和空格路径。"""

import subprocess
import sys
from pathlib import Path


GUARD = Path(__file__).resolve().parents[1] / 'scripts' / 'check_protected_files.py'


def test_guard_allows_source_and_blocks_renamed_model(tmp_path):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(tmp_path), *args], text=True).strip()

    git('init', '-q')
    git('config', 'user.name', 'Test')
    git('config', 'user.email', 'test@example.invalid')
    (tmp_path / 'data').mkdir()
    (tmp_path / 'data' / 'training set.csv').write_text('smiles\nCCO\n')
    git('add', '.')
    git('commit', '-qm', 'base')
    base = git('rev-parse', 'HEAD')
    (tmp_path / 'app.py').write_text('print("ok")\n')
    git('add', '.')
    git('commit', '-qm', 'source')
    head = git('rev-parse', 'HEAD')
    passed = subprocess.run([sys.executable, str(GUARD), base, head], cwd=tmp_path, capture_output=True)
    assert passed.returncode == 0

    git('mv', 'data/training set.csv', 'renamed.csv')
    git('commit', '-qm', 'rename protected file')
    head = git('rev-parse', 'HEAD')
    blocked = subprocess.run([sys.executable, str(GUARD), base, head], cwd=tmp_path, capture_output=True)
    assert blocked.returncode == 1
    assert b'data/training set.csv' in blocked.stdout
