"""선언 경계 분석·추종 오차 실측 — IJCAS r1 재분석 T14 (심사자 R2-11·R1-4·R2-1).

순수 함수만 둔다(rosbag2 의존 없음). bag 읽기는 ``paper/figures/scripts/extract_t14.py``.

## 선언 경계 지표 (R2-11·R1-4)

$V_\\text{floor}$ 가 0 이어도 시변 선언 경계 대비 성능 저하가 가려질 수 있다는 지적에 대해, 시행마다
다음을 낸다. 입력은 V 와 같은 $h$ 시계열(``positions_to_h_series`` — $h = d - r(t)$, $d$ 는 드론–사용자
거리, $r(t)$ 는 선언 반경)이라 V 와 정의가 일치한다.

| 지표 | 정의 |
|---|---|
| 최근접 거리 | $\\min_t d(t)$ |
| 선언 경계 침투 깊이 | $\\max_t \\max(-h(t), 0)$ — 원고의 "선언 반경 대비 최악 일시 초과" |
| 최소 마진 침투 깊이 | $\\max_t \\max(r_\\text{min} - d(t), 0)$ |
| 선언 경계 위반율 $V$ | $h \\lt 0$ 인 시간 비율(좌측 직사각형, ``safety_violation_rate`` 와 동일) |
| 최소 마진 위반율 $V_\\text{floor}$ | $d \\lt r_\\text{min}$ 인 시간 비율(같은 방식) |
| 이탈 횟수·복귀 시간 | $h \\lt 0$ 인 표본의 최대 연속 구간 수와 길이(구간 시작 표본 시각부터 처음 $h \\ge 0$ 표본 시각까지) |
| 깊이 기준 이탈 | 같은 정의를 $h \\lt -\\eta$ (기본 $\\eta$ = 0.01 m)로 — 경계에 mm 단위로 붙어 머무는 구간과 실제 침투를 가른다 |

## 추종 오차 (R2-1, 이론 초안 4A 절 관찰 1)

$\\bar e$ 는 실제 속도 $v$(PX4 위치 메시지의 속도)와 유지된 안전 명령 $u$ 의 차이 $\\lVert v - u \\rVert$ 를
경계 근처 띠의 표본에서만 모은 최댓값이다(2026-10-22 결정). 띠는 두 가지를 함께 낸다.

- **R3 띠(정본)**: 최소 마진 장벽 $g = d - r_\\text{min} - \\delta$ 가 띠 폭 $h_0$ 이하. 따름정리 R3 의
  가정 (B1′) 과 같은 띠다.
- **R2 띠(참고)**: 집행 장벽 $d - r(t) - \\delta$ 가 $h_0$ 이하. 따름정리 R2 의 가정 (B1) 띠다.

$u$ 는 위치 표본 시각 *이전* 마지막 안전 명령(영차 유지, 둘 다 bag 기록 시각)이다. 마지막 명령이
``max_hold_s`` 보다 오래됐으면 그 표본은 쓰지 않는다 — 명령이 끊긴 구간은 가정 (B5) 위반이라 추종 오차가
아니다(ADR-0051 D9 시각 무결성이 따로 다룬다). 버린 표본 수는 함께 보고한다.
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from eval_metrics.schemas import TimeSeries

Vec3 = Tuple[float, float, float]


@dataclass(frozen=True)
class BoundaryStats:
    """시행 하나의 선언 경계 지표 (모듈 docstring 표)."""

    n: int
    min_dist: float
    pen_declared_max: float
    pen_floor_max: float
    v_declared: float
    v_floor: float
    n_excursions: int
    recovery_max_s: float
    recovery_total_s: float
    ends_inside: bool
    n_excursions_deep: int = 0
    recovery_max_s_deep: float = 0.0


def _time_fraction(ts: Sequence[float], inside: Sequence[bool]) -> float:
    """좌측 직사각형 시간 비율 — ``safety.safety_violation_rate`` 와 같은 적분 규칙."""
    total = ts[-1] - ts[0]
    if total <= 0.0:
        raise ValueError(f'시계열 길이 0 — t0={ts[0]}, t_end={ts[-1]}')
    return sum(ts[i + 1] - ts[i] for i in range(len(ts) - 1) if inside[i]) / total


def boundary_stats(h_series: TimeSeries, dist: Sequence[float], r_min: float,
                   depth_m: float = 0.01) -> BoundaryStats:
    """$h$ 시계열과 같은 시각의 거리 열 → ``BoundaryStats``.

    Args:
        h_series: ``positions_to_h_series`` 출력 ($h = d - r(t)$).
        dist: 같은 표본의 드론–사용자 거리 $d$ [m] (``h_series`` 와 같은 길이).
        r_min: 최소 안전 마진 [m].
        depth_m: 깊이 기준 이탈의 문턱 $\\eta$ [m].

    Raises:
        ValueError: 표본 2 개 미만, 길이 불일치, 시계열 길이 0.
    """
    ts, hs = h_series.timestamps, h_series.values
    n = len(ts)
    if n < 2:
        raise ValueError(f'표본 2 개 이상 필요 — got {n}')
    if len(dist) != n:
        raise ValueError(f'dist 길이 {len(dist)} ≠ h 표본 {n}')
    inside = [h < 0.0 for h in hs]
    below_floor = [d < r_min for d in dist]
    runs = _excursions(ts, inside)
    deep = _excursions(ts, [h < -depth_m for h in hs])
    return BoundaryStats(
        n=n,
        min_dist=min(dist),
        pen_declared_max=max(0.0, -min(hs)),
        pen_floor_max=max(0.0, r_min - min(dist)),
        v_declared=_time_fraction(ts, inside),
        v_floor=_time_fraction(ts, below_floor),
        n_excursions=len(runs),
        recovery_max_s=max(runs, default=0.0),
        recovery_total_s=sum(runs),
        ends_inside=inside[-1],
        n_excursions_deep=len(deep),
        recovery_max_s_deep=max(deep, default=0.0),
    )


def _excursions(ts: Sequence[float], inside: Sequence[bool]) -> List[float]:
    """``inside`` 가 참인 최대 연속 구간의 길이 열 — 구간 시작 표본부터 처음 거짓 표본까지
    (끝까지 참이면 마지막 표본까지)."""
    n = len(ts)
    runs: List[float] = []
    i = 0
    while i < n:
        if not inside[i]:
            i += 1
            continue
        j = i
        while j < n and inside[j]:
            j += 1
        runs.append(ts[j if j < n else n - 1] - ts[i])
        i = j
    return runs


# ----------------------------------------------------------------- 추종 오차


@dataclass(frozen=True)
class TrackingSample:
    """띠 판정에 필요한 값을 담은 위치 표본 하나."""

    t: float
    e: float        # ‖v − u‖ [m/s]
    g: float        # 최소 마진 장벽 d − r_min − δ [m]
    h_enf: float    # 집행 장벽 d − r(t) − δ [m]
    hold_s: float   # 유지 중인 안전 명령의 나이 [s]
    # 사용자 쪽으로 향하는 오차 성분 max(0, −n·(v − u)) [m/s], n = 사용자에서 드론으로의 단위벡터.
    # 따름정리 R3 증명 3단계는 n_k^T e 만 쓰고 그 하한만 필요하다 — 크기 ‖e‖ 는 접선·이탈 방향 오차까지 세어
    # 과대하다(ADR-0051 D10 · 2026-10-25 연구자 결정 (A), 가정 (B1′) 정밀화 후보).
    e_toward: float = 0.0


def tracking_samples(
    pos_msgs: Sequence[Tuple[float, Vec3, Vec3]],
    setpoint_msgs: Sequence[Tuple[float, Vec3]],
    user_at: Callable[[float], Vec3],
    r_at: Callable[[float], float],
    r_min: float,
    delta: float,
    max_hold_s: float = 0.1,
    buffer_ratio: float = 0.0,
) -> Tuple[List[TrackingSample], int]:
    """위치·속도 표본마다 유지된 안전 명령과의 오차와 두 장벽 값을 구한다.

    Args:
        pos_msgs: ``[(t, p_enu, v_enu), ...]`` — bag 기록 시각, PX4 위치 메시지(ENU 변환 후).
        setpoint_msgs: ``[(t, u_enu), ...]`` — 안전 명령 bag 기록 시각과 선속도(ENU).
        user_at: 시각 → 사용자 위치(``bag_signals.user_position_lookup``).
        r_at: 시각 → 선언 반경 $r(t)$.
        r_min: 최소 안전 마진 [m].
        delta: 고정 제동 버퍼 [m] (ADR-0051 D25 이전 run 의 ``brake_buffer_m``).
        max_hold_s: 유지 명령 나이 상한 [s]. 넘으면 표본을 버린다(명령 정지 구간).
        buffer_ratio: 반경 비례 제동 버퍼 비율 β (ADR-0051 D25 run 의 ``brake_buffer_ratio``). 집행 경계는
            $(1 + \\beta) r + \\delta$ — 두 방식 중 하나만 0 이 아니다(종전 run 은 β = 0).

    Returns:
        (표본 목록, 명령이 없거나 오래돼 버린 표본 수).
    """
    sp_t = [t for t, _ in setpoint_msgs]
    gain = 1.0 + buffer_ratio
    out: List[TrackingSample] = []
    dropped = 0
    for t, p, v in pos_msgs:
        k = bisect.bisect_right(sp_t, t) - 1
        if k < 0 or t - sp_t[k] > max_hold_s:
            dropped += 1
            continue
        u = setpoint_msgs[k][1]
        pu = user_at(t)
        d = math.dist(p, pu)
        err = tuple(vi - ui for vi, ui in zip(v, u))
        e_n = sum((pi - qi) * ei for pi, qi, ei in zip(p, pu, err)) / d if d > 0 else 0.0
        out.append(TrackingSample(
            t=t, e=math.dist(v, u), g=d - gain * r_min - delta, h_enf=d - gain * r_at(t) - delta,
            hold_s=t - sp_t[k], e_toward=max(0.0, -e_n)))
    return out, dropped


def percentile(values: Sequence[float], q: float) -> Optional[float]:
    """선형 보간 백분위(numpy 기본 'linear' 와 같음). 빈 열이면 None."""
    if not values:
        return None
    s = sorted(values)
    pos = (len(s) - 1) * q / 100.0
    lo = math.floor(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def band_errors(samples: Sequence[TrackingSample], band: str, h0: float, component: str = 'norm') -> List[float]:
    """띠 안 표본의 오차 열. ``band`` = 'R3'(최소 마진 장벽 g) 또는 'R2'(집행 장벽).

    ``component`` = 'norm'(크기 ‖v − u‖) 또는 'toward'(사용자 쪽 성분, ``TrackingSample.e_toward``)."""
    if component not in ('norm', 'toward'):
        raise ValueError(f'component={component!r} — norm 또는 toward')

    def val(s: TrackingSample) -> float:
        return s.e if component == 'norm' else s.e_toward

    if band == 'R3':
        return [val(s) for s in samples if s.g <= h0]
    if band == 'R2':
        return [val(s) for s in samples if s.h_enf <= h0]
    raise ValueError(f'band={band!r} — R3 또는 R2')
