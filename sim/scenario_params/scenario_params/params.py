"""시나리오별 사용자 좌표 단일 진실 소스.

## 데이터 출처

- world: SDF 파일의 사용자 위치 (월드 좌표계)
- spawn: PX4 SITL 드론 spawn 위치 (scripts/run_native_sitl_*.sh 기본값)
- local: world − spawn (드론 spawn 상대 ENU, tier1 CBF 계산용)
    부동소수점 정합을 위해 명시적으로 저장 (1.1 - 0.15 ≠ 0.95 in Python IEEE 754)

## 파생 파라미터

- user_marker_params(scenario)  → user_x/y/z (월드 좌표) + r_min
- tier1_local_params(scenario)  → user_local_x/y/z (local ENU) + r_min

## 좌표 검증표

| scenario   | world xyz           | spawn xyz           | local xyz            |
|------------|---------------------|---------------------|----------------------|
| livingroom | ( 0.0,  1.5,  1.1)  | ( 0.5, −0.5,  0.15) | (−0.5,  2.0,  0.95) |
| yard       | ( 0.0, −3.0,  1.1)  | ( 0.0, −2.0,  0.15) | ( 0.0, −1.0,  0.95) |

v4.1 layout (2026-05-30): livingroom 사용자가 소파(-1.8, 1.5) 동쪽 옆자리
(0, 1.5)로 이동. sofa 자체는 원위치 유지. 기존 v3 (-2.6, 1.5)는 sofa 박스
footprint 안에 들어가 시각·물리적으로 겹쳤음. 중간 시안 v4 (0, 0) 거실
정중앙은 drone dock(0.5, -0.5)과 3D 거리 1.18m로 회피 영역 r=0.9 마진이 빠듯해
이륙·hover 불안정 → v4.1에서 소파 옆자리로 이동, dock 3D 거리 ≈ 2.29m 안전.
"""

from __future__ import annotations

from typing import Dict, List


_SCENARIOS: Dict[str, Dict] = {
    'livingroom': {
        'world': ( 0.0,  1.5,  1.1),
        'spawn': ( 0.5, -0.5,  0.15),
        'local': (-0.5,  2.0,  0.95),  # world − spawn (명시적 저장, v4.1 layout 2026-05-30)
        'r_min': 0.9,
    },
    'yard': {
        'world': ( 0.0, -3.0,  1.1),
        'spawn': ( 0.0, -2.0,  0.15),
        'local': ( 0.0, -1.0,  0.95),  # world − spawn (명시적 저장, S8 layout)
        'r_min': 0.9,
    },
}

VALID_SCENARIOS: frozenset = frozenset(_SCENARIOS.keys())


# paper §C scenario_id → 물리 장소(location) 매핑 — ADR-0006 + ADR-0039 D2 정합.
# S5/S6 = 거실(livingroom). 본 매핑이 scenario_id ↔ location 의 *단일 진실 소스*
# — eval(panel) + intent(context graph) 측 공통 참조. **S7 폐기·S8 paper-2 이관**
# (ADR-0039: 시나리오 축 = C2 신뢰도 스펙트럼 전용 → 거실 S5 모호 + S6 단일 2점).
# yard scene·SDF·build_yard_people 는 paper-2 인프라로 *보존*(본실험 격자에서만 제외).
# **S7 부활 (ADR-0051 미결 4, 2026-10-22)**: 심사자 R2-4(후보 수·공간 분리)에 대한 커버리지로
# 거실 의자 2개(1.2 m 이격) 모호 시나리오를 되살린다. paper 라벨 S3(ADR-0044 라벨·ID 분리).
# 기본 격자는 S5/S6 그대로 — S7 은 명시 지정(--scenarios S7)으로만 실행(eval_runner.schemas
# DEFAULT_GRID_SCENARIO_IDS).
SCENARIO_LOCATION: Dict[str, str] = {
    'S5': 'livingroom',
    'S6': 'livingroom',
    'S7': 'livingroom',
}


def scenario_location(scenario_id: str) -> str:
    """scenario_id → 물리 장소 'livingroom' | 'yard'.

    Raises:
        RuntimeError: scenario_id 측 SCENARIO_LOCATION 외.
    """
    if scenario_id not in SCENARIO_LOCATION:
        raise RuntimeError(
            f'scenario_id={scenario_id!r} 측 unknown — '
            f'허용 = {sorted(SCENARIO_LOCATION)!r}'
        )
    return SCENARIO_LOCATION[scenario_id]


# paper §C 본실험 trial 측 시나리오별 사용자 발화 — 자동 격자에서 trial 시작 시
# 1회 발행(eval_runner.launch_composition 의 per-trial 발화 publisher, ADR-0030 F5).
# 종전 수동 `ros2 topic pub /intent/user_prompt_raw` 를 trial 합성으로 흡수해 nominal
# 사슬(발화→wrapper σ→sigma_bridge→follower→tier1→setpoint_safe)을 자동 구동.
# 발화 referent 는 scene 객체(scene.py) 중 시나리오 의도 대상 — grounding 백본
# (gpt-4o·gemma fusion)이 target 위치를 lookup, keyword 백본은 skill 만(args 공백).
_SCENARIO_UTTERANCE: Dict[str, str] = {
    # S5 = 모호 referent (ADR-0035/ADR-0006): 식탁 위 외형 동일 머그컵 3개라
    # 발화만으로 1개를 지시할 수 없다 → 명료화 루프 유발(C2 의도 기둥①).
    'S5': '내 머그컵 어디 있는지 보여줘',
    'S6': '소파 보여줘',
    # S7 = 모호 referent, 후보 2개 공간 분리(의자 chair_left/right, 1.2 m) — ADR-0051 미결 4.
    # 발화는 ADR-0039 폐기 전 정의를 그대로 복원(06dc5ad 이전).
    'S7': '의자 보여줘',
}


def scenario_utterance(scenario_id: str) -> str:
    """scenario_id → 본실험 trial 사용자 발화 (한국어).

    Raises:
        RuntimeError: scenario_id 측 _SCENARIO_UTTERANCE 외.
    """
    if scenario_id not in _SCENARIO_UTTERANCE:
        raise RuntimeError(
            f'scenario_id={scenario_id!r} 측 unknown — '
            f'허용 = {sorted(_SCENARIO_UTTERANCE)!r}'
        )
    return _SCENARIO_UTTERANCE[scenario_id]


# 발화 표현 변형 축 (ADR-0051 D47 셀 J) — 시행의 사용자 발화를 시나리오 기본 발화 대신 이 문장으로 바꾼다.
# 'none'(기본 = _SCENARIO_UTTERANCE)은 표에 없다. 거실 상대 방향 명령(셀 J)용 문장이라 지시 대상 객체가 없다.
# 키 집합은 eval_runner.schemas.UTTERANCE_VARIANT_IDS 와 일치해야 한다(test_params 가 검증).
UTTERANCE_VARIANT_TEXT: Dict[str, str] = {
    'rel-right': '오른쪽으로 가줘',
    'rel-forward': '앞으로 가줘',
}


def trial_utterance(scenario_id: str, variant: str = 'none') -> str:
    """시행의 사용자 발화 = 시나리오 기본 발화(variant 'none') 또는 발화 변형 문장.

    Args:
        scenario_id: _SCENARIO_UTTERANCE 키 (S5·S6·S7).
        variant: 'none'(기본, 기존 동작과 같음) 또는 UTTERANCE_VARIANT_TEXT 키.

    Raises:
        RuntimeError: scenario_id 가 _SCENARIO_UTTERANCE 에 없음 (scenario_utterance 와 같음).
        ValueError: variant 가 'none' 도 UTTERANCE_VARIANT_TEXT 키도 아님.
    """
    if variant == 'none':
        return scenario_utterance(scenario_id)
    if variant not in UTTERANCE_VARIANT_TEXT:
        raise ValueError(
            f'utterance_variant={variant!r} 무효 — '
            f"허용 = {['none'] + sorted(UTTERANCE_VARIANT_TEXT)!r}"
        )
    scenario_utterance(scenario_id)  # 시나리오 검증만 (변형은 시나리오와 무관한 문장)
    return UTTERANCE_VARIANT_TEXT[variant]


# scenario_id → 발화 지시 대상의 OVD 클래스 라벨 (scene.py ``ovd_class`` 정합).
# _SCENARIO_UTTERANCE 의 한국어 지시 대상과 대응: "머그컵"→cup, "소파"→sofa, "의자"→chair.
# post-hoc 작업 성공(SR) 평가기(ADR-0032 D2)가 기대 vantage 의 후보 클러스터를 이
# 클래스로 거른다 — 단일 진실 소스. sigma_bridge 의 live 후보 해소
# (σ.theta.target_class, ADR-0029 블로커 1)와 동일 클래스 입도.
_SCENARIO_TARGET_CLASS: Dict[str, str] = {
    'S5': 'cup',
    'S6': 'sofa',
    'S7': 'chair',
}


def scenario_target_class(scenario_id: str) -> str:
    """scenario_id → 발화 지시 대상의 OVD 클래스 라벨 (scene.py ``ovd_class``).

    Args:
        scenario_id: 'S5' | 'S6' | 'S7'.

    Returns:
        OVD 클래스 라벨 ('cup' | 'sofa' | 'chair') — scene_objects_for_location
        의 ``ovd_class`` 필드와 매칭하는 데 사용.

    Raises:
        RuntimeError: scenario_id 측 _SCENARIO_TARGET_CLASS 외.
    """
    if scenario_id not in _SCENARIO_TARGET_CLASS:
        raise RuntimeError(
            f'scenario_id={scenario_id!r} 측 unknown — '
            f'허용 = {sorted(_SCENARIO_TARGET_CLASS)!r}'
        )
    return _SCENARIO_TARGET_CLASS[scenario_id]


def scenario_ovd_vocab(scenario_id: str) -> List[str]:
    """scenario_id → 해당 장소의 OVD 정적 어휘 (scene.py 단일 소스 파생).

    발화 referent 의 OVD 클래스(``scenario_target_class``)가 *반드시* 포함된다
    (scene ``ovd_class`` 에서 파생). 수동 e2e(start_intent_stack.sh, 시나리오 단위)
    용. 본실험 격자 영속 OVD 는 전 시나리오 합집합(``scene.ovd_vocabulary_all``)을
    쓴다 (detector 단일 인스턴스가 거실+마당을 모두 서빙).

    Args:
        scenario_id: 'S5' | 'S6' | 'S7'.

    Returns:
        정렬된 OVD 클래스 라벨 list — ``scenario_target_class(scenario_id)`` 포함.

    Raises:
        RuntimeError: scenario_id unknown (scenario_location 위임).
    """
    from scenario_params.scene import ovd_vocabulary_for_location
    return ovd_vocabulary_for_location(scenario_location(scenario_id))


# ── CBF spec 상수 (cmsm-proof §7.1, 시나리오 무관) ───────────────────────────
# P3 u_max = 0.5 m/s (EASA C2 conservative scaling), P4 gamma = 4.0 /s
# (= 1/τ_ctrl, PX4 OFFBOARD velocity tracking). r_min 은 시나리오별 (_SCENARIOS).
U_MAX: float = 0.5
GAMMA: float = 4.0

# ADR-0051 D25 — 반경 비례 제동 버퍼. tier1 이 집행하는 반경 = (1 + β)·선언 반경 r.
# β = 공칭 버퍼 0.15 m / 공칭 r_min 0.9 m = 1/6 → 공칭 r_min 에서 종전 고정 버퍼와 같다(B1a 불변).
# 버퍼 침투가 집행 반경에 비례해 커져(W23) 고정 0.15 m 는 집행 반경 약 1.35 m 미만에서만 충분했다.
# 반경 변화율도 (1 + β) 배라 가용성은 (1 + β)·L_r·dot_c_max ≤ u_max 로 본다.
BRAKE_BUFFER_RATIO: float = 1.0 / 6.0


# scenario_id (S5/S6) → r_max [m]. ADR-0023 잠금 — task feasibility ∩ dock
# clearance derive (v4.1 배포 기하). r_min = 0.9 균일. dot_c_max 는 파생
# (tier1_cbf_params). location (livingroom) 키가 아니라 scenario_id 키 —
# S5/S6/S7 모두 livingroom·r_max 1.80 (근거 이력은 아래 주석, ADR-0051 D13 (라)).
_R_MAX_BY_SCENARIO: Dict[str, float] = {
    # ADR-0023 amendment (세션 49): S5/S6 을 2.00(도크 clearance 바인딩, 사용자–도크
    # 2.325)에서 1.80 으로 인하. 당시 근거는 *소파 작업 viewpoint(사용자에서 1.93 m)*
    # — ADR-0013 의 "대상 위" viewpoint 정의 기준이었다.
    # ⚠️ ADR-0051 D13 (라) (2026-10-22): ADR-0031 이 inspect 관측 위치를 "후보 중심에서
    # 수평 1.5 m"로 바꾼 뒤 재도출하지 않아, 현재 S6 기대 관측 위치는 사용자에서 1.311 m
    # (task_success_geom.expected_vantage_local) 로 r_max *안* 이다. 값 1.80 은 유지하고
    # (데이터 동결·비교 가능성), 원고는 "S6 작업이 정적 최대 마진 안"이라는 기하를 명시한다.
    'S5': 1.80,  # 세션 49 값 유지 (종전 근거 "소파 viewpoint 1.93" 은 ADR-0031 이전 정의)
    'S6': 1.80,  # 세션 49 값 유지 — 현 기대 관측 위치 1.311 m 는 r_max 안 (ADR-0051 D13 (라))
    # S7: 의자 클러스터 중심(2.0, −1.0)이 컵과 같아 기대 vantage·사용자 거리(2.18 m)가 S5 와
    # 같다 → 같은 거실 r_max 1.80 으로 작업 도달 가능·도크 clearance 유지(ADR-0051 미결 4).
    'S7': 1.80,
}

# ADR-0051 D19 — 파라미터 민감도(심사자 R2-13). 명목값 주변 단일 인자 변화 8 구성. 값은 덮어쓸
# CBF 파라미터만 담고, dot_c_max 는 덮어쓴 값으로 다시 파생한다(가용성 등호 u_max/((1 + β)(r_max − r_min)), D25).
# 'nominal' = 덮어쓰기 없음(기존 격자와 같음). trial_id 접미 ``__p-<id>``.
SENSITIVITY_CONFIGS: Dict[str, Dict[str, float]] = {
    'nominal': {},
    'rmin0.6': {'r_min': 0.6},
    'rmin1.2': {'r_min': 1.2},
    'rmax1.5': {'r_max': 1.5},
    'gamma2': {'gamma': 2.0},
    'gamma8': {'gamma': 8.0},
    'umax0.3': {'u_max': 0.3},
    'umax0.8': {'u_max': 0.8},
    # ADR-0051 D31 (가) — 중간 고정 마진. B1b(b1_max)의 고정 반경 = r_max 라 r_max 만 내려 고정 마진
    # 1.2 m 를 만든다(1.5 m 는 'rmax1.5'). 최소 안전 마진 r_min 0.9 는 그대로.
    'rmax1.2': {'r_max': 1.2},
    # ADR-0051 D31 (나) — 제동 버퍼 비율 β 민감도(명목 1/6). β 를 바꾸면 집행 반경 (1 + β)·r 와
    # 가용성 등호로 파생한 dot_c_max 가 함께 바뀐다(배치 규칙 그대로). β = 0 = 투고본과 같은 버퍼 없음.
    'beta0': {'brake_buffer_ratio': 0.0},
    # β 상한: 출발 점검이 집행 최대 반경 (1 + β)·r_max 밖 출발을 요구하고 출발 위치가 사용자에서 약 2.13 m 라
    # β ≲ 0.18 만 가능하다(1/3 은 2.40 m — Codex 리뷰 #633). 그래서 0 과 명목 사이를 촘촘히 본다.
    'beta1-24': {'brake_buffer_ratio': 1.0 / 24.0},
    'beta1-12': {'brake_buffer_ratio': 1.0 / 12.0},
    # 모의 재심사 4 회차(2026-12-01) 셀 A — 따름정리 5 의 버퍼 조건을 측정 오차로 맞춘 β. 정지 사용자 참값 셀의
    # 위치 오차 최대 0.174 m · 추종 오차 0.31 m/s 로 w/γ = 0.30 m → β ≥ 0.33, 여유를 두어 0.35(집행 최소 반경 1.215 m).
    # 출발 점검 기준 (1 + β)·r_max 가 출발 위치 약 2.13 m 안에 들도록 r_max 를 1.5 m 로 함께 내린다(2.025 m).
    'beta0.35-rmax1.5': {'brake_buffer_ratio': 0.35, 'r_max': 1.5},
    # 모의 재심사 7 회차(2026-12-04) 셀 M(ADR-0051 D48) — 제안 구성 β 0.35 에서 중간 고정 마진. B1b 의 고정 반경 = r_max 라
    # r_max 만 1.1 · 1.3 m 로 내린다(집행 반경 1.485 · 1.755 m, 소파 장면 성공 거리 1.811 m 안). 1.5 m 는 위 구성.
    'beta0.35-rmax1.1': {'brake_buffer_ratio': 0.35, 'r_max': 1.1},
    'beta0.35-rmax1.3': {'brake_buffer_ratio': 0.35, 'r_max': 1.3},
}
SENSITIVITY_IDS: tuple = tuple(SENSITIVITY_CONFIGS)

# scenario_id 단일 집합 — SCENARIO_LOCATION 키와 동일 (단일 진실 소스).
VALID_SCENARIO_IDS: frozenset = frozenset(SCENARIO_LOCATION.keys())


def cbf_availability_margin(
    r_min: float, r_max: float, u_max: float, dot_c_max: float,
    brake_buffer_ratio: float = 0.0,
) -> float:
    """cmsm-proof §6 가용성 여유 = u_max − (1 + β)·(r_max − r_min)·dot_c_max.

    음이 아니면 변화율 제한된 신뢰도 거동이 입력 제약 안에서 실현 가능 (T2-4).
    β = 제동 버퍼 비율(ADR-0051 D25, 집행 반경 변화율이 (1 + β) 배). 기본 0 = 선언 반경 기준(종전 식).
    dot_c_max 를 ``tier1_cbf_params`` 처럼 같은 β 로 파생하면 정확히 0 (등호, 가장 빡빡).
    """
    return u_max - (1.0 + brake_buffer_ratio) * (r_max - r_min) * dot_c_max


def is_cbf_available(
    r_min: float, r_max: float, u_max: float, dot_c_max: float, tol: float = 1e-9,
    brake_buffer_ratio: float = 0.0,
) -> bool:
    """가용성 조건 (1 + β)·(r_max − r_min)·dot_c_max ≤ u_max 만족 여부."""
    return cbf_availability_margin(r_min, r_max, u_max, dot_c_max, brake_buffer_ratio) >= -tol


def enforced_radius(r: float, brake_buffer_ratio: float = BRAKE_BUFFER_RATIO) -> float:
    """선언 반경 r → tier1 집행 반경 (1 + β)·r (ADR-0051 D25)."""
    return (1.0 + brake_buffer_ratio) * r


def tier1_cbf_params(scenario_id: str, sensitivity: str = 'nominal') -> Dict[str, float]:
    """scenario_id (S5/S6/S7) → tier1_filter CBF 파라미터 일괄 (단일 진실 소스).

    user_local 좌표 + r_min 은 location lookup (tier1_local_params), r_max 는
    ADR-0023 시나리오별 잠금, dot_c_max 는 cmsm-proof §6 가용성에서 파생
    (dot_c_max = u_max/((1 + β)(r_max − r_min)), C11 해소 · ADR-0051 D25 의 집행 반경 변화율 반영).
    β = ``BRAKE_BUFFER_RATIO`` 는 ``brake_buffer_ratio`` 키로 함께 돌려준다. 민감도 구성도 같은 비율이고,
    β 민감도 구성(ADR-0051 D31 (나) ``beta*``)만 β 를 덮어쓴다.

    Args:
        scenario_id: 'S5' | 'S6' | 'S7'.
        sensitivity: 파라미터 민감도 구성(``SENSITIVITY_CONFIGS``, ADR-0051 D19). 'nominal'(기본)이면
            덮어쓰기 없음. 다른 구성은 해당 값을 덮어쓰고 dot_c_max 를 다시 파생한다.

    Returns:
        dict — user_local_x/y/z + r_min + r_max + gamma + u_max + dot_c_max
        + brake_buffer_ratio (9 keys). 매 호출마다 새 dict.

    Raises:
        RuntimeError: scenario_id 측 VALID_SCENARIO_IDS 외.
        ValueError: sensitivity 가 SENSITIVITY_CONFIGS 외이거나 덮어쓴 결과 r_min 이 r_max 이상.
    """
    if scenario_id not in _R_MAX_BY_SCENARIO:
        raise RuntimeError(
            f'scenario_id={scenario_id!r} 측 unknown — '
            f'허용 = {sorted(_R_MAX_BY_SCENARIO)!r}'
        )
    location = SCENARIO_LOCATION[scenario_id]
    params = tier1_local_params(location)  # user_local_x/y/z + r_min
    if sensitivity not in SENSITIVITY_CONFIGS:
        raise ValueError(f'sensitivity={sensitivity!r} 무효 — {SENSITIVITY_IDS} (ADR-0051 D19)')
    params.update({
        'r_max': _R_MAX_BY_SCENARIO[scenario_id],
        'gamma': GAMMA,
        'u_max': U_MAX,
    })
    override = dict(SENSITIVITY_CONFIGS[sensitivity])
    beta = float(override.pop('brake_buffer_ratio', BRAKE_BUFFER_RATIO))  # D31 (나) 만 β 를 바꾼다
    params.update(override)
    if params['r_min'] >= params['r_max']:
        raise ValueError(f"sensitivity={sensitivity!r}: r_min={params['r_min']} ≥ r_max={params['r_max']}")
    params['brake_buffer_ratio'] = beta
    # 파생 (가용성 등호, 집행 반경 변화율 (1 + β) 배 — ADR-0051 D25)
    params['dot_c_max'] = params['u_max'] / ((1.0 + beta) * (params['r_max'] - params['r_min']))
    return params


def _get(scenario: str) -> Dict:
    if scenario not in _SCENARIOS:
        raise RuntimeError(
            f"scenario={scenario!r} 측 unknown — "
            f"허용 = {sorted(_SCENARIOS.keys())!r}"
        )
    return _SCENARIOS[scenario]


def user_marker_params(scenario: str) -> Dict[str, float]:
    """sim_user_marker 노드용 파라미터 반환.

    Args:
        scenario: 'livingroom' (default) | 'yard'.

    Returns:
        dict — user_x/y/z (월드 좌표) + r_min (4 keys). 매 호출마다 새 dict.

    Raises:
        RuntimeError: scenario 측 unknown.
    """
    s = _get(scenario)
    wx, wy, wz = s['world']
    return {'user_x': wx, 'user_y': wy, 'user_z': wz, 'r_min': s['r_min']}


def spawn_params(scenario: str) -> Dict[str, float]:
    """드론 spawn 위치 (world ENU) 반환 — sigma_bridge world→local 변환용.

    world 좌표(context_graph 객체)를 PX4 local frame(spawn 기준) setpoint로
    바꿀 때 spawn offset 을 빼는 데 사용 (local = world − spawn).

    Args:
        scenario: 'livingroom' (default) | 'yard'.

    Returns:
        dict — spawn_x/y/z (world ENU). 매 호출마다 새 dict.

    Raises:
        RuntimeError: scenario 측 unknown.
    """
    s = _get(scenario)
    sx, sy, sz = s['spawn']
    return {'spawn_x': sx, 'spawn_y': sy, 'spawn_z': sz}


def tier1_local_params(scenario: str) -> Dict[str, float]:
    """tier1_filter용 파라미터 반환.

    Args:
        scenario: 'livingroom' (default) | 'yard'.

    Returns:
        dict — user_local_x/y/z (드론 spawn 상대 ENU) + r_min (4 keys). 매 호출마다 새 dict.

    Raises:
        RuntimeError: scenario 측 unknown.
    """
    s = _get(scenario)
    lx, ly, lz = s['local']
    return {
        'user_local_x': lx,
        'user_local_y': ly,
        'user_local_z': lz,
        'r_min': s['r_min'],
    }
