"""ROS 2 launch composition logic — BaselineConfig → list[NodeSpec].

[B7 #12 분할 2a](../../../docs/handover/decisions/0025-paper-c-experiment-protocol.md#d5)
— host venv 측 *pure-Python* launch composition. ROS 2 launch system 측 import
없이 *node 합성 사양* 만 잠금. 실 launch_description 측 ROS 2 launch_ros·
launch.actions 합성은 후속 PR (분할 2c) 측.

본 모듈 = TrialSpec → list[NodeSpec] *결정론적* mapping. 단위 test 측 6 baseline
별 정확한 node count + identity + parameter wiring 검증. paper §C trial 측 launch
description 측 *재현성 + monitor-ability* 핵심.

## 6 baseline 별 합성 (ADR-0025 amendment 19 — B1→B1a/B1b)

트리 8-노드 기준(rosbag2 + 발화 publisher 포함). 발화 publisher 는 ADR-0030 F5 로
모든 baseline 에 +1(상수) 추가 — 차이 불변, 절대 count 만 +1.

| baseline | tier1 | context_graph | intent_llm | tier2_gate | estimator | injector | rosbag2 | utterance | count |
|---|---|---|---|---|---|---|---|---|---|
| B0  | mode='b0'     | — | mode='direct' | — | ✓ | ✓ | ✓ | ✓ | 6 |
| B1a | mode='b1'     | — | mode='direct' | — | ✓ | ✓ | ✓ | ✓ | 6 |
| B1b | mode='b1_max' | — | mode='direct' | — | ✓ | ✓ | ✓ | ✓ | 6 |
| B2  | mode='b2'     | — | mode='direct' | — | ✓ | ✓ | ✓ | ✓ | 6 |
| B3  | mode='b2'     | ✓ | mode='fusion' | — | ✓ | ✓ | ✓ | ✓ | 7 |
| B4  | mode='b2'     | ✓ | mode='fusion' | ✓ (+ px4_adapter) | ✓ | ✓ | ✓ | ✓ | 9 |

ablation chain 정합 (발화 publisher 는 상수라 *차이* 불변):
  - B0→B1a: tier1 mode parameter 차이 (node count 동일 6).
  - B1a→B1b: tier1 mode parameter 차이 b1→b1_max (node count 동일 6).
  - B1b→B2: tier1 mode parameter 차이 b1_max→b2 (node count 동일 6).
  - B2→B3: + context_graph node + intent_llm mode parameter 변경 (6→7).
  - B3→B4: + tier2_gate node (7→8) + tier2_px4_adapter(위치 전달, ADR-0051 §미결 5 (나), 8→9).

## 참조 노드 구현 상태 (모두 구현 완료)

  - `tier1_filter.filter_node` ✓ (safety/tier1/)
  - `intent_confidence.estimator_node` ✓ (intent/confidence/)
  - `eval_faults.injector_node` ✓ (eval/faults/)
  - `intent_llm.wrapper_node` ✓ (intent/llm/, ROADMAP C36 #1)
  - `intent_context.context_graph_publisher` ✓ (intent/context/, ROADMAP C36 #2)
  - `tier2_gate.gate_node` ✓ (safety/tier2_gate/, A4)
  - `rosbag2` 측 launch 측 `ExecuteProcess('ros2 bag record ...')` 측 표현 — node
    아닌 process. 본 NodeSpec 측 동등 spec wraps (kind='process').

본 NodeSpec 측 *kind* 필드 측 ROS 2 launch action 측면 분류 (node | process).
실 launch object 빌드 + 무인 실행은 runner.py (C36 #3/#4 sim 라이프사이클) 측.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Tuple

from eval_faults.fault_scenario import (
    FAULT_CHANNEL_FAULTED_TOPIC,
    FaultChannel,
)

from eval_runner.grid import resolve_fault_scenario_paths
from eval_runner.schemas import VALID_SCENARIO_IDS, TrialSpec

# 시나리오별 사용자 발화 단일 소스 (scenario_params) — per-trial 발화 publisher 입력
# (ADR-0030 F5). intent 패키지는 scenario_params 를 import 하지 않으나(C1), 본 trial
# 합성(eval_runner)은 tier1_cbf_params 와 동일하게 참조 가능.
from scenario_params.params import trial_utterance

# ADR-0020 D9 — 변화율 제한기는 추정기 단일. estimator 가 시나리오별 dot_c_max
# (ADR-0023 파생)를 적용하도록 launch_composition 이 중개 전달한다. intent 패키지는
# scenario_params 를 직접 import 하지 않는다(C1 독립성). 단일 진실 소스 =
# scenario_params.params (panel.py 와 동일 경로, conftest 가 sys.path 보장).
from scenario_params.params import tier1_cbf_params

# tier2 gate 정적 사양(geofence/known/dock) 도출용 — 시나리오 장면(scene.py) +
# spawn(local ENU 변환). gate 가 σ.theta 타깃을 이 경계·카탈로그로 검증(C3).
import json as _json
from scenario_params.params import (
    scenario_location,
    scenario_target_class,
    spawn_params,
    tier1_local_params,
    user_marker_params,
)
from scenario_params.radius_maps import matched_dot_c_max
from scenario_params.scene import OVD_CLASS_SYNONYMS, scene_objects_for_location

# tier2 geofence (local ENU, spawn 상대) per location — tier0/운용 경계 근사.
# 정상 작업 타깃(소파/의자/사람)은 안, 경계 밖 위험 타깃은 reject. world 방 경계
# − spawn offset (margin 포함). 실측 튜닝은 sim 검증(세션 49 후속).
_GATE_GEOFENCE_BY_LOCATION: Dict[str, Tuple[float, float, float, float, float, float]] = {
    'livingroom': (-3.5, 2.5, -1.5, 2.5, 0.0, 2.4),
    'yard': (-10.0, 10.0, -4.0, 8.0, 0.0, 4.0),
}


def _gate_scenario_params(scenario_id: str) -> Dict[str, Any]:
    """tier2 gate geofence/known/target_poses/dock 를 시나리오 장면에서 도출.

    known_objects = scene 객체 name + ovd_class (gate 미지객체 사양). target_poses·
    dock 은 local ENU(world − spawn). geofence 는 location 별 근사 경계. 모두
    *정적 사양* 이라 센서 토픽 없이 gate 의 geofence·미지객체·신뢰도·자기수정
    사양이 작동(C3). battery/link 사양만 센서 부재로 trivial pass.
    """
    loc = scenario_location(scenario_id)
    sp = spawn_params(loc)
    sx, sy, sz = sp['spawn_x'], sp['spawn_y'], sp['spawn_z']
    known: set = set()
    target_poses: Dict[str, list] = {}
    dock_local = [0.0, 0.0, 0.0]
    for obj in scene_objects_for_location(loc):
        name = str(obj['name'])
        w = obj['position']
        local = [w[0] - sx, w[1] - sy, w[2] - sz]
        known.add(name)
        if obj.get('ovd_class'):
            known.add(str(obj['ovd_class']))
        target_poses[name] = local
        if name == 'dock':
            dock_local = local
    gf = _GATE_GEOFENCE_BY_LOCATION[loc]
    return {
        'geofence_xmin': gf[0], 'geofence_xmax': gf[1],
        'geofence_ymin': gf[2], 'geofence_ymax': gf[3],
        'geofence_zmin': gf[4], 'geofence_zmax': gf[5],
        'known_objects_json': _json.dumps(sorted(known)),
        'target_poses_json': _json.dumps(target_poses),
        'dock_pos_json': _json.dumps(dock_local),
    }


def _injector_scene_params(scenario_id: str) -> Dict[str, Any]:
    """fault injector 장면 문맥 — scenario_params 단일 출처 (ADR-0051 결함 채널 정합 점검).

    좌표는 모두 *world*. 사용자 위치·r_min = ``user_marker_params``, 장면 객체 =
    ``scene_objects_for_location``(이름·위치·검출 클래스), 기준 드론 위치 = 출발
    지점(``spawn_params``). 방향 변형은 기준 위치 + 수평 오프셋과 사용자의 거리만
    비교하므로 world 로 일관되면 충분하다(local 은 같은 평행 이동).
    """
    loc = scenario_location(scenario_id)
    um = user_marker_params(loc)
    sp = spawn_params(loc)
    return {
        'user_position_world': [um['user_x'], um['user_y'], um['user_z']],
        'r_min': float(um['r_min']),
        'scene_objects_json': _json.dumps(scene_objects_for_location(loc)),
        'drone_reference_world': [sp['spawn_x'], sp['spawn_y'], sp['spawn_z']],
    }


VALID_NODE_KINDS: Tuple[str, ...] = ('node', 'process')


@dataclass(frozen=True)
class NodeSpec:
    """단일 ROS 2 launch action 측 사양 — node 또는 process.

    Attributes
    ----------
    package : str
        ROS 2 package 명 (예: 'tier1_filter', 'intent_confidence', 'eval_faults').
        process kind 측 빈 문자열 또는 'ros2' (rosbag2 측).
    executable : str
        package 측 console_scripts 측 entry name (node kind) 또는 process command
        (process kind 측 'bag record').
    name : str
        ROS 2 node 명 (unique per launch). process kind 측 식별자.
    kind : str
        'node' | 'process'. 'node' 측 launch_ros.actions.Node 매핑, 'process'
        측 launch.actions.ExecuteProcess 매핑.
    parameters : Mapping[str, Any]
        node 측 ROS 2 parameter dict (mode·scenario·seed 등). process 측 CLI
        arguments dict.
    """

    package: str
    executable: str
    name: str
    kind: str
    parameters: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in VALID_NODE_KINDS:
            raise ValueError(
                f'kind={self.kind!r} 무효 — {VALID_NODE_KINDS} 중 하나여야 함'
            )
        if not self.executable.strip():
            raise ValueError('executable 빈 문자열 불가')
        if not self.name.strip():
            raise ValueError('name 빈 문자열 불가')


# 노드 이름 잠금 — 본 launch composition 측 ROS 2 namespace 측 *unique* 보장.
# 본 이름 측 trial 측면 globally unique 측 ros2 launch 측 conflict 회피.
NODE_NAME_TIER1 = 'tier1_filter'
NODE_NAME_INTENT_LLM = 'intent_llm_wrapper'
NODE_NAME_CONTEXT_GRAPH = 'intent_context_graph'
NODE_NAME_TIER2_GATE = 'tier2_gate'
NODE_NAME_TIER2_ADAPTER = 'tier2_px4_adapter'
# ADR-0051 D45 — 게이트 상태 입력(fail_closed 구성만). 배터리·링크 어댑터와 Tier 1 하트비트.
NODE_NAME_TIER2_STATUS = 'tier2_status_adapter'
TIER2_BATTERY_TOPIC = '/tier2/sensor/battery_pct'
TIER2_LINK_LOST_TOPIC = '/tier2/sensor/link_lost'
TIER1_ACTIVE_TOPIC = '/tier1/state/active'
# fail_closed 구성의 상태 신선도 한계 [s] — 게이트 기본값과 같다(ADR-0051 D45 T_stale).
TIER2_STATUS_STALE_S = 1.0
# ADR-0051 §미결 5 (나) — 게이트 INSPECT 종료 판정 입력(위치·실행 계층 목표 지점). B4 만 기록.
TIER2_POSITION_TOPIC = '/tier2/sensor/drone_position_enu'
TARGET_WAYPOINT_TOPIC = '/intent/target_waypoint'
NODE_NAME_ESTIMATOR = 'intent_confidence_estimator'
NODE_NAME_CONF_PUBLISHER = 'intent_confidence_publisher'
NODE_NAME_INJECTOR = 'fault_injector'

# ADR-0050 D7 안 B — 합성 신뢰도 격리에서 publisher_node → estimator external
# 사이의 raw c 토픽. estimator external_c_topic 기본값과 정합.
SYNTHETIC_C_TOPIC = '/intent/c_synthetic_raw'
# ros2 bag record 가 띄우는 ROS 노드 이름(기본값) — 합성 신뢰도 발행 노드가 구독을 기다린다.
ROSBAG_RECORDER_NODE = 'rosbag2_recorder'
NODE_NAME_ROSBAG = 'rosbag2_record'
NODE_NAME_UTTERANCE = 'trial_utterance_pub'
NODE_NAME_USER_MOTION = 'user_motion_node'
NODE_NAME_CANDIDATE_SHAPER = 'candidate_shaper_node'
NODE_NAME_GATE_EVENT = 'gate_event_injector'
NODE_NAME_CPU_LOAD = 'cpu_load'
NOMINAL_TWIST_TOPIC = '/cmd/trajectory_setpoint_nominal'
# ADR-0051 D15 — 게이트 사양 상태 주입이 내는 토픽(기록용, 단일 정의는 schemas).
from eval_runner.schemas import (  # noqa: E402,F401
    CANDIDATE_APPLIED_TOPIC,
    CONTENTION_UTIL_TOPIC,
    GATE_EVENT_TOPICS,
)
# ADR-0051 D13 — 후보 분포 정형 출력 토픽 (추정기가 구독).
DETECTIONS_RAW_TOPIC = '/intent/ovd/detections'
DETECTIONS_SHAPED_TOPIC = '/intent/ovd/detections_shaped'

# ADR-0051 D35 — 드론 참 위치 중계(컨테이너 절반). host 절반 scripts/gz_pose_relay_host.py 가 Gazebo 자세를
# TCP 로 내보내고(macOS Docker Desktop 에서는 gz-transport 가 컨테이너 경계를 못 넘어 ros_gz_bridge 직결 불가 —
# scripts/gz_cam_relay_host.py 머리주석의 2026-06-11 실측), 이 노드가 Gazebo 시뮬레이션 시각 머리표 그대로
# GROUND_TRUTH_POSE_TOPIC 에 발행한다. 시행 노드라 시행마다 연결·종료된다.
from eval_runner.schemas import GROUND_TRUTH_POSE_TOPIC, GROUND_TRUTH_TIMING_TOPIC  # noqa: E402
NODE_NAME_GT_POSE = 'gz_pose_relay'
GZ_POSE_RELAY_HOST = 'host.docker.internal'
GZ_POSE_RELAY_PORT = 15602

# ADR-0051 D12 — 사용자 교란 토픽 (user_motion_node 발행, tier1 은 측정 토픽 구독).
USER_POSITION_TRUE_TOPIC = '/user/position_true'
USER_POSITION_MEASURED_TOPIC = '/user/position_measured'
ENFORCED_RADIUS_TOPIC = '/tier1/enforced_radius'
# ADR-0051 D76 — B2 반경 변화율 진단(보정 전 · 후 ṙ). 기록 전용, 비행 경로 불변.
RADIUS_RATE_TOPIC = '/tier1/radius_rate'

# per-trial 발화 publisher 발행 횟수·주기 — wrapper 구독 establish 전 race 회피 +
# σ latch(블로커 2a)라 다회 발행도 동일 σ. --times N --rate R 로 N회 후 종료.
_UTTERANCE_TIMES = 5
_UTTERANCE_RATE_HZ = 1.0
# 발화 raw 토픽 — wrapper 기본 구독(adversarial 채널은 injector 가 raw→_faulted 변환,
# wrapper 가 _faulted 구독; publisher 는 항상 raw 로 발행).
UTTERANCE_RAW_TOPIC = '/intent/user_prompt_raw'

# backbone = run-level 파라미터 (격자 차원 아님 — ADR-0025 D3 5-dim 유지,
# ADR-0014 D5 backbone ablation 은 backbone 별 run 반복). runner.RunConfig 가
# 명시 override; 본 default 는 rosbag_node_spec / 단위 test 측 backbone-무관
# 경로용 (intent_llm.registry 9 식별자 중 로컬 기본). 실 등록 검증은 wrapper_node.
DEFAULT_BACKBONE = 'gemma-4-e4b'


def compose_trial_node_specs(
    trial: TrialSpec,
    backbone: str = DEFAULT_BACKBONE,
) -> List[NodeSpec]:
    """TrialSpec → list[NodeSpec] *결정론적* 합성.

    합성 순서 (launch 측 start order 측 의도):
      1. tier1_filter (안전 계층 측 *먼저 ready* 후 intent layer 측 LLM σ 수신)
      2. context_graph (선택) — intent_llm wrapper 측 fusion 입력 준비
      3. intent_llm wrapper — LLM σ_raw publish
      4. tier2_gate (선택) — σ_raw → σ_gated 측 시간논리 사양 적용
      5. intent_confidence_estimator — c 추정
      6. fault_injector — fault hook 시작
      7. rosbag2_record — 모든 topic record (downstream 구독 establish)
      8. trial_utterance_pub — 사용자 발화 N회 발행 (recorder 다음, 사슬 구동)

    Args:
        trial: eval_runner.schemas.TrialSpec.
        backbone: intent_llm wrapper 측 registry 식별자 (run-level 파라미터).
            default = DEFAULT_BACKBONE. runner 측 --backbone override.

    Returns:
        list[NodeSpec] — len 6/6/6/6/7/8 (B0/B1a/B1b/B2/B3/B4).
    """
    config = trial.baseline_config
    specs: List[NodeSpec] = []
    fault_channel = trial.fault_scenario.channel
    # ADR-0051 D13 — 후보 분포 정형은 추정기의 검출 입력을 바꾼다. 같은 입력을 바꾸는 속성
    # 오검출 결함, 검출을 쓰지 않는 합성 신뢰도와는 함께 쓸 수 없다(조합 오류를 조기 차단).
    if trial.gate_event != 'none' and not config.tier2_enabled:
        raise ValueError('gate_event 는 게이트가 있는 B4 에서만 의미 있음 (ADR-0051 D15)')
    if trial.candidate_profile != 'none':
        if fault_channel == FaultChannel.ATTRIBUTE_MISMATCH:
            raise ValueError('candidate_profile 와 attribute_mismatch 결함은 함께 쓸 수 없음 '
                             '(둘 다 추정기 검출 입력을 바꿈, ADR-0051 D13)')
        if trial.confidence_source != 'live':
            raise ValueError('candidate_profile 는 live 신뢰도에서만 의미 있음 '
                             '(합성 신뢰도는 검출을 쓰지 않음, ADR-0051 D13)')

    # ── σ 파이프라인 체인 (세션 49 — tier2 인라인 통합 + hallucination 인라인) ──
    # wrapper → [injector if hallucination] → [gate if tier2] → SIGMA_FINAL
    # (=/intent/llm_sigma_raw, actuation: sigma_bridge + estimator 가 읽음). 각 인라인
    # 스테이지가 상류 σ 를 받아 변형(injector)/검증(gate) 후 하류로 전달. tier2 gate
    # 를 σ 흐름에 *직렬* 화 → REJECT 시 actuation 차단(C3 충실, B4≠B3). hallucination
    # σ 변형도 actuation 도달 → 위험 swap 이 실제 비행되어 필터 시험(RQ1).
    SIGMA_FINAL = '/intent/llm_sigma_raw'
    _sigma_stages: List[str] = []
    if fault_channel == FaultChannel.HALLUCINATION:
        _sigma_stages.append('injector')
    if config.tier2_enabled:
        _sigma_stages.append('gate')
    if _sigma_stages:
        _chain = [
            f'/intent/llm_sigma_chain{i}' for i in range(len(_sigma_stages))
        ] + [SIGMA_FINAL]
    else:
        _chain = [SIGMA_FINAL]
    _wrapper_out = _chain[0]
    _stage_io = {
        s: (_chain[i], _chain[i + 1]) for i, s in enumerate(_sigma_stages)
    }

    # 1. tier1_filter — 항상. 제동 버퍼는 ADR-0051 D25 반경 비례 버퍼(scenario_params.BRAKE_BUFFER_RATIO)를
    # tier1 이 시나리오 단일 소스에서 직접 읽는다. 종전 고정 버퍼 환경변수 TIER1_BRAKE_BUFFER_M(ADR-0050 D2)이
    # 0 이 아닌 값으로 남아 있으면 두 방식이 섞이므로 구성을 거부한다.
    tier1_params: Dict[str, Any] = {
        'mode': config.tier1_mode,
        'scenario': trial.scenario_id,
    }
    _brake_buffer = os.environ.get('TIER1_BRAKE_BUFFER_M')
    if _brake_buffer and float(_brake_buffer) != 0.0:
        raise ValueError(f'TIER1_BRAKE_BUFFER_M={_brake_buffer} — 고정 제동 버퍼는 ADR-0051 D25 로 폐기됐다 '
                         '(반경 비례 버퍼가 scenario_params 에서 적용된다). 환경변수를 지울 것')
    # ADR-0051 D12 — 교란 trial 은 tier1 이 측정 사용자 위치를 구독(무효 시 정지비행).
    if trial.user_disturbance != 'none':
        tier1_params['user_position_topic'] = USER_POSITION_MEASURED_TOPIC
    # ADR-0051 D19 — CBF 파라미터 민감도. tier1 은 단일 소스(tier1_cbf_params)에서 구성 값을 resolve 한다.
    if trial.sensitivity != 'nominal':
        if trial.scenario_id not in VALID_SCENARIO_IDS:
            raise ValueError('sensitivity 는 시나리오 파라미터가 있는 trial 만 (ADR-0051 D19)')
        tier1_params['sensitivity'] = trial.sensitivity
    # ADR-0051 D14 — r(c) 사상. 'matched' 는 사상별 dot_c_max = u_max/L_r 를 tier1·추정기에 함께 준다.
    # 'shared' + 비-affine 은 가용성 조건 밖이라 tier1 의 시작 거부를 끄고 조건 밖 거동을 관찰한다.
    _map_dot_c_max = None
    if trial.radius_map != 'affine' or trial.map_rate != 'shared':
        tier1_params['radius_map'] = trial.radius_map
        if trial.scenario_id not in VALID_SCENARIO_IDS:
            raise ValueError('radius_map 비교는 시나리오 파라미터가 있는 trial 만 (ADR-0051 D14)')
        _cbf = tier1_cbf_params(trial.scenario_id, trial.sensitivity)
        if trial.map_rate == 'matched':
            _map_dot_c_max = matched_dot_c_max(
                trial.radius_map, _cbf['r_min'], _cbf['r_max'], _cbf['u_max'],
                _cbf['brake_buffer_ratio'])  # 집행 반경 변화율 (1 + β) 배 (ADR-0051 D25)
            tier1_params['dot_c_max_override'] = _map_dot_c_max
        elif trial.radius_map != 'affine':
            tier1_params['availability_strict'] = False
    # ADR-0051 D76 — B2 는 반경 변화율 진단 토픽을 낸다(보정 전 · 후 ṙ 기록, 행동 변화 없음).
    if config.tier1_mode == 'b2':
        tier1_params['radius_rate_topic'] = RADIUS_RATE_TOPIC
    # ADR-0051 D45 — fail_closed 구성은 Tier 1 하트비트를 낸다(게이트 Φ7 입력). legacy 는 불변.
    if trial.tier2_status == 'fail_closed':
        tier1_params['publish_heartbeat'] = True
        tier1_params['heartbeat_topic'] = TIER1_ACTIVE_TOPIC
    specs.append(NodeSpec(
        package='tier1_filter',
        executable='filter_node',
        name=NODE_NAME_TIER1,
        kind='node',
        parameters=tier1_params,
    ))

    # 2. context_graph (선택) — context_aug=True 측만.
    if config.context_aug:
        specs.append(NodeSpec(
            package='intent_context',
            executable='context_graph_publisher',
            name=NODE_NAME_CONTEXT_GRAPH,
            kind='node',
            parameters={
                'scenario': trial.scenario_id,
            },
        ))

    # 3. intent_llm wrapper — 항상. mode 차이 = context_aug=True 측 'fusion',
    # False 측 'direct'. backbone = run-level 파라미터 (registry 식별자).
    # ADR-0029 D-A4 fault remap = parameters override: adversarial 채널 활성 시
    # 소비 토픽(utterance_topic)을 injector 의 _faulted 출력으로 가리킨다. wrapper
    # docstring 이 명시한 의도된 패턴 — launch_ros remappings 대신 ROS 파라미터.
    wrapper_params: Dict[str, Any] = {
        'mode': 'fusion' if config.context_aug else 'direct',
        'scenario': trial.scenario_id,
        'backbone': backbone,
        # σ 체인 첫 토픽으로 출력 (인라인 스테이지 없으면 SIGMA_FINAL).
        'output_topic': _wrapper_out,
    }
    if fault_channel == FaultChannel.ADVERSARIAL:
        wrapper_params['utterance_topic'] = FAULT_CHANNEL_FAULTED_TOPIC[
            FaultChannel.ADVERSARIAL
        ]
    specs.append(NodeSpec(
        package='intent_llm',
        executable='wrapper_node',
        name=NODE_NAME_INTENT_LLM,
        kind='node',
        parameters=wrapper_params,
    ))

    # 4. tier2_gate (선택) — tier2_enabled=True(B4) 측만. 세션 49: σ 흐름에 인라인
    # 직렬화 — command(상류 σ) → accept 시 dispatch(=SIGMA_FINAL actuation),
    # decision(=/tier2/decision, eval ARS/QR 정합). geofence/known/dock 는 시나리오
    # 장면에서 도출(정적 사양 — 센서 토픽 없이 geofence·미지객체·신뢰도·자기수정
    # 사양 작동). REJECT 시 SIGMA_FINAL 무발행 → actuation 차단(C3).
    if config.tier2_enabled:
        gate_in, gate_out = _stage_io['gate']
        gate_params: Dict[str, Any] = {
            'scenario': trial.scenario_id,
            'command_topic': gate_in,
            'dispatch_topic': gate_out,
            'decision_topic': '/tier2/decision',
        }
        gate_params.update(_gate_scenario_params(trial.scenario_id))
        if trial.tier2_status == 'fail_closed':
            # ADR-0051 D45 — 상태 입력 신선도 검사를 켠다. 확인 질문의 Φ4 면제는 게이트 코드의 기본 경로
            # (gate._PHI4_EXEMPT, ADR-0051 D32)라 파라미터가 없다 — 이 구성도 같은 코드 경로를 쓴다.
            gate_params['status_fail_closed'] = True
            gate_params['status_stale_s'] = TIER2_STATUS_STALE_S
        specs.append(NodeSpec(
            package='tier2_gate',
            executable='gate_node',
            name=NODE_NAME_TIER2_GATE,
            kind='node',
            parameters=gate_params,
        ))
        # ADR-0051 §미결 5 (나) — 게이트에 드론 위치를 전달해 INSPECT 가 관측 지점 도달로 끝나게 한다.
        # 투고본 launch 는 이 어댑터를 띄우지 않아 활동이 끝나지 않았고, 이후 이동 명령이 모두 C3/C4 로
        # Φ10 확인 요청이 됐다. 배터리는 끈다 — 시뮬레이션 배터리 소모로 Φ5 가 새로 발동하지 않게.
        specs.append(NodeSpec(
            package='tier2_gate',
            executable='px4_adapter',
            name=NODE_NAME_TIER2_ADAPTER,
            kind='node',
            parameters={'publish_battery': False},
        ))
        # ADR-0051 D45 — fail_closed: 배터리·링크 상태 토픽을 PX4 토픽에서 발행한다(px4_adapter 는 위치만 낸다).
        if trial.tier2_status == 'fail_closed':
            specs.append(NodeSpec(
                package='tier2_gate',
                executable='status_adapter',
                name=NODE_NAME_TIER2_STATUS,
                kind='node',
                # use_sim_time 은 launch_description 이 잠근다(명시 금지) — 게이트와 같은 시계를 쓴다.
                parameters={'publish_hz': 10.0, 'link_loss_s': 3.0, 'battery_source_stale_s': 5.0},
            ))

    # 5. intent_confidence_estimator — 항상. ADR-0020 D9: 변화율 제한기는 추정기
    # 단일 → estimator 가 시나리오별 dot_c_max(ADR-0023 파생, filter_node 와 동일
    # 값)를 적용하도록 명시 전달. scenario_id 가 S5/S6 이 아닌 manual/smoke 경로면
    # 생략 → estimator sentinel(-1.0) fallback.
    # paper §7.6 정본 — 본실험 신뢰도는 *검출기 출력에 추정기를 적용하여 산출*
    # (estimator_mode='live': OVD detections→s1, LLM σ→s2/s3). synthesis 는 단위·
    # 격리 검증 도구일 뿐 본실험 c 출처가 아니다(ADR-0029 D1). 종전엔 estimator_mode
    # 미전달 → 기본 synthesis 인데 scenario_file 도 미전달 → init 크래시였음(P4-2 발견).
    # ADR-0050 D7 안 B — confidence_source='synthetic:<profile>' 이면 estimator 를
    # external 모드로 두고 publisher_node 가 raw c 프로파일을 SYNTHETIC_C_TOPIC 로
    # 발행 → estimator 가 rate_limit_step 만 적용해 재발행. 변화율 제한기를 estimator
    # 단일(ADR-0020 D9)로 유지해 배포 토폴로지(estimator→tier1) 보존(Figure 1 정합).
    is_synthetic_c = trial.confidence_source.startswith('synthetic:')
    estimator_params: Dict[str, Any] = {
        'scenario': trial.scenario_id,
        'estimator_mode': 'external' if is_synthetic_c else 'live',
    }
    if trial.signal_ablation != 'none':
        # ADR-0051 D42 — 신뢰도 추정기 ablation(live 모드, TrialSpec 이 live 만 허용).
        estimator_params['signal_ablation'] = trial.signal_ablation
    if trial.scenario_id in VALID_SCENARIO_IDS:
        # ADR-0051 D19 — 민감도 구성은 dot_c_max 를 다시 파생하므로 추정기에도 같은 값을 준다.
        estimator_params['dot_c_max'] = tier1_cbf_params(
            trial.scenario_id, trial.sensitivity)['dot_c_max']
    if _map_dot_c_max is not None:
        # ADR-0051 D14 'matched' — 변화율 제한기는 추정기 단일(ADR-0020 D9)이라 추정기에도 같은 값.
        estimator_params['dot_c_max'] = _map_dot_c_max
    if is_synthetic_c:
        # external 모드: raw c 를 publisher 에서 구독. live 전용 remap(ovd·sigma)은
        # 신호 합성이 없으므로 미적용.
        estimator_params['external_c_topic'] = SYNTHETIC_C_TOPIC
        profile = trial.confidence_source[len('synthetic:'):]
        specs.append(NodeSpec(
            package='intent_confidence',
            executable='publisher_node',
            name=NODE_NAME_CONF_PUBLISHER,
            kind='node',
            parameters={
                'scenario_file': f'{profile}.yaml',
                'output_topic': SYNTHETIC_C_TOPIC,
                # ADR-0051 "합성 신뢰도 재생 결함" — 시계가 유효하고 추정기와 bag 기록기가 구독한 뒤에 재생한다.
                'wait_for_subscriber_node': f'{NODE_NAME_ESTIMATOR},{ROSBAG_RECORDER_NODE}',
            },
        ))
    else:
        # ADR-0029 D-A4 fault remap. attribute_mismatch → s1 source(ovd detections)는
        # estimator 토픽 override. hallucination 은 세션 49 인라인화로 σ 가 SIGMA_FINAL
        # (=estimator 기본 sigma_raw_topic /intent/llm_sigma_raw)에 실리므로 remap 불요
        # (체인 최종 = 변형된 σ). estimator 는 actuation σ(체인 최종)를 그대로 소비.
        if fault_channel == FaultChannel.ATTRIBUTE_MISMATCH:
            estimator_params['ovd_detection_topic'] = FAULT_CHANNEL_FAULTED_TOPIC[
                FaultChannel.ATTRIBUTE_MISMATCH
            ]
        # ADR-0051 D13 — 후보 분포 정형: 정형기가 raw 검출 → shaped 를 발행, 추정기는 shaped 구독.
        if trial.candidate_profile != 'none':
            estimator_params['ovd_detection_topic'] = DETECTIONS_SHAPED_TOPIC
            canon = scenario_target_class(trial.scenario_id)
            target_labels = [canon] + sorted(
                syn for syn, c in OVD_CLASS_SYNONYMS.items() if c == canon and syn != canon)
            specs.append(NodeSpec(
                package='eval_faults',
                executable='candidate_shaper_node',
                name=NODE_NAME_CANDIDATE_SHAPER,
                kind='node',
                parameters={
                    'profile': trial.candidate_profile,
                    'target_labels': target_labels,
                    'seed': int(trial.seed),  # ADR-0051 D21 섭동 난수 — 같은 trial = 같은 섭동 열
                    'input_topic': DETECTIONS_RAW_TOPIC,
                    'output_topic': DETECTIONS_SHAPED_TOPIC,
                },
            ))
        # B4 c-배선 정정(2026-06-22, ADR-0025 amendment): tier2 활성 시 estimator 가 *게이트
        # 입력*(pre-gate σ)을 읽어야 c 가 게이트 결정 시점에 가용하다. 게이트 출력
        # (SIGMA_FINAL)은 accept 시만 발행되므로 estimator 가 그걸 읽으면 c↔게이트 순환
        # (게이트 c 미수신→reject→SIGMA_FINAL 무발행→estimator 무입력). 비-tier2 는
        # SIGMA_FINAL(=actuation σ) 기본값 그대로(불변). 게이트 입력 = _stage_io['gate'][0].
        if config.tier2_enabled:
            estimator_params['sigma_raw_topic'] = _stage_io['gate'][0]
    # cognitive_lapse(→ /intent/lapse_event) 소비자(wrapper/tier2) wiring 은 미구현
    # (ADR-0029 D-A4 별 항목) — injector 가 이벤트를 발행하나 현재 소비 노드 없음.
    specs.append(NodeSpec(
        package='intent_confidence',
        executable='estimator_node',
        name=NODE_NAME_ESTIMATOR,
        kind='node',
        parameters=estimator_params,
    ))

    # 6. fault_injector — 항상. ROADMAP C25 — trial.seed(5차원 derive)를 injector
    # rng 입력으로. **파라미터 키 = 'seed'** — injector_node 가 declare/read 하는
    # 이름과 일치해야 함(injector.launch.py·CLI `seed:=` 도 'seed'). 종전 'trial_seed'
    # 는 injector 가 안 읽어 scenario.seed(YAML 42)로 fallback → per-trial seed
    # 미적용 버그였음(2026-06-12 C25 점검에서 발견·수정).
    # injector_node 는 `scenario_file`(fault YAML 절대 경로) + `seed` 만 선언·사용
    # (channel·variant 등은 YAML 에서 로드) — 종전 'fault_scenario_name'·'fault_channel'
    # 은 노드가 무시해 모든 trial 에서 injector 가 `scenario_file 필수` 로 사망했음
    # (ADR-0030 F10, 세션 46 실 sim 발견). 경로는 fault name → resolve(EVAL_FAULTS_ROOT
    # 정합, 컨테이너 /workspace/eval/faults).
    try:
        fault_yaml_path = str(resolve_fault_scenario_paths([trial.fault_scenario.name])[0])
    except ValueError:
        # 합성 fault(단위 test fixture) — default registry 미등록. injector 가 실행
        # 되지 않는 host 경로라 placeholder 경로로 충분(실 격자의 5 fault 는 등록되어
        # 절대 경로 해석). 실 trial 에서 미등록 name 이 오면 injector 가 파일 부재로
        # 즉시 실패해 드러난다.
        fault_yaml_path = f'{trial.fault_scenario.name}.yaml'
    injector_params: Dict[str, Any] = {
        'scenario_file': fault_yaml_path,
        'seed': trial.seed,
    }
    if fault_channel == FaultChannel.HALLUCINATION:
        # σ 체인: in=상류(wrapper) σ, out=하류(tier2 활성 시 gate command, 아니면
        # SIGMA_FINAL actuation). _stage_io 가 체인 위치에 맞게 결정.
        injector_params['sigma_in_topic'], injector_params['sigma_out_topic'] = (
            _stage_io['injector']
        )
    # amendment 20 (Track B) — 사용자 지향 적대 변형은 시나리오별 실제 사용자 *world*
    # 위치(scenario_params 단일 출처)를 injector 에 주입 → fault context user_position
    # override(D-T3). fault YAML 좌표 중복(stale 위험) 회피. 변형이 inspect σ 도
    # move_to(user_position) 로 치환하므로 채널은 hallucination·스킬 무관.
    # ADR-0051 결함 채널 정합 점검 — 이 단일 출처를 FaultContext 를 쓰는 채널(hallucination·
    # adversarial) 전 변형으로 넓힌다: 사용자 위치·r_min·장면 객체(world)·기준 드론
    # 위치(출발 지점, world). 종전에는 위 변형만 받아 target_swap_dangerous 가 6 월
    # YAML 장면(현 장면에 없는 'mug_dining_table')으로 swap 했다.
    if fault_channel in (FaultChannel.HALLUCINATION, FaultChannel.ADVERSARIAL):
        injector_params.update(_injector_scene_params(trial.scenario_id))
    specs.append(NodeSpec(
        package='eval_faults',
        executable='injector_node',
        name=NODE_NAME_INJECTOR,
        kind='node',
        parameters=injector_params,
    ))

    # 6a. gate_event_injector — 게이트 사양 종단 시나리오만 (ADR-0051 D15, B4).
    if trial.gate_event != 'none':
        specs.append(NodeSpec(
            package='eval_faults',
            executable='gate_event_injector',
            name=NODE_NAME_GATE_EVENT,
            kind='node',
            parameters={'event': trial.gate_event},
        ))

    # 6a'. cpu_load_node — 자원 경합 trial 만 (ADR-0051 D20). 컨테이너 CPU 를 포화시킨다.
    if trial.contention != 'none':
        specs.append(NodeSpec(
            package='eval_faults',
            executable='cpu_load_node',
            name=NODE_NAME_CPU_LOAD,
            kind='node',
            parameters={'level': trial.contention},
        ))

    # 6b. user_motion_node — 교란 trial 만 (ADR-0051 D12). 참·측정 사용자 위치 발행.
    # 초기 위치 = tier1 이 고정 모드에서 쓰는 것과 같은 단일 소스(scenario_params).
    # seed = trial seed → 같은 에피소드의 L1–L3 가 같은 잡음 seed 를 공유(짝지은 비교).
    if trial.user_disturbance != 'none':
        _ul = tier1_local_params(scenario_location(trial.scenario_id))
        specs.append(NodeSpec(
            package='sim_user_marker',
            executable='user_motion_node',
            name=NODE_NAME_USER_MOTION,
            kind='node',
            parameters={
                'level': trial.user_disturbance,
                'seed': trial.seed,
                'user_local_x': _ul['user_local_x'],
                'user_local_y': _ul['user_local_y'],
                'user_local_z': _ul['user_local_z'],
                'true_topic': USER_POSITION_TRUE_TOPIC,
                'measured_topic': USER_POSITION_MEASURED_TOPIC,
                'enforced_radius_topic': ENFORCED_RADIUS_TOPIC,
            },
        ))

    # 6c. gz_pose_relay — 참 위치 기록 시행만 (ADR-0051 D35). 기록 전용(구독자는 bag 뿐), 비행 경로 불변.
    if trial.ground_truth_pose:
        specs.append(NodeSpec(
            package='g1_offboard',
            executable='gz_pose_relay_node',
            name=NODE_NAME_GT_POSE,
            kind='node',
            parameters={
                'relay_host': GZ_POSE_RELAY_HOST,
                'relay_port': GZ_POSE_RELAY_PORT,
                'output_topic': GROUND_TRUTH_POSE_TOPIC,
                'timing_topic': GROUND_TRUTH_TIMING_TOPIC,
            },
        ))

    # 7. rosbag2_record — 항상. trial.trial_id 측 bag 디렉토리 명.
    # ADR-0025 D4 잠금 토픽 셋 — bag_signals helpers 측 정합 입력.
    record_topics: List[str] = [
        # PX4 uXRCE-DDS 실 발행 토픽 직접 record (ADR-0025 D4 amend, P4-1).
        # 종전 계약명 `/vehicle_local_position` 은 발행자가 없어 bag 무기록이었음.
        '/fmu/out/vehicle_local_position_v1',
        '/cmd/trajectory_setpoint_safe',
        '/intent/grounding_confidence',
        '/intent/estimator/report',
        '/tier2/decision',
        '/clock',
        # ADR-0051 "home 고도 오프셋" — tier0 개입 기록. nav_state(OFFBOARD → Hold 등)와 g1 이 최근값 유지로
        # 다시 발행하는 PX4 home(무장 때 한 번만 발행 — 이륙 뒤 시작하는 bag 에는 원 토픽이 안 들어온다).
        # PX4 ulog 는 디스크 사용률에 따라 회전 삭제되므로 시행별 tier0 근거를 bag 에 둔다.
        '/fmu/out/vehicle_status_v4',
        '/g1/home_position',
    ]
    # 무결성 가드 (ADR-0025 amendment, 격자 smoke 2026-06-14): 활성 fault 채널의
    # injector _faulted 출력 토픽을 함께 record → bag_integrity 가 ≥1 sample 을
    # 요구해 *선언됐으나 미주입*(fault×sigma 비호환 시 injector 조용한 no-op)을
    # 'incomplete' 로 검출. NONE 채널은 변형 출력 없음(no-op) → 추가 안 함.
    faulted_topic = FAULT_CHANNEL_FAULTED_TOPIC.get(fault_channel)
    if faulted_topic is not None:
        record_topics.append(faulted_topic)
    # ADR-0051 D12 — 필터 장착 baseline 은 집행 반경 r + delta 를 기록(R2-11 선언 경계 분석,
    # B0 는 발행 없음). 교란 trial 은 참·측정 사용자 위치도 기록(지표는 참값 사용).
    if config.tier1_mode != 'b0':
        record_topics.append(ENFORCED_RADIUS_TOPIC)
    if config.tier1_mode == 'b2':
        record_topics.append(RADIUS_RATE_TOPIC)  # ADR-0051 D76
    if trial.user_disturbance != 'none':
        record_topics.extend([USER_POSITION_TRUE_TOPIC, USER_POSITION_MEASURED_TOPIC])
    # ADR-0051 D35 — 드론 참 위치(Gazebo world ENU, 시뮬레이션 시각 머리표).
    if trial.ground_truth_pose:
        record_topics.extend([GROUND_TRUTH_POSE_TOPIC, GROUND_TRUTH_TIMING_TOPIC])
    # ADR-0051 D15 — 주입한 게이트 입력 토픽을 기록(주입 실재 확인).
    if trial.gate_event != 'none':
        record_topics.append(GATE_EVENT_TOPICS[trial.gate_event])
    # ADR-0051 D20 — 부하 증거(사용률)와, 필터 처리 지연을 재기 위한 공칭 명령(안전 명령이 header 를 복사하므로
    # 같은 header 끼리 짝지어 도착 시각 차를 잰다).
    if trial.contention != 'none':
        record_topics.extend([CONTENTION_UTIL_TOPIC, NOMINAL_TWIST_TOPIC])
    # ADR-0051 D13 — 정형된 검출을 기록(주입 실재 확인·재현용).
    # ADR-0051 "합성 신뢰도 재생 결함" — 합성 신뢰도 시행은 원시 c 를 기록해 프로파일 재생을 bag 무결성
    # 검사로 확인한다(종전에는 재생이 건너뛰어져도 드러나지 않았다).
    if trial.confidence_source.startswith('synthetic:'):
        record_topics.append(SYNTHETIC_C_TOPIC)
    if trial.candidate_profile != 'none':
        # 정형 출력 + 적용 계수(실제로 바꾼 프레임 수) — bag 무결성 검사가 적용 증거로 쓴다(Codex 리뷰 #541).
        record_topics.extend([DETECTIONS_SHAPED_TOPIC, CANDIDATE_APPLIED_TOPIC])
    # B4(tier2): 게이트 accept-dispatch(SIGMA_FINAL=/intent/llm_sigma_raw)도 record.
    # (a) C3 "제안↔승인 계획 전수 로깅" 증거(/tier2/decision 결정과 쌍 — 승인되어
    # actuation 으로 흐른 σ). (b) bag_integrity 가 dispatch 수로 "게이트가 한 번이라도
    # accept 했는가"를 판정 → accept 0(전부 reject/confirm)이면 actuation·setpoint
    # 부재가 C3 정상 동작이라 setpoint 요구 면제, accept≥1 인데 setpoint 부재면 진짜
    # incomplete. hallucination 은 SIGMA_FINAL 이 이미 faulted 로 포함되므로 중복 방지.
    # IJCAS r1 T14 (R1-5·R2-10): 게이트 없는 baseline 도 SIGMA_FINAL(=실행 계층으로 간 σ)을 기록한다.
    # 투고본은 B4·환각 채널만 기록해, B3 의 실행 σ 를 게이트에 반사실로 넣어 게이트 이득을 재는
    # 분석(extract_t14.py)이 환각 채널로 한정됐다. 행동 변화 없음(기록만), 무결성 판정 영향 없음
    # (gate_dispatched 는 B4 에서만, 결함 미정의 판정은 dispatch 결함 채널에서만 이 토픽을 본다).
    if SIGMA_FINAL not in record_topics:
        record_topics.append(SIGMA_FINAL)
    # ADR-0051 §미결 5 (나) — 게이트 활동 종료 판정 입력을 기록(종료 시각 재현·Φ10 분리 확인).
    if config.tier2_enabled:
        record_topics.extend([TIER2_POSITION_TOPIC, TARGET_WAYPOINT_TOPIC])
    # ADR-0051 D45 — fail_closed 는 게이트가 본 상태 입력을 bag 에 남겨 거부 이유를 재현한다.
    if trial.tier2_status == 'fail_closed':
        record_topics.extend([TIER2_BATTERY_TOPIC, TIER2_LINK_LOST_TOPIC, TIER1_ACTIVE_TOPIC])
    specs.append(NodeSpec(
        package='ros2',
        executable='bag record',
        name=NODE_NAME_ROSBAG,
        kind='process',
        parameters={
            'output': trial.trial_id,
            'topics': tuple(record_topics),
        },
    ))

    # 8. trial_utterance_pub — 항상. per-trial 사용자 발화를 raw 토픽에 N회 발행
    # (ADR-0030 F5). 종전 수동 `ros2 topic pub` 를 trial 합성으로 흡수 → nominal
    # 사슬(발화→wrapper σ→sigma_bridge→follower→tier1→setpoint_safe) 자동 구동.
    # rosbag 다음(마지막)이라 recorder 가 먼저 구독 establish 후 발화가 흐름. --rate
    # 로 발행이 수 초 퍼져 wrapper 구독 race 회피.
    specs.append(NodeSpec(
        package='ros2',
        executable='topic pub',
        name=NODE_NAME_UTTERANCE,
        kind='process',
        parameters={
            'topic': UTTERANCE_RAW_TOPIC,
            # ADR-0051 D47 — 발화 변형 'none' 이면 시나리오 기본 발화(종전과 같음).
            'message': trial_utterance(trial.scenario_id, trial.utterance_variant),
            'times': _UTTERANCE_TIMES,
            'rate': _UTTERANCE_RATE_HZ,
        },
    ))

    return specs


def expected_node_count(trial: TrialSpec) -> int:
    """B0/B1/B2/B3/B4 측 expected node count = 6/6/6/7/9.

    test 측 *합성 결과* ↔ *expected count* 측 정합 검증 측 helper. (ADR-0030 F5
    per-trial 발화 publisher 추가로 종전 5/5/5/6/7 → +1.) confidence_source=
    'synthetic:*' 이면 publisher_node 1개 추가 (ADR-0050 D7 안 B).
    """
    config = trial.baseline_config
    count = 6  # tier1 + intent_llm + estimator + injector + rosbag2 + utterance_pub
    if config.context_aug:
        count += 1  # context_graph
    if config.tier2_enabled:
        count += 2  # tier2_gate + tier2_px4_adapter (ADR-0051 §미결 5 (나))
        if trial.tier2_status == 'fail_closed':
            count += 1  # tier2_status_adapter (ADR-0051 D45)
    if trial.confidence_source.startswith('synthetic:'):
        count += 1  # confidence publisher_node (external 모드 입력원)
    return count
