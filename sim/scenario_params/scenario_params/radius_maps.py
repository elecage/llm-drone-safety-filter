"""신뢰도-변조 안전 마진 사상 $r(c)$ 모음 — 단일 진실 소스 (ADR-0051 D14, 심사자 R2-12).

모든 사상은 단위 구간의 신뢰도 $c$ 에 대해 단조 비증가이고, 끝점 $r(0) = r_\\text{max}$,
$r(1) = r_\\text{min}$ 을 지키며, 립시츠 상수 $L_r$ 가 유한하다(이론 초안 명제 R1 의 조건).
여기서 $\\Delta = r_\\text{max} - r_\\text{min}$ 이다. 정규화 형태 $\\phi(c) \\in [0, 1]$ 로 정의하고
$r(c) = r_\\text{min} + \\phi(c) \\Delta$ 로 쓴다($\\phi(0) = 1$, $\\phi(1) = 0$).

| 이름 | $\\phi(c)$ | $L_r / \\Delta$ | 성격 |
|---|---|---|---|
| ``affine`` | $1 - c$ | 1 | 투고본 식 (3). 끝점이 같은 단조 사상 중 $L_r$ 최소(명제 R1) |
| ``pow-eager`` | $(1 - c)^2$ | 2 | 낮은 신뢰도에서 빨리 좁힘(볼록) |
| ``pow-hold`` | $1 - c^2$ | 2 | 높은 신뢰도까지 넓게 유지(오목) |
| ``deadband`` | 구간별 선형: $c \\le 0.3$ 이면 1, $c \\ge 0.7$ 이면 0, 사이 선형 | 2.5 | 구간별(piecewise) — 계단형의 립시츠 근사 |

계단형(구간별 상수)은 $L_r$ 이 무한대라 변화율 제한 아래 정리 2 조건 밖이다 — 포함하지 않는다
(ADR-0051 D13/§미결 4). 위험 보정형 사상은 보정 데이터(R2-3)가 나온 뒤 오프라인으로만 다룬다.

시스템 쪽 사용처: tier1 `filter_node`(반경·$\\dot r = r'(c) \\dot c$·가용성 검사), 지표
`eval_metrics.bag_signals`·`counterfactual`($\\bar r$). 같은 정의를 import 해 어긋남을 막는다.
"""

from __future__ import annotations

from typing import Callable, Dict, Tuple

# 이름 → (phi, dphi/dc, L_r/Delta)
_DEADBAND_LO, _DEADBAND_HI = 0.3, 0.7


def _clip01(c: float) -> float:
    return min(max(float(c), 0.0), 1.0)


def _affine(c: float) -> Tuple[float, float]:
    return 1.0 - c, -1.0


def _pow_eager(c: float) -> Tuple[float, float]:
    return (1.0 - c) ** 2, -2.0 * (1.0 - c)


def _pow_hold(c: float) -> Tuple[float, float]:
    return 1.0 - c * c, -2.0 * c


def _deadband(c: float) -> Tuple[float, float]:
    if c <= _DEADBAND_LO:
        return 1.0, 0.0
    if c >= _DEADBAND_HI:
        return 0.0, 0.0
    w = _DEADBAND_HI - _DEADBAND_LO
    return 1.0 - (c - _DEADBAND_LO) / w, -1.0 / w


_MAPS: Dict[str, Tuple[Callable[[float], Tuple[float, float]], float]] = {
    'affine': (_affine, 1.0),
    'pow-eager': (_pow_eager, 2.0),
    'pow-hold': (_pow_hold, 2.0),
    'deadband': (_deadband, 1.0 / (_DEADBAND_HI - _DEADBAND_LO)),
}

RADIUS_MAP_NAMES: Tuple[str, ...] = tuple(_MAPS)
DEFAULT_RADIUS_MAP = 'affine'


def _get(name: str):
    if name not in _MAPS:
        raise ValueError(f'radius_map={name!r} 무효 — {list(_MAPS)} 중 하나')
    return _MAPS[name]


def radius(name: str, c: float, r_min: float, r_max: float) -> float:
    """$r(c)$ [m]. $c$ 는 단위 구간으로 제한해 계산한다."""
    phi, _ = _get(name)[0](_clip01(c))
    return r_min + phi * (r_max - r_min)


def radius_slope(name: str, c: float, r_min: float, r_max: float) -> float:
    """$dr/dc$ [m] — 시변 CBF 의 $\\dot r = (dr/dc) \\dot c$ 용. 꺾이는 점에서는 한쪽 기울기."""
    _, dphi = _get(name)[0](_clip01(c))
    return dphi * (r_max - r_min)


def lipschitz(name: str, r_min: float, r_max: float) -> float:
    """$L_r = \\sup_c \\lvert r'(c) \\rvert$ [m]. 가용성 조건 $L_r \\dot c_{\\max} \\le u_\\text{max}$ 에 쓴다."""
    return _get(name)[1] * (r_max - r_min)


def matched_dot_c_max(name: str, r_min: float, r_max: float, u_max: float,
                      brake_buffer_ratio: float = 0.0) -> float:
    """사상별 가용성을 등호로 맞춘 $\\dot c_{\\max} = u_\\text{max} / ((1 + \\beta) L_r)$ (ADR-0051 §미결 4 의 (나)).

    β = 제동 버퍼 비율(ADR-0051 D25 — 집행 반경 변화율이 (1 + β) 배). 기본 0 = 종전 식(선언 반경 기준).
    풀런 시행 구성은 ``tier1_cbf_params(...)['brake_buffer_ratio']`` 를 넘긴다."""
    return u_max / ((1.0 + brake_buffer_ratio) * lipschitz(name, r_min, r_max))
