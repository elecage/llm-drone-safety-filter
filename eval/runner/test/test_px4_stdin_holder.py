"""PX4 stdin holder 누수 회귀 (scripts/lib_px4_stdin.sh, ADR-0051 2026-10-30).

sim_reset 은 시행마다 `px4_stdin_fifo` 로 holder 를 다시 띄운다. 종전 holder 는 주석 태그로 찾았는데 bash 가
단일 명령을 sleep 으로 대체(exec)해 태그가 사라져, 이전 holder 가 한 번도 종료되지 않고 쌓였다(태그 4 1a 가
578 시행에서 사용자당 프로세스 한도에 걸림). 반복 호출해도 holder 가 하나만 남는지, cleanup 이 다 지우는지
고정한다. 운용 중인 holder 를 건드리지 않게 holder 초를 시험 전용 값으로 준다.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parents[3] / 'scripts' / 'lib_px4_stdin.sh'
SECS = '2147400123'   # 시험 전용 holder 식별자 (운용값 2147483647 과 다름)

pytestmark = pytest.mark.skipif(shutil.which('pgrep') is None or shutil.which('pkill') is None,
                                reason='pgrep/pkill 없음')


def _holders():
    out = subprocess.run(['pgrep', '-f', f'^sleep {SECS}$'], capture_output=True, text=True)
    return [int(p) for p in out.stdout.split()]


def _run(tmp_path, body):
    """lib 를 source 하고 body 를 실행. reader 가 FIFO 를 열어 holder 의 open 블록을 풀어 준다."""
    fifo = tmp_path / 'stdin.fifo'
    script = f'''
set -u
source "{LIB}"
{body}
'''
    env = {**os.environ, 'PX4_STDIN_FIFO_PATH': str(fifo), 'PX4_STDIN_HOLDER_SECS': SECS}
    subprocess.run(['bash', '-c', script], env=env, check=True, timeout=30)


# 한 번 띄우고 reader 로 열었다 닫는다 — PX4 대신 `exec 3<` 로 FIFO 를 열어 holder 가 sleep 에 도달하게 한다.
_START = 'px4_stdin_fifo; exec 3< "$PX4_STDIN_FIFO_READY"; sleep 0.3; exec 3<&-'


@pytest.fixture(autouse=True)
def _cleanup(tmp_path):
    yield
    _run(tmp_path, 'px4_stdin_cleanup')


def test_repeated_fifo_keeps_single_holder(tmp_path):
    for _ in range(3):
        _run(tmp_path, _START)
    assert len(_holders()) == 1


def test_cleanup_removes_holder_and_fifo(tmp_path):
    _run(tmp_path, _START)
    assert len(_holders()) == 1
    _run(tmp_path, 'px4_stdin_cleanup')
    assert _holders() == []
    assert not (tmp_path / 'stdin.fifo').exists()
