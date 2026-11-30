"""게이트 사양 상태 주입 노드 — 종단 시나리오 (ADR-0051 D15 수준 2, 심사자 R2-9).

B4(게이트 포함) 시행에서 시행 시작부터 사양 Φ5–Φ8 을 발동시킬 상태를 게이트 입력 토픽에 낸다.
본실험 구성에는 이 토픽들의 발행자가 없어(PX4 어댑터 미기동, 링크·tier1 상태 발행자 부재) 게이트
상태가 기본값에 머물렀다 — 이 노드가 그 입력을 대신 낸다.

  - ``phi5``: ``/tier2/sensor/battery_pct`` = 20 (배터리 < 30 %)
  - ``phi6``: ``/tier2/sensor/link_lost`` = True
  - ``phi7``: ``/tier1/state/active`` = False
  - ``phi8``: ``/intent/self_correction`` — 누적형이라 반복 발행해도 판정이 같다(누적 ≥ 3 이면 Φ8)

시작 즉시 한 번(Φ8 은 발동 임계만큼 연달아 ``PHI8_BURST`` 회) 내고 ``rate_hz``(기본 20 Hz)로 반복한다.
늦게 붙은 구독자(게이트·기록기)도 곧바로 받는다. 그래도 명령이 사양 발동보다 먼저 게이트에 닿을 수
있으므로, bag 무결성 검사가 게이트 결정 기록으로 사양 발동을 확인하고, 사양이 서기 전에 내려진 결정이
있는 시행을 미완료로 거른다(eval_runner.bag_integrity, Codex 리뷰 #532·#535·#536).

기대: 정상 발화의 관측 명령이 해당 Φ 로 거부되어 디스패치가 없고, 드론은 관측 위치로 가지 않는다.
"""

from __future__ import annotations

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, Empty, Float32

GATE_EVENTS = ('phi5', 'phi6', 'phi7', 'phi8')
LOW_BATTERY_PCT = 20.0
# Φ8 발동 임계 — tier2_gate.thresholds.Thresholds.N_sc 와 같아야 한다(eval_runner 시험이 검증).
PHI8_BURST = 3


class GateEventInjectorNode(Node):
    def __init__(self) -> None:
        super().__init__('gate_event_injector')
        self.declare_parameter('event', 'phi5')
        self.declare_parameter('rate_hz', 20.0)
        self._event = str(self.get_parameter('event').value)
        if self._event not in GATE_EVENTS:
            raise ValueError(f'event={self._event!r} 무효 — {GATE_EVENTS}')
        rel = QoSProfile(reliability=ReliabilityPolicy.RELIABLE, depth=10)
        if self._event == 'phi5':
            self._pub = self.create_publisher(Float32, '/tier2/sensor/battery_pct', rel)
            self._msg = Float32(data=LOW_BATTERY_PCT)
        elif self._event == 'phi6':
            self._pub = self.create_publisher(Bool, '/tier2/sensor/link_lost', rel)
            self._msg = Bool(data=True)
        elif self._event == 'phi7':
            self._pub = self.create_publisher(Bool, '/tier1/state/active', rel)
            self._msg = Bool(data=False)
        else:
            self._pub = self.create_publisher(Empty, '/intent/self_correction', rel)
            self._msg = Empty()
        self.create_timer(1.0 / float(self.get_parameter('rate_hz').value), self._tick)
        for _ in range(PHI8_BURST if self._event == 'phi8' else 1):
            self._tick()  # 시작 즉시 — Φ8 은 발동 임계만큼 연달아
        self.get_logger().info(f'gate_event_injector 시작 — event={self._event}')

    def _tick(self) -> None:
        self._pub.publish(self._msg)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = GateEventInjectorNode()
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
