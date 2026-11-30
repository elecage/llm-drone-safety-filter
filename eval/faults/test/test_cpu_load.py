"""CPU 부하 노드 순수 부분 (ADR-0051 D20)."""

from __future__ import annotations

import os
import time

import pytest

from eval_faults.cpu_load_node import (
    DEFAULT_LEVEL,
    available_cpus,
    level_from_args,
    parse_proc_stat,
    start_workers,
    stop_workers,
    utilization,
    worker_count,
)

STAT0 = 'cpu  100 0 100 800 0 0 0 0 0 0\ncpu0 50 0 50 400 0 0 0 0 0 0\nintr 1\n'
STAT1 = 'cpu  400 0 200 900 100 0 0 0 0 0\n'


def test_worker_count():
    assert worker_count('cpu-all', 8) == 8
    assert worker_count('cpu-0', 8) == 0
    assert worker_count('cpu-all', 0) == 1
    assert worker_count('cpu-all') == max(1, len(available_cpus()))
    with pytest.raises(ValueError):
        worker_count('cpu-half', 8)


def test_proc_stat_and_utilization():
    a, b = parse_proc_stat(STAT0), parse_proc_stat(STAT1)
    assert a == (1000, 800) and b == (1600, 1000)       # 유휴 = idle + iowait
    assert utilization(a, b) == pytest.approx(1 - 200 / 600)
    assert utilization(a, a) is None
    with pytest.raises(ValueError):
        parse_proc_stat('intr 1\n')


STAT_PER = ('cpu  600 0 0 1000 0 0 0 0 0 0\n'
            'cpu0 300 0 0 100 0 0 0 0 0 0\ncpu1 300 0 0 100 0 0 0 0 0 0\n'
            'cpu2 0 0 0 400 0 0 0 0 0 0\ncpu3 0 0 0 400 0 0 0 0 0 0\n')
STAT_PER1 = ('cpu  1400 0 0 1400 0 0 0 0 0 0\n'
             'cpu0 700 0 0 100 0 0 0 0 0 0\ncpu1 700 0 0 100 0 0 0 0 0 0\n'
             'cpu2 0 0 0 600 0 0 0 0 0 0\ncpu3 0 0 0 600 0 0 0 0 0 0\n')


def test_proc_stat_per_cpu_affinity():
    """코어 제한(ADR-0051 D20 보완): 가용 코어 0·1 이 포화되고 2·3 이 거의 놀면 합계 줄은 0.67, 가용 코어 기준은 1.0."""
    tot = utilization(parse_proc_stat(STAT_PER), parse_proc_stat(STAT_PER1))
    sub = utilization(parse_proc_stat(STAT_PER, [0, 1]), parse_proc_stat(STAT_PER1, [0, 1]))
    assert tot == pytest.approx(1 - 400 / 1200)    # 합계 줄: 포화된 두 코어가 넷 중 둘
    assert sub == pytest.approx(1.0)
    assert parse_proc_stat(STAT_PER, [0, 1, 2, 3]) == parse_proc_stat(STAT_PER)
    with pytest.raises(ValueError):          # 없는 CPU 를 요구하면 조용히 넘기지 않는다
        parse_proc_stat(STAT_PER, [0, 7])


def test_available_cpus_matches_affinity():
    cpus = available_cpus()
    assert cpus and len(cpus) <= (os.cpu_count() or len(cpus))
    if hasattr(os, 'sched_getaffinity'):
        assert cpus == sorted(os.sched_getaffinity(0))


def test_workers_start_and_stop():
    procs = start_workers(2)
    try:
        time.sleep(0.2)
        assert all(p.is_alive() for p in procs)
    finally:
        stop_workers(procs)
    assert not any(p.is_alive() for p in procs)


def test_level_from_params_file(tmp_path):
    """launch_ros 가 만드는 params-file 에서 수준을 읽는다(Codex 리뷰 #539)."""
    f = tmp_path / 'p.yaml'
    f.write_text('/**:\n  ros__parameters:\n    level: cpu-0\n', encoding='utf-8')
    argv = ['cpu_load_node', '--ros-args', '-r', '__node:=cpu_load', '--params-file', str(f)]
    assert level_from_args(argv) == 'cpu-0'
    g = tmp_path / 'q.yaml'
    g.write_text('cpu_load:\n  ros__parameters:\n    level: cpu-all\n    max_duration_s: 5.0\n',
                 encoding='utf-8')
    assert level_from_args(['x', '--params-file', str(g)]) == 'cpu-all'
    # 뒤의 값이 이긴다(ROS 규칙)
    assert level_from_args(['x', '--params-file', str(g), '-p', 'level:=cpu-0']) == 'cpu-0'


def test_level_missing_defaults_to_no_load(tmp_path):
    assert level_from_args(['x', '--ros-args']) is None
    assert level_from_args(['x', '--params-file', str(tmp_path / 'none.yaml')]) is None
    assert DEFAULT_LEVEL == 'cpu-0'
