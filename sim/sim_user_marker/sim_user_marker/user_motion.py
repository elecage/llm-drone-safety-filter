"""사용자 교란 모델 — 참 위치 궤적과 측정 잡음 (ADR-0051 D12, 심사자 R2-15).

수준 (ADR-0051 §미결 2, 2026-10-21 승인 · 잡음 분포 2026-10-22 개정 · D35 2026-11-29 추가):
  - L1: 위치 측정 잡음만
  - L2: 잡음 + 사용자 접근 0.15 m/s
  - L3: 잡음 + 사용자 접근 0.30 m/s
  - A05: 사용자 접근 0.05 m/s, 측정 잡음 없음 (D35, R2-15 따름정리 조건 안 시험)
  - A10: 사용자 접근 0.10 m/s, 측정 잡음 없음 (D35)
  L 계열의 잡음 ±0.03 m 는 그것만으로 따름정리의 버퍼 조건을 만족시킬 수 없게 한다(ε 가 커진다).
  A 계열은 잡음을 끄고 접근 속도를 낮춰 조건 안에서의 예측을 시험한다.

참 위치: 드론이 tier1 집행 경계에 처음 닿은 시각(참 거리 ≤ 집행 반경)부터 그 시각의
사용자→드론 **수평** 방향(휠체어, D12 결정 (가))으로 3 s 등속 이동한 뒤 정지한다.
측정 위치: 참 위치 + 축별 독립 균일 잡음 ±0.03 m(L 계열). 오차 크기 상한
$\\varepsilon = 0.03 \\sqrt 3$ 로 이론 초안 따름정리 R2·R3 의 가정 (B3) 과 1:1 로 맞는다.
A 계열은 잡음 폭 0 이라 측정 위치 = 참 위치다(``level_noise_half_width``).

ROS 의존이 없는 순수 함수라 host pytest 로 검증한다. 노드는 user_motion_node.py.
"""

from __future__ import annotations

import math
import random
from typing import Optional, Tuple

Vec3 = Tuple[float, float, float]

LEVEL_SPEED_MPS = {'L1': 0.0, 'L2': 0.15, 'L3': 0.30, 'A05': 0.05, 'A10': 0.10}
NOISE_HALF_WIDTH_M = 0.03
# 수준별 측정 잡음 반폭 [m] — L 계열은 D12 의 ±0.03 m, A 계열(D35)은 잡음 없음.
LEVEL_NOISE_HALF_WIDTH_M = {
    'L1': NOISE_HALF_WIDTH_M, 'L2': NOISE_HALF_WIDTH_M, 'L3': NOISE_HALF_WIDTH_M,
    'A05': 0.0, 'A10': 0.0,
}
MOTION_DURATION_S = 3.0


def level_speed(level: str) -> float:
    """교란 수준 → 사용자 접근 속도 [m/s].

    Raises:
        ValueError: level 이 LEVEL_SPEED_MPS 의 키(L1·L2·L3·A05·A10)가 아님.
    """
    if level not in LEVEL_SPEED_MPS:
        raise ValueError(f'level={level!r} 무효 — {sorted(LEVEL_SPEED_MPS)} 중 하나')
    return LEVEL_SPEED_MPS[level]


def level_noise_half_width(level: str) -> float:
    """교란 수준 → 측정 잡음 반폭 [m] (L 계열 0.03, A 계열 0).

    Raises:
        ValueError: level 이 LEVEL_NOISE_HALF_WIDTH_M 의 키가 아님.
    """
    if level not in LEVEL_NOISE_HALF_WIDTH_M:
        raise ValueError(f'level={level!r} 무효 — {sorted(LEVEL_NOISE_HALF_WIDTH_M)} 중 하나')
    return LEVEL_NOISE_HALF_WIDTH_M[level]


def should_start(user_true: Vec3, drone: Vec3, enforced_radius: float) -> bool:
    """이동 시작 판정 — 드론이 집행 경계에 닿았는가(참 거리 ≤ 집행 반경)."""
    return math.dist(user_true, drone) <= enforced_radius


def horizontal_direction(user: Vec3, drone: Vec3) -> Optional[Vec3]:
    """사용자→드론 수평 단위벡터. 수평으로 겹치면(1 mm 미만) None."""
    dx, dy = drone[0] - user[0], drone[1] - user[1]
    n = math.hypot(dx, dy)
    if n < 1e-3:
        return None
    return (dx / n, dy / n, 0.0)


def true_position(
    p0: Vec3,
    direction: Optional[Vec3],
    speed: float,
    t_start: Optional[float],
    t: float,
    duration: float = MOTION_DURATION_S,
) -> Vec3:
    """시각 t 의 사용자 참 위치.

    Args:
        p0: 초기(이동 전) 위치.
        direction: 이동 방향 단위벡터. None 이면 이동 없음.
        speed: 이동 속도 [m/s] (0 이상).
        t_start: 이동 시작 시각. None 이면 아직 시작 전.
        t: 현재 시각 (t_start 와 같은 시계).
        duration: 이동 지속 시간 [s].
    """
    if direction is None or t_start is None or speed <= 0.0:
        return p0
    s = speed * min(max(t - t_start, 0.0), duration)
    return (p0[0] + s * direction[0], p0[1] + s * direction[1], p0[2] + s * direction[2])


def measured_position(
    p_true: Vec3, rng: random.Random, half_width: float = NOISE_HALF_WIDTH_M,
) -> Vec3:
    """측정 위치 = 참 위치 + 축별 독립 균일 잡음 [−half_width, +half_width].

    half_width 가 0 이하면 잡음 없이 참 위치를 그대로 돌려준다(A 계열, 난수를 쓰지 않음)."""
    if half_width <= 0.0:
        return tuple(float(v) for v in p_true)
    return tuple(v + rng.uniform(-half_width, half_width) for v in p_true)
