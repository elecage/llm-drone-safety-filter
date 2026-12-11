# -*- coding: utf-8 -*-
"""ADR-0051 D35 참값 분석 순수 함수 — 좌표 변환 · 보간 · 상태 나이 · 참값 경로 지연 · 벽 틈.

rosbag2 의존이 없어 host 에서 시험한다(``test_truth_lib.py``). bag 읽기와 시행 집계는 ``truth_error.py``.

## 좌표 변환 (Gazebo world ENU ↔ PX4 local)

- 참값: Gazebo ``/world/livingroom_base/pose/info`` 의 기체 모델 원점 자세(world ENU).
- PX4 추정: ``vehicle_local_position_v1`` 의 (x, y, z) NED → ENU 는 (y, x, −z) (``bag_reader.ned_to_enu``).
- local ENU = world ENU − spawn. spawn = ``scenario_params.spawn_params(location)`` (거실 (0.5, −0.5, 0.15)) 로,
  tier1 이 사용자 위치를 local 로 바꿀 때 쓰는 값과 같다(``tier1_local_params`` = world − spawn). 그래서
  ``truth_local − p_px4`` 는 tier1 이 쓰는 드론–사용자 거리에 들어가는 오차 그대로다(EKF 원점이 spawn 과 어긋난
  상수 오프셋도 ε 에 포함). 상수 오프셋을 따로 보려고 시행 첫 1 s 중앙 오프셋(``start_offset``)을 함께 낸다.
- 회전은 없다고 둔다(PX4 GZBridge 가 world ENU 를 NED 로 축만 바꿔 넘기고, SITL 자력계도 같은 world 기준).
  태그 5 ulog 참값 비교의 "수평 고정 차이 = spawn, 시행 내 변동 최대 약 5 cm"(ADR-0051 풀런 점검 태그 5)와 맞다.
- 기준점: 참값은 모델 원점(``sim/models/px4vision_indoor/model.sdf`` 링크 자세 0), PX4 는 EKF 기체 원점. 두 점이
  다르면 상수에 가까운 오프셋으로 나타난다(스모크 시작 오프셋 점검 대상).
"""
from __future__ import annotations

import bisect
import math
from typing import List, Optional, Sequence, Tuple

Vec3 = Tuple[float, float, float]

# W27 벽 접촉 판정과 같은 기하 (paper/ijcas_r1/analysis/fullrun/t16/q3/wall_gap.py 에서 옮김 — 그 스크립트는
# import 시 실행되므로 상수만 복제). 북쪽 벽 방 쪽 면 world y 2.0 m, 기체 충돌 상자 반폭 0.235 m, 로터 원판.
WALL_Y = 2.0
BOX_H = 0.235
ROTORS = [(0.0935, -0.107), (-0.0935, 0.107), (0.0935, 0.107), (-0.0935, -0.107)]
R_ROTOR = 0.128
WALL_CONTACT_GAP_M = 0.01  # wall_gap_summary 와 같은 접촉 기준(틈 ≤ 1 cm 표본 1 개 이상)
# ADR-0051 D53 천장 셀 — 천장 안쪽 면 world z 2.4 m(livingroom_base_ceiling.sdf), 기체 윗면 = 기준점 위 0.055 m
# (충돌 상자 높이 0.11 의 반, 로터 원판 0.03 + 0.0025 보다 높음). 기울기는 무시한다(상한 쪽으로 작은 오차).
CEILING_Z = 2.4
HULL_TOP = 0.055


def world_to_local(p_world: Vec3, spawn: Vec3) -> Vec3:
    return tuple(a - b for a, b in zip(p_world, spawn))


def yaw_enu_from_quat(qx: float, qy: float, qz: float, qw: float) -> float:
    """사원수(world ENU) → 기수각 θ [rad, ENU x 축 기준 반시계]."""
    return math.atan2(2.0 * (qw * qz + qx * qy), 1.0 - 2.0 * (qy * qy + qz * qz))


def wall_gap(y_world: float, yaw_enu: float) -> float:
    """북쪽 벽까지 틈 [m] (wall_gap.py half_y 와 같은 식 — 그쪽은 θ = π/2 − ψ_NED)."""
    ct, st = math.cos(yaw_enu), math.sin(yaw_enu)
    box = BOX_H * (abs(ct) + abs(st))
    rot = max(bx * st + by * ct for bx, by in ROTORS) + R_ROTOR
    return WALL_Y - (y_world + max(box, rot))



def ceiling_gap(z_world: float) -> float:
    """2.4 m 천장 면까지 틈 [m] — 천장 없는 장면에서는 같은 높이의 가상 면까지 틈."""
    return CEILING_Z - (z_world + HULL_TOP)


GAP_TOL_S = 1e-6


def interp_at(ts: Sequence[float], vals: Sequence[Vec3], q: float, max_gap_s: float = 0.1) -> Optional[Vec3]:
    """정렬된 시각 ts 의 값 vals 를 q 에서 선형 보간. 범위 밖이거나 양옆 간격이 max_gap_s 를 넘으면 None.

    간격 비교는 1 µs 여유를 둔다 — 머리표가 정수 ns 라 정확히 0.1 s 간격(50 Hz 표본 4 개 누락)도 부동소수점 차로
    0.1 을 넘게 계산될 수 있다(2026-11-30 스모크 S6 B2 시행 0.84 s 지점).
    """
    i = bisect.bisect_left(ts, q)
    if i < len(ts) and ts[i] == q:
        return vals[i]
    if i == 0 or i >= len(ts):
        return None
    t0, t1 = ts[i - 1], ts[i]
    if t1 - t0 > max_gap_s + GAP_TOL_S or t1 <= t0:
        return None
    w = (q - t0) / (t1 - t0)
    a, b = vals[i - 1], vals[i]
    return tuple(x + w * (y - x) for x, y in zip(a, b))


def latest_before(rec_ts: Sequence[float], t: float) -> int:
    """기록 시각 rec_ts(오름차순)에서 t 이하 마지막 표본 번호. 없으면 −1."""
    return bisect.bisect_right(rec_ts, t) - 1


def arrival_sim_time(truth_rec: Sequence[float], truth_stamp: Sequence[float], t_rec: float
                     ) -> Optional[Tuple[float, float]]:
    """위치 표본이 기록된 시각 t_rec 의 시뮬레이션 시각 추정 → (하한, 경과 보정값).

    하한 = t_rec 이전에 기록된 마지막 참값의 Gazebo 머리표. 경과 보정값 = 하한 + (t_rec − 그 참값 기록 시각)
    (실시간 비율 ≤ 1 이면 벽시계 경과 ≥ 시뮬레이션 경과라 이 보정은 과대 쪽). 둘 다 참값 경로 자체의 지연
    d_T 만큼 실제보다 이르다 — 이 방법으로는 보이지 않는 부분이며 ``truth_path_excess`` 와 중계 시각 기록으로
    따로 상계한다.
    """
    j = latest_before(truth_rec, t_rec)
    if j < 0:
        return None
    lo = truth_stamp[j]
    return lo, lo + (t_rec - truth_rec[j])


def _lower_line(x: Sequence[float], y: Sequence[float]) -> Optional[Tuple[float, float]]:
    """y 를 x 의 직선 하한선 a + b·x 로 — 기울기는 반 칸 떨어진 표본 쌍 기울기의 중앙값(Theil–Sen 변형, 늦은
    표본 몇 개에 끌리지 않음), 절편은 잔차 최솟값. 표본이 3 개 미만이면 None."""
    n = len(x)
    if n < 3:
        return None
    h = n // 2
    slopes = [(y[i + h] - y[i]) / (x[i + h] - x[i]) for i in range(n - h) if x[i + h] > x[i]]
    b = quantile(slopes, 0.5) or 0.0
    a = min(yy - b * xx for xx, yy in zip(x, y))
    return a, b


# PX4 시계 판별 허용 [s] — PX4 위치 timestamp 가 bag 기록 시각과 이만큼 안이면 벽시계, 참값 머리표 범위와
# 이만큼 안이면 Gazebo 시각으로 본다(두 원점 차는 SITL 에서 10^9 s 규모라 경계값에 민감하지 않다).
PX4_CLOCK_TOL_S = 5.0


def px4_clock_kind(px4_rec: Sequence[float], px4_ts: Sequence[float], truth_stamp: Sequence[float]) -> str:
    """PX4 시계가 어느 시계인가 → 'wall' · 'sim' · 'unknown'.

    PX4 SITL 이 Gazebo lockstep 이면 PX4 시각 = Gazebo 시각이고, lockstep 을 풀고 돌면(macOS 헤드리스 영속 셸,
    ``up.sh`` HEADLESS 가 gz 를 unpause) PX4 는 host 벽시계로 돈다 — 2026-11-30 supp2 스모크 bag 에서 PX4
    timestamp 가 bag 기록 시각보다 약 6 ms 이르고 참값 머리표(시뮬레이션 시각 42–102 s)와 원점이 달랐다.
    """
    if not px4_ts:
        return 'unknown'
    if abs(quantile([r - t for r, t in zip(px4_rec, px4_ts)], 0.5)) <= PX4_CLOCK_TOL_S:
        return 'wall'
    if truth_stamp and truth_stamp[0] - PX4_CLOCK_TOL_S <= quantile(px4_ts, 0.5) <= truth_stamp[-1] + PX4_CLOCK_TOL_S:
        return 'sim'
    return 'unknown'


def wall_to_sim_map(truth_stamp: Sequence[float], truth_host_wall: Sequence[float]
                    ) -> Optional[Tuple[float, float]]:
    """host 벽시계 → Gazebo 시뮬레이션 시각 사상 (a, k): sim(w) = (w − a) / k.

    참값 중계(host 프로세스)는 같은 표본의 Gazebo 머리표 s 와 host 수신 벽시계 w 를 함께 남긴다. w − s 를 s 의
    직선 하한선으로 잡으면 w ≈ a + k·s (k = 1 + 두 시계 속도 차) 이고, 하한선 위 잔차는 gz 발행 → host 수신
    전달 지연의 변동분이다. PX4 도 같은 host 에서 gz-transport 로 센서를 받아 같은 벽시계로 시각을 찍으므로,
    PX4 시각을 이 사상으로 시뮬레이션 시각에 옮긴다. 하한선에 남는 상수 몫(같은 기계 안 gz-transport 최소 전달
    지연)은 보이지 않는다 — 옮긴 PX4 시각을 그만큼 늦게 잡아 참값을 그만큼 이른 시점에서 읽는다(최대 기체 속력 ×
    그 지연, D35 의 미측정 몫과 같은 종류).
    """
    line = _lower_line(truth_stamp, [w - s for s, w in zip(truth_stamp, truth_host_wall)])
    if line is None:
        return None
    a, b = line
    k = 1.0 + b
    if k <= 0:
        return None
    return a, k


def truth_path_excess(truth_rec: Sequence[float], truth_stamp: Sequence[float]) -> List[float]:
    """참값 경로 지연의 *변동분* — o = 기록 시각 − 머리표 를 직선(벽시계·시뮬레이션 시계 속도 차) 하한선 위로 잰 값.

    o 의 상수 부분(두 시계 원점 차 + 경로 최소 지연)은 구분되지 않는다. 기울기(두 시계 속도 차)는 반 칸 떨어진
    표본 쌍 기울기의 중앙값(Theil–Sen 변형 — 늦은 표본 몇 개에 끌리지 않음)으로 잡고, 잔차 최솟값만큼 내려
    하한선으로 삼아 각 표본의 잔차(≥ 0)를 돌려준다. 시계 계단(VM 정지)이 있으면 큰 값으로 드러난다.
    """
    n = len(truth_rec)
    if n < 3:
        return []
    o = [r - s for r, s in zip(truth_rec, truth_stamp)]
    h = n // 2
    # 설명 변수는 머리표(경로 지연의 영향을 받지 않는 시뮬레이션 시각)다 — 기록 시각을 쓰면 늦은 표본의 지연이
    # (1 − 기울기) 배로 줄어 보인다.
    x = list(truth_stamp)
    slopes = [(o[i + h] - o[i]) / (x[i + h] - x[i]) for i in range(n - h) if x[i + h] > x[i]]
    b = quantile(slopes, 0.5) or 0.0
    res = [y - b * t for t, y in zip(x, o)]
    m = min(res)
    return [r - m for r in res]


def quantile(vals: Sequence[float], q: float) -> Optional[float]:
    if not vals:
        return None
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def summarize(vals: Sequence[float]) -> dict:
    return {'n': len(vals), 'med': quantile(vals, 0.5), 'p99': quantile(vals, 0.99),
            'max': max(vals) if vals else None}


def median_vec(vecs: Sequence[Vec3]) -> Optional[Vec3]:
    if not vecs:
        return None
    return tuple(quantile([v[k] for v in vecs], 0.5) for k in range(3))


# 따름정리 조건의 허용 추종 오차 [m/s] — ADR-0051 D35 사전 등록(ε 의 지연 몫 3 cm, 측정 잡음 0).
# 버퍼 조건 0.6 − v_user − 0.033 − 0.12, 후퇴 조건 0.5 − v_user − 0.033.
LEVEL_V_USER = {'A05': 0.05, 'A10': 0.10}


def allowed_tracking_error(level: str) -> Optional[Tuple[float, float]]:
    """수준 → (버퍼 조건 허용 ē, 후퇴 조건 허용 ē). A 계열이 아니면 None."""
    v = LEVEL_V_USER.get(level)
    if v is None:
        return None
    return 0.6 - v - 0.033 - 0.12, 0.5 - v - 0.033


# 따름정리 R3′ 상수(태그 16 · 이 셀 공통): r_min 0.9 m · β 1/6 · γ 4 /s · u_max 0.5 m/s
R_MIN_M, BETA, GAMMA, U_MAX = 0.9, 1.0 / 6.0, 4.0, 0.5


def allowed_tracking_error_eps(v_user: float, eps: float, beta: float = BETA) -> Tuple[float, float]:
    """실측 위치 오차 상계 eps [m] · 사용자 속도 v_user [m/s] · 버퍼 비율 beta 에서 (버퍼 조건 허용 ē, 후퇴 조건 허용 ē).

    beta 기본값은 태그 16 명목 1/6. 셀 A(모의 4 회차, β 0.35)처럼 시행 구성이 β 를 바꾸면 그 값을 넘긴다.

    버퍼: γβ r_min ≥ w = ē + v_user + 2 eps u_max / r_min + γ eps.  후퇴 (C): ē + v_user + 2 eps² u_max / r_min² ≤ u_max
    (2026-12-06 모의 재심사 16 회차 M1 — 종전 선형 방향 항은 이차항을 버린 약한 꼴, truth_hyp.conditions 주석).
    사전 등록값(allowed_tracking_error)은 eps 의 지연 몫 3 cm 가정(철회한 /clock 기반 값)이라 따로 둔다.
    """
    k = 2.0 * eps * U_MAX / R_MIN_M
    k_ret = 2.0 * eps * eps * U_MAX / (R_MIN_M * R_MIN_M)
    return GAMMA * beta * R_MIN_M - v_user - k - GAMMA * eps, U_MAX - v_user - k_ret


# 참값 기록 구간 밖에서 범위 점검을 면제하는 최대 폭 [s]. 스모크에서 bag 이 참값보다 늦게 닫힌 끝은 시행마다
# 0.05–0.11 s 였다. 이보다 멀리 구간 밖에 있는 띠 표본(중계가 시행 도중 끊긴 뒤 등)은 면제하지 않고 재지 못한
# 표본으로 센다(Codex 리뷰 #639).
TRUTH_EDGE_MAX_S = 0.2


def truth_edge_exempt(t: float, t_first: float, t_last: float, max_s: float = TRUTH_EDGE_MAX_S) -> bool:
    """기록 시각 t 의 위치 표본이 참값 기록 구간 [t_first, t_last] 밖이되 max_s 안인가 — 범위 점검 면제 대상."""
    return (t_first - max_s <= t < t_first) or (t_last < t <= t_last + max_s)


def band_covered(n_band: int, n_band_measured: int) -> bool:
    """띠 안 위치 표본 전부를 쟀는가 — 조건 판정의 전제(Codex 리뷰 #635).

    참값: 중계가 시행 도중 끊기면 그 뒤 표본은 보간이 안 돼 위치 오차 최대에서 빠진다.
    추종 오차: 안전 명령이 오래 유지된 표본은 오차 계산에서 빠진다. 띠 표본이 하나라도 빠지면
    (또는 띠 표본이 없으면) 최대가 사용자 접근 구간을 덮지 못하므로 판정을 내지 않는다.
    """
    return n_band > 0 and n_band_measured == n_band


# 판정용 명령 유지 상한 [s] — 따름정리의 간격 조건 γ T_k ≤ 1 이 허용하는 최대 유지 시간 1/γ.
# 이보다 짧게 유지된 표본은 실제로 유지된 명령과 비교하고, 이보다 오래 유지된 띠 안 표본은 조건 밖이다.
MAX_HOLD_VERDICT_S = 1.0 / GAMMA


PREDICTED_MIN_DIST_M = 0.9  # (1 + β) r_min − w/γ ≥ 0.9 m (D35 사전 기대)
