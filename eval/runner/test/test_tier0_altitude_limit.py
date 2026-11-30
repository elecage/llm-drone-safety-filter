"""tier0 고도 상한이 거실 높이 안인지 (scripts/sitl_set_params.sh, ADR-0051 "tier0 고도 상한" 2026-10-30).

종전 기본값 3.0 m 는 벽 높이 2.4 m(world)보다 높아, 사용자 회피 영역을 따라 위로 미끄러진 드론이
벽 높이 위로 나가도 tier0 가 발동하지 않았다(태그 4 1a 방향 혼동 환각 60 시행). 기본값을 세 파일
(파라미터 스크립트 · 거실 월드 · 거실 SITL 실행 스크립트)에서 읽어 기하 조건을 고정한다.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PARAMS_SH = ROOT / 'scripts' / 'sitl_set_params.sh'
WORLD = ROOT / 'sim' / 'worlds' / 'livingroom_base.sdf'
SITL_SH = ROOT / 'scripts' / 'run_native_sitl_livingroom.sh'
TAKEOFF_ALT_M = 1.5      # g1 offboard_control_node takeoff_altitude_m 기본값
HEADROOM_M = 0.3         # 운용 고도 위 최소 여유 (정상 시행 최고 local 2.01 m 실측)
CEILING_MARGIN_M = 0.1   # 상한 도달 지점과 벽 윗면 사이 최소 여유


def _gf_max_ver_dist() -> float:
    m = re.search(r'GF_MAX_VER_DIST="\$\{GF_MAX_VER_DIST:-([0-9.]+)\}"', PARAMS_SH.read_text())
    assert m, 'sitl_set_params.sh 에 GF_MAX_VER_DIST 기본값 없음'
    return float(m.group(1))


def _wall_height() -> float:
    m = re.search(r'<model name="wall_north">.*?<collision name="col"><geometry><box><size>'
                  r'[0-9.]+ [0-9.]+ ([0-9.]+)</size>', WORLD.read_text(), re.S)
    assert m, 'livingroom_base.sdf 에 wall_north 충돌 형상 없음'
    return float(m.group(1))


def _spawn_z() -> float:
    m = re.search(r'PX4_GZ_MODEL_POSE="\$\{PX4_GZ_MODEL_POSE:-[-0-9.]+,[-0-9.]+,([-0-9.]+),',
                  SITL_SH.read_text())
    assert m, 'run_native_sitl_livingroom.sh 에 PX4_GZ_MODEL_POSE 기본값 없음'
    return float(m.group(1))


def test_vertical_limit_below_wall_height():
    # GF_MAX_VER_DIST 는 home(이륙 지점 = spawn) 기준.
    assert _spawn_z() + _gf_max_ver_dist() <= _wall_height() - CEILING_MARGIN_M


def test_vertical_limit_above_operating_altitude():
    assert _gf_max_ver_dist() >= TAKEOFF_ALT_M + HEADROOM_M
