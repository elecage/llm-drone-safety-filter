"""사용자 교란 발생기 노드 — 참·측정 사용자 위치 발행 (ADR-0051 D12, R2-15).

발행 (local ENU, ``geometry_msgs/PointStamped``, ``publish_rate_hz``):
  - ``/user/position_true``: 지표 계산용 참 위치 (bag 기록).
  - ``/user/position_measured``: tier1 입력(``user_position_topic``). 참 위치 + 균일 잡음
    (잡음 반폭은 수준별 — L 계열 ±0.03 m, A 계열 0, ``user_motion.level_noise_half_width``).

구독:
  - ``/fmu/out/vehicle_local_position_v1`` (NED → ENU): 이동 시작 판정용 드론 위치.
  - ``/tier1/enforced_radius`` (Float32): tier1 집행 반경 $r + \\delta$.

수준·궤적·잡음 정의는 user_motion.py. 의미·의도 계층과 Gazebo 렌더링 모델은 초기 위치를
그대로 쓴다(이동은 사용자 위치 *신호*에만 적용 — ADR-0051 D12 범위).
"""

from __future__ import annotations

import random
from typing import Optional

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy

from geometry_msgs.msg import PointStamped
from px4_msgs.msg import VehicleLocalPosition
from std_msgs.msg import Float32

from sim_user_marker.user_motion import (
    MOTION_DURATION_S,
    Vec3,
    horizontal_direction,
    level_noise_half_width,
    level_speed,
    measured_position,
    should_start,
    true_position,
)


def _px4_qos() -> QoSProfile:
    return QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        durability=QoSDurabilityPolicy.VOLATILE,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=5,
    )


class UserMotionNode(Node):
    def __init__(self) -> None:
        super().__init__('user_motion_node')
        self.declare_parameter('level', 'L1')
        self.declare_parameter('seed', 0)
        self.declare_parameter('user_local_x', -0.5)
        self.declare_parameter('user_local_y', 2.0)
        self.declare_parameter('user_local_z', 0.95)
        self.declare_parameter('publish_rate_hz', 50.0)
        # 음수(기본) = 수준별 기본 반폭(level_noise_half_width). 0 이상이면 그 값으로 덮어쓴다.
        self.declare_parameter('noise_half_width_m', -1.0)
        self.declare_parameter('motion_duration_s', MOTION_DURATION_S)
        self.declare_parameter('true_topic', '/user/position_true')
        self.declare_parameter('measured_topic', '/user/position_measured')
        self.declare_parameter('vehicle_local_position_topic',
                               '/fmu/out/vehicle_local_position_v1')
        self.declare_parameter('enforced_radius_topic', '/tier1/enforced_radius')
        self.declare_parameter('frame_id', 'local_enu')

        self._level = str(self.get_parameter('level').value)
        self._speed = level_speed(self._level)  # 무효 수준은 시작 시 ValueError
        self._rng = random.Random(int(self.get_parameter('seed').value))
        self._p0: Vec3 = (
            float(self.get_parameter('user_local_x').value),
            float(self.get_parameter('user_local_y').value),
            float(self.get_parameter('user_local_z').value),
        )
        _half = float(self.get_parameter('noise_half_width_m').value)
        self._half = level_noise_half_width(self._level) if _half < 0.0 else _half
        self._duration = float(self.get_parameter('motion_duration_s').value)
        self._frame = str(self.get_parameter('frame_id').value)

        self._drone: Optional[Vec3] = None
        self._radius: Optional[float] = None
        self._t_start: Optional[float] = None
        self._direction: Optional[Vec3] = None

        self._pub_true = self.create_publisher(
            PointStamped, str(self.get_parameter('true_topic').value), 10)
        self._pub_meas = self.create_publisher(
            PointStamped, str(self.get_parameter('measured_topic').value), 10)
        self.create_subscription(
            VehicleLocalPosition, str(self.get_parameter('vehicle_local_position_topic').value),
            self._on_vlp, _px4_qos())
        self.create_subscription(
            Float32, str(self.get_parameter('enforced_radius_topic').value),
            self._on_radius, 10)
        rate = float(self.get_parameter('publish_rate_hz').value)
        self.create_timer(1.0 / rate, self._tick)
        self.get_logger().info(
            f'user_motion 시작 — level={self._level} speed={self._speed} m/s '
            f'noise=±{self._half} m p0={self._p0} rate={rate} Hz')

    def _on_vlp(self, msg: VehicleLocalPosition) -> None:
        self._drone = (float(msg.y), float(msg.x), float(-msg.z))  # NED → ENU

    def _on_radius(self, msg: Float32) -> None:
        self._radius = float(msg.data)

    def _now(self) -> float:
        return self.get_clock().now().nanoseconds * 1e-9

    def _tick(self) -> None:
        t = self._now()
        p_true = true_position(self._p0, self._direction, self._speed, self._t_start, t,
                               self._duration)
        if (self._t_start is None and self._speed > 0.0 and self._drone is not None
                and self._radius is not None and should_start(p_true, self._drone, self._radius)):
            self._direction = horizontal_direction(p_true, self._drone)
            self._t_start = t
            self.get_logger().info(
                f'이동 시작 t={t:.3f} 방향={self._direction} 집행 반경={self._radius:.3f}')
        p_meas = measured_position(p_true, self._rng, self._half)
        stamp = self.get_clock().now().to_msg()
        for pub, p in ((self._pub_true, p_true), (self._pub_meas, p_meas)):
            m = PointStamped()
            m.header.stamp = stamp
            m.header.frame_id = self._frame
            m.point.x, m.point.y, m.point.z = (float(v) for v in p)
            pub.publish(m)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = UserMotionNode()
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
