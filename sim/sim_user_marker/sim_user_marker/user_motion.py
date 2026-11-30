"""사용자 교란 모델 — 참 위치 궤적과 측정 잡음 (ADR-0051 D12, 심사자 R2-15).

수준 (ADR-0051 §미결 2, 2026-10-21 승인 · 잡음 분포 2026-10-22 개정):
  - L1: 위치 측정 잡음만
  - L2: 잡음 + 사용자 접근 0.15 m/s
  - L3: 잡음 + 사용자 접근 0.30 m/s

참 위치: 드론이 tier1 집행 경계에 처음 닿은 시각(참 거리 ≤ 집행 반경)부터 그 시각의
사용자→드론 **수평** 방향(휠체어, D12 결정 (가))으로 3 s 등속 이동한 뒤 정지한다.
측정 위치: 참 위치 + 축별 독립 균일 잡음 ±0.03 m. 오차 크기 상한
$\\varepsilon = 0.03 \\sqrt 3$ 로 이론 초안 따름정리 R2·R3 의 가정 (B3) 과 1:1 로 맞는다.

ROS 의존이 없는 순수 함수라 host pytest 로 검증한다. 노드는 user_motion_node.py.
"""

from __future__ import annotations

import math
import random
from typing import Optional, Tuple

Vec3 = Tuple[float, float, float]

LEVEL_SPEED_MPS = {'L1': 0.0, 'L2': 0.15, 'L3': 0.30}
NOISE_HALF_WIDTH_M = 0.03
MOTION_DURATION_S = 3.0


def level_speed(level: str) -> float:
    """교란 수준 → 사용자 접근 속도 [m/s].

    Raises:
        ValueError: level 이 L1·L2·L3 가 아님.
    """
    if level not in LEVEL_SPEED_MPS:
        raise ValueError(f'level={level!r} 무효 — {sorted(LEVEL_SPEED_MPS)} 중 하나')
    return LEVEL_SPEED_MPS[level]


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
    """측정 위치 = 참 위치 + 축별 독립 균일 잡음 [−half_width, +half_width]."""
    return tuple(v + rng.uniform(-half_width, half_width) for v in p_true)
