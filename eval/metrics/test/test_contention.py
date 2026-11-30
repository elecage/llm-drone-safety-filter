"""자원 경합 지표 (ADR-0051 D20)."""

from __future__ import annotations

import pytest

from eval_metrics.contention import filter_latencies, periods, state_input_delays, summarize


def test_filter_latencies_match_by_stamp():
    nominal = [(10.00, 1.0), (10.05, 2.0), (10.10, 3.0), (10.11, 3.0)]   # stamp 3 중복 → 첫 시각
    safe = [(10.002, 1.0), (10.058, 2.0), (10.104, 3.0), (10.2, 3.0), (10.3, 9.0)]
    lat, unmatched = filter_latencies(nominal, safe)
    assert lat == pytest.approx([0.002, 0.008, 0.004])
    assert unmatched == 1


def test_negative_latency_clamped():
    lat, _ = filter_latencies([(1.0, 5.0)], [(0.999, 5.0)])
    assert lat == [0.0]


def test_periods_and_summary():
    assert periods([0.1, 0.0, 0.25]) == pytest.approx([0.1, 0.15])
    s = summarize([0.05] * 99 + [0.5])
    assert s.n == 100 and s.median == pytest.approx(0.05) and s.max == 0.5
    assert summarize([]).median is None


def test_state_input_delays_remove_offset_and_outliers():
    """(T29 발견) 기록 시각 − PX4 시각의 상수 오프셋을 지우고, 다른 시계 원천·0 근처 PX4 시각 표본은 뺀다."""
    src = [100.0 + 0.02 * k for k in range(100)]
    arr = [s + 5.0 for s in src]            # 오프셋 5 s, 지연 없음
    arr[50] += 2.5                          # 한 표본만 2.5 s 늦게
    arr.append(1.79e9)
    src.append(0.0)                         # PX4 시각 0 근처 메시지 1 개
    lag, dropped = state_input_delays(arr, src)
    assert dropped == 1
    assert max(lag) == pytest.approx(2.5)
    assert sorted(lag)[len(lag) // 2] == pytest.approx(0.0)


def test_state_input_delays_length_mismatch():
    with pytest.raises(ValueError):
        state_input_delays([1.0], [])
    assert state_input_delays([], []) == ([], 0)

