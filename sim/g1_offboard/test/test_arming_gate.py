"""HeightSettleGate 단위 시험 — 태그 5 1a ulog 의 지상 고도 추정 궤적을 본뜬 입력."""

from g1_offboard.arming_gate import HeightSettleGate


def feed(gate, samples, t0=0.0, dt=0.1):
    """(z, vz) 를 t0 부터 dt 간격으로 넣고 마지막 시각을 돌려준다."""
    t = t0
    for z, vz in samples:
        gate.add(t, z, vz, True)
        t += dt
    return t - dt


def test_stable_ground_settles_after_hold():
    g = HeightSettleGate(hold_s=3.0)
    g.reset(0.0)
    t = feed(g, [(0.05, 0.0)] * 29)          # 0–2.8 s
    assert not g.settled(t)
    t = feed(g, [(0.05, 0.0)] * 3, t0=t + 0.1)   # 3.1 s
    assert g.settled(t) and g.ready(t)


def test_drift_like_tag5_hold_trial_blocks_arming():
    # 03_22_36.ulg: 3–11 s 동안 추정 z 가 +0.18 → −0.30 으로 vz ≈ 0.2–0.27 m/s 로 흐른다.
    g = HeightSettleGate()
    g.reset(0.0)
    zs = [0.18 - 0.025 * i for i in range(80)]   # 8 s, vz 0.25 m/s
    t = feed(g, [(z, 0.25) for z in zs])
    assert not g.settled(t)
    assert not g.ready(t)


def test_slow_creep_under_vz_threshold_blocked_by_range():
    # |vz| 는 상한 아래(0.04 m/s)지만 3 s 동안 0.12 m 흐르면 안정이 아니다.
    g = HeightSettleGate()
    g.reset(0.0)
    t = feed(g, [(0.004 * i, 0.04) for i in range(40)])
    assert not g.settled(t)


def test_invalid_or_fast_sample_restarts_run():
    g = HeightSettleGate(hold_s=3.0)
    g.reset(0.0)
    for i in range(25):
        g.add(i * 0.1, 0.0, 0.0, True)
    g.add(2.5, 0.0, 0.0, False)              # 무효 표본 — 연속 구간 리셋
    for i in range(26, 50):
        g.add(i * 0.1, 0.0, 0.0, True)
    assert not g.settled(4.9)                # 리셋 뒤 2.3 s
    for i in range(50, 60):
        g.add(i * 0.1, 0.0, 0.0, True)
    assert g.settled(5.9)


def test_samples_before_reset_ignored():
    g = HeightSettleGate(hold_s=3.0)
    for i in range(50):
        g.add(i * 0.1, 0.0, 0.0, True)       # reset 전 — 무시
    g.reset(5.0)
    assert not g.settled(5.0)
    assert not g.ready(5.0)


def test_timeout_allows_arming():
    g = HeightSettleGate(timeout_s=45.0)
    g.reset(10.0)
    assert not g.ready(54.9)
    assert g.ready(55.0) and g.timed_out(55.0) and not g.settled(55.0)


def test_sample_gap_restarts_run():
    # Codex 리뷰 #576: 전달이 끊긴 뒤 첫 표본으로 바로 안정 판정하면 안 된다.
    g = HeightSettleGate(hold_s=3.0, max_gap_s=0.5)
    g.reset(0.0)
    g.add(0.0, 0.0, 0.0, True)
    g.add(4.0, 0.3, 0.0, True)
    assert not g.settled(4.0)
    t = feed(g, [(0.3, 0.0)] * 31, t0=4.1)   # 4.1–7.1 s 연속
    assert g.settled(t)


def test_stale_last_sample_not_settled():
    g = HeightSettleGate(hold_s=3.0, max_gap_s=0.5)
    g.reset(0.0)
    t = feed(g, [(0.0, 0.0)] * 35)           # 0–3.4 s
    assert g.settled(t)
    assert not g.settled(t + 1.0)            # 이후 표본 없음


def test_arming_action_aligns_offset_ground_then_arms():
    from g1_offboard.arming_gate import ARM_ALIGN, ARM_GO, ARM_WAIT, arming_action
    # 스모크 smoke_tag6 첫 시행: 안정 뒤 지면 local z +0.178 → 원점 재설정.
    assert arming_action(False, False, 0.178, 0) == ARM_WAIT
    assert arming_action(True, False, 0.178, 0) == ARM_ALIGN
    assert arming_action(True, False, 0.01, 1) == ARM_GO
    assert arming_action(True, False, -0.06, 1) == ARM_ALIGN


def test_arming_action_gives_up_after_attempts_or_timeout():
    from g1_offboard.arming_gate import ARM_GO, arming_action
    assert arming_action(True, False, 0.2, 3) == ARM_GO       # 시도 상한
    assert arming_action(False, True, 0.2, 0) == ARM_GO       # 대기 상한
