"""반사실 신뢰도 재생 — 기록된 추정기 보고로 후보 분포 정형 시의 $\\bar r$ 계산 (ADR-0051 D13 (가)).

S5·S7 은 관측 위치가 사용자에서 2.177 m 로 모든 집행 반경(종전 $r_\\text{max} + \\delta$ ≤ 1.95 m, ADR-0051 D25 의
$(1 + \\beta) r_\\text{max}$ ≤ 2.10 m) 밖이라
드론이 경계 근처에 가지 않는다. 그래서 비행 궤적·검출 시점은 신뢰도와 무관하고, 후보 분포를
정형했다면 바뀌는 것은 신뢰도와 선언 반경뿐이다. 비행 대신 기록으로 재생한다.

재생 규칙 (추정기 `estimator_node` 의 한 tick 과 같다):
  1. 접지 구간(``s1_reason`` ∈ {ok, latched}, ``s1_absent`` 거짓)의 $s_1$ 을 목표값으로 바꾼다.
     비접지 구간은 기록값 그대로(부재면 0).
  2. $c_\\text{raw} = g(s_1, s_2, s_3)$ — `intent_confidence.estimator.compute_g` 그대로.
  3. $\\tilde c$ = 변화율 제한기 한 step — `rate_limit_step` 그대로. $dt$ 는 보고 ``stamp_ns`` 간격,
     출발값은 첫 보고의 기록 ``c_tilde``, 상한은 보고의 ``dot_c_max``.
  4. $r(\\tilde c)$ 시계열의 시간 평균 = $\\bar r$ (`overconservativeness`, 지표와 같은 정의).

검증: 목표값 없이(``s1_target=None``) 재생하면 기록된 ``c_tilde`` 가 다시 나와야 한다
(``replay_max_abs_error``). 이 값이 크면 재생 모델이 추정기와 어긋난 것이다.

적용 조건: B2(게이트 없음) 만. B3·B4 는 게이트가 신뢰도로 행동을 바꾸므로 궤적이 신뢰도에
의존한다. 시행별로 CBF 비활성(최소 거리 > 최대 집행 반경)을 호출자가 확인한다.
"""

from __future__ import annotations

import json
from typing import List, Optional, Tuple

from intent_confidence.estimator import GInputs, compute_g, rate_limit_step

from eval_metrics.overconservativeness import overconservativeness
from eval_metrics.schemas import TimeSeries

GROUNDED_REASONS = ('ok', 'latched')


def _g(rep: dict, s1: float) -> float:
    return compute_g(GInputs(
        s1=s1, s2=float(rep['s2']), s3=float(rep['s3']),
        s1_absent=False, s2_absent=bool(rep['s2_absent']),
        s3_absent=bool(rep['s3_absent']),
        s3_structural=bool(rep.get('s3_structural', False)),
    ))


def replay_c_tilde(
    reports: List[dict],
    s1_target: Optional[float] = None,
    dot_c_max: Optional[float] = None,
) -> List[Tuple[float, float]]:
    """추정기 보고 열 → 재생한 ``[(t_s, c_tilde), ...]``.

    첫 보고는 기록된 ``c_tilde`` 에서 출발한다(그 tick 의 $dt$ 가 보고에 없다). 첫 tick 은 접지
    전이라 정형 여부와 무관하다. 두 번째 보고부터 추정기와 같은 곱셈·변화율 제한을 적용한다.

    Args:
        reports: EstimatorReport dict 들(``stamp_ns`` 순). ``stamp_ns``·``s1``·``s2``·``s3``·
            ``s1_absent``·``s2_absent``·``s3_absent``·``s1_reason``·``c_tilde``·``dot_c_max`` 필요.
        s1_target: 접지 구간에 넣을 $s_1$. None 이면 기록 $s_1$ 그대로(검증용 재생).
        dot_c_max: 변화율 상한 덮어쓰기. None 이면 보고의 값. 사상 비교 'matched'
            (사상별 $u_\\text{max} / L_r$, ADR-0051 D14)를 오프라인으로 재생할 때 쓴다.

    Raises:
        ValueError: 보고가 비었거나 시각이 줄어듦.
    """
    if not reports:
        raise ValueError('reports 빈 list')
    first = reports[0]
    c_tilde = float(first['c_tilde'])
    out: List[Tuple[float, float]] = [(int(first['stamp_ns']) * 1e-9, c_tilde)]
    prev_ns = int(first['stamp_ns'])
    for rep in reports[1:]:
        ns = int(rep['stamp_ns'])
        if ns < prev_ns:
            raise ValueError(f'stamp_ns 감소 {prev_ns} → {ns}')
        grounded = (rep.get('s1_reason', 'ok') in GROUNDED_REASONS) and not rep['s1_absent']
        if grounded:
            s1 = float(rep['s1']) if s1_target is None else float(s1_target)
        else:
            s1 = 0.0 if rep['s1_absent'] else float(rep['s1'])
        c_raw = _g(rep, s1)
        rate = float(rep['dot_c_max']) if dot_c_max is None else float(dot_c_max)
        c_tilde = rate_limit_step(c_raw, c_tilde, max((ns - prev_ns) * 1e-9, 1e-9), rate)
        out.append((ns * 1e-9, c_tilde))
        prev_ns = ns
    return out


def r_bar_from_c(
    c_series: List[Tuple[float, float]], r_min: float, r_max: float,
    radius_map: str = 'affine',
) -> float:
    """$\\tilde c$ 시계열 → $\\bar r$ (지표 `overconservativeness` 와 같은 정의, 사상 선택 가능)."""
    from scenario_params.radius_maps import radius
    ts = TimeSeries(
        timestamps=tuple(t for t, _ in c_series),
        values=tuple(radius(radius_map, c, r_min, r_max) for _, c in c_series),
    )
    return overconservativeness(ts)


def replay_max_abs_error(reports: List[dict]) -> float:
    """검증 — 목표값 없이 재생한 $\\tilde c$ 와 기록 ``c_tilde`` 의 최대 절대 차이."""
    rep_c = replay_c_tilde(reports, None)
    return max(abs(c - float(r['c_tilde'])) for (_, c), r in zip(rep_c, reports))


def parse_reports(json_strs: List[str]) -> List[dict]:
    """EstimatorReport JSON 문자열 열 → dict 열 (stamp_ns 순 정렬)."""
    reps = [json.loads(s) for s in json_strs]
    reps.sort(key=lambda r: int(r['stamp_ns']))
    return reps
