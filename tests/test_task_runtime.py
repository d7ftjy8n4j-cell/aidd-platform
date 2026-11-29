"""用真实短生命周期子进程验证 worker 退出和强制回收。"""

import os
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from task_runtime import is_process_running, terminate_process, read_log_tail


@pytest.mark.parametrize('pid', [0, -1, True, None])
def test_invalid_pid_is_never_running(pid):
    assert not is_process_running(pid)


def test_cancel_waits_for_real_child_process():
    process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    try:
        assert is_process_running(process.pid)
        terminate_process(process, timeout=2)
        assert process.poll() is not None
        assert not is_process_running(process.pid)
        terminate_process(process, timeout=2)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


@pytest.mark.skipif(os.name == 'nt', reason='POSIX SIGTERM 信号测试')
def test_cancel_kills_and_reaps_unresponsive_worker():
    script = (
        'import signal, time; '
        'signal.signal(signal.SIGTERM, signal.SIG_IGN); '
        'print("ready", flush=True); time.sleep(60)'
    )
    process = subprocess.Popen([sys.executable, '-c', script], stdout=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == 'ready'
        terminate_process(process, timeout=0.2)
        assert process.returncode is not None
        assert not is_process_running(process.pid)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()


def test_progress_file_does_not_keep_dead_worker_alive(tmp_path):
    process = subprocess.Popen([sys.executable, '-c', 'pass'])
    process.wait(timeout=5)
    (tmp_path / 'progress.txt').write_text('0.5\n运行中')
    assert not is_process_running(process.pid)


def test_log_reader_limits_bytes_and_handles_partial_utf8(tmp_path):
    log = tmp_path / 'worker.log'
    log.write_bytes(b'x' * 100_000 + '模拟失败'.encode('utf-8'))
    tail = read_log_tail(str(log), max_bytes=11)
    assert len(tail) <= 11
    assert tail.endswith('拟失败')
