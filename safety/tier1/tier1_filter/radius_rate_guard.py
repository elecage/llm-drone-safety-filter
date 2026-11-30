"""반경 변화율 예측값 보정 — 감소 기울기가 최소 안전 마진을 넘지 못하게 한다 (ADR-0051 D10).

배경 (2026-10-22, paper/ijcas_r1/theory_corollary_draft.md 이산시간 분석):
추정기는 변화율 제한 신뢰도 $\\tilde c$ 를 주기 $T_c$(기본 10 Hz)의 계단 신호로 발행하고, filter_node 는
신뢰도 메시지가 올 때만 $\\dot{\\tilde c}$ 를 다시 계산해 다음 메시지까지 그대로 쓴다. 시변 CBF-QP 제약
$\\hat n^\\top u \\ge -\\gamma h + \\dot r$ 에서 $\\dot r$ 가 음수(반경 감소 예측)이면 그만큼 사용자 쪽 접근을 허용한다.
이 예측이 실제보다 오래가는 두 경우에 최소 안전 마진 $r_\\text{min}$ 이 깎인다.

1. 반경이 $r_\\text{min}$ 에 도달(신뢰도 1 로 포화)했는데 직전 감소 기울기가 다음 메시지까지 남아 있다.
   최대 $A = (r_\\text{max} - r_\\text{min}) \\dot c_{\\max} T_c$ ≈ 0.05 m 만큼 접근이 더 허용된다.
2. 신뢰도 메시지가 멈춘다(상류 정지). 감소 기울기가 무기한 남아, 반경은 고정인데 선언 경계 안쪽
   약 $u_\\text{max} / \\gamma$ 에서 머문다.

보정 (두 가지 모두 감소 기울기에만 적용 — 증가 기울기는 바깥으로 밀어내는 안전한 방향이라 그대로 둔다):
  - **하한**: $\\dot r \\ge -\\kappa (r - r_\\text{min})$, $\\kappa = \\min(\\gamma, 1 / (\\text{max\\_age\\_factor} \\cdot T_c))$.
    - $\\kappa \\le \\gamma$ 이면 시변 제약 우변 $-\\gamma (d - r - \\delta) + \\dot r$ 가 정적 최소 마진 제약 우변
      $-\\gamma (d - r_\\text{min} - \\delta)$ 이상이 된다. 즉 시변 제약이 최소 마진 안전 집합의 정적 CBF 제약보다
      항상 엄격하다. 계단 신뢰도·표본화와 무관하게 최소 안전 마진 보장이 정적 B1a 논법으로 환원된다
      (이론 초안 이산시간 절).
    - $\\kappa \\le 1 / (\\text{max\\_age\\_factor} \\cdot T_c)$ 이면 만료 전까지 예측 반경이 $r_\\text{min}$ 아래로 가지 않는다.
  - **만료**: 마지막 신뢰도 갱신 후 ``max_age_factor`` × $T_c$ 가 지나면 감소 기울기를 0 으로 둔다.
    상류 정지 시 선언 경계 안쪽 정체를 막는다(최소 안전 마진 보장에는 하한만으로 충분).

B1a·B1b(정적 반경)는 $\\dot r$ 를 쓰지 않으므로 영향이 없다. ROS 의존이 없는 순수 함수라 host pytest 로 검증한다.
"""

from __future__ import annotations

# 추정기 발행 주기 기본값 [s] — intent_confidence estimator publish_rate_hz 기본 10 Hz 와 정합.
DEFAULT_CONFIDENCE_PERIOD_S = 0.1
# 마지막 갱신 후 이 배수의 주기가 지나면 감소 기울기를 만료한다(지터 여유 0.5 주기).
DEFAULT_MAX_AGE_FACTOR = 1.5


def guard_radius_rate(
    r: float,
    r_dot: float,
    r_min: float,
    age_s: float,
    gamma: float,
    period_s: float = DEFAULT_CONFIDENCE_PERIOD_S,
    max_age_factor: float = DEFAULT_MAX_AGE_FACTOR,
) -> float:
    """예측 반경 변화율 $\\dot r$ 를 보정해 반환한다.

    Args:
        r: 현재 반경 $r(\\tilde c)$ [m]. $r_\\text{min}$ 이상.
        r_dot: 측정 반경 변화율 [m/s]. 음수 = 반경 감소 예측.
        r_min: 최소 안전 마진 [m].
        age_s: 마지막 신뢰도 갱신 후 경과 시간 [s]. 0 이상.
        gamma: CBF 이득 $\\gamma$ [1/s]. 양수.
        period_s: 신뢰도 발행 주기 $T_c$ [s]. 양수.
        max_age_factor: 만료 배수. 1 이상.

    Returns:
        보정된 $\\dot r$. 증가 기울기(0 이상)는 그대로, 감소 기울기는 하한·만료 적용.

    Raises:
        ValueError: gamma·period_s 가 양수가 아니거나 max_age_factor 가 1 미만.
    """
    if gamma <= 0.0:
        raise ValueError(f'gamma 는 양수: {gamma}')
    if period_s <= 0.0:
        raise ValueError(f'period_s 는 양수: {period_s}')
    if max_age_factor < 1.0:
        raise ValueError(f'max_age_factor 는 1 이상: {max_age_factor}')
    if r_dot >= 0.0:
        return r_dot
    if age_s > max_age_factor * period_s:
        return 0.0
    # kappa <= gamma: 시변 제약이 정적 최소 마진 제약보다 엄격. kappa <= 1/(만료 시간): 만료 전 예측 반경 >= r_min.
    kappa = min(gamma, 1.0 / (max_age_factor * period_s))
    floor_rate = -kappa * max(r - r_min, 0.0)
    return max(r_dot, floor_rate)
