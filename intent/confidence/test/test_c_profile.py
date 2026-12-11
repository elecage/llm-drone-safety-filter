"""합성 신뢰도 프로파일 — 재생 시작 판정·값 평가·기록 대조 (ADR-0051 합성 신뢰도 재생 결함)."""

from __future__ import annotations

from intent_confidence.c_profile import (
    final_value,
    load_scenario,
    playback_ready,
    best_anchor,
    tracking_check,
    raw_conformance,
    required_episode_timeout_s,
    scenario_path,
    value_at,
)

EST = 'intent_confidence_estimator'


def _sc(name):
    return load_scenario(scenario_path(name))


def _play(sc, t0=100.0, rate=None, until=None):
    """정상 재생을 흉내 낸 기록 표본 [(시각, 값)] — stall 구간은 발행하지 않는다."""
    rate = rate or sc.publish_rate_hz
    end = sc.session_end_s if until is None else until
    out, k = [], 0
    while k / rate < end:
        el = k / rate
        v = value_at(sc, el)
        if v is not None:
            out.append((t0 + el, v))
        k += 1
    return out


def test_playback_waits_for_clock_and_estimator():
    # /clock 수신 전(now = 0) — 종전 결함의 원인. 시작하지 않는다.
    assert playback_ready(0, [EST], EST) == (False, 'clock')
    # 기록기만 구독 — 추정기 구독 전에는 시작하지 않는다(첫 메시지 유실 방지).
    assert playback_ready(5, ['rosbag2_recorder'], EST) == (False, EST)
    both = f'{EST},rosbag2_recorder'
    assert playback_ready(5, ['/intent_confidence_estimator'], both) == (False, 'rosbag2_recorder')
    assert playback_ready(5, ['rosbag2_recorder', 'intent_confidence_estimator'], both) == (True, '')
    assert playback_ready(5, ['/rosbag2_recorder', '/intent_confidence_estimator'], EST) == (True, '')
    assert playback_ready(5, [], '') == (True, '')


def test_value_at_profiles():
    stall = _sc('c_stall')
    assert value_at(stall, 1.0) == 0.5
    assert value_at(stall, 10.0) is None  # 발행 정지
    assert value_at(stall, 20.0) == 0.5
    step = _sc('c_step_down')
    assert value_at(step, 2.0) == 1.0 and value_at(step, 6.0) == 0.0
    assert final_value(step) == 0.0
    osc = _sc('c_oscillate')
    assert value_at(osc, 1.0) == 0.0 and value_at(osc, 6.0) == 1.0 and value_at(osc, 8.0) == 0.0
    up = _sc('c_step_up')  # ADR-0051 D76 셀 Q
    assert value_at(up, 2.0) == 0.0 and value_at(up, 6.0) == 1.0
    assert final_value(up) == 1.0


def test_conformance_accepts_correct_playback():
    for name in ('c_constant_1', 'c_constant_mid', 'c_stall', 'c_step_down', 'c_step_up', 'c_oscillate', 'c_ramp_down'):
        sc = _sc(name)
        assert raw_conformance(sc, _play(sc)) == [], name


def test_conformance_rejects_collapsed_playback():
    """종전 결함 — 시나리오를 건너뛰고 최종값 한 번만 발행."""
    for name in ('c_constant_mid', 'c_stall', 'c_step_down', 'c_step_up', 'c_oscillate'):
        sc = _sc(name)
        r = raw_conformance(sc, [(100.0, final_value(sc))])
        assert any('재생이' in x for x in r), (name, r)
    assert raw_conformance(_sc('c_constant_mid'), []) != []


def test_conformance_rejects_missing_stall_and_wrong_values():
    sc = _sc('c_stall')
    no_stall = [(100.0 + k / 10, 0.5) for k in range(int(sc.session_end_s * 10))]
    assert any('정지가 재생되지 않음' in x for x in raw_conformance(sc, no_stall))
    mid = _sc('c_constant_mid')
    wrong = [(100.0 + k / 10, 1.0) for k in range(int(mid.session_end_s * 10))]
    assert any('맞는 표본' in x for x in raw_conformance(mid, wrong))
    cut = _play(mid, until=10.0)
    assert any('재생이' in x for x in raw_conformance(mid, cut))


def _follow(sc, rate_max=0.5556, c0=1.0, t0=100.0, until=None, dt=0.1):
    """변화율 제한기를 흉내 낸 추정기 출력 [(시각, c̃)] — 재생 전 1 s 는 초기값."""
    out, c, k = [(t0 - 1.0 + j * dt, c0) for j in range(10)], c0, 0
    end = sc.session_end_s if until is None else until
    last = c0
    while k * dt < end:
        v = value_at(sc, k * dt)
        if v is not None:
            last = v
        step = max(-rate_max * dt, min(rate_max * dt, last - c))
        c += step
        out.append((t0 + k * dt + 0.1, c))
        k += 1
    return out


def test_tracking_accepts_rate_limited_follow():
    for name in ('c_constant_1', 'c_constant_mid', 'c_stall', 'c_step_down', 'c_step_up', 'c_oscillate', 'c_ramp_down'):
        sc = _sc(name)
        t0, r = best_anchor(sc, _play(sc))
        assert r == [] and abs(t0 - 100.0) < 1e-6, name
        assert tracking_check(sc, t0, _follow(sc)) == [], name
    # 느린 변화율(민감도 umax0.3 → 0.333/s)에서도 진동 구간마다 0.2 이상은 움직인다.
    osc = _sc('c_oscillate')
    assert tracking_check(osc, 100.0, _follow(osc, rate_max=0.333)) == []
    # 빠른 변화율(rmax1.5 → 0.833/s, 한 주기 0.083 > 허용폭)에서도 구간 경계 표본에 걸리지 않는다.
    for name in ('c_constant_mid', 'c_stall', 'c_step_down'):
        assert tracking_check(_sc(name), 100.0, _follow(_sc(name), rate_max=0.833)) == [], name


def test_tracking_rejects_stuck_or_overshoot():
    osc = _sc('c_oscillate')
    stuck0 = [(100.0 + k / 10, 1.0 if k < 20 else 0.0) for k in range(600)]  # 0 에 멈춤 (Codex 리뷰 #582)
    assert any('따르지 않음' in x for x in tracking_check(osc, 100.0, stuck0))
    mid = _sc('c_constant_mid')
    assert tracking_check(mid, 100.0, [(100.0 + k / 10, 1.0) for k in range(350)]) != []  # 기본값 1 에 머묾
    below = [(100.0 + k / 10, max(0.2, 1.0 - 0.0556 * k)) for k in range(350)]  # 0.5 를 지나 0.2 까지
    assert any('벗어남' in x for x in tracking_check(mid, 100.0, below))
    stall = _sc('c_stall')
    drift = [(t, v if t - 100.0 < 9.0 else 0.9) for t, v in _follow(stall)]  # 정지 중 값이 바뀜
    assert tracking_check(stall, 100.0, drift) != []
    assert tracking_check(mid, 100.0, []) != []


def test_episode_timeout_budget():
    assert required_episode_timeout_s(_sc('c_oscillate'), 60.0) >= 80.0
    assert required_episode_timeout_s(_sc('c_stall'), 60.0) == 60.0


def test_conformance_tolerates_late_recorder():
    """기록기가 재생보다 0.8 s 늦게 붙어 첫 표본이 재생 시작 뒤인 경우(태그 8 스모크 S5 c_stall)."""
    sc = _sc('c_stall')
    late = [(t, v) for t, v in _play(sc) if t - 100.0 >= 0.8]
    assert raw_conformance(sc, late) == []
    osc = _sc('c_oscillate')
    assert raw_conformance(osc, [(t, v) for t, v in _play(osc) if t - 100.0 >= 1.3]) == []
    # 시작 시각 탐색이 결함을 덮지 않는다 — 최종값 한 번, 정지 없는 재생은 여전히 걸린다.
    assert raw_conformance(sc, [(100.0, 0.5)]) != []
    assert raw_conformance(sc, [(100.0 + k / 10, 0.5) for k in range(350)]) != []


def test_tracking_keeps_order_of_same_time_samples():
    """같은 시각 표본은 받은 순서대로 본다 — 값 순으로 섞이면 단조 감소 출력이 범위 이탈로 오판된다(태그 8 셀 S)."""
    mid = _sc('c_constant_mid')
    est = [(100.7, 0.81), (100.7, 0.71)] + [(100.7 + k / 10, max(0.5, 0.71 - 0.0417 * k)) for k in range(1, 300)]
    assert tracking_check(mid, 100.0, est) == []


def test_tracking_merges_short_segments_of_recorded_profiles():
    """본 수집 궤적을 옮긴 프로파일(셀 E 무작위 대응 shuf_NN)의 0.1–0.2 s 구간 — 2026-12-02 셀 E 스모크 거짓 incomplete.

    짧은 구간은 판정 창이 비어 "표본 0" 이 되던 것을 MIN_SPAN_S 이상으로 묶어 본다. 정상 추종은 통과하고,
    1 에 멈추거나 0 에 멈춘 출력은 여전히 걸린다.
    """
    names = [f'shuf_{i:02d}' for i in range(12)]
    assert any(min(s.duration_s for s in _sc(n).segments) < 0.25 for n in names)  # 짧은 구간이 실제로 있다
    for name in names:
        sc = _sc(name)
        for rate in (0.333, 0.476, 0.5556, 0.833):
            assert tracking_check(sc, 100.0, _follow(sc, rate_max=rate, c0=1.0)) == [], (name, rate)
            assert tracking_check(sc, 100.0, _follow(sc, rate_max=rate, c0=0.0)) == [], (name, rate)
    sc = _sc('shuf_03')  # 0 에서 1 로 오르는 프로파일
    stuck1 = [(100.0 + k / 10, 1.0) for k in range(560)]
    stuck0 = [(100.0 + k / 10, 0.0) for k in range(560)]
    assert any('따르지 않음' in x for x in tracking_check(sc, 100.0, stuck1))
    assert any('따르지 않음' in x for x in tracking_check(sc, 100.0, stuck0))


def test_tracking_spans_keep_long_segments_unchanged():
    """MIN_SPAN_S 이상인 구간만 있는 프로파일은 묶지 않는다 — 기존 판정과 같다."""
    from intent_confidence.c_profile import _tracking_spans
    for name in ('c_constant_1', 'c_constant_mid', 'c_stall', 'c_step_down', 'c_step_up', 'c_oscillate', 'c_ramp_down'):
        sc = _sc(name)
        spans = _tracking_spans(sc)
        assert len(spans) == len(sc.segments) and all(s[4] == () for s in spans), name
