#!/usr/bin/env bash
# sitl_get_param.sh — 실행 중인 PX4 SITL 의 파라미터 값을 MAVLink 로 읽어 한 줄로 출력한다.
#
#   scripts/sitl_get_param.sh GF_ACTION        → "1"
#
# run_grid.py 가 시행마다 sim_reset 뒤 tier0 지오펜스 동작(GF_ACTION)을 확인할 때 쓴다(EXPECT_GF_ACTION).
# PX4 는 시행마다 재기동하며 파라미터 파일(rootfs/parameters.bson)을 다시 읽는다. sitl_set_params.sh 로 바꾼
# 값이 파일에 저장되기 전에 PX4 가 종료되면 재기동한 PX4 는 예전 값으로 돈다(2026-11-09, ADR-0051
# "tier0 동작 파라미터 저장 경쟁"). 그래서 실행 중 값이 아니라 리셋 뒤 PX4 가 실제로 쓰는 값을 확인한다.
#
# 정수 파라미터는 PX4 가 param_value(float32) 에 바이트 그대로 싣는다(PARAM_ENCODE_BYTEWISE) — 디코딩한다.
# 실패하면 비영 반환(출력 없음).
set -euo pipefail

NAME="${1:?파라미터 이름}"
PX4_DIR="${PX4_DIR:-$HOME/PX4-Autopilot}"
MAVLINK_PORT="${MAVLINK_PORT:-14540}"
TIMEOUT_S="${TIMEOUT_S:-30}"

# shellcheck disable=SC1091
source "$PX4_DIR/.venv/bin/activate"

python3 - "$NAME" "$MAVLINK_PORT" "$TIMEOUT_S" <<'PYEOF'
import struct
import sys
import time

from pymavlink import mavutil

name, port, timeout_s = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
master = mavutil.mavlink_connection(f'udp:0.0.0.0:{port}', source_system=255)
if master.wait_heartbeat(timeout=timeout_s) is None:
    print(f'heartbeat 미수신 ({timeout_s:.0f}s)', file=sys.stderr)
    sys.exit(2)
deadline = time.time() + 10
while time.time() < deadline:
    master.mav.param_request_read_send(master.target_system, master.target_component, name.encode('ascii'), -1)
    msg = master.recv_match(type='PARAM_VALUE', blocking=True, timeout=2)
    if msg is None or msg.param_id != name:
        continue
    if msg.param_type == mavutil.mavlink.MAV_PARAM_TYPE_INT32:
        print(struct.unpack('<i', struct.pack('<f', msg.param_value))[0])
    else:
        print(msg.param_value)
    sys.exit(0)
print(f'{name} PARAM_VALUE 미수신', file=sys.stderr)
sys.exit(3)
PYEOF
