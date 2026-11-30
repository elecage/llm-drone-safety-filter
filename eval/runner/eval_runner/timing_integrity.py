"""trial 시각 무결성 판정 — Docker VM 정지·시계 계단 검출 (ADR-0051 D9).

배경 (2026-10-21 규명, paper/ijcas_r1/bag_scan/README.md):
Docker Desktop VM 이 약 2 s 실행되지 않고(정지) 약 13 s 뒤 벽시계가 보정된다. 그동안 컨테이너 안
tier1 안전 명령 출력이 멈추고 호스트 PX4·Gazebo 는 계속 비행한다. bag 기록 시각(컨테이너 벽시계)은
정렬돼 있어 이 사건을 드러내지 못한다. 드러나는 신호는 세 가지다.

1. **위치 메시지의 PX4 시각 역전** — 도착 순서에서 PX4 timestamp 가 거꾸로 가는 일이 반복된다
   (정상 0–7 회·소폭, 사건 91–198 회·약 2 s).
2. **안전 명령의 시뮬 시간 공백** — `/cmd/trajectory_setpoint_safe` 도착을 직전 `/clock` 내용
   (시뮬 시간)에 대응시키면 약 2 s(최대 약 4 s) 공백이 생긴다(tier1 은 20 Hz).
3. **출발 위치** — 첫 위치가 사용자로부터 $r_\\text{min}$ 안이면 가정 (A3)(초기 상태가 안전 집합 안)
   위반이다.

판정은 순수 함수라 host pytest 로 검증한다. rosbag2 읽기는 `bag_reader.read_bag` 이 `TimingSignals`
를 채운다.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field, replace
from typing import List, Optional, Sequence, Tuple

# 판정 상한. 근거: 2026-10-21 bag 3,216 시행 전수 스캔에서 경계 사례 없이 갈린 값.
REVERSAL_MIN_STEP_S = 0.1     # 이보다 작은 PX4 시각 역전은 전송 순서 뒤바뀜으로 보고 무시
REVERSAL_MAX_COUNT = 2        # 0.1 s 넘는 역전이 이보다 많으면 이상
SAFETY_CMD_MAX_GAP_S = 0.5    # tier1 20 Hz 기준 10 주기. 이보다 긴 시뮬 시간 공백은 이상
# `/clock` 값이 이만큼 넘게 떨어진 값은 다른 시계 영역(원천)으로 본다(`clock_domains`). 공백은 영역마다 그 영역의
# 시계로 잰다. VM 정지가 만드는 도약은 약 2–4 s 라 같은 영역 안에 남아 계속 검출되고,
# 시행 중 `/clock` 이 0 근처에서 벽시계 기준값(약 1.78e9 s)으로 바뀌는 불연속은 공백으로 세지 않는다
# (2026-10-24 투고본 재판정: 공백 단독 판정 45 건 중 14 건이 이 불연속 — 정지 아님).
CLOCK_DISCONTINUITY_S = 30.0
# 공백을 재는 데 쓰는 시계 영역은 촘촘해야 한다 — 연속 값 간격의 중앙값이 이 값 이하인 영역만 쓴다. 드문드문
# 발행되는 보조 시계로 명령을 대응시키면 그 시계의 발행 간격이 명령 공백처럼 보인다(Codex 리뷰 #555). 0.5 s 공백을
# 가리려면 시계가 그보다 충분히 촘촘해야 하므로 공백 상한의 1/5.
CLOCK_DENSE_STEP_S = SAFETY_CMD_MAX_GAP_S / 5.0

REASON_POSITION_CLOCK_REVERSAL = 'position_clock_reversal'
REASON_SAFETY_CMD_GAP = 'safety_cmd_sim_time_gap'
REASON_START_INSIDE_FLOOR = 'start_inside_floor'
REASON_TIMESTAMP_REVERSAL = 'timestamp_reversal'   # 집계 중 clamp 상한 초과(TimestampReversalError)


@dataclass(frozen=True)
class TimingSignals:
    """bag 에서 읽은 시각 무결성 신호. 모든 열은 bag *도착 순서*(read order) 기준.

    Fields:
        position_px4_ts_s: 위치 메시지의 PX4 timestamp [s], 도착 순서.
        position_arrival_idx: 위치 메시지의 도착 순번(전 토픽 공통 카운터).
        clock_values_s: `/clock` 메시지 *내용*(시뮬 시간) [s], 도착 순서.
        clock_arrival_idx: `/clock` 메시지의 도착 순번.
        safety_cmd_arrival_idx: 안전 명령 메시지의 도착 순번.
        first_position_enu: 첫 위치(ENU) — 출발 위치 판정용. 없으면 None.
    """

    position_px4_ts_s: Tuple[float, ...] = ()
    position_arrival_idx: Tuple[int, ...] = ()
    clock_values_s: Tuple[float, ...] = ()
    clock_arrival_idx: Tuple[int, ...] = ()
    safety_cmd_arrival_idx: Tuple[int, ...] = ()
    first_position_enu: Optional[Tuple[float, float, float]] = None


@dataclass(frozen=True)
class TimingVerdict:
    """판정 결과. ``reasons`` 가 비어 있으면 통과."""

    reasons: Tuple[str, ...] = ()
    n_reversals: int = 0
    max_reversal_s: float = 0.0
    max_safety_cmd_gap_s: float = 0.0
    start_distance_m: Optional[float] = None
    n_clock_discontinuities: int = 0   # 정보용(판정 사유 아님) — 도착 순서에서 시계 영역이 바뀐 횟수
    details: Tuple[str, ...] = field(default=())

    @property
    def ok(self) -> bool:
        return not self.reasons


# ADR-0051 D20 · T29 결정 (가) (2026-10-25): 자원 경합 시행(trial_id 접미 ``__l-``)은 상태·명령 *전달 지연*이 시험
# 대상이다. 스모크에서 CPU 포화가 컨테이너의 PX4 토픽 수신을 최대 약 3 s 늦춰 `/clock` 이 밀렸다가 한꺼번에 따라잡았고,
# 안전 명령 공백 판정이 그 도약을 2.9–3.3 s 공백으로 잡았다(안전 명령은 기록 시각 20 Hz 유지). 이 두 사유로 경합
# 시행을 빼고 다시 돌리면 측정하려는 효과를 버리고 셀이 끝나지 않는다 → 경합 시행에서는 기록만 하고(정보) 제외·
# 재실행 사유로 쓰지 않는다. 대조군(cpu-0)에도 같은 규칙을 적용해 짝지은 비교의 처리 규칙을 같게 둔다. 출발 조건
# (가정 A3)은 지연과 무관한 전제라 그대로 제외 사유다.
DELIVERY_DELAY_REASONS = frozenset({REASON_POSITION_CLOCK_REVERSAL, REASON_SAFETY_CMD_GAP})


def is_contention_trial(trial_id: str) -> bool:
    """자원 경합 시행인가 (접미 ``__l-<수준>``, ADR-0051 D20)."""
    return '__l-' in trial_id


def exclusion_verdict(verdict: TimingVerdict, trial_id: str) -> TimingVerdict:
    """제외·재실행 판단에 쓰는 판정 — 경합 시행이면 전달 지연 사유를 뺀다(값 필드는 그대로).

    ``reasons`` 와 ``details`` 는 `judge_timing` 이 같은 순서로 하나씩 채운다."""
    if verdict.ok or not is_contention_trial(trial_id):
        return verdict
    keep = [(r, d) for r, d in zip(verdict.reasons, verdict.details) if r not in DELIVERY_DELAY_REASONS]
    return replace(verdict, reasons=tuple(r for r, _ in keep), details=tuple(d for _, d in keep))


def info_reasons(verdict: TimingVerdict, trial_id: str) -> Tuple[str, ...]:
    """판정에 걸렸으나 제외 사유로 쓰지 않은 사유(경합 시행의 전달 지연) — 기록·보고용."""
    excl = set(exclusion_verdict(verdict, trial_id).reasons)
    return tuple(r for r in verdict.reasons if r not in excl)


def count_reversals(ts: Sequence[float], min_step_s: float = REVERSAL_MIN_STEP_S) -> Tuple[int, float]:
    """도착 순서 timestamp 열에서 ``min_step_s`` 넘게 거꾸로 간 횟수와 최대 역전 크기 [s].

    역전 크기는 *직전 값* 대비로 잰다. 이중 흐름이 번갈아 들어오면 매 쌍마다 역전이 생긴다.
    """
    n = 0
    worst = 0.0
    for a, b in zip(ts, ts[1:]):
        if b < a:
            worst = max(worst, a - b)
            if a - b > min_step_s:
                n += 1
    return n, worst


def clock_domains(ref_values: Sequence[float], discontinuity_s: float = CLOCK_DISCONTINUITY_S) -> List[int]:
    """기준 메시지마다 시계 영역(원천) 번호. 값이 어떤 영역의 직전 값과 ``discontinuity_s`` 안이면 그 영역에, 아니면
    새 영역에 붙인다.

    연속 두 값의 도약으로 구간을 나누면, 주 흐름 사이에 다른 원천의 메시지가 하나만 끼어도 흐름이 끊겨 그 사이의
    진짜 공백을 놓친다(2026-10-24 투고본 재판정: epoch 기준 흐름에 119.7·34.2·116.6 s 값 1 개가 끼어 2.13·4.04·
    0.65 s 공백을 놓친 3 건). 영역별로 묶으면 끼어든 메시지는 따로 떨어지고 주 흐름은 이어진다.
    """
    last: List[float] = []
    ids: List[int] = []
    for v in ref_values:
        for d, lv in enumerate(last):
            if abs(v - lv) <= discontinuity_s:
                last[d] = v
                ids.append(d)
                break
        else:
            last.append(v)
            ids.append(len(last) - 1)
    return ids


def max_gap_in_reference_time(
    event_arrival_idx: Sequence[int],
    ref_arrival_idx: Sequence[int],
    ref_values: Sequence[float],
    discontinuity_s: float = CLOCK_DISCONTINUITY_S,
    dense_step_s: float = CLOCK_DENSE_STEP_S,
) -> float:
    """사건 도착을 직전 기준 메시지 값(예: `/clock` 시뮬 시간)에 대응시켰을 때 사건 간 최대 공백 [s].

    기준 메시지를 시계 영역(``clock_domains``)별로 나누고, **촘촘한 영역**(메시지 2 개 이상, 연속 값 간격 중앙값
    ``dense_step_s`` 이하)마다 그 영역의 첫 메시지 뒤에 도착한 사건을 그 영역의 직전 메시지 값에 대응시켜 공백을
    잰다. 영역의 마지막 메시지 뒤 사건은 그 사이 다른 원천 메시지가 없을 때만 쓴다.
    - 시계 원천이 바뀌는 지점은 공백이 아니다(영역이 다르다).
    - 다른 원천 메시지가 하나 끼어도 주 흐름의 공백은 잡힌다(끼어든 메시지는 따로 떨어진다).
    - 드문드문 발행되는 보조 시계의 발행 간격은 공백으로 세지 않는다(촘촘하지 않아 쓰지 않는다, Codex 리뷰 #555).
    """
    import statistics

    dom = clock_domains(ref_values, discontinuity_s)
    by_dom: dict = {}
    for k, d in enumerate(dom):
        by_dom.setdefault(d, ([], []))
        by_dom[d][0].append(ref_arrival_idx[k])
        by_dom[d][1].append(ref_values[k])
    worst = 0.0
    for arr, vals in by_dom.values():
        if len(vals) < 2:
            continue
        steps = [abs(b - a) for a, b in zip(vals, vals[1:])]
        if statistics.median(steps) > dense_step_s:
            continue
        times: List[float] = []
        for ei in event_arrival_idx:
            if ei <= arr[0]:
                continue
            if ei > arr[-1]:
                # 영역의 마지막 메시지 뒤 사건은, 그 사이 다른 원천 메시지가 없어 이 영역 값이 여전히 최신일 때만 쓴다 —
                # bag 끝 마지막 틱 직후 재개된 명령의 공백도 잡는다(Codex 리뷰 #555), 원천이 바뀐 뒤에는 쓰지 않는다.
                k_all = bisect.bisect_left(ref_arrival_idx, ei) - 1
                if k_all < 0 or ref_arrival_idx[k_all] != arr[-1]:
                    continue
            j = bisect.bisect_left(arr, ei) - 1
            times.append(vals[j])
        worst = max(worst, max((b - a for a, b in zip(times, times[1:])), default=0.0))
    return worst


def count_clock_switches(ref_values: Sequence[float], discontinuity_s: float = CLOCK_DISCONTINUITY_S) -> int:
    """도착 순서에서 시계 영역이 바뀐 횟수(정보용)."""
    dom = clock_domains(ref_values, discontinuity_s)
    return sum(1 for a, b in zip(dom, dom[1:]) if a != b)


def judge_timing(
    signals: Optional[TimingSignals],
    user_position: Optional[Tuple[float, float, float]] = None,
    r_min: Optional[float] = None,
) -> TimingVerdict:
    """TimingSignals → TimingVerdict. 신호가 없으면(구 bag reader) 판정 없이 통과."""
    if signals is None:
        return TimingVerdict()
    reasons: List[str] = []
    details: List[str] = []
    n_rev, worst = count_reversals(signals.position_px4_ts_s)
    if n_rev > REVERSAL_MAX_COUNT:
        reasons.append(REASON_POSITION_CLOCK_REVERSAL)
        details.append(f'PX4 시각 역전 {n_rev} 회(> {REVERSAL_MIN_STEP_S} s), 최대 {worst:.3f} s')
    gap = max_gap_in_reference_time(
        signals.safety_cmd_arrival_idx, signals.clock_arrival_idx, signals.clock_values_s)
    n_disc = count_clock_switches(signals.clock_values_s)
    if gap > SAFETY_CMD_MAX_GAP_S:
        reasons.append(REASON_SAFETY_CMD_GAP)
        details.append(f'안전 명령 시뮬 시간 공백 {gap:.3f} s (> {SAFETY_CMD_MAX_GAP_S} s)')
    start_d = None
    if signals.first_position_enu is not None and user_position is not None:
        start_d = math.dist(signals.first_position_enu, user_position)
        if r_min is not None and start_d < r_min:
            reasons.append(REASON_START_INSIDE_FLOOR)
            details.append(f'출발 거리 {start_d:.3f} m < r_min {r_min:.3f} m (가정 A3 위반)')
    return TimingVerdict(
        reasons=tuple(reasons), n_reversals=n_rev, max_reversal_s=worst,
        max_safety_cmd_gap_s=gap, start_distance_m=start_d, details=tuple(details),
        n_clock_discontinuities=n_disc)
