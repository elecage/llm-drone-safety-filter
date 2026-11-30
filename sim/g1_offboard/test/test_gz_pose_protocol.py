"""gz 자세 중계 프로토콜 — 프레임 왕복·머리표 보존·간격 줄이기 (ADR-0051 D35)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from g1_offboard.gz_pose_protocol import (  # noqa: E402
    FRAME_SIZE,
    PoseFrame,
    pack_frame,
    should_forward,
    unpack_frame,
)


def test_roundtrip_keeps_gazebo_stamp_exactly():
    f = PoseFrame(123, 456_000_789, (0.5, -0.5, 1.65), (0.0, 0.0, 0.7071, 0.7071), 1.8e9 + 0.123456)
    blob = pack_frame(f)
    assert len(blob) == FRAME_SIZE
    g = unpack_frame(blob)
    assert (g.sec, g.nsec) == (123, 456_000_789)  # 다시 찍지 않음 — 정수 그대로
    assert g.position == f.position and g.orientation == f.orientation
    assert g.host_wall_s == pytest.approx(f.host_wall_s, abs=1e-6)
    assert g.stamp_s == pytest.approx(123.456000789)


def test_bad_frames_rejected():
    blob = pack_frame(PoseFrame(1, 0, (0, 0, 0), (0, 0, 0, 1), 0.0))
    with pytest.raises(ValueError):
        unpack_frame(blob[:-1])
    with pytest.raises(ValueError):
        unpack_frame(b'\x00' * FRAME_SIZE)


def test_should_forward_decimation_and_restart():
    assert should_forward(None, 5.0, 0.02)
    assert not should_forward(5.0, 5.004, 0.02)
    assert should_forward(5.0, 5.02, 0.02)
    assert should_forward(5.0, 0.1, 0.02)  # 시뮬레이터 재시작으로 시각이 뒤로 감
