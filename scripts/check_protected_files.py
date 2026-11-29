"""阻止优化 PR 意外改写数据、模型与依赖声明。"""

from __future__ import annotations

import argparse
from pathlib import PurePosixPath
import subprocess


DEPENDENCY_FILES = {
    'requirements.txt', 'dev-requirements.txt', 'environment_md.yml',
    'pyproject.toml', 'poetry.lock', 'uv.lock', 'packages.txt',
}
MODEL_SUFFIXES = {'.pkl', '.pickle', '.pth', '.pt', '.onnx', '.safetensors'}


def protected_paths(paths: list[str]) -> list[str]:
    """返回受保护路径，包含删除、重命名源路径和带空格的文件名。"""
    return [path for path in paths if (
        PurePosixPath(path).parts[:1] in [('data',), ('artifacts',)]
        or PurePosixPath(path).name in DEPENDENCY_FILES
        or PurePosixPath(path).suffix.lower() in MODEL_SUFFIXES
    )]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', help='PR 基准提交 SHA')
    parser.add_argument('head', help='PR 分支提交 SHA')
    args = parser.parse_args()
    # --no-renames 同时列出重命名前后的路径，不能通过移出 data/ 绕过检查。
    changed = subprocess.check_output([
        'git', 'diff', '--name-only', '--no-renames', '-z',
        f'{args.base}...{args.head}', '--',
    ]).decode('utf-8', errors='surrogateescape').split('\0')
    blocked = protected_paths([path for path in changed if path])
    if blocked:
        print('受保护文件发生变更；请将数据/模型/依赖更新拆为专门审核的 PR：')
        for path in blocked:
            print(repr(path))
        return 1
    print('受保护文件检查通过')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
