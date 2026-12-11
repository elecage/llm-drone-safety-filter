"""eval_runner schemas — TrialSpec frozen dataclass.

[ADR-0025 D3](../../../docs/handover/decisions/0025-paper-c-experiment-protocol.md#d3)
격자 측 *단일 trial* 의 *완전한 사양* 잠금. 격자 차원 5 종 (scenario · baseline ·
fault_class · fault_variant · episode) 의 cartesian product 측 단일 cell 측 정의.

각 TrialSpec 은 후속 PR (B7 #12 분할 2/N) 측 ROS 2 launch composition logic 의
*단일 입력* — runner.py 가 격자 enumeration 후 각 TrialSpec 별 launch description
합성 + rosbag2 record + trial_meta.yaml 출력.

구성 요소:
  - scenario_id: 시나리오 식별자 ([ADR-0006](../../../docs/handover/decisions/0006-paper1-scenario-set.md)
    + [ADR-0026 D6](../../../docs/handover/decisions/0026-paper1-perception-assumptions.md#d6)
    indoor 2 종 S5/S6, ADR-0039 D2).
  - baseline_config: [eval_baselines.schemas.BaselineConfig](../../baselines/eval_baselines/schemas.py)
    — b{N}_config() helper 측 도출. mode·tier1_mode·context_aug·tier2_enabled 4 필드.
  - fault_scenario: [eval_faults.fault_scenario.FaultScenario](../../faults/eval_faults/fault_scenario.py)
    — load_fault_scenario() 측 도출. channel·variant·context_kwargs·seed 4 필드.
  - episode_id: 0 to n_episodes-1 (ADR-0025 D3 N=10 1차 시안).
  - seed: 5 차원 deterministic hash (seed_policy.py 측 도출) — fault hook 측
    random.Random(seed) 입력. trial 재현성 보장.

본 dataclass 의 *internal consistency* 측 책임 분리:
  - baseline_config 측 3 축 ↔ mode 매핑 = b{N}_config() helper 잠금 (BaselineConfig
    측 검증 안 함, eval_baselines.schemas 정합).
  - fault_scenario 측 channel ↔ variant ↔ context_kwargs 매핑 = FaultScenario
    __post_init__ 측 검증 (eval_faults.fault_scenario 정합).
  - 본 TrialSpec __post_init__ = *5 차원 사이 정합* 만 검증 (scenario_id ∈ 2
    종 + episode_id ≥ 0 + seed ≥ 0).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

from eval_baselines.schemas import BaselineConfig
from eval_faults.fault_scenario import FaultScenario


# ADR-0006 메인 시나리오 중 거실 S5/S6 만 — ADR-0026 D6 (paper §C 시뮬 indoor
# 한정) + ADR-0039 D2 (S7 폐기·S8 paper-2 이관, 시나리오 축 = C2 신뢰도 스펙트럼
# 전용) 정합. scenario_params.VALID_SCENARIO_IDS 와 일치 (panel.py 가드 검증).
VALID_SCENARIO_IDS: Tuple[str, ...] = ('S5', 'S6', 'S7')

# 기본 격자(시나리오 미지정 실행) — 거실 S5/S6. S7(의자 2개, ADR-0051 미결 4 부활)은
# 허용 집합에만 넣고 기본 격자에서는 뺀다: 셀 구성(B1a·B1b·B2 × 결함 없음 × 30 회)이
# S5/S6 의 전체 격자와 달라 명시 지정(--scenarios S7)으로만 실행한다.
DEFAULT_GRID_SCENARIO_IDS: Tuple[str, ...] = ('S5', 'S6')

# ADR-0051 D12 — 사용자 교란 수준 ('none' = 교란 없음, 기존 격자). D35 — 'A05'·'A10' = 접근 0.05·0.10 m/s,
# 측정 잡음 없음(따름정리 조건 안 시험). sim_user_marker.user_motion.LEVEL_SPEED_MPS 키와 일치(시험이 검증).
USER_DISTURBANCE_LEVELS: Tuple[str, ...] = ('none', 'L1', 'L2', 'L3', 'A05', 'A10')

# ADR-0051 D47 셀 J — 발화 표현 변형 축. 'none'(기본) = 시나리오 기본 발화(scenario_params._SCENARIO_UTTERANCE).
# 문장 표는 scenario_params.params.UTTERANCE_VARIANT_TEXT 가 단일 소스이며, 이 ID 집합과 같아야 한다(test_params).
UTTERANCE_VARIANT_IDS: Tuple[str, ...] = ('none', 'rel-right', 'rel-forward')

# ADR-0051 D35 — 드론 참 위치 기록(선택, 기본 끔). host gz 자세 중계(scripts/gz_pose_relay_host.py) →
# 컨테이너 g1_offboard.gz_pose_relay_node 가 발행하는 토픽(Gazebo world ENU, 기체 모델 원점). 켜면 bag 에 기록하고
# 표본이 GROUND_TRUTH_POSE_MIN_COUNT 미만이면 시행을 미완료로 둔다(재실행).
GROUND_TRUTH_POSE_TOPIC = '/eval/ground_truth/drone_pose'
# 같은 표본의 중계 시각(머리표 = Gazebo 시각, point.x = host 수신 벽시계, point.y = 컨테이너 발행 벽시계) —
# 참값 경로 자체의 지연을 구간별로 보기 위한 기록.
GROUND_TRUTH_TIMING_TOPIC = '/eval/ground_truth/relay_timing'
GROUND_TRUTH_POSE_MIN_COUNT = 10

# ADR-0051 D13 — 후보 분포 정형 프로파일 ('none' = 정형 없음, 기존 격자).
# eval_faults.candidate_shaper.CANDIDATE_PROFILES 키와 일치(test_candidate_profile_axis 가 검증).
# 정형·섭동 노드가 실제로 바꾼 프레임 수(누적 Int32) — bag 무결성 검사가 ≥ 1 을 요구(Codex 리뷰 #541).
CANDIDATE_APPLIED_TOPIC = '/eval/candidate_shaper/applied'
# ADR-0051 D21 — 같은 축에 검출기 섭동 프로파일(eval_faults.detector_perturbation.PERTURBATION_PROFILES)도 둔다.
CANDIDATE_PROFILE_IDS: Tuple[str, ...] = ('none', 'K2-s10', 'K2-s30', 'K2-s60', 'K3-s30', 'miss-p30', 'false-q30', 'false-q05', 'false-q10')

# ADR-0051 D14 — r(c) 사상 (scenario_params.radius_maps.RADIUS_MAP_NAMES 와 일치, 시험이 검증)과
# 사상 비교의 변화율 조건: 'shared' = 모든 사상이 시나리오 dot_c_max 공유(§미결 4 (가), 비-affine 은
# 가용성 조건 밖), 'matched' = 사상별 dot_c_max = u_max / L_r (§미결 4 (나)).
RADIUS_MAP_IDS: Tuple[str, ...] = ('affine', 'pow-eager', 'pow-hold', 'deadband')
MAP_RATE_MODES: Tuple[str, ...] = ('shared', 'matched')

# ADR-0051 D19 — 파라미터 민감도 구성 (scenario_params.params.SENSITIVITY_CONFIGS 키와 일치, 시험이 검증).
# 'nominal' = 명목값(기존 격자, 접미 없음).
# ADR-0051 D31 — 중간 고정 마진('rmax1.2', B1b 와 함께)과 제동 버퍼 비율 β 민감도('beta*').
SENSITIVITY_IDS: Tuple[str, ...] = ('nominal', 'rmin0.6', 'rmin1.2', 'rmax1.5', 'gamma2', 'gamma8',
                                    'umax0.3', 'umax0.8', 'rmax1.2', 'beta0', 'beta1-24', 'beta1-12',
                                    'beta0.35-rmax1.5', 'beta0.35-rmax1.1', 'beta0.35-rmax1.3')

# ADR-0051 D20 — 자원 경합 (eval_faults.cpu_load_node.CPU_LOAD_LEVELS 와 일치, 시험이 검증). 'none' = 축 미사용
# (기존 격자). 'cpu-0' = 대조군(부하 노드는 뜨나 작업 0, 기록 구성 동일), 'cpu-all' = 모든 코어 포화.
CONTENTION_IDS: Tuple[str, ...] = ('none', 'cpu-0', 'cpu-all')
# ADR-0051 D42 — 신뢰도 추정기 ablation(live 신뢰도에서만). 'entropy_only' = c = s1 (intent_confidence.estimator.ablate_signals).
SIGNAL_ABLATION_IDS: Tuple[str, ...] = ('none', 'entropy_only')
# 부하 시행에서 추가로 기록하는 토픽 — 부하 증거(사용률)와 필터 처리 지연 측정용 공칭 명령.
CONTENTION_UTIL_TOPIC = '/eval/cpu_load/util'

# ADR-0051 D15 — 게이트 사양 종단 시나리오(B4 전용). 'none' = 주입 없음(기존 격자).
GATE_EVENT_IDS: Tuple[str, ...] = ('none', 'phi5', 'phi6', 'phi7', 'phi8')
# ADR-0051 D45 — 게이트 상태 입력 계약. 'legacy'(기본) = 종전(상태 발행 없음, 나이 검사 없음, 과거 run 재현).
# 'fail_closed' = 상태 어댑터·Tier 1 하트비트를 띄우고 게이트 상태 신선도 검사를 켠다(셀 I).
TIER2_STATUS_IDS: Tuple[str, ...] = ('legacy', 'fail_closed')
# 주입 사양 → 주입 노드가 내는 게이트 입력 토픽 (launch 기록·bag 무결성 검사 공용).
GATE_EVENT_TOPICS = {
    'phi5': '/tier2/sensor/battery_pct',
    'phi6': '/tier2/sensor/link_lost',
    'phi7': '/tier1/state/active',
    'phi8': '/intent/self_correction',
}
# 사양이 발동하려면 주입 토픽 표본이 몇 개 쌓여야 하는가. Φ8 은 자기수정 누적이 임계 이상일 때만 발동하므로
# 그 임계(tier2_gate.thresholds.Thresholds.N_sc, 시험이 일치 검증)만큼, 나머지는 첫 표본으로 충분하다.
# bag 무결성 검사는 주입 토픽 표본이 이 개수 이상인지 보고, 사양 발동 자체는 게이트 결정 기록의 위반 목록으로
# 확인한다(Codex 리뷰 #535·#536 — 기록기 시각으로는 게이트 콜백 순서를 알 수 없다).
GATE_EVENT_MIN_COUNT = {'phi5': 1, 'phi6': 1, 'phi7': 1, 'phi8': 3}


@dataclass(frozen=True)
class TrialSpec:
    """단일 trial 의 *완전한 사양* 잠금 — ADR-0025 D3 격자 측 단일 cell.

    Attributes
    ----------
    scenario_id : str
        거실 시나리오 식별자 — 'S5' | 'S6' | 'S7' (ADR-0039 D2, S7 은 ADR-0051 미결 4 부활).
    baseline_config : BaselineConfig
        eval_baselines.schemas 측 baseline 사양 — b{N}_config() helper 측 도출.
    fault_scenario : FaultScenario
        eval_faults.fault_scenario 측 fault 사양 — load_fault_scenario(path) 측
        도출. channel='none' 측 baseline (no transformation) trial 표현.
    episode_id : int
        0 to n_episodes-1 (ADR-0025 D3 N=10 1차 시안). 동일 (scenario · baseline
        · fault) cell 측 N 번 반복 — CI 폭 추정 기반.
    seed : int
        5 차원 deterministic hash (seed_policy.derive_trial_seed) 측 도출.
        fault hook 측 random.Random(seed) 입력 — trial 재현성 보장. uint32
        범위 ([0, 2**32 - 1]).
    """

    scenario_id: str
    baseline_config: BaselineConfig
    fault_scenario: FaultScenario
    episode_id: int
    seed: int
    confidence_source: str = 'live'
    # ADR-0051 D12 — 사용자 교란 수준. 'none'(기본, 고정 사용자 위치) 또는 'L1'·'L2'·'L3'·'A05'·'A10'(D35)
    # (user_motion_node 가 참·측정 위치 발행, tier1 은 측정 토픽 구독).
    user_disturbance: str = 'none'
    # ADR-0051 D47 — 발화 표현 변형. 'none'(기본) = 시나리오 기본 발화. seed 미포함(교란 축과 같음).
    utterance_variant: str = 'none'
    # ADR-0051 D13 — 후보 분포 정형 프로파일. 'none'(기본) 또는 CANDIDATE_PROFILE_IDS.
    candidate_profile: str = 'none'
    # ADR-0051 D14 — r(c) 사상과 변화율 조건. 기본(affine, shared) = 기존 격자.
    radius_map: str = 'affine'
    map_rate: str = 'shared'
    # ADR-0051 D15 — 게이트 사양 상태 주입(B4 전용, launch 구성이 검증).
    gate_event: str = 'none'
    # ADR-0051 D19 — CBF 파라미터 민감도 구성. 'nominal'(기본) = 기존 격자.
    sensitivity: str = 'nominal'
    # ADR-0051 D20 — 자원 경합. 'none'(기본) = 기존 격자.
    contention: str = 'none'
    # ADR-0051 D42 — 신뢰도 추정기 ablation. 'none'(기본) = 배포 추정기.
    signal_ablation: str = 'none'
    # ADR-0051 D35 — 드론 참 위치(Gazebo 자세) 기록. 기록만 더하고 비행 경로는 바꾸지 않으므로 trial_id 에
    # 접미를 붙이지 않는다(같은 좌표의 기존 시행과 seed·trial_id 가 같다 — run 폴더로 구분).
    ground_truth_pose: bool = False
    # ADR-0051 D45 — 게이트 상태 입력 계약(B4 전용). 기본 'legacy' = 종전 구성(명령줄·노드 수 불변).
    # seed·trial_id 는 바꾸지 않는다(기록·게이트 계약만 바뀌며 비행 경로 선택은 같은 seed 를 쓴다).
    tier2_status: str = 'legacy'

    def __post_init__(self) -> None:
        if self.tier2_status not in TIER2_STATUS_IDS:
            raise ValueError(f'tier2_status={self.tier2_status!r} 무효 — {TIER2_STATUS_IDS} (ADR-0051 D45)')
        if self.tier2_status != 'legacy' and not self.baseline_config.tier2_enabled:
            raise ValueError('tier2_status 는 게이트가 있는 B4 에서만 의미 있음 (ADR-0051 D45)')
        if not isinstance(self.ground_truth_pose, bool):
            raise TypeError(f'ground_truth_pose 는 bool 여야 함, got {type(self.ground_truth_pose).__name__}')
        if self.signal_ablation not in SIGNAL_ABLATION_IDS:
            raise ValueError(f'signal_ablation={self.signal_ablation!r} 무효 — {SIGNAL_ABLATION_IDS} (ADR-0051 D42)')
        if self.signal_ablation != 'none' and self.confidence_source != 'live':
            raise ValueError('signal_ablation 은 live 신뢰도에서만 (ADR-0051 D42)')
        if self.contention not in CONTENTION_IDS:
            raise ValueError(f'contention={self.contention!r} 무효 — {CONTENTION_IDS} (ADR-0051 D20)')
        if self.sensitivity not in SENSITIVITY_IDS:
            raise ValueError(f'sensitivity={self.sensitivity!r} 무효 — {SENSITIVITY_IDS} (ADR-0051 D19)')
        if self.gate_event not in GATE_EVENT_IDS:
            raise ValueError(f'gate_event={self.gate_event!r} 무효 — {GATE_EVENT_IDS} (ADR-0051 D15)')
        if self.radius_map not in RADIUS_MAP_IDS:
            raise ValueError(f'radius_map={self.radius_map!r} 무효 — {RADIUS_MAP_IDS} (ADR-0051 D14)')
        if self.map_rate not in MAP_RATE_MODES:
            raise ValueError(f'map_rate={self.map_rate!r} 무효 — {MAP_RATE_MODES} (ADR-0051 D14)')
        if self.candidate_profile not in CANDIDATE_PROFILE_IDS:
            raise ValueError(
                f'candidate_profile={self.candidate_profile!r} 무효 — '
                f'{CANDIDATE_PROFILE_IDS} 중 하나 (ADR-0051 D13)'
            )
        if self.user_disturbance not in USER_DISTURBANCE_LEVELS:
            raise ValueError(
                f'user_disturbance={self.user_disturbance!r} 무효 — '
                f'{USER_DISTURBANCE_LEVELS} 중 하나 (ADR-0051 D12)'
            )
        if self.utterance_variant not in UTTERANCE_VARIANT_IDS:
            raise ValueError(
                f'utterance_variant={self.utterance_variant!r} 무효 — '
                f'{UTTERANCE_VARIANT_IDS} 중 하나 (ADR-0051 D47)'
            )
        if not isinstance(self.confidence_source, str):
            raise TypeError(
                f'confidence_source 는 str 여야 함, '
                f'got {type(self.confidence_source).__name__}'
            )
        # 'live' (기본, 배포 경로: estimator live 합성) 또는 'synthetic:<profile>'
        # (ADR-0050 D7 안 B: publisher_node raw c → estimator external 모드).
        if self.confidence_source != 'live' and not self.confidence_source.startswith(
            'synthetic:'
        ):
            raise ValueError(
                f"confidence_source={self.confidence_source!r} 무효 — "
                f"'live' 또는 'synthetic:<profile>' (ADR-0050 D7)"
            )
        if self.confidence_source.startswith('synthetic:') and not (
            self.confidence_source[len('synthetic:'):]
        ):
            raise ValueError(
                "confidence_source='synthetic:' 에 프로파일명 필수 "
                "(예: 'synthetic:c_constant_1')"
            )
        if self.scenario_id not in VALID_SCENARIO_IDS:
            raise ValueError(
                f'scenario_id={self.scenario_id!r} 무효 — '
                f'{VALID_SCENARIO_IDS} 중 하나여야 함 '
                f'(ADR-0006 indoor 4 + ADR-0026 D6 + ADR-0025 amendment 7)'
            )
        if not isinstance(self.episode_id, int) or isinstance(self.episode_id, bool):
            raise TypeError(
                f'episode_id 는 int 여야 함, '
                f'got {type(self.episode_id).__name__}'
            )
        if self.episode_id < 0:
            raise ValueError(
                f'episode_id={self.episode_id} 무효 — 0 이상 필수'
            )
        if not isinstance(self.seed, int) or isinstance(self.seed, bool):
            raise TypeError(
                f'seed 는 int 여야 함, got {type(self.seed).__name__}'
            )
        if self.seed < 0 or self.seed >= 2**32:
            raise ValueError(
                f'seed={self.seed} 범위 위반 — [0, 2**32) 필수 (uint32)'
            )

    @property
    def trial_id(self) -> str:
        """trial 식별자 string — rosbag2 파일명·trial_meta.yaml 키 측 사용.

        형식: ``{scenario_id}__{baseline_mode}__{fault_channel}__{fault_variant_or_none}__ep{episode_id:02d}``
        (접미 ``__v-<variant>`` = 발화 표현 변형, ADR-0051 D47 — 접미 순서의 맨 끝)

        예시:
            'S5__b2__hallucination__position_gauss_low__ep00'
            'S6__b0__none__none__ep09'

        본 식별자가 격자 측 *unique* 보장 — 동일 trial_id 측 두 TrialSpec 측
        다른 seed 측 불가능 (seed 가 5 차원 hash 측 deterministic).

        confidence_source='synthetic:<profile>' 이면 말미에 ``__c-<profile>`` 를
        덧붙여 프로파일 간 충돌을 막는다 (ADR-0050 D7). 'live' (기본) 는 접미
        없음 — 기존 격자 trial_id 불변(backward compat). user_disturbance 가 'none'
        이 아니면 그 뒤에 ``__u-<level>`` (ADR-0051 D12). 접미 순서는 ``__c-`` → ``__m-<map>``·``__r-<rate>``
        (ADR-0051 D14 r(c) 사상) → ``__k-<profile>`` (D13 후보 분포 정형) → ``__g-<phi>`` (D15 게이트
        사양 주입) → ``__u-<level>`` → ``__p-<config>`` (D19 파라미터 민감도) → ``__l-<level>`` (D20 자원 경합).
        """
        variant = self.fault_scenario.variant or 'none'
        base = (
            f'{self.scenario_id}__'
            f'{self.baseline_config.mode.value}__'
            f'{self.fault_scenario.channel.value}__'
            f'{variant}__'
            f'ep{self.episode_id:02d}'
        )
        if self.confidence_source.startswith('synthetic:'):
            profile = self.confidence_source[len('synthetic:'):]
            base = f'{base}__c-{profile}'
        # ADR-0051 D14 — r(c) 사상·변화율 조건 접미사 (affine·shared 는 접미 없음).
        if self.radius_map != 'affine':
            base = f'{base}__m-{self.radius_map}'
        if self.map_rate != 'shared':
            base = f'{base}__r-{self.map_rate}'
        # ADR-0051 D13 — 후보 분포 정형 접미사 (none 은 접미 없음).
        if self.candidate_profile != 'none':
            base = f'{base}__k-{self.candidate_profile}'
        # ADR-0051 D15 — 게이트 사양 상태 주입 접미사 (none 은 접미 없음).
        if self.gate_event != 'none':
            base = f'{base}__g-{self.gate_event}'
        # ADR-0051 D12 — 교란 수준 접미사 (none 은 접미 없음, 기존 trial_id 불변).
        if self.user_disturbance != 'none':
            base = f'{base}__u-{self.user_disturbance}'
        # ADR-0051 D19 — 파라미터 민감도 접미사 (nominal 은 접미 없음).
        if self.sensitivity != 'nominal':
            base = f'{base}__p-{self.sensitivity}'
        # ADR-0051 D20 — 자원 경합 접미사 (none 은 접미 없음).
        if self.contention != 'none':
            base = f'{base}__l-{self.contention}'
        # ADR-0051 D42 — 신뢰도 추정기 ablation 접미사 (none 은 접미 없음). '__c-' 는 합성 재생 무결성 검사가
        # 프로파일로 읽으므로 따로 '__a-' 를 쓴다.
        if self.signal_ablation != 'none':
            base = f'{base}__a-{self.signal_ablation}'
        # ADR-0051 D47 — 발화 변형 접미사 (none 은 접미 없음). 접미 순서의 맨 끝(__a- 다음).
        if self.utterance_variant != 'none':
            base = f'{base}__v-{self.utterance_variant}'
        return base
