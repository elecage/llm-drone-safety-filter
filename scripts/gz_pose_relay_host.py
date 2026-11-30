#!/usr/bin/env python3
"""gz_pose_relay_host.py — host Gazebo 기체 자세 → Docker 컨테이너 TCP 중계 (host 절반, ADR-0051 D35).

목적 (심사자 R2-1): bag 에는 PX4 추정 위치(``/fmu/out/vehicle_local_position_v1``)만 있어, 따름정리의 위치 오차
상계 ε 에 들어가는 *상태 추정 오차*와 *상태 입력 지연*을 독립 참값으로 잴 수 없었다. 이 중계가 Gazebo 의 기체
모델 참 자세를 시뮬레이션 시각 머리표와 함께 컨테이너로 보내고, 컨테이너 절반
(``g1_offboard.gz_pose_relay_node``)이 ``/eval/ground_truth/drone_pose`` 로 발행해 bag 에 기록된다.

경로 선택 (ros_gz_bridge 아님): macOS native 트랙(ADR-0008)에서 gz 서버는 host, ROS 2 는 Docker Desktop 컨테이너
안이라 gz-transport 발견이 컨테이너 경계를 못 건넌다(``scripts/gz_cam_relay_host.py`` 머리주석의 2026-06-11 실측
(1)–(3)). 그래서 카메라 중계와 같은 검증된 원시 경로를 쓴다: host 에서 Homebrew gz Python 바인딩으로 구독 → TCP
→ 컨테이너. Linux 단일 호스트라면 ``ros_gz_bridge parameter_bridge
/world/<world>/pose/info@tf2_msgs/msg/TFMessage[gz.msgs.Pose_V`` 로 대신할 수 있다(이 경우에도 머리표는 Gazebo 시각).

구독 토픽: ``/world/<world>/pose/info`` (``gz.msgs.Pose_V``, SceneBroadcaster 발행 — 월드 SDF 가 시스템 plugin 을
선언하지 않아 gz 기본값으로 채워진다). PX4 의 gz 연결부(GZBridge)도 같은 토픽에서 이름이 기체 모델과 같은 항목을
찾아 SITL 참값(``vehicle_*_groundtruth``)을 만든다 — 최상위 모델 항목의 자세는 world 좌표다. 기체 모델 이름 기본값
``px4vision_indoor_0`` = PX4 가 ``PX4_SIM_MODEL=gz_px4vision_indoor`` 로 띄운 ``sim/models/px4vision_indoor`` 의 0 번
인스턴스(``docs/handover/progress/2026-05-24-g2-scenario-local-frame.md`` 의 ``gz model -m px4vision_indoor_0``).
월드 이름 기본값 ``livingroom_base`` (``sim/worlds/livingroom_base.sdf``, ``run_native_sitl_livingroom.sh``).

머리표: Pose_V 의 header.stamp(시뮬레이션 시각)를 그대로 보낸다. 다시 찍지 않는다. 함께 보내는 host 벽시계
수신 시각은 참값 경로 지연(gz 발행 → host 수신 → 컨테이너 발행 → bag 기록)을 구간별로 보기 위한 것이다.

간격: 기본 50 Hz 로 줄인다(머리표 기준 ``--max-rate-hz``). 시뮬레이터 재시작(시행마다 sim_reset)으로 시각이 뒤로
가면 바로 보낸다. gz 서버가 다시 떠도 구독은 gz-transport 가 새 발행자에 다시 붙는다(카메라 중계와 같은 동작 —
스모크에서 확인할 것).

프로토콜: ``sim/g1_offboard/g1_offboard/gz_pose_protocol.py`` (경로로 import — 이 스크립트는 gz 바인딩이 보이는
host python 으로 돌고 리포 .venv 를 쓰지 않는다). 클라이언트 하나씩 받고, 연결 시 대기열을 비운다.

실행 (Mac mini host, up.sh 가 GT_POSE=1 일 때 띄운다):
    GZ_IP=127.0.0.1 ~/.venvs/llmdrone-gz/bin/python3 -u scripts/gz_pose_relay_host.py --port 15602
준비(gz 바인딩 + protobuf venv)는 ``scripts/gz_cam_relay_host.py`` 머리주석과 같다. GZ_IP=127.0.0.1 필수.
"""

from __future__ import annotations

import argparse
import collections
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'sim' / 'g1_offboard'))
from g1_offboard.gz_pose_protocol import PoseFrame, pack_frame, should_forward  # noqa: E402


class _Queue:
    """스레드 안전 FIFO(최대 길이 — 넘치면 가장 오래된 것부터 버림)."""

    def __init__(self, maxlen: int) -> None:
        self._cond = threading.Condition()
        self._q: collections.deque = collections.deque(maxlen=maxlen)
        self.dropped = 0

    def put(self, item: bytes) -> None:
        with self._cond:
            if len(self._q) == self._q.maxlen:
                self.dropped += 1
            self._q.append(item)
            self._cond.notify_all()

    def clear(self) -> None:
        with self._cond:
            self._q.clear()

    def get_all(self, timeout: float = 1.0) -> list:
        with self._cond:
            if not self._q:
                self._cond.wait(timeout)
            out = list(self._q)
            self._q.clear()
            return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--world', default='livingroom_base')
    ap.add_argument('--model', default='px4vision_indoor_0')
    ap.add_argument('--bind', default='0.0.0.0')
    ap.add_argument('--port', type=int, default=15602)
    ap.add_argument('--max-rate-hz', type=float, default=50.0)
    args = ap.parse_args()

    try:
        from gz.transport13 import Node  # type: ignore
        from gz.msgs10.pose_v_pb2 import Pose_V  # type: ignore
    except ImportError as exc:
        print(f'[gz_pose_relay_host] ERROR: gz Python 바인딩 import 실패 — {exc}', file=sys.stderr)
        return 1

    topic = f'/world/{args.world}/pose/info'
    period = 1.0 / args.max_rate_hz
    q = _Queue(maxlen=2000)
    st = {'rx': 0, 'fwd': 0, 'miss': 0, 'last': None, 'warned': False}

    def _on_pose_v(msg) -> None:
        st['rx'] += 1
        stamp = msg.header.stamp
        stamp_s = stamp.sec + stamp.nsec * 1e-9
        for p in msg.pose:
            if p.name == args.model:
                break
        else:
            st['miss'] += 1
            if not st['warned'] and st['miss'] >= 50:
                st['warned'] = True
                names = sorted({p.name for p in msg.pose})
                print(f'[gz_pose_relay_host] WARN: 모델 {args.model!r} 없음 — 보이는 이름 {names[:40]}', flush=True)
            return
        if not should_forward(st['last'], stamp_s, period):
            return
        st['last'] = stamp_s
        pos, ori = p.position, p.orientation
        q.put(pack_frame(PoseFrame(int(stamp.sec), int(stamp.nsec), (pos.x, pos.y, pos.z),
                                   (ori.x, ori.y, ori.z, ori.w), time.time())))
        st['fwd'] += 1

    node = Node()
    if not node.subscribe(Pose_V, topic, _on_pose_v):
        print(f'[gz_pose_relay_host] ERROR: 구독 실패 — {topic}', file=sys.stderr)
        return 1
    print(f'[gz_pose_relay_host] 구독 {topic} 모델 {args.model} → tcp {args.bind}:{args.port} '
          f'(최대 {args.max_rate_hz} Hz)', flush=True)

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((args.bind, args.port))
    server.listen(1)
    while True:
        conn, addr = server.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        q.clear()  # 앞 시행 사이에 쌓인 표본은 보내지 않는다
        print(f'[gz_pose_relay_host] 클라이언트 {addr} (수신 {st["rx"]} · 전달 {st["fwd"]} · '
              f'모델 없음 {st["miss"]} · 대기열 넘침 {q.dropped})', flush=True)
        try:
            while True:
                batch = q.get_all()
                if batch:
                    conn.sendall(b''.join(batch))
        except (BrokenPipeError, ConnectionResetError, OSError):
            print('[gz_pose_relay_host] 클라이언트 끊김 — accept 재대기', flush=True)
        finally:
            conn.close()


if __name__ == '__main__':
    sys.exit(main())
