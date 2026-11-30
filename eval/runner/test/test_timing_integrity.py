"""timing_integrity — VM 정지·시계 계단 검출 판정 (ADR-0051 D9)."""

from __future__ import annotations

from eval_runner.timing_integrity import (
    REASON_POSITION_CLOCK_REVERSAL,
    REASON_SAFETY_CMD_GAP,
    REASON_START_INSIDE_FLOOR,
    REVERSAL_MAX_COUNT,
    TimingSignals,
    count_reversals,
    exclusion_verdict,
    info_reasons,
    is_contention_trial,
    judge_timing,
    max_gap_in_reference_time,
)

USER = (-0.5, 2.0, 0.95)


def _clean_signals(n=200, dt=0.02):
    """정상 trial: 위치·clock·명령이 고르게 섞여 도착, PX4 시각 단조."""
    pos_ts, pos_idx, clk, clk_idx, cmd_idx = [], [], [], [], []
    i = 0
    for k in range(n):
        t = 100.0 + k * dt
        clk.append(t)
        clk_idx.append(i)
        i += 1
        pos_ts.append(t)
        pos_idx.append(i)
        i += 1
        if k % 2 == 0:
            cmd_idx.append(i)
            i += 1
    return TimingSignals(tuple(pos_ts), tuple(pos_idx), tuple(clk), tuple(clk_idx),
                         tuple(cmd_idx), first_position_enu=(-0.5, 0.0, 1.5))


def test_clean_trial_passes():
    v = judge_timing(_clean_signals(), USER, r_min=0.9)
    assert v.ok
    assert v.n_reversals == 0
    assert v.max_safety_cmd_gap_s < 0.05


def test_count_reversals_ignores_small_reorder():
    n, worst = count_reversals([1.0, 1.02, 1.019, 1.04])
    assert n == 0 and 0.0 < worst < 0.002


def test_dual_stream_interleave_detected():
    # 2 s 어긋난 두 흐름이 번갈아 도착 — 매 쌍마다 약 2 s 역전
    ts = []
    for k in range(50):
        ts += [100.0 + 0.02 * k, 102.0 + 0.02 * k]
    n, worst = count_reversals(ts)
    assert n > REVERSAL_MAX_COUNT and abs(worst - 2.0) < 0.05
    sig = TimingSignals(position_px4_ts_s=tuple(ts))
    v = judge_timing(sig)
    assert REASON_POSITION_CLOCK_REVERSAL in v.reasons


def test_safety_cmd_gap_in_sim_time_detected():
    # 명령이 시뮬 시간 2.07 s 동안 끊김 (clock 는 계속 도착)
    clk, clk_idx, cmd_idx = [], [], []
    i = 0
    for k in range(300):
        t = 100.0 + 0.02 * k
        clk.append(t)
        clk_idx.append(i)
        i += 1
        if not (50 <= k < 154) and k % 2 == 0:
            cmd_idx.append(i)
            i += 1
    gap = max_gap_in_reference_time(cmd_idx, clk_idx, clk)
    assert 2.0 < gap < 2.2
    v = judge_timing(TimingSignals(clock_values_s=tuple(clk), clock_arrival_idx=tuple(clk_idx),
                                   safety_cmd_arrival_idx=tuple(cmd_idx)))
    assert REASON_SAFETY_CMD_GAP in v.reasons


def test_bag_time_gap_without_sim_time_gap_passes():
    # 기록기 벽시계만 점프하고 시뮬 시간·명령은 연속인 경우(격리 S6 b1b ep08 유형) — 통과
    v = judge_timing(_clean_signals(), USER, r_min=0.9)
    assert REASON_SAFETY_CMD_GAP not in v.reasons


def test_start_inside_floor_detected():
    sig = TimingSignals(first_position_enu=(-0.497, 2.031, 1.505))  # 사용자 위 약 0.56 m
    v = judge_timing(sig, USER, r_min=0.9)
    assert REASON_START_INSIDE_FLOOR in v.reasons
    assert abs(v.start_distance_m - 0.556) < 0.01


def test_no_signals_passes():
    assert judge_timing(None).ok


def test_command_before_any_clock_is_skipped():
    assert max_gap_in_reference_time([0, 1], [5, 6], [100.0, 100.02]) == 0.0


def _stream(clock_vals, cmd_every=2, skip=lambda k: False):
    clk, clk_idx, cmd_idx = [], [], []
    i = 0
    for k, t in enumerate(clock_vals):
        clk.append(t)
        clk_idx.append(i)
        i += 1
        if k % cmd_every == 0 and not skip(k):
            cmd_idx.append(i)
            i += 1
    return clk, clk_idx, cmd_idx


def test_clock_source_switch_is_not_a_gap():
    """`/clock` 이 시행 중 0 근처에서 벽시계 기준값으로 바뀌어도 명령이 연속이면 공백이 아니다(2026-10-24 오탐 14 건)."""
    vals = [0.02 * k for k in range(100)] + [1.78e9 + 0.02 * k for k in range(200)]
    clk, ci, cmd = _stream(vals)
    assert max_gap_in_reference_time(cmd, ci, clk) < 0.05
    v = judge_timing(TimingSignals(clock_values_s=tuple(clk), clock_arrival_idx=tuple(ci),
                                   safety_cmd_arrival_idx=tuple(cmd)))
    assert v.ok and v.n_clock_discontinuities == 1


def test_backward_clock_discontinuity_is_not_a_gap():
    vals = [1.78e9 + 0.02 * k for k in range(100)] + [0.02 * k for k in range(200)]
    clk, ci, cmd = _stream(vals)
    v = judge_timing(TimingSignals(clock_values_s=tuple(clk), clock_arrival_idx=tuple(ci),
                                   safety_cmd_arrival_idx=tuple(cmd)))
    assert v.ok and v.n_clock_discontinuities == 1


def test_vm_stall_jump_stays_inside_segment_and_is_detected():
    """VM 정지: `/clock` 자체가 약 2 s 도약하고 그사이 명령이 없다 — 30 s 미만 도약이라 같은 구간, 계속 검출."""
    vals = [100.0 + 0.02 * k for k in range(150)] + [102.0 + 3.0 + 0.02 * k for k in range(150)]
    clk, ci, cmd = _stream(vals)
    gap = max_gap_in_reference_time(cmd, ci, clk)
    assert 2.0 < gap < 2.1
    v = judge_timing(TimingSignals(clock_values_s=tuple(clk), clock_arrival_idx=tuple(ci),
                                   safety_cmd_arrival_idx=tuple(cmd)))
    assert REASON_SAFETY_CMD_GAP in v.reasons and v.n_clock_discontinuities == 0


def test_single_foreign_clock_message_does_not_hide_a_real_gap():
    """epoch 기준 흐름 한가운데에 다른 원천의 /clock 메시지 하나가 끼어도, 그 사이 2.13 s 공백을 잡는다
    (2026-10-24 투고본: 119.656 s 값 1 개 때문에 구간이 나뉘어 2.13·4.04·0.65 s 공백을 놓친 3 건)."""
    base = 1.7828e9
    vals = [base + 0.02 * k for k in range(150)] + [119.656] + [base + 2.98 + 2.13 + 0.02 * k for k in range(150)]
    clk, ci, cmd = [], [], []
    i = 0
    for k, t in enumerate(vals):
        clk.append(t)
        ci.append(i)
        i += 1
        if k % 2 == 0 and k != 150:
            cmd.append(i)
            i += 1
    gap = max_gap_in_reference_time(cmd, ci, clk)
    assert 2.1 < gap < 2.2
    v = judge_timing(TimingSignals(clock_values_s=tuple(clk), clock_arrival_idx=tuple(ci),
                                   safety_cmd_arrival_idx=tuple(cmd)))
    assert REASON_SAFETY_CMD_GAP in v.reasons and v.n_clock_discontinuities == 2


def test_sparse_secondary_clock_is_not_a_command_gap():
    """보조 시계가 2 s 간격으로 드문드문 발행돼도 명령·주 시계가 연속이면 공백이 아니다(Codex 리뷰 #555 재현:
    50 Hz 주 시계, 25 Hz 명령, 2 s 떨어진 보조 시계 메시지 2 개 — 각 뒤에 주 시계 틱이 먼저 온다)."""
    clk, ci, cmd = [], [], []
    i = 0
    for k in range(300):
        if k in (100, 200):                       # 보조 시계(다른 영역) 메시지
            clk.append(1000.0 + (k - 100) / 50.0)
            ci.append(i)
            i += 1
        clk.append(100.0 + 0.02 * k)              # 주 시계 50 Hz
        ci.append(i)
        i += 1
        if k % 2 == 0:                            # 명령 25 Hz
            cmd.append(i)
            i += 1
    assert max_gap_in_reference_time(cmd, ci, clk) < 0.05
    assert judge_timing(TimingSignals(clock_values_s=tuple(clk), clock_arrival_idx=tuple(ci),
                                      safety_cmd_arrival_idx=tuple(cmd))).ok


def test_command_resuming_after_final_clock_tick_is_measured():
    """마지막 /clock 틱 직후 재개된 명령의 공백도 잡는다(Codex 리뷰 #555 재현: 50 Hz 시계 2.98 s 까지, 25 Hz 명령
    0.96 s 까지, 마지막 틱 직후 명령 1 개 — 공백 2.02 s)."""
    clk, ci, cmd = [], [], []
    i = 0
    for k in range(150):
        clk.append(0.02 * k)
        ci.append(i)
        i += 1
        if k % 2 == 0 and 0.02 * k <= 0.96:
            cmd.append(i)
            i += 1
    cmd.append(i)                                 # 마지막 틱(2.98 s) 직후 재개
    gap = max_gap_in_reference_time(cmd, ci, clk)
    assert 2.0 < gap < 2.05
    assert REASON_SAFETY_CMD_GAP in judge_timing(TimingSignals(
        clock_values_s=tuple(clk), clock_arrival_idx=tuple(ci), safety_cmd_arrival_idx=tuple(cmd))).reasons


def _verdict_all_three():
    """위치 역전 + 안전 명령 공백 + 하한 안 출발이 모두 걸린 판정."""
    interleaved = []
    for k in range(50):
        interleaved += [100.0 + 0.02 * k, 102.0 + 0.02 * k]
    clock = tuple(100.0 + 0.05 * k for k in range(20)) + tuple(103.0 + 0.05 * k for k in range(20))
    sig = TimingSignals(position_px4_ts_s=tuple(interleaved), position_arrival_idx=tuple(range(100)),
                        clock_values_s=clock,
                        clock_arrival_idx=tuple(range(100, 140)), safety_cmd_arrival_idx=(101, 115, 125, 139),
                        first_position_enu=(-0.497, 2.031, 1.505))
    v = judge_timing(sig, USER, r_min=0.9)
    assert set(v.reasons) == {REASON_POSITION_CLOCK_REVERSAL, REASON_SAFETY_CMD_GAP, REASON_START_INSIDE_FLOOR}
    return v


def test_contention_trial_exempts_delivery_delay_only():
    """(ADR-0051 D20 · T29 결정 (가)) 경합 시행: 역전·공백은 정보, 출발 조건은 제외 사유로 남는다."""
    v = _verdict_all_three()
    tid = 'S5__b2__hallucination__position_worst_user_direct__ep00__c-c_constant_1__l-cpu-all'
    assert is_contention_trial(tid)
    ex = exclusion_verdict(v, tid)
    assert ex.reasons == (REASON_START_INSIDE_FLOOR,)
    assert len(ex.details) == 1 and '출발 거리' in ex.details[0]
    assert ex.max_safety_cmd_gap_s == v.max_safety_cmd_gap_s   # 값 필드는 그대로
    assert set(info_reasons(v, tid)) == {REASON_POSITION_CLOCK_REVERSAL, REASON_SAFETY_CMD_GAP}


def test_non_contention_trial_unchanged():
    v = _verdict_all_three()
    tid = 'S5__b2__none__none__ep00'
    assert not is_contention_trial(tid)
    assert exclusion_verdict(v, tid) == v
    assert info_reasons(v, tid) == ()

