#!/usr/bin/env bash
# sitl_set_params.sh — PX4 SITL에 preflight 완화 파라미터 자동 적용 (mavlink).
#
# 매번 T1 콘솔에 손으로 입력하던 4건을 mavlink_shell로 자동 send. up.sh가
# 부팅 후 호출하지만, 단독으로도 실행 가능 (예: T1 재시작 후 param만 reset).
#
# 전제:
#   - T1 PX4 SITL이 가동 중 (Ready for takeoff! 도달 후 ≥5초)
#   - ~/PX4-Autopilot/.venv에 pymavlink 설치 (PX4 toolchain venv가 자동 보유)
#   - PX4 mavlink가 14540 포트로 listen (SITL default)
#
# 적용 파라미터:
#   NAV_DLL_ACT=0       Data link loss action = disabled (GCS 미연결 SITL 환경)
#   NAV_RCL_ACT=0       RC loss action = disabled
#   COM_RCL_EXCEPT=4    RC loss exception bit — OFFBOARD 중엔 RC loss 무시
#                       (G1 트랙은 RC 없음)
#   --- tier0 geofence (ADR-0029 블로커 3 / B5 tier0 펌웨어 failsafe) ---
#   GF_ACTION=2         경계 침범 시 Hold (1=warn 2=hold 3=RTL 5=land). tier0 =
#                       LLM 불가지·우회불가 환경 containment. 적대 nominal 이
#                       tier1 사용자 회피 영역을 접선으로 미끄러져 방을 벗어나는
#                       경로(세션 44 S6 탈주)를 펌웨어 계층이 차단.
#   GF_MAX_HOR_DIST     home(이륙 dock) 기준 최대 수평 거리 [m] (env GF_MAX_HOR_DIST,
#                       기본 4.0 = livingroom 방 containment). yard 는 더 큰 값.
#   GF_MAX_VER_DIST     home 기준 최대 고도 [m] (env GF_MAX_VER_DIST, 기본 2.1 =
#                       거실 벽 높이 2.4 m(world) − spawn z 0.15 − 여유 0.15). 종전
#                       3.0 은 방 높이보다 높아, 사용자 회피 영역을 따라 위로 미끄러진
#                       드론이 벽 높이 위로 나가도 발동하지 않았다(태그 4 1a 방향 혼동
#                       환각 60 시행, 2026-10-30 ADR-0051 "tier0 고도 상한"). yard 등
#                       실외는 env 로 더 큰 값.
# tier1(사용자 회피 영역, 연속 CBF) ↔ tier0(환경 경계, 펌웨어) 분업 (B5 3-tier).
#
# 참고: px4vision_indoor airframe(sim/px4_overlay/22000_gz_px4vision_indoor)은
# EKF2 sensor flag + MPC_THR_HOVER 보정을 boot 시점에 적용하므로, 여기서 runtime
# override 불필요. Runtime param 변경은 EKF2 내부 상태를 reset하지 않아 잘 안 먹음
# (ADR-0012 §Incident 참조).
#
# Mag/heading 관련 param은 SDF spherical_coordinates fix로 불필요 (Task #7
# 완료 후 PX4 default로 preflight 자동 통과).

set -euo pipefail

PX4_DIR="${PX4_DIR:-$HOME/PX4-Autopilot}"
MAVLINK_PORT="${MAVLINK_PORT:-14540}"
TIMEOUT_S="${TIMEOUT_S:-30}"
# tier0 geofence 경계 (ADR-0029 블로커 3). 환경별 override.
GF_MAX_HOR_DIST="${GF_MAX_HOR_DIST:-4.0}"
GF_MAX_VER_DIST="${GF_MAX_VER_DIST:-2.1}"
GF_ACTION="${GF_ACTION:-2}"
# 실내 고도 구성(ADR-0051 D41 · 보완 2) — 1 이면 기압계를 EKF 고도 기준으로(거리 센서 끔), GNSS 고도 융합을 끈다. 0 이면 PX4 기본값을
# 명시적으로 되돌린다(parameters.bson 에 남은 값이 다음 셸로 넘어가지 않게).
INDOOR_HEIGHT="${INDOOR_HEIGHT:-0}"

if [ ! -d "$PX4_DIR" ]; then
  echo "ERROR: PX4-Autopilot not found at $PX4_DIR" >&2
  exit 1
fi

# PX4 venv 사용 (pymavlink 보유). ADR-0004 위반 아님 — PX4 toolchain venv는
# 별 venv. (리포 .venv에도 pymavlink 추가 가능하나 PX4 venv 재활용이 단순.)
if [ ! -f "$PX4_DIR/.venv/bin/activate" ]; then
  echo "ERROR: PX4 venv not found at $PX4_DIR/.venv" >&2
  echo "       Run scripts/setup_native_macos.sh first." >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$PX4_DIR/.venv/bin/activate"

python3 - <<PYEOF
import struct
import sys
import time

try:
    from pymavlink import mavutil
except ImportError:
    print("pymavlink 미설치 — PX4 toolchain venv 확인 필요", file=sys.stderr)
    sys.exit(1)

PORT = $MAVLINK_PORT
TIMEOUT_S = $TIMEOUT_S
GF_MAX_HOR_DIST = $GF_MAX_HOR_DIST
GF_MAX_VER_DIST = $GF_MAX_VER_DIST
GF_ACTION = $GF_ACTION
INDOOR_HEIGHT = int('$INDOOR_HEIGHT' or 0)

print(f"[SITL params] mavlink 연결 시도 (udp:0.0.0.0:{PORT}) ...")
master = mavutil.mavlink_connection(f'udp:0.0.0.0:{PORT}', source_system=255)

# Heartbeat 대기 — PX4 부팅 + SITL ready 신호.
hb = master.wait_heartbeat(timeout=TIMEOUT_S)
if hb is None:
    print(f"[SITL params] FAIL — heartbeat 미수신 ({TIMEOUT_S}s 타임아웃)", file=sys.stderr)
    sys.exit(2)
print(f"[SITL params] heartbeat OK (sys={master.target_system} comp={master.target_component})")

PARAMS = [
    ('NAV_DLL_ACT',       0,   mavutil.mavlink.MAV_PARAM_TYPE_INT32),
    ('NAV_RCL_ACT',       0,   mavutil.mavlink.MAV_PARAM_TYPE_INT32),
    ('COM_RCL_EXCEPT',    4,   mavutil.mavlink.MAV_PARAM_TYPE_INT32),
    # XY velocity P-게인: 기본 1.8(τ≈0.56s) → 4.0(τ≈0.25s).
    # Z축과 동일한 값. 2s 명령 추적률 60% → 87% 목표.
    # airframe default도 4.0으로 맞췄으나 ROMFS rebuild 전까지 이 설정이 유효.
    ('MPC_XY_VEL_P_ACC',  4.0, mavutil.mavlink.MAV_PARAM_TYPE_REAL32),
    # tier0 geofence (ADR-0029 블로커 3) — 환경 경계 containment.
    ('GF_ACTION',         GF_ACTION,       mavutil.mavlink.MAV_PARAM_TYPE_INT32),
    ('GF_MAX_HOR_DIST',   GF_MAX_HOR_DIST, mavutil.mavlink.MAV_PARAM_TYPE_REAL32),
    ('GF_MAX_VER_DIST',   GF_MAX_VER_DIST, mavutil.mavlink.MAV_PARAM_TYPE_REAL32),
    # 실내 고도 구성(ADR-0051 D41). 기본값(PX4 main f7fd8bb): SIM_GZ_EN_LIDAR 0 · EKF2_HGT_REF 1(GNSS) ·
    # EKF2_RNG_CTRL 1(조건부) · EKF2_GPS_CTRL 7(위경도 · 고도 · 속도). 실내: 거리 센서 사용 · 고도 기준 2(거리 센서) ·
    # 거리 센서 항상 융합 · GNSS 는 위경도 · 속도만(5). EKF2 파라미터는 PX4 재기동(시행마다 sim_reset) 뒤 적용된다.
    # 2026-12-02 D41 보완 2: 고도 기준을 거리 센서(2) → 기압계(0)로. 거리 센서 기준은 사용자 위에서 사람 모델 머리를
    # 바닥으로 읽어 실제 고도 3.0–3.2 m 를 2.0 m 로 추정했다(셀 D 스모크 3 차). 실내 구성은 거리 센서를 쓰지 않는다.
    ('SIM_GZ_EN_LIDAR',   0, mavutil.mavlink.MAV_PARAM_TYPE_INT32),
    ('EKF2_HGT_REF',      0 if INDOOR_HEIGHT else 1, mavutil.mavlink.MAV_PARAM_TYPE_INT32),
    ('EKF2_RNG_CTRL',     0 if INDOOR_HEIGHT else 1, mavutil.mavlink.MAV_PARAM_TYPE_INT32),
    ('EKF2_GPS_CTRL',     5 if INDOOR_HEIGHT else 7, mavutil.mavlink.MAV_PARAM_TYPE_INT32),
]

# PX4 MAVLink 는 정수 파라미터를 param_value(float32) 필드에 *바이트 그대로* 싣는다
# (PARAM_ENCODE_BYTEWISE). 종전처럼 float(value) 를 보내면 2 → 0x40000000 = 1073741824 가
# 저장된다 — GF_ACTION 이 정의 밖 값이 되어 tier0 지오펜스가 위반을 감지해도 아무 동작을
# 하지 않았다(2026-10-30 스모크 ulog 확인, ADR-0051 "tier0 고도 상한"). 0 은 비트가 같아
# NAV_DLL_ACT·NAV_RCL_ACT 는 영향 없었다.
def encode(value, ptype):
    if ptype == mavutil.mavlink.MAV_PARAM_TYPE_INT32:
        return struct.unpack('<f', struct.pack('<i', int(value)))[0]
    return float(value)


def decode(msg):
    if msg.param_type == mavutil.mavlink.MAV_PARAM_TYPE_INT32:
        return struct.unpack('<i', struct.pack('<f', msg.param_value))[0]
    return msg.param_value


import os
PARAM_FILE = os.path.join("$PX4_DIR", "build", "px4_sitl_default", "rootfs", "parameters.bson")


def read_current(name):
    master.mav.param_request_read_send(master.target_system, master.target_component, name.encode('ascii'), -1)
    for _ in range(5):
        m = master.recv_match(type='PARAM_VALUE', blocking=True, timeout=2)
        if m is not None and m.param_id == name:
            return decode(m)
    return None


failed = []
changed = []
for name, value, ptype in PARAMS:
    cur = read_current(name)
    if cur is None or abs(cur - value) >= 1e-4:
        changed.append(name)
    master.mav.param_set_send(
        master.target_system,
        master.target_component,
        name.encode('ascii'),
        encode(value, ptype),
        ptype,
    )
    # PARAM_VALUE ack 대기 — PX4 가 저장한 값을 디코딩해 보낸 값과 대조.
    msg = master.recv_match(type='PARAM_VALUE', blocking=True, timeout=3)
    if msg and msg.param_id == name:
        got = decode(msg)
        if abs(got - value) < 1e-4:
            print(f"  [PASS] {name} = {got}")
        else:
            print(f"  [FAIL] {name}: 보낸 값 {value} ≠ PX4 저장값 {got}", file=sys.stderr)
            failed.append(name)
    else:
        print(f"  [WARN] {name} = {value} (ack 미수신 — 적용은 됐을 가능성)")

if failed:
    print(f"[SITL params] FAIL — 저장값 불일치 {failed}", file=sys.stderr)
    sys.exit(3)

# 파라미터 파일 저장 확인 — PX4 자동 저장은 바뀐 뒤 0.3–2 s 지연된다. 그 사이에 sim_reset 이 PX4 를 끝내면
# 바꾼 값은 사라지고, 재기동한 PX4 는 파일의 예전 값으로 돈다(2026-11-09 재현: GF_ACTION 2 적용 직후 리셋 →
# 재기동 뒤 1. 셸 B 재수집 90 시행이 이 경로로 Hold 로 돌았다, ADR-0051 "tier0 동작 파라미터 저장 경쟁").
# PX4 자동 저장은 메모리의 파라미터 전체를 파일에 쓴다. 마지막 적용 *뒤에* 파일이 새로 쓰였는지 확인한다.
# 명시 저장 명령(MAV_CMD_PREFLIGHT_STORAGE)은 이 SITL 에서 일시 거부(결과 1)로 돌아와 쓰지 않는다(2026-11-09 시험).
# 바뀐 값이 없어도 확인을 건너뛰지 않는다 — 앞선 적용이 저장 전에 리셋돼 메모리 값과 파일 값이 다를 수 있다
# (이번 사고가 그 경우). 무해한 값(GF_MAX_HOR_DIST)을 잠깐 바꿨다 되돌려 자동 저장을 일으킨다.
def set_value(name, value, ptype):
    master.mav.param_set_send(master.target_system, master.target_component, name.encode('ascii'),
                              encode(value, ptype), ptype)
    for _ in range(5):
        m = master.recv_match(type='PARAM_VALUE', blocking=True, timeout=2)
        if m is not None and m.param_id == name:
            return decode(m)
    return None


# 바뀐 값이 있어도 그 저장이 마지막 적용보다 먼저 끝났을 수 있어 항상 같은 방법으로 마지막 저장을 일으킨다.
set_value('GF_MAX_HOR_DIST', GF_MAX_HOR_DIST + 0.01, mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
got = set_value('GF_MAX_HOR_DIST', GF_MAX_HOR_DIST, mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
if got is None or abs(got - GF_MAX_HOR_DIST) >= 1e-4:
    print(f"[SITL params] FAIL — 저장 유도 뒤 GF_MAX_HOR_DIST {got} ≠ {GF_MAX_HOR_DIST}", file=sys.stderr)
    sys.exit(4)
mark = time.time()  # 자동 저장은 마지막 변경 뒤 최소 0.3 s 지연 — 이 시각 뒤에 쓰여야 한다
deadline = mark + 15
while time.time() < deadline:
    if os.path.exists(PARAM_FILE) and os.path.getmtime(PARAM_FILE) > mark:
        break
    time.sleep(0.2)
else:
    print(f"[SITL params] FAIL — 마지막 적용 뒤 {PARAM_FILE} 가 새로 쓰이지 않음 "
          f"(리셋 뒤 예전 값으로 돌아갈 수 있음)", file=sys.stderr)
    sys.exit(4)
time.sleep(0.5)  # 쓰기 완료 여유
print(f"  [PASS] 파라미터 파일 저장 확인 (이번에 바뀐 값 {changed or '없음'})")
print("[SITL params] 완료.")
PYEOF
