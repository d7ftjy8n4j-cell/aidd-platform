"""后台进程的存活探测、取消回收与有界日志读取。"""

import os
from pathlib import Path
import subprocess


def is_process_running(pid: int) -> bool:
    """进度文件不代表进程存活；拒绝会作用于整个进程组的非正 PID。"""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            exit_code = wintypes.DWORD()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))) and exit_code.value == 259
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # Linux 的僵尸进程仍占用 PID，但已不会再写入结果。
    try:
        state = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0]
        return state not in {'Z', 'X'}
    except (OSError, IndexError):
        return True


def terminate_process(process: subprocess.Popen, timeout: float = 5) -> None:
    """先温和退出，再强制终止；两种路径都 wait，避免残留僵尸进程。"""
    if process.poll() is None:
        try:
            process.terminate()
        except ProcessLookupError:
            pass
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=timeout)


def read_log_tail(path: str, max_bytes: int = 8192) -> str:
    """只读取尾部固定字节数，避免错误展示将整个 worker 日志载入内存。"""
    if max_bytes <= 0:
        raise ValueError('max_bytes 必须为正数')
    with open(path, 'rb') as log_file:
        log_file.seek(0, os.SEEK_END)
        log_file.seek(max(0, log_file.tell() - max_bytes))
        return log_file.read(max_bytes).decode('utf-8', errors='replace')
