"""드론 참 위치 중계 수신 노드 — host gz 자세 → ROS 토픽 (ADR-0051 D35, 심사자 R2-1).

host 절반 = ``scripts/gz_pose_relay_host.py`` (Gazebo ``/world/<world>/pose/info`` 를 구독해 기체 모델 자세만
TCP 로 보냄). 이 노드는 컨테이너에서 ``host.docker.internal:<port>`` 로 *나가는* TCP 연결만 쓴다 — macOS Docker
Desktop 에서 검증된 방향(카메라 중계 ``scripts/gz_cam_relay_node.py`` · Ollama 와 같은 패턴). ros_gz_bridge 로
직결하지 않는 이유는 ``scripts/gz_cam_relay_host.py`` 머리주석(2026-06-11 실측: gz-transport 발견 멀티캐스트가
컨테이너 경계를 못 건넘)과 같다.

발행:
  - ``output_topic`` (기본 ``/eval/ground_truth/drone_pose``, ``geometry_msgs/PoseStamped``):
    header.stamp = **Gazebo 시뮬레이션 시각 그대로**(다시 찍지 않음), frame_id = ``gz_world_enu``.
    위치 = 기체 모델 원점의 Gazebo world 좌표(ENU). PX4 local 과의 변환은 분석 단계에서 한다
    (``paper/ijcas_r1/analysis/supp2/truth_error.py`` 머리주석).
  - ``timing_topic`` (기본 ``/eval/ground_truth/relay_timing``, ``geometry_msgs/PointStamped``):
    header.stamp = 같은 Gazebo 시각, point.x = host 가 gz 메시지를 받은 벽시계 [s], point.y = 이 노드가 발행한
    컨테이너 벽시계 [s]. 참값 경로 자체의 지연을 구간별로 나눠 보기 위한 기록이다.

시행 노드(launch_composition 이 ``TrialSpec.ground_truth_pose`` 일 때만 띄움)라 시행마다 연결하고 끝에 끊는다.
구독자는 bag 기록기뿐이라 비행 경로에 영향이 없다.
"""

from __future__ import annotations

import socket
import threading
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy

from builtin_interfaces.msg import Time
from geometry_msgs.msg import PointStamped, PoseStamped

from g1_offboard.gz_pose_protocol import FRAME_SIZE, unpack_frame


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError('중계 연결 종료')
        buf.extend(chunk)
    return bytes(buf)


class GzPoseRelayNode(Node):
    def __init__(self) -> None:
        super().__init__('gz_pose_relay')
        self.declare_parameter('relay_host', 'host.docker.internal')
        self.declare_parameter('relay_port', 15602)
        self.declare_parameter('output_topic', '/eval/ground_truth/drone_pose')
        self.declare_parameter('timing_topic', '/eval/ground_truth/relay_timing')
        self.declare_parameter('frame_id', 'gz_world_enu')
        self.declare_parameter('reconnect_period_s', 0.5)

        self._host = str(self.get_parameter('relay_host').value)
        self._port = int(self.get_parameter('relay_port').value)
        self._frame_id = str(self.get_parameter('frame_id').value)
        self._reconnect_s = float(self.get_parameter('reconnect_period_s').value)
        qos = QoSProfile(reliability=QoSReliabilityPolicy.RELIABLE,
                         durability=QoSDurabilityPolicy.VOLATILE,
                         history=QoSHistoryPolicy.KEEP_LAST, depth=100)
        self._pub = self.create_publisher(PoseStamped, str(self.get_parameter('output_topic').value), qos)
        self._pub_t = self.create_publisher(PointStamped, str(self.get_parameter('timing_topic').value), qos)
        self._rx = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self.get_logger().info(f'gz_pose_relay — tcp {self._host}:{self._port} → '
                               f'{self.get_parameter("output_topic").value}')

    def _publish(self, blob: bytes) -> None:
        f = unpack_frame(blob)
        stamp = Time(sec=int(f.sec), nanosec=int(f.nsec))  # Gazebo 시각 그대로
        m = PoseStamped()
        m.header.stamp = stamp
        m.header.frame_id = self._frame_id
        m.pose.position.x, m.pose.position.y, m.pose.position.z = (float(v) for v in f.position)
        (m.pose.orientation.x, m.pose.orientation.y,
         m.pose.orientation.z, m.pose.orientation.w) = (float(v) for v in f.orientation)
        self._pub.publish(m)
        t = PointStamped()
        t.header.stamp = stamp
        t.header.frame_id = 'relay_timing'
        t.point.x = float(f.host_wall_s)
        t.point.y = time.time()
        self._pub_t.publish(t)
        self._rx += 1
        if self._rx % 500 == 1:
            self.get_logger().info(f'수신 {self._rx} 표본 (마지막 sim {f.stamp_s:.3f} s)')

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                with socket.create_connection((self._host, self._port), timeout=2.0) as sock:
                    sock.settimeout(5.0)
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    self.get_logger().info('중계 연결됨')
                    while not self._stop.is_set():
                        self._publish(_recv_exact(sock, FRAME_SIZE))
            except (OSError, ConnectionError, ValueError) as exc:
                if not self._stop.is_set():
                    self.get_logger().warn(f'중계 연결 실패/끊김 — {exc!r}, {self._reconnect_s} s 뒤 재시도')
                    time.sleep(self._reconnect_s)

    def destroy_node(self) -> None:
        self._stop.set()
        super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = GzPoseRelayNode()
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
