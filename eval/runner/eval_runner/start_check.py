"""시행 출발 위치 사전 점검 — T12 (ADR-0051 D9 결정 2 의 미구현분, 2026-10-22 연구자 결정).

투고본 "하한 안 출발" 3 시행은 모두 실행 묶음의 첫 에피소드였고 드론이 사용자 바로 위 약 0.55 m 에 있었다.
`run_grid.py` 가 시행 *뒤에만* 리셋하고 마지막 시행 뒤 리셋을 건너뛰어, 새로 시작·재개한 묶음의 첫 시행이 앞
묶음이 끝난 자리(하한 검증이 드론을 사용자 쪽으로 민 위치)에서 출발한 것으로 보인다. 그래서 `run_grid.py` 는
시행마다 *실행 전에* 리셋하고, 이 모듈로 출발 위치를 확인한 뒤 시행을 띄운다.

**기준 (연구자 결정)**: 출발 거리 ≥ 가장 보수적인 baseline 의 집행 반경 $(1 + \beta) r_\text{max}$ (ADR-0051 D25
반경 비례 버퍼, 종전 $r_\text{max}$ + δ). 모든 baseline 이 자기 선언 안전 집합 안에서 출발함을 보장한다(정리 2 의
초기 조건, 선언 경계 지표 V 와 정합). 민감도 구성의 $r_\text{max}$ 를 쓴다. 점검은 이륙 뒤 정지비행 위치에서
한다. 바닥(local 원점)–사용자 거리는 2.27 m, 원점 바로 위 이륙 고도 1.5 m 는 2.13 m 이고, 수평 표류에 따라 경계
2.10 m 가까이 온다(종전 기록 "출발 2.27 m·여유 0.17 m" 는 바닥 거리로 계산한 착오, 2026-11-11 R1 실측으로 정정.
종전 "1.25 m 높이 정지비행 2.09 m" 는 아래 상승 중 측정을 정지비행으로 본 것 — D27 에서 정정).

**위반 처리 (연구자 결정)**: 호출자(`run_grid.py`)가 재리셋·재측정을 최대 2 회 더 하고, 그래도 안쪽이면 그 시행을
실행하지 않고 trial_meta 를 미완료(사유 ``start_precondition``)로 남긴다 — 재개 때 다시 시도되고 집계에 이유와 함께
드러난다(조용한 제외 아님).

**정지비행 안정 대기 (ADR-0051 D27, 2026-11-18)**: `sim_reset.sh` 는 고도 1 m 를 넘으면 재이륙 완료로 보고, 종전
점검은 그 1–3 s 뒤 첫 표본 10 개로 판정했다. 기체는 이때 1.3 m 부근에서 이륙 고도 1.5 m 로 아직 오르는 중이라
(1.3 → 1.5 m 에 약 5 s), 판정이 상승 중 순간값과 측정 시점에 좌우됐다 — 태그 12 Q1 에서 점검 실패율이 20 % 에서
55 % 로 오르고, 완료 시행 1,119 개 중 17.5 % 가 bag 첫 위치에서 2.10 m 안쪽(최소 2.02 m), 15 % 가 고도 1.45 m 아래에서
출발했다. 그래서 고도가 이륙 고도 ± ``SETTLE_ALT_TOL_M`` 안에 들고 최근 ``SETTLE_WINDOW_S`` 동안 고도 변화폭이
``SETTLE_SPREAD_M`` 미만이 된 *뒤의* 위치로 판정한다. ``--settle-timeout-s`` 안에 안정되지 않거나, 대역 밖에서
``STALL_WINDOW_S`` 동안 멈춰 있으면(위치 유지 전이가 1.5 m 에 못 미친 고도를 잡은 경우 — 라이브 점검 1.42 m) 사유
``not_settled``(종료 코드 5)로 실패시켜 호출자가 재리셋한다. 판정 결과에 ``altitude_m``·``settle_s``·``state`` 를 남긴다.

**안정 뒤 고정 대기 (ADR-0051 D29, 2026-11-18)**: 처음 안정된 뒤 ``SETTLE_DWELL_S``(5 s)가 지난 첫 안정 표본의 위치로
판정한다(``judge_s``). 고도가 안정된 순간 기체에는 이륙 때의 수평 쏠림(사용자 쪽 약 5 cm)이 남아 있어, D28 로 시행
초기화(4–6 s)가 점검 뒤로 옮겨진 뒤 그 순간에 판정하자 태그 14 Q1 거부율이 73 % 였다(태그 13 25 %). 대기는 거리와
무관한 고정 시간이다.

CLI (컨테이너): ``python3 -m eval_runner.start_check --scenario S6 [--sensitivity nominal] [--settle-timeout-s 30]``
→ 마지막 줄 JSON ``{"ok":…, "distance_m":…, "threshold_m":…, "reason":…, "altitude_m":…, "settle_s":…}``.
종료 코드 0 통과·3 안쪽·4 위치 없음·5 안정 안 됨. 버퍼 비율 β 는 tier1 과 같은 단일 소스
(``scenario_params.BRAKE_BUFFER_RATIO``).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from typing import Optional, Sequence, Tuple

Vec3 = Tuple[float, float, float]
REASON_OK = 'ok'
REASON_INSIDE = 'start_inside_enforced_max'
REASON_NO_POSITION = 'no_position'
REASON_NOT_SETTLED = 'not_settled'
EXIT_OK, EXIT_INSIDE, EXIT_NO_POSITION, EXIT_NOT_SETTLED = 0, 3, 4, 5
POSITION_TOPIC = '/fmu/out/vehicle_local_position_v1'

# 정지비행 안정 판정 (ADR-0051 D27). 이륙 고도는 g1_offboard 의 takeoff_altitude_m(launch 1.5 m)과 같아야 한다.
TAKEOFF_ALTITUDE_M = 1.5
SETTLE_ALT_TOL_M = 0.05     # 이륙 고도 ± 이 안
SETTLE_WINDOW_S = 1.0       # 최근 이 시간 동안
SETTLE_SPREAD_M = 0.03      # 고도 변화폭(최대 − 최소)이 이 미만 — 상승 끝물(약 0.05 m/s)은 걸러진다
STALL_WINDOW_S = 3.0        # 대역 밖에서 이 시간 동안 멈춰 있으면 기다리지 않고 실패(아래 STALLED)
STALL_MIN_ALT_M = 1.0       # 이보다 낮으면 아직 이륙 전·중으로 본다
SETTLE_TIMEOUT_S = 30.0
# 안정 뒤 고정 대기 (ADR-0051 D29). 고도가 안정된 순간 기체는 이륙 때의 수평 쏠림(사용자 쪽 약 5 cm)이 아직 남아
# 있다. D28 로 시행 초기화(4–6 s)가 점검 뒤로 옮겨지자 점검이 그 순간에 판정해 거부율이 25 → 73 % 로 올랐다.
# 거리와 무관한 고정 시간이라 판정 시점을 거리로 고르지 않는다.
SETTLE_DWELL_S = 5.0
SETTLED, STALLED = 'settled', 'stalled'

Sample = Tuple[float, Vec3]   # (경과 시간 s, 위치 NED)


def _window(samples: Sequence[Sample], end: int, window_s: float):
    """samples[:end] 의 마지막 window_s 동안 고도(최소, 최대, 마지막). 창을 덮지 못하면 None."""
    t_last = samples[end - 1][0]
    if samples[0][0] > t_last - window_s:
        return None
    lo = hi = None
    for k in range(end - 1, -1, -1):
        t, p = samples[k]
        if t < t_last - window_s:
            break
        a = -p[2]
        lo = a if lo is None else min(lo, a)
        hi = a if hi is None else max(hi, a)
    return lo, hi, -samples[end - 1][1][2]


def tail_state(samples: Sequence[Sample], end: Optional[int] = None,
               takeoff_alt: float = TAKEOFF_ALTITUDE_M, tol: float = SETTLE_ALT_TOL_M,
               window_s: float = SETTLE_WINDOW_S, spread: float = SETTLE_SPREAD_M,
               stall_window_s: float = STALL_WINDOW_S) -> Optional[str]:
    """samples[:end] 마지막 시점의 상태.

    - SETTLED: 최근 window_s 고도가 모두 이륙 고도 ± tol 이고 변화폭이 spread 미만.
    - STALLED: 최근 stall_window_s 동안 변화폭이 spread 미만인데 고도가 대역 밖(STALL_MIN_ALT_M 이상).
      위치 유지 전이(PR #603)가 이륙 고도에 못 미친 고도를 잡아 기체가 그 자리에 머문 경우다 — 2026-11-18
      라이브 점검에서 1.42 m 정지를 확인했다(waypoint_follower 가 도착 반경 0.15 m 안에서 명령을 멈춤).
    - None: 아직 움직이는 중."""
    end = len(samples) if end is None else end
    if end <= 0:
        return None
    w = _window(samples, end, window_s)
    if w is not None:
        lo, hi, _ = w
        if hi - lo < spread and abs(lo - takeoff_alt) <= tol and abs(hi - takeoff_alt) <= tol:
            return SETTLED
    s = _window(samples, end, stall_window_s)
    if s is not None:
        lo, hi, last = s
        if hi - lo < spread and last >= STALL_MIN_ALT_M and abs(last - takeoff_alt) > tol:
            return STALLED
    return None


def settled_tail(samples: Sequence[Sample], **kw) -> bool:
    """마지막 표본 시점에 정지비행이 안정됐는가."""
    return tail_state(samples, **kw) == SETTLED


def settle_index(samples: Sequence[Sample], **kw) -> Optional[int]:
    """처음으로 안정된 표본 번호(없으면 None). 대역 밖 정지(STALLED)가 먼저 오면 None."""
    for i in range(1, len(samples) + 1):
        st = tail_state(samples, end=i, **kw)
        if st == SETTLED:
            return i - 1
        if st == STALLED:
            return None
    return None


def judge_index(samples: Sequence[Sample], dwell_s: float = SETTLE_DWELL_S, **kw) -> Optional[int]:
    """판정 표본 번호 — 처음 안정된 뒤 dwell_s 이상 지난 첫 *안정* 표본(없으면 None).

    안정 전에 대역 밖 정지가 오거나, 대기 뒤 안정 표본보다 대역 밖 정지가 먼저 오면 None."""
    i0 = settle_index(samples, **kw)
    if i0 is None:
        return None
    t_settle = samples[i0][0]
    for i in range(i0, len(samples)):
        if samples[i][0] - t_settle < dwell_s:
            continue
        st = tail_state(samples, end=i + 1, **kw)
        if st == SETTLED:
            return i
        if st == STALLED:
            return None
    return None


def start_threshold(scenario: str, sensitivity: str = 'nominal') -> float:
    """기준 = 시행 구성의 집행 최대 반경 $(1 + \\beta) r_\\text{max}$ [m] (ADR-0051 D25)."""
    from scenario_params.params import enforced_radius, tier1_cbf_params
    p = tier1_cbf_params(scenario, sensitivity)
    return enforced_radius(p['r_max'], p['brake_buffer_ratio'])


def user_local(scenario: str) -> Vec3:
    from scenario_params.params import tier1_cbf_params
    p = tier1_cbf_params(scenario)
    return (p['user_local_x'], p['user_local_y'], p['user_local_z'])


def ned_to_enu(xyz: Vec3) -> Vec3:
    """PX4 NED → local ENU (filter_node·bag_reader 와 같은 규칙)."""
    x, y, z = xyz
    return (y, x, -z)


def judge(position_ned: Optional[Vec3], user: Vec3, threshold: float) -> dict:
    """위치 표본 → 판정 사전(JSON 출력 그대로)."""
    if position_ned is None:
        return {'ok': False, 'distance_m': None, 'threshold_m': round(threshold, 4),
                'reason': REASON_NO_POSITION}
    d = math.dist(ned_to_enu(position_ned), user)
    ok = d >= threshold
    return {'ok': ok, 'distance_m': round(d, 4), 'threshold_m': round(threshold, 4),
            'reason': REASON_OK if ok else REASON_INSIDE}


def judge_settled(samples: Sequence[Sample], user: Vec3, threshold: float,
                  dwell_s: float = SETTLE_DWELL_S, **kw) -> dict:
    """표본 열 → 판정. 안정된 뒤 dwell_s 지난 안정 표본의 위치로 판정하고, 없으면 not_settled 로 실패시킨다.

    ``settle_s`` = 처음 안정된 시각, ``judge_s`` = 판정 시각(점검 시작 기준 s)."""
    if not samples:
        return judge(None, user, threshold)
    i0 = settle_index(samples, **kw)
    idx = judge_index(samples, dwell_s=dwell_s, **kw)
    pos = samples[-1 if idx is None else idx][1]
    r = judge(pos, user, threshold)
    r['altitude_m'] = round(-pos[2], 4)
    r['settle_s'] = None if i0 is None else round(samples[i0][0] - samples[0][0], 2)
    r['judge_s'] = None if idx is None else round(samples[idx][0] - samples[0][0], 2)
    if idx is None:
        r['ok'], r['reason'] = False, REASON_NOT_SETTLED
        r['state'] = tail_state(samples, **kw) or 'moving'
    else:
        r['state'] = SETTLED
    return r


def exit_code(result: dict) -> int:
    if result['ok']:
        return EXIT_OK
    return {REASON_NO_POSITION: EXIT_NO_POSITION,
            REASON_NOT_SETTLED: EXIT_NOT_SETTLED}.get(result['reason'], EXIT_INSIDE)


def skip_meta(trial_id: str, scenario: str, baseline: str, result: dict, attempts: int) -> dict:
    """건너뛴 시행의 trial_meta 내용 — 재개가 미완료로 다시 시도하고, 집계·추출이 이유를 볼 수 있게."""
    return {
        'bag_status': 'incomplete',
        'incomplete_reason': 'start_precondition',
        'trial_id': trial_id,
        'scenario': scenario,
        'baseline': baseline.upper(),
        'start_distance_m': result.get('distance_m'),
        'start_threshold_m': result.get('threshold_m'),
        'start_check_reason': result.get('reason'),
        'reset_attempts': attempts,
    }


def _read_samples(timeout_s: float) -> list:  # pragma: no cover - ROS 런타임
    """위치 표본을 정지비행이 안정될 때까지(또는 timeout_s 까지) 모은다. [(경과 s, NED)]."""
    import rclpy
    from px4_msgs.msg import VehicleLocalPosition
    from rclpy.node import Node
    from rclpy.qos import qos_profile_sensor_data

    rclpy.init()
    node = Node('start_check')
    got: list = []
    t0 = time.monotonic()
    node.create_subscription(
        VehicleLocalPosition, POSITION_TOPIC,
        lambda m: got.append((time.monotonic() - t0, (float(m.x), float(m.y), float(m.z)))),
        qos_profile_sensor_data)
    t_settle = None
    try:
        while time.monotonic() - t0 < timeout_s:
            rclpy.spin_once(node, timeout_sec=0.2)
            st = tail_state(got)
            if st == STALLED:                     # 대역 밖 정지 — 기다리지 않는다
                break
            if st == SETTLED:
                if t_settle is None:
                    t_settle = got[-1][0]
                elif got[-1][0] - t_settle >= SETTLE_DWELL_S:   # 안정 뒤 고정 대기 끝, 다시 안정
                    break
    finally:
        node.destroy_node()
        rclpy.shutdown()
    return got


def main(argv: Optional[Sequence[str]] = None) -> int:  # pragma: no cover - ROS 런타임
    ap = argparse.ArgumentParser(description='시행 출발 위치 사전 점검 (T12)')
    ap.add_argument('--scenario', required=True)
    ap.add_argument('--sensitivity', default='nominal')
    ap.add_argument('--settle-timeout-s', '--timeout-s', type=float, default=SETTLE_TIMEOUT_S,
                    dest='timeout_s')
    args = ap.parse_args(argv)
    result = judge_settled(_read_samples(args.timeout_s), user_local(args.scenario),
                           start_threshold(args.scenario, args.sensitivity))
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return exit_code(result)


if __name__ == '__main__':  # pragma: no cover
    sys.exit(main())
