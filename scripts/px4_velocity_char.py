#!/usr/bin/env python3
"""실험 F — PX4 속도 추종 특성화 (별도 모의 의견서 M7 · 실험 F, 2026-12-01).

정지비행 중인 기체에 안전 명령 토픽(/cmd/trajectory_setpoint_safe, TwistStamped, 20 Hz)으로 속도 계단을 직접 내고
PX4 추정 속도(/fmu/out/vehicle_local_position_v1)를 기록한다. Tier 1 시행 노드는 떠 있지 않아야 한다(영속 셸만).
프로파일(ENU, 반복 REPS 회) — 사용자(거실 world (0, 1.5))에게 다가가지 않도록 x 는 동쪽, y 는 남쪽으로만 간다:
  hold 3 s → +x 0.5 m/s 3 s → −x 0.5 m/s 3 s → 0 3 s (반전 · 정지 거리)
  → −y 0.5 m/s 2 s → +y 0.5 m/s 2 s → 0 3 s
  → −z 0.2 m/s 1 s → +z 0.2 m/s 1 s → 0 3 s
2026-12-01 1 차 실행 수정: 종전 +z 0.3 m/s 1.5 s 를 먼저 올려 국부 고도 2.05 m 에 닿았고, 이어 정지 구간에서 2.07 m 까지 올라
Tier 0 고도 상한(GF_MAX_VER_DIST 2.1 m) 근처에서 2 회째 반복부터 offboard 명령이 먹지 않았다. 고도 단계를 ±0.2 m 로 줄이고
아래로 먼저 가며, 비행 모드(nav_state)를 기록해 offboard(14)가 아닌 표본을 분석에서 뺀다. 표본은 위치 메시지마다 기록한다.
출력 CSV: t, 단계 이름, 명령 vx vy vz(ENU), 추정 vx vy vz(ENU), 추정 x y z(ENU, 원점 = PX4 국부 원점), nav_state.
분석: paper/ijcas_r1/analysis/expF/analyze_velocity_char.py

실행(컨테이너): python3 /workspace/scripts/px4_velocity_char.py --out /workspace/results/runs/expF/char.csv --reps 5
"""
import argparse
import csv
import time

import rclpy
from geometry_msgs.msg import TwistStamped
from px4_msgs.msg import VehicleLocalPosition, VehicleStatus
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy

PROFILE = [('hold', (0, 0, 0), 3.0), ('x+', (0.5, 0, 0), 3.0), ('x-', (-0.5, 0, 0), 3.0), ('x0', (0, 0, 0), 3.0),
           ('y-', (0, -0.5, 0), 2.0), ('y+', (0, 0.5, 0), 2.0), ('y0', (0, 0, 0), 3.0),
           ('z-', (0, 0, -0.2), 1.0), ('z+', (0, 0, 0.2), 1.0), ('z0', (0, 0, 0), 3.0)]


class Char(Node):
    def __init__(self, out, reps):
        super().__init__('px4_velocity_char')
        self.pub = self.create_publisher(TwistStamped, '/cmd/trajectory_setpoint_safe', 10)
        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, history=HistoryPolicy.KEEP_LAST, depth=5)
        self.create_subscription(VehicleLocalPosition, '/fmu/out/vehicle_local_position_v1', self.on_pos, qos)
        self.create_subscription(VehicleStatus, '/fmu/out/vehicle_status_v4', self.on_status, qos)
        self.nav_state = -1
        self.cmd, self.step_name = (0.0, 0.0, 0.0), 'hold'
        self.pos = None
        self.rows = []
        self.out = out
        self.steps = [s for _ in range(reps) for s in PROFILE]
        self.i, self.t_step = 0, None
        self.t0 = None
        self.create_timer(0.05, self.tick)

    def on_status(self, m):
        self.nav_state = int(m.nav_state)

    def on_pos(self, m):
        # NED → ENU: x_e = y_n, y_e = x_n, z_e = −z_n
        self.pos = (m.vy, m.vx, -m.vz, m.y, m.x, -m.z)
        if self.t0 is not None:   # 위치 메시지마다 기록(종전 20 Hz 타이머만 → 분해능 0.05 s)
            self.rows.append([round(time.monotonic() - self.t0, 4), self.step_name, *self.cmd,
                              *(round(x, 4) for x in self.pos), self.nav_state])

    def tick(self):
        now = time.monotonic()
        if self.pos is None:
            return
        if self.t0 is None:
            self.t0, self.t_step = now, now
        name, v, dur = self.steps[self.i]
        if now - self.t_step >= dur:
            self.i += 1
            self.t_step = now
            if self.i >= len(self.steps):
                self.finish()
                return
            name, v, dur = self.steps[self.i]
        msg = TwistStamped()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.twist.linear.x, msg.twist.linear.y, msg.twist.linear.z = (float(x) for x in v)
        self.pub.publish(msg)
        self.cmd, self.step_name = tuple(float(x) for x in v), name

    def finish(self):
        with open(self.out, 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['t', 'step', 'cmd_vx', 'cmd_vy', 'cmd_vz', 'vx', 'vy', 'vz', 'x', 'y', 'z', 'nav_state'])
            w.writerows(self.rows)
        self.get_logger().info(f'wrote {self.out} ({len(self.rows)} rows)')
        raise SystemExit(0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--reps', type=int, default=5)
    a = ap.parse_args()
    rclpy.init()
    node = Char(a.out, a.reps)
    try:
        rclpy.spin(node)
    except SystemExit:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
