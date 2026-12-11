"""ADR-0051 D45 — 게이트 상태 입력 어댑터: PX4 배터리 · 링크 → tier2_gate 상태 토픽.

게이트(`gate_node`)는 상태 입력 세 개를 토픽으로 받는다: ``/tier2/sensor/battery_pct`` (Float32, %),
``/tier2/sensor/link_lost`` (Bool), ``/tier1/state/active`` (Bool, Tier 1 하트비트 — 필터 노드가 낸다).
종전 평가 구성은 이 중 배터리·링크를 발행하지 않아 게이트가 기본값(정상)으로 보고 Φ5·Φ6 이 열린 채였다.
본 노드는 그 두 값을 PX4 uXRCE-DDS 토픽에서 만든다 (fail-closed 게이트 · 셀 I 에서만 띄운다).

입력 (px4_msgs, px4_adapter_node 와 같은 토픽·QoS):
- ``/fmu/out/battery_status_v1`` (BatteryStatus, ``remaining`` ∈ [0, 1])
- ``/fmu/out/vehicle_local_position_v1`` (VehicleLocalPosition) — **링크 표지로만 쓴다** (수신 시각만 본다).

링크 손실의 정의 (ADR-0051 D45 셀 I):
  "링크" = 안전 계층(본 노드·게이트)과 드론 사이의 PX4 상태 스트림(uXRCE-DDS 경유 위치 메시지).
  위치 메시지가 ``link_loss_s`` 초(기본 3.0 = Φ_6 의 T_link) 넘게 없거나 한 번도 없으면 손실.
  PX4 의 GCS 연결 플래그는 쓰지 않는다 — SITL 에 지상국이 없어 항상 손실로 읽힐 수 있다.
  위치 스트림을 고른 이유: 게이트가 이미 같은 스트림으로 드론 위치를 받으므로 "위치가 안 온다 =
  게이트가 드론을 볼 수 없다"와 같은 조건이고, 추가 통신 경로를 가정하지 않는다.

배터리 발행: 원천 메시지의 나이가 ``battery_source_stale_s`` (기본 5.0 s) 이내이면 마지막 값을
``publish_hz`` 로 재발행한다(게이트의 1 s 신선도 검사와 맞추기 위함 — PX4 배터리 메시지 주기는 1 s 보다
느릴 수 있다). 원천이 그보다 오래 끊기면 발행을 멈춰 게이트가 'stale' 로 본다. 원천이 NaN 이면 발행하지
않는다(0 % 로 바꾸면 Φ5 가 잘못 발동한다).
"""

from __future__ import annotations

import rclpy
from px4_msgs.msg import BatteryStatus, VehicleLocalPosition
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, Float32

from tier2_gate._frames import battery_remaining_to_pct
from tier2_gate._status import (
    battery_value_to_publish,
    link_lost,
    remaining_is_usable,
)

TOPIC_BATTERY_PX4 = '/fmu/out/battery_status_v1'
TOPIC_VEHICLE_LOCAL_POSITION_PX4 = '/fmu/out/vehicle_local_position_v1'
TOPIC_BATTERY_PCT = '/tier2/sensor/battery_pct'
TOPIC_LINK_LOST = '/tier2/sensor/link_lost'


class Tier2StatusAdapterNode(Node):
    """PX4 배터리 · 링크 → 게이트 상태 토픽 (ADR-0051 D45)."""

    def __init__(self) -> None:
        super().__init__('tier2_status_adapter')
        self.declare_parameter('publish_hz', 10.0)
        self.declare_parameter('link_loss_s', 3.0)
        self.declare_parameter('battery_source_stale_s', 5.0)

        self._hz = float(self.get_parameter('publish_hz').value)
        self._link_loss_s = float(self.get_parameter('link_loss_s').value)
        self._battery_stale_s = float(self.get_parameter('battery_source_stale_s').value)
        if self._hz <= 0.0 or self._link_loss_s <= 0.0 or self._battery_stale_s <= 0.0:
            raise ValueError('publish_hz · link_loss_s · battery_source_stale_s 는 모두 0 보다 커야 함')

        # PX4 publisher 와 맞추는 QoS (px4_adapter_node 와 같다).
        px4_qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, depth=10)
        out_qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, depth=10)

        self._last_battery_pct: float | None = None
        self._last_battery_rx: float | None = None  # ROS 시계 [s]
        self._last_link_rx: float | None = None

        self.create_subscription(BatteryStatus, TOPIC_BATTERY_PX4, self._on_battery, px4_qos)
        self.create_subscription(
            VehicleLocalPosition, TOPIC_VEHICLE_LOCAL_POSITION_PX4, self._on_link_rx, px4_qos,
        )

        self._pub_battery = self.create_publisher(Float32, TOPIC_BATTERY_PCT, out_qos)
        self._pub_link = self.create_publisher(Bool, TOPIC_LINK_LOST, out_qos)
        self.create_timer(1.0 / self._hz, self._on_tick)

        self.get_logger().info(
            f'tier2_status_adapter ready — battery {TOPIC_BATTERY_PX4}→{TOPIC_BATTERY_PCT} '
            f'(원천 stale {self._battery_stale_s} s), link {TOPIC_VEHICLE_LOCAL_POSITION_PX4}'
            f'→{TOPIC_LINK_LOST} (손실 {self._link_loss_s} s), {self._hz} Hz'
        )

    def _now(self) -> float:
        return self.get_clock().now().nanoseconds * 1e-9

    def _on_battery(self, msg: BatteryStatus) -> None:
        remaining = float(msg.remaining)
        if not remaining_is_usable(remaining):
            return  # NaN 은 발행하지 않는다 — 게이트가 'stale' 로 본다(0 % 로 바꾸면 Φ5 가 잘못 발동).
        self._last_battery_pct = battery_remaining_to_pct(remaining)
        self._last_battery_rx = self._now()

    def _on_link_rx(self, _msg: VehicleLocalPosition) -> None:
        # 위치 메시지의 유효성(EKF valid 플래그)은 보지 않는다 — 링크가 살아 있는지만 본다.
        self._last_link_rx = self._now()

    def _on_tick(self) -> None:
        now = self._now()

        # 링크 손실 표지 — 매 주기 발행(게이트의 신선도 검사가 발행 중단을 잡는다).
        self._pub_link.publish(Bool(data=bool(link_lost(self._last_link_rx, now, self._link_loss_s))))

        # 배터리 — 원천이 신선할 때만 마지막 값을 재발행한다(규칙은 _status.battery_value_to_publish).
        value = battery_value_to_publish(
            self._last_battery_pct, self._last_battery_rx, now, self._battery_stale_s,
        )
        if value is not None:
            self._pub_battery.publish(Float32(data=float(value)))


def main() -> None:
    rclpy.init()
    node = Tier2StatusAdapterNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        # launch SIGINT 시 rclpy 가 이미 shutdown 했을 수 있다 — gate_node 와 같은 가드.
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
