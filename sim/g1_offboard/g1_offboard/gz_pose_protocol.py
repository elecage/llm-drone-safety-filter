"""드론 참 위치 중계 프로토콜 — host gz 자세 → 컨테이너 TCP (ADR-0051 D35, 심사자 R2-1).

순수 함수만 둔다(ROS·gz 의존 없음). host 절반 = ``scripts/gz_pose_relay_host.py``(이 모듈을 경로로 import),
컨테이너 절반 = ``g1_offboard.gz_pose_relay_node``. 둘이 같은 정의를 쓰도록 한 곳에 둔다.

프레임 (고정 길이, 네트워크 바이트 순서):
    MAGIC        '!I'   0x675A5031 ('gZP1')
    sec, nsec    '!qI'  Gazebo 시뮬레이션 시각 — Pose_V 머리표 그대로(다시 찍지 않는다)
    x, y, z      '!3d'  기체 모델 원점 위치, Gazebo world 좌표(ENU) [m]
    qx,qy,qz,qw  '!4d'  자세 사원수 (world 기준)
    host_wall_s  '!d'   host 가 gz 메시지를 받은 벽시계 시각 [s, UNIX] — 참값 경로 지연 분해용

시뮬레이션 시각 머리표를 그대로 두는 이유: PX4 위치(``/fmu/out/vehicle_local_position_v1``)와 ``/clock``
(``px4_clock_bridge_node`` 가 그 위치 메시지의 timestamp 를 재발행)은 같은 경로라, 그 경로의 지연은 ``/clock``
으로는 보이지 않는다. 참값 경로(gz-transport → host 중계 → TCP → 컨테이너)는 독립이므로 그 머리표가 위치 표본
도착 시점의 시뮬레이션 시각을 추정하는 독립 시계가 된다.
"""

from __future__ import annotations

import struct
from typing import NamedTuple, Optional

MAGIC = 0x675A5031  # 'gZP1'
FRAME = struct.Struct('!IqI3d4dd')
FRAME_SIZE = FRAME.size


class PoseFrame(NamedTuple):
    sec: int
    nsec: int
    position: tuple   # (x, y, z) Gazebo world ENU [m]
    orientation: tuple  # (qx, qy, qz, qw)
    host_wall_s: float

    @property
    def stamp_s(self) -> float:
        return self.sec + self.nsec * 1e-9


def pack_frame(frame: PoseFrame) -> bytes:
    x, y, z = frame.position
    qx, qy, qz, qw = frame.orientation
    return FRAME.pack(MAGIC, int(frame.sec), int(frame.nsec), float(x), float(y), float(z),
                      float(qx), float(qy), float(qz), float(qw), float(frame.host_wall_s))


def unpack_frame(blob: bytes) -> PoseFrame:
    """고정 길이 프레임 → PoseFrame.

    Raises:
        ValueError: 길이 불일치 또는 MAGIC 불일치(스트림 어긋남 — 연결을 다시 맺어야 한다).
    """
    if len(blob) != FRAME_SIZE:
        raise ValueError(f'프레임 길이 {len(blob)} ≠ {FRAME_SIZE}')
    magic, sec, nsec, x, y, z, qx, qy, qz, qw, hw = FRAME.unpack(blob)
    if magic != MAGIC:
        raise ValueError(f'MAGIC 불일치 0x{magic:08x}')
    return PoseFrame(sec, nsec, (x, y, z), (qx, qy, qz, qw), hw)


def should_forward(last_stamp_s: Optional[float], stamp_s: float, min_period_s: float) -> bool:
    """간격 줄이기 — 직전에 보낸 머리표보다 min_period_s 이상 뒤면 보낸다.

    시각이 뒤로 가면(시뮬레이터 재시작 — 시행마다 sim_reset 이 gz 를 다시 띄운다) 바로 보낸다.
    """
    if last_stamp_s is None or stamp_s < last_stamp_s:
        return True
    return stamp_s - last_stamp_s >= min_period_s - 1e-9
