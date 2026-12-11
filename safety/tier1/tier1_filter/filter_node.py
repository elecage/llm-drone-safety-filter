"""티어1 안전 필터 노드 — B0 (pass-through) / B1 (정적 CBF-QP) / B2 (신뢰도 변조 CBF-QP).

ADR-0011 D1 architecture:

    [nominal source: G2 player / *의도해석기* / fault-injection]
       → /cmd/trajectory_setpoint_nominal   (TwistStamped, ENU, local frame)
       → /cmd/pose_setpoint_nominal         (PoseStamped, ENU, local frame)
       → [본 노드 — B0/B1/B2 분기]
       → /cmd/trajectory_setpoint_safe      (TwistStamped, ENU, local frame)
       → /cmd/pose_setpoint_safe            (PoseStamped, ENU, local frame)
       → [G1: ENU→NED 변환 + PX4 packing]

모드 (launch param ``mode``):
  - ``b0``: pass-through (필터 없음, 안전 위반 baseline 입증용).
  - ``b1``: 정적 CBF-QP — $r = r_\\text{min}$ 고정 (cmsm-proof §5 명제 1). baseline B1a
            (정적 최소 마진 = 효율 baseline, ADR-0025 amendment 19).
  - ``b1_max``: 정적 CBF-QP — $r = r_\\text{max}$ 고정. baseline B1b (정적 최대 마진 =
            안전 baseline, ADR-0025 amendment 19). ``b1`` 과 동일 정적 CBF 로직이되
            반경만 $r_\\text{max}$ — SR·$\\bar r$ 를 *실 비행* 으로 측정하기 위해 메트릭
            상수가 아니라 실제 $r_\\text{max}$ 로 비행.
  - ``b2``: 신뢰도 변조 CBF-QP — $r(\\tilde c) = r_\\text{min} + (1-\\tilde c)(r_\\text{max}-r_\\text{min})$
            (cmsm-proof §6 정리 2). $\\tilde c$는 변화율 제한기를 거친 신뢰도.

CBF spec (cmsm-proof §7.1 P1-P5, 2026-05-25 잠금):
  - $r_\\text{min} = 0.9$ m (b_human 0.75m + drone radius 0.142m + brake 0.025m).
  - $r_\\text{max} = 1.5$ m (시안; 시나리오 task spec에서 조정).
  - $\\gamma = 4.0$ /s (PX4 closed-loop $1/\\tau_\\text{ctrl}$).
  - $u_\\text{max} = 0.5$ m/s (EASA C2 conservative scaling).
  - $\\dot{\\tilde c}_\\text{max} = u_\\text{max} / (r_\\text{max} - r_\\text{min}) = 0.833$ /s
    (§6 가용성 조건에서 자동 derive).

신뢰도 입력 (B2 전용):
  - 구독 토픽: ``/intent/grounding_confidence`` (``std_msgs/Float32``, $c \\in [0,1]$).
  - 변화율 제한기: 매 update마다 $\\dot c_\\text{raw} = (c_\\text{new} - \\tilde c_\\text{prev}) / \\Delta t$
    계산 후 $|\\dot c| \\le \\dot c_\\text{max}$로 clamp. $\\tilde c$, $\\dot{\\tilde c}$ 저장.
  - 미수신 default: $\\tilde c = 1.0$ ($r = r_\\text{min}$, B1과 동일 동작 — fail-active).
    * fail-safe로 $\\tilde c = 0.0$ ($r = r_\\text{max}$)을 쓰지 *않는* 이유: 노드 부팅 직후
      *의도해석기* mock이 아직 publish 안 한 일시적 상태와, *의도해석기*가 실제로 모호 명령에
      반응해 $c$를 낮춘 상태를 구분 못 함. 노드 부팅 직후엔 B1 동작이 안전 측면에서 충분
      (정형 보장 = $\\mathcal{C}_\\text{floor}$ 전방불변성).
  - 비유한값 (NaN/Inf) 수신: 0.0(최대 마진)으로 복구 — *부재*(위 fail-active)와 달리
    *비정상*은 상류 고장 신호이므로 보수 방향 (confidence_guard.sanitize_confidence).

drone 위치 (``vehicle_local_position``) 미수신 (B1·B2): CBF 평가 불가 → nominal
twist 를 **영속도(안전 정지비행)로 대체** 발행. pose 는 projection 이 drone 위치와
무관하므로 정상 처리. (설계 근거: RESEARCH_CONTEXT §B11-8 — 위치 추적 실패 시
즉시 안전 호버를 티어1에 내장. 종전 pass-through 는 필터 우회 fail-unsafe 경로였음,
2026-06-12 세션 34 정정.)

사용자 위치 (ADR-0051 D12): 기본은 고정 파라미터(시나리오 resolve). ``user_position_topic``
(``geometry_msgs/PointStamped``, local ENU)을 설정하면 측정 위치를 구독해 쓰고, 첫 수신 전이나
마지막 수신 후 ``user_position_timeout_s`` 가 지나면 정지비행한다(twist = 영속도, pose = 현재
드론 위치 유지). 매 필터 계산의 집행 반경 $(1 + \beta) r$ (ADR-0051 D25) 은 ``/tier1/enforced_radius`` 로 발행한다
(행동 변화 없음 — 사용자 교란 발생기의 이동 시작 판정·선언 경계 분석용).

좌표계: 모든 토픽 ENU local frame (PX4 EKF origin 기준). `vehicle_local_position`
(NED)은 본 노드 내부에서 ENU로 변환 — $x_\\text{ENU} = y_\\text{NED}$,
$y_\\text{ENU} = x_\\text{NED}$, $z_\\text{ENU} = -z_\\text{NED}$.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy

from geometry_msgs.msg import PointStamped, PoseStamped, TwistStamped
from px4_msgs.msg import VehicleLocalPosition
from std_msgs.msg import Bool, Float32, Float32MultiArray

from tier1_filter.cbf_qp import (
    cbf_qp_velocity_modulated,
    cbf_qp_velocity_static,
    project_pose_to_safe_modulated,
    project_pose_to_safe_static,
)
from tier1_filter.confidence_guard import sanitize_confidence
from tier1_filter.radius_rate_guard import DEFAULT_CONFIDENCE_PERIOD_S, guard_radius_rate
from tier1_filter.user_position_source import (
    DEFAULT_USER_POSITION_TIMEOUT_S,
    user_position_valid,
)
from tier1_filter.scenario_layout import (
    VALID_SCENARIO_IDS,
    tier1_cbf_params,
)
from scenario_params.radius_maps import (
    DEFAULT_RADIUS_MAP,
    lipschitz,
    radius,
    radius_slope,
)


class FilterMode(Enum):
    B0 = 'b0'
    B1 = 'b1'
    B1_MAX = 'b1_max'
    B2 = 'b2'


def _px4_qos() -> QoSProfile:
    """PX4 uXRCE-DDS 호환 QoS — BEST_EFFORT + VOLATILE."""
    return QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        durability=QoSDurabilityPolicy.VOLATILE,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=5,
    )


class Tier1FilterNode(Node):
    def __init__(self) -> None:
        super().__init__('tier1_filter')

        # --- 파라미터 ---
        self.declare_parameter('mode', 'b0')
        self.declare_parameter('input_twist_topic', '/cmd/trajectory_setpoint_nominal')
        self.declare_parameter('input_pose_topic', '/cmd/pose_setpoint_nominal')
        self.declare_parameter('output_twist_topic', '/cmd/trajectory_setpoint_safe')
        self.declare_parameter('output_pose_topic', '/cmd/pose_setpoint_safe')
        # scenario_id (S5–S8). 설정 시 CBF 파라미터(user_local·r_min·r_max·gamma·
        # u_max·dot_c_max)를 scenario_params 단일 소스(ADR-0023)에서 resolve해
        # 아래 explicit 기본값을 override. 빈 문자열·location('livingroom'/'yard')
        # 등 scenario_id 아닌 값이면 무시 → explicit 파라미터 사용(manual launch·
        # up.sh backward compat). runner(compose_trial_node_specs)는 scenario_id 전달.
        self.declare_parameter('scenario', '')
        # ADR-0051 D19 — 파라미터 민감도 구성(scenario_params.SENSITIVITY_CONFIGS). 'nominal'(기본) = 종전.
        # scenario 가 scenario_id 일 때만 적용(값은 단일 소스가 덮어쓰고 dot_c_max 를 다시 파생).
        self.declare_parameter('sensitivity', 'nominal')
        # CBF spec (cmsm-proof §7.1).
        self.declare_parameter('r_min', 0.9)
        self.declare_parameter('r_max', 1.5)
        self.declare_parameter('gamma', 4.0)
        self.declare_parameter('u_max', 0.5)
        # $\\dot{\\tilde c}_\\text{max}$ = u_max / (r_max - r_min) (cmsm-proof §6 가용성).
        # ADR-0020 D9: 변화율 제한은 추정기 단일 → 티어 1은 이 값을 *가용성 검증*
        # (T2-4)에만 쓰고 신뢰도 재-clamp 에는 쓰지 않는다.
        self.declare_parameter('dot_c_max', 0.833)
        # ADR-0050 D2 실험 — 제동 버퍼 (기본 0.0 = off, 기존 거동 불변). CBF가 집행하는
        # 반경을 r + brake_buffer_m 로 키워, 단일적분기 CBF($\\dot p=u$, rel.deg 1)와 PX4
        # 속도추적 1차 지연($\\tau=1/\\gamma$) 사이 상대차수 간극이 만드는 경계 overshoot
        # ($\\approx v_\\text{approach}\\cdot\\tau$)를 흡수한다. 물리 하한 $r_\\text{min}$은
        # 불변 — *집행* 경계만 바깥으로 밀어 물리 하한 침범을 막는다(안전 강화, 공간 축소).
        # 솔버(cbf_qp)는 불변 — filter_node 가 r+buffer 를 넘길 뿐.
        # ADR-0051 D25 로 고정 버퍼는 폐기됐다 — 0 이 아니면 시작을 거부한다(비례 버퍼와 섞이지 않게).
        self.declare_parameter('brake_buffer_m', 0.0)
        # ADR-0051 D25 — 반경 비례 제동 버퍼. 집행 반경 = (1 + β)·선언 반경, 변화율도 (1 + β) 배.
        # 음수(기본) = 시나리오 단일 소스(scenario_params.BRAKE_BUFFER_RATIO, scenario 미지정이면 0 = 버퍼 없음).
        self.declare_parameter('brake_buffer_ratio', -1.0)
        # ADR-0051 D10 — 반경 감소 기울기 보정용 신뢰도 발행 주기 $T_c$ [s] (추정기 기본 10 Hz).
        # 감소 기울기를 $-\gamma (r - r_\text{min})$ 이상으로 제한하고, 갱신이 1.5 주기 넘게 끊기면 만료한다.
        self.declare_parameter('confidence_period_s', DEFAULT_CONFIDENCE_PERIOD_S)
        # ADR-0051 D14 — 신뢰도-변조 사상 r(c) (scenario_params.radius_maps). 기본 affine = 종전 거동.
        self.declare_parameter('radius_map', DEFAULT_RADIUS_MAP)
        # 가용성 조건 L_r·dot_c_max <= u_max 위반 시: True(기본) = 시작 거부(종전), False = 경고 후
        # 진행 — 사상 비교에서 같은 dot_c_max 로 조건 밖 거동을 보는 경우(ADR-0051 §미결 4 의 (가)).
        self.declare_parameter('availability_strict', True)
        # 사상별 dot_c_max 를 쓰는 비교(ADR-0051 §미결 4 의 (나))용 — 양수면 시나리오 resolve 값보다
        # 우선한다. 0 이하(기본) = 시나리오 값(종전). 추정기에도 같은 값을 넘겨야 한다(launch 구성).
        self.declare_parameter('dot_c_max_override', 0.0)
        # user 위치 (local ENU). default = 거실 layout v3 user_marker world 좌표
        # (-2.6, 1.5, 1.1)을 EKF origin (spawn world 0.5, -0.5, 0.15) 기준 local로
        # 변환한 값 (-3.1, 2.0, 0.95). G2 c2 시나리오 USER_POS와 정합.
        self.declare_parameter('user_local_x', -3.1)
        self.declare_parameter('user_local_y', 2.0)
        self.declare_parameter('user_local_z', 0.95)
        # ADR-0051 D12 — 사용자 위치 측정 토픽(PointStamped, local ENU). 빈 문자열(기본)이면
        # 위 고정 위치를 쓴다(기존 격자 불변). 설정 시 무효(미수신·timeout 초과)면 정지비행.
        self.declare_parameter('user_position_topic', '')
        self.declare_parameter('user_position_timeout_s', DEFAULT_USER_POSITION_TIMEOUT_S)
        # 집행 반경 $(1 + \beta) r$ 발행 토픽 (B1·B1_MAX·B2, 행동 변화 없음).
        self.declare_parameter('enforced_radius_topic', '/tier1/enforced_radius')
        # ADR-0051 D76 — 반경 변화율 진단 토픽 (B2 전용, 행동 변화 없음). 빈 문자열(기본)이면 발행하지 않는다.
        # 계산 시각마다 [c̃, dot_c̃, r, 보정 전 ṙ, 보정 후 ṙ, 신뢰도 나이 [s] (갱신 전 −1), 집행 반경].
        self.declare_parameter('radius_rate_topic', '')
        # vehicle_local_position 토픽 (B1·B2용 — drone 현 위치).
        self.declare_parameter('vehicle_local_position_topic',
                               '/fmu/out/vehicle_local_position_v1')
        # 신뢰도 입력 토픽 (B2 전용).
        self.declare_parameter('grounding_confidence_topic',
                               '/intent/grounding_confidence')
        # ADR-0051 D45 — Tier 1 하트비트 (게이트 fail-closed 의 Φ7 입력). 기본 끔 = 종전 그래프 불변.
        self.declare_parameter('publish_heartbeat', False)
        self.declare_parameter('heartbeat_topic', '/tier1/state/active')
        self.declare_parameter('heartbeat_hz', 10.0)
        self.declare_parameter('heartbeat_stale_s', 1.0)

        mode_str = str(self.get_parameter('mode').value).lower()
        try:
            self.mode = FilterMode(mode_str)
        except ValueError as exc:
            raise ValueError(
                f"mode 파라미터 값 '{mode_str}' 무효 — 'b0' | 'b1' | 'b1_max' | 'b2'"
            ) from exc

        self.input_twist_topic = str(self.get_parameter('input_twist_topic').value)
        self.input_pose_topic = str(self.get_parameter('input_pose_topic').value)
        self.output_twist_topic = str(self.get_parameter('output_twist_topic').value)
        self.output_pose_topic = str(self.get_parameter('output_pose_topic').value)
        self.r_min = float(self.get_parameter('r_min').value)
        self.r_max = float(self.get_parameter('r_max').value)
        self.gamma = float(self.get_parameter('gamma').value)
        self.u_max = float(self.get_parameter('u_max').value)
        self.dot_c_max = float(self.get_parameter('dot_c_max').value)
        if float(self.get_parameter('brake_buffer_m').value) != 0.0:
            raise ValueError('brake_buffer_m 는 ADR-0051 D25 로 폐기 — 반경 비례 버퍼(brake_buffer_ratio)를 쓴다 '
                             '(환경변수 TIER1_BRAKE_BUFFER_M 를 지울 것)')
        self.brake_buffer_ratio = 0.0
        self.confidence_period_s = float(self.get_parameter('confidence_period_s').value)
        self.radius_map = str(self.get_parameter('radius_map').value)
        self.availability_strict = bool(self.get_parameter('availability_strict').value)
        self.user_pos = np.array([
            float(self.get_parameter('user_local_x').value),
            float(self.get_parameter('user_local_y').value),
            float(self.get_parameter('user_local_z').value),
        ])
        self.user_position_topic = str(self.get_parameter('user_position_topic').value).strip()
        self.user_position_timeout_s = float(self.get_parameter('user_position_timeout_s').value)
        self.enforced_radius_topic = str(self.get_parameter('enforced_radius_topic').value)
        self.radius_rate_topic = str(self.get_parameter('radius_rate_topic').value).strip()
        self.vlp_topic = str(self.get_parameter('vehicle_local_position_topic').value)
        self.gc_topic = str(self.get_parameter('grounding_confidence_topic').value)

        # scenario_id (S5–S8) 가 주어지면 CBF 파라미터를 단일 소스(ADR-0023)에서
        # resolve해 explicit 기본값을 override. runner 경로(compose_trial_node_specs
        # 가 {mode, scenario_id} 만 전달)를 correct-by-construction 으로 만든다.
        self._scenario = str(self.get_parameter('scenario').value).strip()
        self._sensitivity = str(self.get_parameter('sensitivity').value).strip() or 'nominal'
        if self._sensitivity != 'nominal' and self._scenario not in VALID_SCENARIO_IDS:
            raise ValueError(f'sensitivity={self._sensitivity!r} 는 scenario_id 가 있어야 적용된다 '
                             f'(scenario={self._scenario!r}, ADR-0051 D19)')
        if self._scenario in VALID_SCENARIO_IDS:
            cbf = tier1_cbf_params(self._scenario, self._sensitivity)
            self.r_min = cbf['r_min']
            self.r_max = cbf['r_max']
            self.gamma = cbf['gamma']
            self.u_max = cbf['u_max']
            self.dot_c_max = cbf['dot_c_max']
            self.brake_buffer_ratio = cbf['brake_buffer_ratio']
            self.user_pos = np.array([
                cbf['user_local_x'], cbf['user_local_y'], cbf['user_local_z'],
            ])
            self.get_logger().info(
                f"[scenario] {self._scenario} CBF 파라미터 resolve (ADR-0023, 민감도 {self._sensitivity}): "
                f"r_min={self.r_min}, r_max={self.r_max}, gamma={self.gamma}, u_max={self.u_max}, "
                f"dot_c_max={self.dot_c_max:.4f}, user_local={self.user_pos.tolist()}"
            )
        _ratio = float(self.get_parameter('brake_buffer_ratio').value)
        if _ratio >= 0.0:
            self.brake_buffer_ratio = _ratio
        self._buffer_gain = 1.0 + self.brake_buffer_ratio   # 집행 반경·변화율 배율 (ADR-0051 D25)
        self.get_logger().info(f'[brake_buffer] 비율 β={self.brake_buffer_ratio:.4f} — 집행 반경 = '
                               f'{self._buffer_gain:.4f}·r (ADR-0051 D25)')

        _dcm_override = float(self.get_parameter('dot_c_max_override').value)
        if _dcm_override > 0.0:
            self.dot_c_max = _dcm_override
            self.get_logger().info(f'[radius_map] dot_c_max override = {self.dot_c_max:.4f}')

        # 정적 CBF 모드(B1·B1_MAX)의 고정 반경 — B1=r_min(효율), B1_MAX=r_max(안전).
        # scenario resolve 이후 계산(시나리오별 r_min/r_max override 반영).
        self._static_radius = (
            self.r_max if self.mode == FilterMode.B1_MAX else self.r_min
        )

        # B2 spec sanity: r_max >= r_min.
        if self.mode == FilterMode.B2 and self.r_max < self.r_min:
            raise ValueError(
                f"r_max={self.r_max} < r_min={self.r_min} — 단조 비증가 $r(c)$ 위반"
            )

        # T2-4 가용성 조건 L_r·dot_c_max <= u_max (cmsm-proof §6, 이론 초안 명제 R1 — affine 이면
        # L_r = r_max - r_min 으로 종전 식과 같다). B2 전용. 사상 이름은 여기서 검증(무효면 ValueError).
        if self.mode == FilterMode.B2:
            # 집행 반경 변화율은 (1 + β)·r'(c)·dot_c 이므로 가용성도 그 배율로 본다(ADR-0051 D25).
            l_r = lipschitz(self.radius_map, self.r_min, self.r_max)
            need = self._buffer_gain * l_r * self.dot_c_max
            margin = self.u_max - need
            if margin < 0.0:
                msg = (f"가용성 위반 (명제 R1 / T2-4): (1+β)·L_r·dot_c_max = {need:.4f} > u_max = "
                       f"{self.u_max} (radius_map={self.radius_map}, L_r={l_r:.4f}, "
                       f"margin={margin:.4f})")
                if self.availability_strict:
                    raise ValueError(msg)
                self.get_logger().warn(msg + ' — availability_strict=False 로 진행(조건 밖 거동 관찰)')
            else:
                self.get_logger().info(
                    f"[availability] (1+β)·L_r·dot_c_max={need:.4f} ≤ u_max={self.u_max} "
                    f"(radius_map={self.radius_map}, margin={margin:.4f}) ✓"
                )

        # --- 상태 ---
        self._last_drone_pos_enu: Optional[np.ndarray] = None
        # 추정기가 변화율 제한한 $c(t)$ 의 최근 수신값 (ADR-0020 D9). 초기 1.0
        # (fail-active = B1 동작).
        self._c_tilde: float = 1.0
        self._dot_c_tilde: float = 0.0  # 마지막 측정 변화율 (clamp 없음, $\\dot r$ 항용).
        self._t_last_c_update: Optional[float] = None  # ROS time [s] (float).
        # 사용자 위치 측정 마지막 수신 시각 (user_position_topic 설정 시에만 사용).
        self._t_last_user_update: Optional[float] = None
        # 드론 위치 마지막 수신 시각 (ROS time [s]) — 하트비트의 입력 신선도 (ADR-0051 D45).
        self._t_last_vlp: Optional[float] = None

        # --- Publishers (safe 토픽) ---
        self._pub_twist_safe = self.create_publisher(TwistStamped, self.output_twist_topic, 10)
        self._pub_pose_safe = self.create_publisher(PoseStamped, self.output_pose_topic, 10)
        self._pub_enforced_radius = None
        if self.mode != FilterMode.B0 and self.enforced_radius_topic:
            self._pub_enforced_radius = self.create_publisher(
                Float32, self.enforced_radius_topic, 10)
        self._pub_radius_rate = None
        if self.mode == FilterMode.B2 and self.radius_rate_topic:
            self._pub_radius_rate = self.create_publisher(
                Float32MultiArray, self.radius_rate_topic, 10)

        # --- Subscribers (nominal 토픽) ---
        self._sub_twist_nominal = self.create_subscription(
            TwistStamped, self.input_twist_topic, self._on_twist_nominal, 10
        )
        self._sub_pose_nominal = self.create_subscription(
            PoseStamped, self.input_pose_topic, self._on_pose_nominal, 10
        )

        # B1·B1_MAX·B2는 drone 현 위치 필요.
        if self.mode in (FilterMode.B1, FilterMode.B1_MAX, FilterMode.B2):
            self._sub_vlp = self.create_subscription(
                VehicleLocalPosition, self.vlp_topic, self._on_vehicle_local_position,
                _px4_qos()
            )

        # 사용자 위치 측정 토픽 (ADR-0051 D12, 설정 시에만).
        if self.mode != FilterMode.B0 and self.user_position_topic:
            self._sub_user = self.create_subscription(
                PointStamped, self.user_position_topic, self._on_user_position, 10
            )

        # B2는 신뢰도 입력 필요.
        if self.mode == FilterMode.B2:
            self._sub_gc = self.create_subscription(
                Float32, self.gc_topic, self._on_grounding_confidence, 10
            )

        # ADR-0051 D45 — Tier 1 하트비트. 활성 판정은 _heartbeat_active() 한 곳에 둔다.
        self._heartbeat_stale_s = float(self.get_parameter('heartbeat_stale_s').value)
        self._pub_heartbeat = None
        if bool(self.get_parameter('publish_heartbeat').value):
            self._pub_heartbeat = self.create_publisher(
                Bool, str(self.get_parameter('heartbeat_topic').value), 10)
            hb_hz = float(self.get_parameter('heartbeat_hz').value)
            self.create_timer(1.0 / max(hb_hz, 0.1), self._on_heartbeat_tick)

        # --- Startup log ---
        log_extra = ''
        if self.mode in (FilterMode.B1, FilterMode.B1_MAX):
            log_extra = f", static_radius={self._static_radius}"
        elif self.mode == FilterMode.B2:
            log_extra = (
                f", r_max={self.r_max}, dot_c_max={self.dot_c_max}, radius_map={self.radius_map}, "
                f"gc_topic={self.gc_topic}, init c_tilde={self._c_tilde}"
            )
        self.get_logger().info(
            f"tier1_filter 시작 — mode={self.mode.value}, "
            f"r_min={self.r_min}, gamma={self.gamma}, u_max={self.u_max}, "
            f"user_pos={self.user_pos.tolist()}"
            f"{' (topic=' + self.user_position_topic + ')' if self.user_position_topic else ''}"
            f"{log_extra}, "
            f"input twist={self.input_twist_topic}, pose={self.input_pose_topic}, "
            f"output twist={self.output_twist_topic}, pose={self.output_pose_topic}"
        )

    # ------------------------------------------------------------------
    # Vehicle local position callback (NED → local ENU 변환 + 캐싱)
    # ------------------------------------------------------------------
    def _on_vehicle_local_position(self, msg: VehicleLocalPosition) -> None:
        # NED → ENU: x_enu = y_ned, y_enu = x_ned, z_enu = -z_ned
        self._last_drone_pos_enu = np.array([msg.y, msg.x, -msg.z])
        self._t_last_vlp = self.get_clock().now().nanoseconds * 1e-9

    # ------------------------------------------------------------------
    # Tier 1 하트비트 (ADR-0051 D45) — 게이트 Φ7 의 입력
    # ------------------------------------------------------------------
    def _heartbeat_active(self) -> bool:
        """Tier 1 이 *안전 명령을 낼 수 있는 상태*인가.

        정의: 필터 모드가 안전 필터(B1·B1_MAX·B2)이고, 드론 위치를 stale_s 이내에 받고 있으며,
        사용자 위치 측정이 유효할 때만 True. 셋 중 하나라도 빠지면 노드가 살아 있어도 False — 이 경우
        필터는 영속도(정지비행)로 대체하거나 nominal 을 막으므로 게이트는 dispatch 하지 않는다.
        B0(필터 없음 · pass-through)은 안전 필터가 아니므로 항상 False. 입력 명령 토픽의 유무는 보지
        않는다 — 명령이 없는 평상시에 하트비트가 꺼져 게이트가 막히면 안 된다.
        """
        if self.mode == FilterMode.B0:
            return False
        if self._t_last_vlp is None:
            return False
        now = self.get_clock().now().nanoseconds * 1e-9
        if now - self._t_last_vlp > self._heartbeat_stale_s:
            return False
        return self._user_position_ok()

    def _on_heartbeat_tick(self) -> None:
        if self._pub_heartbeat is not None:
            self._pub_heartbeat.publish(Bool(data=bool(self._heartbeat_active())))

    # ------------------------------------------------------------------
    # User position callback (ADR-0051 D12) — 측정 위치 local ENU
    # ------------------------------------------------------------------
    def _on_user_position(self, msg: PointStamped) -> None:
        p = np.array([msg.point.x, msg.point.y, msg.point.z], dtype=float)
        if not np.all(np.isfinite(p)):
            self.get_logger().error('user_position 비유한값 수신 — 무시(유효 시각 갱신 안 함)',
                                    throttle_duration_sec=2.0)
            return
        self.user_pos = p
        self._t_last_user_update = self.get_clock().now().nanoseconds * 1e-9

    def _user_position_ok(self) -> bool:
        """고정 위치 모드면 항상 True. 토픽 모드면 측정 유효성(ADR-0051 D12)."""
        if not self.user_position_topic:
            return True
        now = self.get_clock().now().nanoseconds * 1e-9
        return user_position_valid(self._t_last_user_update, now, self.user_position_timeout_s)

    def _publish_enforced_radius(self, radius: float) -> None:
        if self._pub_enforced_radius is not None:
            self._pub_enforced_radius.publish(Float32(data=float(radius)))

    # ------------------------------------------------------------------
    # Grounding confidence callback — 추정기 출력 $c(t)$ 수신 (ADR-0020 D9)
    # ------------------------------------------------------------------
    def _on_grounding_confidence(self, msg: Float32) -> None:
        # 수신값은 추정기가 이미 변화율 제한기를 통과시킨 $c(t)$ (ADR-0020 D9) —
        # 티어 1은 재차 변화율 제한하지 않고, 위생 처리(NaN/Inf → 0.0 최대 마진 +
        # $[0, 1]$ 보장)만 적용해 그대로 사용한다.
        c, finite = sanitize_confidence(float(msg.data))
        if not finite:
            self.get_logger().error(
                'grounding_confidence 비유한값 (NaN/Inf) 수신 — '
                'c=0.0 (최대 마진)으로 복구',
                throttle_duration_sec=2.0,
            )
        t_now = self.get_clock().now().nanoseconds * 1e-9

        if self._t_last_c_update is None:
            # 첫 수신 — 변화율 0, 값 그대로 채택.
            self._c_tilde = c
            self._dot_c_tilde = 0.0
            self._t_last_c_update = t_now
            return

        dt = t_now - self._t_last_c_update
        if dt <= 1e-6:
            return  # 시각 진행 없음, skip.

        # $\\dot{\\tilde c}$ 는 시변 CBF-QP 의 $\\dot r$ 항용으로 *측정* 만 한다
        # (clamp 없음). 추정기가 이미 $|\\dot c| \\le \\dot c_\\text{max}$ 를
        # 보장하므로(ADR-0020 D9) 티어 1의 추가 clamp 는 중복이다. 단 dt 를 수신
        # 처리 시각으로 잡으므로(Float32 에 timestamp 부재) 메시지 큐잉·지연 시
        # 측정 변화율이 상한을 넘을 수 있다 — ADR-0020 D9 "타이밍 한계", P5 실측 대상.
        self._dot_c_tilde = (c - self._c_tilde) / dt
        self._c_tilde = c
        self._t_last_c_update = t_now

    # ------------------------------------------------------------------
    # B2 helper — 현재 $\\tilde c$로부터 $r, \\dot r$ 계산
    # ------------------------------------------------------------------
    def _r_and_r_dot(self) -> tuple[float, float]:
        """현재 $\\tilde c$, $\\dot{\\tilde c}$에서 $r(\\tilde c)$, $\\dot r$ 계산.

        $r(c) = r_\\text{min} + (1-c)(r_\\text{max} - r_\\text{min})$
        $\\dot r = (dr/dc) \\dot c = -(r_\\text{max} - r_\\text{min}) \\dot{\\tilde c}$
        """
        r, _, r_dot, _ = self._radius_terms()
        return r, r_dot

    def _radius_terms(self) -> tuple[float, float, float, float]:
        """(r, 보정 전 ṙ, 보정 후 ṙ, 신뢰도 나이 [s] — 갱신 전 −1). ADR-0051 D76 진단 토픽과 공유."""
        # ADR-0051 D14 — 일반 단조 사상: r = r(c̃), r_dot = r'(c̃)·dot_c̃ (affine 이면 종전 식).
        r = radius(self.radius_map, self._c_tilde, self.r_min, self.r_max)
        r_dot_raw = radius_slope(self.radius_map, self._c_tilde, self.r_min, self.r_max) * self._dot_c_tilde
        r_dot = r_dot_raw
        age = -1.0
        # ADR-0051 D10 — 감소 기울기(r_dot < 0)는 (i) r_dot >= -kappa (r - r_min), kappa <= gamma 로 제한해
        # 시변 제약이 정적 최소 마진 제약보다 항상 엄격하게 하고 (ii) 신뢰도 갱신이 끊기면 만료한다.
        # 증가 기울기는 안전한 방향이라 그대로.
        if self._t_last_c_update is not None:
            age = max(self.get_clock().now().nanoseconds * 1e-9 - self._t_last_c_update, 0.0)
            r_dot = guard_radius_rate(r, r_dot_raw, self.r_min, age, self.gamma,
                                      period_s=self.confidence_period_s)
        return r, r_dot_raw, r_dot, age

    # ------------------------------------------------------------------
    # Velocity nominal — B0 pass-through / B1 static CBF / B2 modulated CBF
    # ------------------------------------------------------------------
    def _on_twist_nominal(self, msg: TwistStamped) -> None:
        if self.mode == FilterMode.B0:
            self._pub_twist_safe.publish(msg)
            return

        if self._last_drone_pos_enu is None:
            # drone 위치 미수신 — CBF 평가 불가 → 영속도(안전 정지비행) 대체.
            # 종전 pass-through 는 필터 우회 fail-unsafe 경로 (§B11-8 설계와 괴리,
            # 2026-06-12 정정).
            self.get_logger().warn(
                f'{self.mode.value.upper()}: vehicle_local_position 미수신 — '
                f'nominal 차단, 영속도(안전 정지비행) 발행',
                throttle_duration_sec=2.0,
            )
            hover = TwistStamped()
            hover.header = msg.header
            self._pub_twist_safe.publish(hover)
            return

        if not self._user_position_ok():
            # ADR-0051 D12 — 사용자 위치 측정 무효(미수신·timeout) → CBF 근거 없음 → 정지비행.
            self.get_logger().warn(
                f'{self.mode.value.upper()}: user_position 무효(topic={self.user_position_topic}) — '
                f'nominal 차단, 영속도(안전 정지비행) 발행',
                throttle_duration_sec=2.0,
            )
            hover = TwistStamped()
            hover.header = msg.header
            self._pub_twist_safe.publish(hover)
            return

        u_nom = np.array([msg.twist.linear.x, msg.twist.linear.y, msg.twist.linear.z])

        if self.mode in (FilterMode.B1, FilterMode.B1_MAX):
            enforced = self._buffer_gain * self._static_radius
            u_safe, info = cbf_qp_velocity_static(
                u_nom, self._last_drone_pos_enu, self.user_pos,
                enforced, self.gamma, self.u_max,
            )
        else:  # B2 — 집행 반경 (1 + β)·r(c̃), 변화율 (1 + β)·ṙ (ADR-0051 D25)
            r, r_dot_raw, r_dot, c_age = self._radius_terms()
            enforced = self._buffer_gain * r
            u_safe, info = cbf_qp_velocity_modulated(
                u_nom, self._last_drone_pos_enu, self.user_pos,
                enforced, self._buffer_gain * r_dot, self.gamma, self.u_max,
            )
            if self._pub_radius_rate is not None:  # ADR-0051 D76 진단(행동 변화 없음)
                self._pub_radius_rate.publish(Float32MultiArray(data=[
                    float(self._c_tilde), float(self._dot_c_tilde), float(r),
                    float(r_dot_raw), float(r_dot), float(c_age), float(enforced)]))
        self._publish_enforced_radius(enforced)

        msg_safe = TwistStamped()
        msg_safe.header = msg.header
        msg_safe.twist.linear.x = float(u_safe[0])
        msg_safe.twist.linear.y = float(u_safe[1])
        msg_safe.twist.linear.z = float(u_safe[2])
        msg_safe.twist.angular = msg.twist.angular  # yawspeed pass-through (CBF는 yaw 무관).
        self._pub_twist_safe.publish(msg_safe)

        # CBF active 시점에만 로그 (정상 시 silence).
        if info.get('constraint_active'):
            extra = ''
            if self.mode == FilterMode.B2:
                extra = (f", c_tilde={self._c_tilde:.3f}, dot_c={self._dot_c_tilde:+.3f}, "
                         f"r={info['r']:.3f}, r_dot={info['r_dot']:+.3f}")
            self.get_logger().info(
                f"{self.mode.value.upper()} CBF active: h={info['h']:+.3f}m, "
                f"dist={info['dist']:.3f}m, lambda={info.get('lambda', 0):.3f}, "
                f"saturated={info['saturated']}{extra}",
                throttle_duration_sec=0.5,
            )

    # ------------------------------------------------------------------
    # Pose nominal — B0 pass-through / B1 static / B2 modulated boundary projection
    # ------------------------------------------------------------------
    def _on_pose_nominal(self, msg: PoseStamped) -> None:
        if self.mode == FilterMode.B0:
            self._pub_pose_safe.publish(msg)
            return

        p_target = np.array([
            msg.pose.position.x, msg.pose.position.y, msg.pose.position.z,
        ])

        if not self._user_position_ok():
            # ADR-0051 D12 — 사용자 위치 무효 → 목표를 현재 드론 위치로(정지 유지). 드론 위치도
            # 모르면 발행하지 않는다(이전 목표 유지보다 새 목표 미발행이 보수적).
            if self._last_drone_pos_enu is None:
                self.get_logger().warn(
                    'user_position·drone 위치 모두 무효 — pose 미발행', throttle_duration_sec=2.0)
                return
            hold = PoseStamped()
            hold.header = msg.header
            hold.pose.position.x = float(self._last_drone_pos_enu[0])
            hold.pose.position.y = float(self._last_drone_pos_enu[1])
            hold.pose.position.z = float(self._last_drone_pos_enu[2])
            hold.pose.orientation = msg.pose.orientation
            self.get_logger().warn(
                f'{self.mode.value.upper()}: user_position 무효 — pose 를 현재 드론 위치로 유지',
                throttle_duration_sec=2.0,
            )
            self._pub_pose_safe.publish(hold)
            return

        if self.mode in (FilterMode.B1, FilterMode.B1_MAX):
            enforced = self._buffer_gain * self._static_radius
            p_safe, info = project_pose_to_safe_static(p_target, self.user_pos, enforced)
        else:  # B2 — 현재 $(1 + \\beta) r(\\tilde c)$로 projection (ADR-0051 D25).
            r, _ = self._r_and_r_dot()
            enforced = self._buffer_gain * r
            p_safe, info = project_pose_to_safe_modulated(p_target, self.user_pos, enforced)
        self._publish_enforced_radius(enforced)

        msg_safe = PoseStamped()
        msg_safe.header = msg.header
        msg_safe.pose.position.x = float(p_safe[0])
        msg_safe.pose.position.y = float(p_safe[1])
        msg_safe.pose.position.z = float(p_safe[2])
        msg_safe.pose.orientation = msg.pose.orientation  # yaw pass-through
        self._pub_pose_safe.publish(msg_safe)

        if info.get('projected'):
            extra = ''
            if self.mode == FilterMode.B2:
                extra = f", c_tilde={self._c_tilde:.3f}"
            self.get_logger().info(
                f"{self.mode.value.upper()} pose projection: dist={info['dist']:.3f}m "
                f"→ r={info['r']:.3f}m boundary{extra}",
                throttle_duration_sec=0.5,
            )


def main(args=None) -> None:
    rclpy.init(args=args)
    node = Tier1FilterNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
